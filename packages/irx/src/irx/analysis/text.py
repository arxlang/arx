"""
title: Semantic contracts for checked Unicode text operations.
summary: len and ord take one positional text value. int(text, base=10)
  accepts ASCII digits/letters with an optional sign and surrounding
  whitespace, returning i64 without prefixes, underscores, Unicode
  digits, or partial parse. split(sep=none, maxsplit=-1) and strip(chars=none)
  use Unicode whitespace by default. Explicit separators preserve
  empty fields; chars is a code-point set. Indexing and half-open
  slicing use nonnegative code-point positions, clipped slice bounds,
  and step 1. Owned results never borrow source storage.
"""

import astx

from public import private

from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.ownership import (
    list_resource_ownership,
    string_resource_ownership,
)
from irx.analysis.resolved_nodes import (
    OwnershipKind,
    ResolvedTextOperation,
    TextOperationKind,
)
from irx.analysis.types import is_assignable, is_integer_type, is_string_type
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@private
@typechecked
def is_cache_safe_index(
    analyzer: SemanticAnalyzerCore, expression: astx.AST
) -> bool:
    """
    title: Recognize integer index expressions without side effects.
    summary: Allow integer arithmetic, but retain the receiver snapshot for
      calls, assignments and other expressions that could mutate it.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      expression: Evaluated index expression.
    returns: Whether the index can be evaluated without mutating the receiver.
    """
    if not is_integer_type(analyzer._expr_type(expression)):
        return False
    if isinstance(expression, astx.Identifier | astx.LiteralInteger):
        return True
    if isinstance(expression, astx.BinaryOp) and expression.op_code in {
        "+",
        "-",
        "*",
    }:
        return is_cache_safe_index(
            analyzer, expression.lhs
        ) and is_cache_safe_index(analyzer, expression.rhs)
    return False


@private
@typechecked
def plan_text_query_cache(
    analyzer: SemanticAnalyzerCore,
    kind: TextOperationKind,
    evaluations: tuple[astx.AST, ...],
) -> bool:
    """
    title: Select bindings that can safely reuse UTF-8 query metadata.
    summary: Keep snapshots for computed receivers and index expressions
      that can call code or mutate the receiver.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      kind: Resolved text operation.
      evaluations: Operands in source evaluation order.
    returns: Whether the receiver can be queried in place.
    """
    function = analyzer.context.current_function
    if function is None or function.signature.metadata.get("generator"):
        return False
    if kind not in {TextOperationKind.LENGTH, TextOperationKind.INDEX}:
        return False
    if kind is TextOperationKind.INDEX and not is_cache_safe_index(
        analyzer, evaluations[1]
    ):
        return False
    receiver = evaluations[0]
    if not isinstance(receiver, astx.Identifier):
        return False
    symbol = analyzer._semantic(receiver).resolved_symbol
    if symbol is None or not isinstance(
        symbol.declaration, astx.Argument | astx.VariableDeclaration
    ):
        return False
    analyzer._semantic(symbol.declaration).text_query_cache = True
    return True


@private
@typechecked
def text_error(
    analyzer: SemanticAnalyzerCore, node: astx.AST, message: str
) -> None:
    """
    title: Report a text-contract violation at its source expression.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      message: Diagnostic or output message.
    """
    analyzer.context.diagnostics.add(
        message, node=node, code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    )


@private
@typechecked
def set_text_operation(
    analyzer: SemanticAnalyzerCore,
    node: astx.AST,
    kind: TextOperationKind,
    evaluations: tuple[astx.AST, ...],
    indices: tuple[int | None, ...],
) -> None:
    """
    title: Publish a validated operation with explicit result ownership.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      kind: Kind of value or operation.
      evaluations: Evaluations.
      indices: Indices.
    """
    for value in evaluations:
        if not isinstance(value, astx.Expr):
            text_error(analyzer, value, "text operands must be expressions")
            return
    if not all(
        analyzer._require_value_expression(value, context="text operand")
        for value in evaluations
    ):
        return
    info = analyzer._semantic(node)
    info.resolved_text_operation = ResolvedTextOperation(
        kind,
        evaluations,
        indices,
        cache_receiver=plan_text_query_cache(analyzer, kind, evaluations),
    )
    info.resource_ownership = None
    result: astx.DataType = astx.Int64()
    if kind is TextOperationKind.FLOAT:
        result = astx.Float64()
    elif kind is TextOperationKind.SPLIT:
        result = astx.ListType([astx.String()])
        info.resource_ownership = list_resource_ownership(OwnershipKind.OWNED)
    elif kind is TextOperationKind.CODEPOINTS:
        result = astx.ListType([astx.Int64()])
        info.resource_ownership = list_resource_ownership(OwnershipKind.OWNED)
    elif kind in {
        TextOperationKind.INDEX,
        TextOperationKind.SLICE,
        TextOperationKind.STRIP,
        TextOperationKind.CHARACTER,
    }:
        result = astx.String()
        info.resource_ownership = string_resource_ownership(
            OwnershipKind.OWNED
        )
    function = analyzer.context.current_function
    if (
        info.resource_ownership is not None
        and function is not None
        and (function.signature.metadata.get("generator") is not None)
    ):
        text_error(
            analyzer,
            node,
            "owned text results in generators require lifecycle cleanup",
        )
    analyzer._set_type(node, result)


