"""
title: Resolve declaration initializers without erasing inference requests.
"""

import astx

from public import private

from irx.analysis.class_lifecycle import lifecycle_children
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.resolved_nodes import FailedInferenceType
from irx.analysis.types import clone_type, is_none_type
from irx.analysis.validation import validate_assignment
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@private
@typechecked
def local_dataframe_type(
    analyzer: SemanticAnalyzerCore, name: str, value: astx.DataFrameType
) -> astx.DataFrameType:
    """
    title: Retain known columns only for a binding with one definition.
    parameters:
      analyzer: Semantic analyzer for the function.
      name: Local binding receiving the table.
      value: Type and column information from its initializer.
    returns: Value schema when stable, otherwise a plain table.
    """
    function = analyzer.context.current_function
    if (
        value.columns is None
        or function is None
        or function.definition is None
    ):
        return astx.DataFrameType()
    writes = function.signature.metadata.get("dataframe_rebindings")
    if writes is None:
        writes = set()
        pending: list[astx.AST] = [function.definition.body]
        while pending:
            node = pending.pop()
            if (
                isinstance(node, astx.BinaryOp)
                and node.op_code == "="
                and isinstance(node.lhs, astx.Identifier)
            ):
                writes.add(node.lhs.name)
            elif isinstance(node, astx.VariableAssignment):
                writes.add(node.name)
            elif isinstance(node, astx.BorrowArgument | astx.BorrowRetarget):
                if node.access == astx.BorrowAccess.exclusive and isinstance(
                    node.source, astx.Identifier
                ):
                    writes.add(node.source.name)
            elif isinstance(node, astx.BorrowDeclaration):
                if node.access == astx.BorrowAccess.exclusive and isinstance(
                    node.value, astx.Identifier
                ):
                    writes.add(node.value.name)
            pending.extend(lifecycle_children(node))
        function.signature.metadata["dataframe_rebindings"] = writes
    return (
        astx.DataFrameType()
        if name in writes
        else astx.DataFrameType(value.columns, row_count=value.row_count)
    )


@private
@typechecked
def resolve_initializer_type(
    analyzer: SemanticAnalyzerCore,
    node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
) -> astx.DataType | None:
    """
    title: Resolve a declaration initializer for storage or error recovery.
    summary: Analyze each initializer once per visit. Explicit annotations
      provide contextual literal types; inference supplies no expected type.
      Neither path changes the original annotation. Missing, ambiguous, and
      non-value inference reserves the declaration with a recovery type.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    returns: Concrete storage type, recovery type, or no type.
    """
    info = analyzer._semantic(node)
    info.resolved_type = None
    info.resolved_symbol = None
    info.module_storage = None
    info.resource_ownership = None
    inferred = isinstance(node.type_, astx.InferredType)
    missing = node.value is None or isinstance(node.value, astx.Undefined)
    if not inferred:
        declared = analyzer._resolve_declared_type(node.type_, node=node)
        if isinstance(declared, FailedInferenceType):
            return declared
    if missing and (
        inferred or node.mutability == astx.MutabilityKind.constant
    ):
        analyzer.context.diagnostics.add(
            f"Declaration '{node.name}' requires an initializer",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
        )
        return FailedInferenceType() if inferred else None
    if missing:
        return node.type_
    value = node.value
    assert value is not None
    if (
        not inferred
        and isinstance(node.type_, astx.NullableType)
        and isinstance(value, astx.LiteralNone)
    ):
        value = astx.Cast(value, node.type_)
        value.loc = node.value.loc
        node.value = value
    contextualize_literal(value, None if inferred else node.type_)
    diagnostics = analyzer.context.diagnostics
    checkpoint = diagnostics.checkpoint()
    analyzer.visit(value)
    value_type = analyzer._expr_type(value)
    if isinstance(value_type, FailedInferenceType):
        return value_type if inferred else node.type_
    if inferred and diagnostics.has_errors_since(checkpoint):
        return FailedInferenceType()
    if inferred and isinstance(value, astx.LiteralNone):
        analyzer.context.diagnostics.add(
            f"Cannot infer a concrete type for '{node.name}' from none; "
            "supply an explicit nullable type",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return FailedInferenceType()
    if not analyzer._require_value_expression(
        value, context=f"Initializer for '{node.name}'", fallback=node
    ):
        return FailedInferenceType() if inferred else None
    if isinstance(value_type, astx.DataFrameType) and (
        inferred
        or (
            isinstance(node.type_, astx.DataFrameType)
            and node.type_.columns is None
        )
    ):
        return local_dataframe_type(analyzer, node.name, value_type)
    if inferred:
        if (
            value_type is None
            or is_none_type(value_type)
            or isinstance(value_type, astx.InferredType)
            or type(value_type) in {astx.DataType, astx.types.AnyType}
        ):
            analyzer.context.diagnostics.add(
                f"Cannot infer a concrete type for '{node.name}'; "
                "supply an explicit type or typed constructor",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return FailedInferenceType()
        analyzer._resolve_declared_type(value_type, node=node)
        return clone_type(value_type)
    validate_assignment(
        analyzer.context.diagnostics,
        target_name=node.name,
        target_type=node.type_,
        value_type=value_type,
        node=node,
    )
    return node.type_
