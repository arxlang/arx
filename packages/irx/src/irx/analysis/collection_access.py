"""
title: Resolve collection access from semantic receiver types.
"""

import astx

from plum import dispatch
from public import private

from irx.analysis.collection_base import collection_base_access
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.ownership import resource_ownership
from irx.analysis.sets import MUTATING_COLLECTION_METHODS, resolve_set_method
from irx.builtins.collections.sets import set_element_type
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import copy_type, typechecked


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
    analyzer._semantic(node).normalized_collection = normalized
    analyzer._set_type(node, analyzer._expr_type(normalized))
    analyzer._set_resource_ownership(node, resource_ownership(normalized))
    return True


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
    if not isinstance(analyzer._expr_type(node.value), astx.DataFrameType):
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