@private
@typechecked
def text_integer_argument(
    analyzer: SemanticAnalyzerCore, value: astx.AST, name: str
) -> bool:
    """
    title: Require an integer losslessly representable in the signed
      i64 ABI.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      value: Value to process.
      name: Name identifying the declaration or operation.
    returns: 'Result of this operation: require an integer losslessly
      representable in the signed i64 ABI.'
    """
    contextualize_literal(value, astx.Int64())
    analyzer.visit(value)
    actual = analyzer._expr_type(value)
    if is_integer_type(actual) and is_assignable(astx.Int64(), actual):
        return True
    text_error(
        analyzer,
        value,
        f"text {name} requires an integer representable as i64; "
        "use an explicit checked cast for wider unsigned values",
    )
    return False


@private
@typechecked
def resolve_text_call(
    analyzer: SemanticAnalyzerCore, node: astx.FunctionCall | astx.MethodCall
) -> None:
    """
    title: Bind builtin text calls without reordering argument evaluation.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    """
    method = isinstance(node, astx.MethodCall)
    name = node.method_name if isinstance(node, astx.MethodCall) else node.fn
    schemas = {
        "split": ("sep", "maxsplit"),
        "strip": ("chars",),
        "int": ("text", "base"),
        "float": ("text",),
        "ord": ("text",),
        "chr": ("codepoint",),
        "codepoints": (),
    }
    methods = {"split", "strip", "codepoints"}
    if name not in schemas or method != (name in methods):
        text_error(analyzer, node, f"unsupported text method '{name}'")
        return
    names = schemas[name]
    if astx.get_template_args(node) is not None:
        text_error(
            analyzer, node, f"{name} does not accept template arguments"
        )
        return
    positional = tuple(node.args)
    if len(positional) > len(names):
        text_error(analyzer, node, f"too many arguments to {name}")
        return
    supplied = list(zip(names, positional))
    occupied = {key for key, _ in supplied}
    for keyword in node.keywords:
        if keyword.name not in names or name in {"ord", "chr"}:
            text_error(
                analyzer, keyword, f"unknown {name} argument '{keyword.name}'"
            )
            return
        if keyword.name in occupied:
            text_error(
                analyzer,
                keyword,
                f"duplicate {name} argument '{keyword.name}'",
            )
            return
        occupied.add(keyword.name)
        supplied.append((keyword.name, keyword.value))
    if not method and names[0] not in occupied:
        argument = "a code point" if name == "chr" else "a text argument"
        text_error(analyzer, node, f"{name} requires {argument}")
        return
    evaluations: list[astx.AST] = []
    if isinstance(node, astx.MethodCall):
        evaluations.append(
            node.receiver
        )  # Already analyzed by method dispatch.
    indices: dict[str, int | None] = dict.fromkeys(names)
    valid = True
    for key, expression in supplied:
        indices[key] = len(evaluations)
        evaluations.append(expression)
        if key in {"base", "maxsplit", "codepoint"}:
            valid = text_integer_argument(analyzer, expression, key) and valid
            continue
        analyzer.visit(expression)
        if key in {"sep", "chars"} and isinstance(
            expression, astx.LiteralNone
        ):
            indices[key] = None
            evaluations.pop()
            continue
        if not is_string_type(analyzer._expr_type(expression)):
            text_error(analyzer, expression, f"{name} {key} requires text")
            valid = False
    if not valid:
        return
    kind = TextOperationKind(name)
    arguments = ((0,) if method else ()) + tuple(indices[key] for key in names)
    set_text_operation(analyzer, node, kind, tuple(evaluations), arguments)


@private
@typechecked
def resolve_text_subscript(
    analyzer: SemanticAnalyzerCore, node: astx.SubscriptExpr
) -> None:
    """
    title: Bind a text index or clipped slice after analyzing its receiver.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    """
    slicing = node.is_slice
    operands = (
        (("start", node.lower), ("stop", node.upper), ("step", node.step))
        if slicing
        else (("index", node.index),)
    )
    evaluations: list[astx.AST] = [node.value]
    indices: list[int | None] = [0]
    valid = True
    for name, expression in operands:
        if slicing and isinstance(expression, astx.LiteralNone):
            indices.append(None)
            continue
        indices.append(len(evaluations))
        evaluations.append(expression)
        valid = text_integer_argument(analyzer, expression, name) and valid
    if valid:
        set_text_operation(
            analyzer,
            node,
            TextOperationKind.SLICE if slicing else TextOperationKind.INDEX,
            tuple(evaluations),
            tuple(indices),
        )
