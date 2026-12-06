"""
title: Resolve collection access from semantic receiver types.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import astx

from plum import dispatch
from public import private

from irx.analysis.annotations import BoundAnnotation
from irx.analysis.collection_base import collection_base_access
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import FailedInferenceType, SemanticClass
from irx.analysis.sets import MUTATING_COLLECTION_METHODS, resolve_set_method
from irx.analysis.types import same_type
from irx.builtins.collections.sets import set_element_type
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import copy_type, typechecked

if TYPE_CHECKING:
    from irx.analysis.analyzer import SemanticAnalyzer


@private
@typechecked
def attach_collection_operation(
    analyzer: SemanticAnalyzerCore, node: astx.AST, normalized: astx.Expr
) -> bool:
    """
    title: Preserve an analyzed operation for type-independent lowering.
    summary: The original receiver is emitted only by the normalized
      operation. Lowering consumes this sidecar without reclassifying
      receiver types.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      normalized: Normalized.
    returns: 'Result of this operation: preserve an analyzed operation
      for type-independent lowering.'
    """
    normalized.loc = node.loc
    analyzer.visit(normalized)
    return attach_checked_operation(analyzer, node, normalized)


@private
@typechecked
def attach_checked_operation(
    analyzer: SemanticAnalyzerCore, node: astx.AST, normalized: astx.Expr
) -> bool:
    """
    title: Publish the result type, ownership and lowering plan of a checked
      expression.
    parameters:
      analyzer: Analyzer that checked the expression.
      node: Source access.
      normalized: Checked replacement operation.
    returns: True when the source access has been handled.
    """
    analyzer._semantic(node).normalized_collection = normalized
    analyzer._set_type(node, analyzer._expr_type(normalized))
    analyzer._set_resource_ownership(node, resource_ownership(normalized))
    return True


@private
@typechecked
def schema_argument(
    bound: BoundAnnotation | None,
) -> astx.AnnotationGroup | None:
    """
    title: Extract the sole named pack of a frame specialization.
    parameters:
      bound: Concrete class binding, when present.
    returns: Ordered schema or None for a different class shape.
    """
    if bound is None or len(bound.arguments) != 1:
        return None
    fields = bound.arguments[0][1]
    if (
        isinstance(fields, astx.AnnotationGroup)
        and fields.entry_kind == "Field"
    ):
        return fields
    return None


@private
@typechecked
def selected_columns(
    analyzer: SemanticAnalyzerCore,
    node: astx.FieldAccess | astx.SubscriptExpr,
    schema: astx.AnnotationGroup,
) -> astx.AnnotationGroup | None:
    """
    title: Select concrete types in the order requested by the author.
    parameters:
      analyzer: Analyzer reporting invalid selectors.
      node: Written selection.
      schema: Ordered receiver schema.
    returns: Static keyword arguments for the selection hook.
    """
    keys: list[astx.Expr]
    if isinstance(node, astx.FieldAccess):
        keys = [astx.LiteralString(node.field_name, loc=node.loc)]
    elif isinstance(node.index, (astx.ListExpr, astx.LiteralList)):
        keys = list(node.index.elements)
    else:
        keys = [node.index]
    selected: dict[str, astx.DataType] = {}
    if not keys:
        analyzer.context.diagnostics.add(
            "column projection requires at least one label", node=node
        )
        return None
    for key in keys:
        if not isinstance(key, astx.LiteralString):
            analyzer.context.diagnostics.add(
                "column selection requires literal string labels", node=key
            )
            return None
        if key.value in selected:
            analyzer.context.diagnostics.add(
                f"duplicate column '{key.value}'", node=key
            )
            return None
        position = schema.field_positions.get(key.value)
        if position is None:
            analyzer.context.diagnostics.add(
                f"unknown column '{key.value}'", node=key
            )
            return None
        selected[key.value] = schema.arguments[position]
    return astx.AnnotationGroup(
        tuple(selected.values()),
        tuple(selected),
        loc=node.loc,
        label_locs=tuple(key.loc for key in keys),
    )


@private
@typechecked
def resolve_schema_selection(
    analyzer: SemanticAnalyzerCore,
    node: astx.FieldAccess | astx.SubscriptExpr,
    cls: SemanticClass,
) -> bool:
    """
    title: Bind ordinary column selection to the receiver's explicit methods.
    parameters:
      analyzer: Analyzer resolving the receiver and method.
      node: Written selection expression.
      cls: Nominal class of the receiver.
    returns: Whether an explicit selection hook handled the operation.
    """
    if TYPE_CHECKING:
        assert isinstance(analyzer, SemanticAnalyzer)
    if isinstance(node, astx.SubscriptExpr) and node.is_slice:
        if "__slice__" not in cls.method_groups:
            return False
        names = ("start", "stop", "step")
        bounds = (node.lower, node.upper, node.step)
        keywords = tuple(
            astx.KeywordArgument(
                name, cast(astx.DataType, bound), loc=bound.loc
            )
            for name, bound in zip(names, bounds, strict=True)
            if not isinstance(bound, astx.LiteralNone)
        )
        call = astx.MethodCall(node.value, "__slice__", (), keywords=keywords)
        call.loc = node.loc
        analyzer.resolve_receiver_method(call)
        dispatch = analyzer._semantic(call).resolved_method_call
        if dispatch:
            params = tuple(dispatch.function.prototype.args)
            if tuple(param.name for param in params) != names or any(
                not same_type(param.type_, astx.Int64())
                or not analyzer._argument_has_default(param)
                for param in params
            ):
                analyzer.context.diagnostics.add(
                    "slice hooks require defaulted i64 bounds "
                    "start, stop and step",
                    node=node,
                )
        actual = analyzer._expr_type(call)
        if actual is not None and not same_type(
            actual, analyzer._expr_type(node.value)
        ):
            analyzer.context.diagnostics.add(
                "row slicing must preserve the receiver type", node=node
            )
        return attach_checked_operation(analyzer, node, call)
    if (
        isinstance(node, astx.FieldAccess)
        and node.field_name in cls.member_table
    ):
        return False
    multiple = isinstance(node, astx.SubscriptExpr) and isinstance(
        node.index, (astx.ListExpr, astx.LiteralList)
    )
    method = "__project__" if multiple else "__columns__"
    if method not in cls.method_groups:
        return False
    resolver = analyzer.context.annotations
    key = cls.module_key, cls.name
    schema = (
        schema_argument(resolver.applications.get(key)) if resolver else None
    )
    if resolver is None or schema is None:
        analyzer.context.diagnostics.add(
            "column selection requires one named schema pack", node=node
        )
        return True
    selected = selected_columns(analyzer, node, schema)
    if selected is None:
        return True
    call = astx.MethodCall(node.value, method, ())
    call.loc = node.loc
    astx.set_template_args(call, selected)
    analyzer.resolve_receiver_method(call)
    actual = analyzer._expr_type(call)
    if isinstance(actual, FailedInferenceType) or actual is None:
        analyzer._set_type(node, actual)
        return True
    result_key = (
        (actual.module_key or "", actual.name)
        if isinstance(actual, astx.ClassType)
        else None
    )
    if multiple:
        fields = (
            schema_argument(resolver.applications.get(result_key))
            if result_key
            else None
        )
        if not (
            result_key
            and resolver.origins.get(result_key) == resolver.origins[key]
            and fields
            and fields.labels == selected.labels
            and all(
                same_type(a, b)
                for a, b in zip(
                    fields.arguments, selected.arguments, strict=True
                )
            )
        ):
            analyzer.context.diagnostics.add(
                "projection must return the frame with the selected "
                "schema in order",
                node=node,
            )
        return attach_checked_operation(analyzer, node, call)
    label = selected.labels[0]
    assert label is not None
    if result_key is None or resolver.record_fields.get(result_key) != {label}:
        analyzer.context.diagnostics.add(
            "column selection must return a record with the selected field",
            node=node,
        )
        return True
    field = astx.FieldAccess(call, label)
    field.loc = node.loc
    analyzer.resolve_receiver_field(field)
    return attach_checked_operation(analyzer, node, field)


@private
@dispatch
@typechecked
def resolve_collection_access(
    analyzer: SemanticAnalyzerCore, node: astx.AST
) -> bool:
    """
    title: Reject unsupported internal collection-access node shapes.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    returns: 'Result of this operation: reject unsupported internal
      collection-access node shapes.'
    raises:
      TypeError: If the caller supplies a non-access node.
    """
    del analyzer
    raise TypeError(
        f"Unsupported collection-access node: {type(node).__name__}"
    )


@copy_type(resolve_collection_access)
@dispatch
@typechecked
def resolve_collection_access(
    analyzer: SemanticAnalyzerCore, node: astx.MethodCall
) -> bool:
    """
    title: Resolve list append and dataframe metadata from the receiver
      type.
    summary: DataFrame nrows/ncols take no arguments, keywords, or
      template arguments and normalize to the canonical i64 count
      operations. Invalid signatures report a type mismatch at the
      call's source location; non-DataFrame receivers retain their
      ordinary method rules.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    returns: Resolved list append and dataframe metadata from the
      receiver type.
    """
    analyzer._semantic(node).normalized_collection = None
    receiver_type = analyzer._expr_type(node.receiver)
    analyzer._semantic(node).resolved_set_operation = None
    if isinstance(receiver_type, astx.ClassType):
        access = (
            astx.BorrowAccess.exclusive
            if node.method_name in MUTATING_COLLECTION_METHODS
            else astx.BorrowAccess.read_only
        )
        base = collection_base_access(
            analyzer, node.receiver, access, method=node.method_name
        )
        if base is not None:
            call = astx.MethodCall(
                base, node.method_name, node.args, keywords=node.keywords
            )
            if templates := astx.get_template_args(node):
                astx.set_template_args(call, templates)
            return attach_collection_operation(analyzer, node, call)
    if (key := set_element_type(receiver_type)) is not None:
        resolve_set_method(analyzer, node, key)
        return True
    if (
        isinstance(receiver_type, astx.ListType)
        and node.method_name == "append"
    ):
        if (
            node.keywords
            or astx.get_template_args(node)
            or len(node.args) != 1
        ):
            analyzer.context.diagnostics.add(
                "List append expects exactly one positional argument "
                "and no templates",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return True
        return attach_collection_operation(
            analyzer, node, astx.ListAppend(node.receiver, node.args[0])
        )
    if not isinstance(
        receiver_type, astx.DataFrameType
    ) or node.method_name not in {"nrows", "ncols"}:
        return False
    if node.args or node.keywords or astx.get_template_args(node):
        analyzer.context.diagnostics.add(
            f"DataFrame {node.method_name} expects no arguments or templates",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return True
    operation = (
        astx.DataFrameRowCount(node.receiver)
        if node.method_name == "nrows"
        else astx.DataFrameColumnCount(node.receiver)
    )
    return attach_collection_operation(analyzer, node, operation)


@copy_type(resolve_collection_access)
@dispatch
@typechecked
def resolve_collection_access(
    analyzer: SemanticAnalyzerCore, node: astx.FieldAccess
) -> bool:
    """
    title: Resolve dataframe field-style access without frontend type guesses.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    returns: Resolved dataframe field-style access without frontend type
      guesses.
    """
    analyzer._semantic(node).normalized_collection = None
    receiver = analyzer._expr_type(node.value)
    if isinstance(receiver, astx.ClassType):
        cls = analyzer._resolve_class_from_type(
            receiver, node=node, unknown_message="unknown class {name}"
        )
        return cls is not None and resolve_schema_selection(
            analyzer, node, cls
        )
    if not isinstance(receiver, astx.DataFrameType):
        return False
    if receiver.columns is None:
        analyzer.context.diagnostics.add(
            "Runtime-schema dataframe column access requires a static schema",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
        )
        return True
    return attach_collection_operation(
        analyzer, node, astx.DataFrameColumnAccess(node.value, node.field_name)
    )


@copy_type(resolve_collection_access)
@dispatch
@typechecked
def resolve_collection_access(
    analyzer: SemanticAnalyzerCore, node: astx.SubscriptExpr
) -> bool:
    """
    title: Resolve dataframe string keys while preserving static-schema checks.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    returns: Resolved dataframe string keys while preserving static-schema
      checks.
    """
    analyzer._semantic(node).normalized_collection = None
    base = collection_base_access(
        analyzer, node.value, astx.BorrowAccess.read_only
    )
    if base is not None:
        normalized = (
            astx.SubscriptExpr(
                base, lower=node.lower, upper=node.upper, step=node.step
            )
            if node.is_slice
            else astx.SubscriptExpr(base, index=node.index)
        )
        return attach_collection_operation(analyzer, node, normalized)
    receiver = analyzer._expr_type(node.value)
    if isinstance(receiver, astx.ClassType):
        resolver = analyzer.context.annotations
        fields = (
            resolver.record_fields.get(
                (receiver.module_key or "", receiver.name)
            )
            if resolver
            else None
        )
        if fields is not None and not node.is_slice:
            if (
                not isinstance(node.index, astx.LiteralString)
                or node.index.value not in fields
            ):
                analyzer.context.diagnostics.add(
                    "record access requires a known static label",
                    node=node.index,
                )
                analyzer._set_type(node, FailedInferenceType())
                return True
            field = astx.FieldAccess(node.value, node.index.value)
            field.loc = node.loc
            if TYPE_CHECKING:
                assert isinstance(analyzer, SemanticAnalyzer)
            analyzer.resolve_receiver_field(field)
            return attach_checked_operation(analyzer, node, field)
        cls = analyzer._resolve_class_from_type(
            receiver, node=node, unknown_message="unknown class {name}"
        )
        if cls is not None and resolve_schema_selection(analyzer, node, cls):
            return True
    if not isinstance(receiver, astx.DataFrameType):
        return False
    if node.is_slice or not isinstance(node.index, astx.LiteralString):
        analyzer.context.diagnostics.add(
            "DataFrame column access requires one string literal key",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return True
    return attach_collection_operation(
        analyzer,
        node,
        astx.DataFrameStringColumnAccess(node.value, node.index.value),
    )
