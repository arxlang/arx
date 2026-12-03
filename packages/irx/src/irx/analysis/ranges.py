"""
title: Typed lazy range construction and checked access contracts.
"""

import astx

from public import private

from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.numeric_policy import (
    integer_bounds,
    is_lossless_numeric_conversion,
    lossless_common_numeric_type,
)
from irx.analysis.resolved_nodes import (
    CallingConvention,
    FailedInferenceType,
    ResolvedRangeConstruction,
)
from irx.analysis.types import display_type_name
from irx.analysis.validation import validate_call
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

RANGE_PARAMETERS = ("start", "stop", "step")


@private
@typechecked
def range_operand_types(
    analyzer: SemanticAnalyzerCore,
    operands: tuple[astx.KeywordArgument, ...],
    explicit: astx.DataType | None,
) -> dict[str, astx.DataType] | None:
    """
    title: Analyze each operand once and context-type exact literals.
    parameters:
      analyzer: Active semantic analyzer.
      operands: Source-ordered range arguments with normalized names.
      explicit: Explicit result element type, if supplied.
    returns: Operand types by parameter name, or none for failed operands.
    """
    typed_bounds: list[astx.DataType] = []
    for argument in operands:
        if not isinstance(argument.value, astx.LiteralInteger):
            analyzer.visit(argument.value)
            type_ = analyzer._expr_type(argument.value)
            if (
                argument.name in {"start", "stop"}
                and type_ is not None
                and integer_bounds(type_) is not None
            ):
                typed_bounds.append(type_)

    context = explicit
    if context is None and typed_bounds:
        context = typed_bounds[0]
        for bound in typed_bounds[1:]:
            context = lossless_common_numeric_type(context, bound)
            if context is None:
                break
    limits = integer_bounds(context) if context is not None else None
    result: dict[str, astx.DataType] = {}
    failed_operand = False
    for index, argument in enumerate(operands, 1):
        value = argument.value
        if isinstance(value, astx.LiteralInteger):
            target = None
            if (
                argument.name in {"start", "stop"}
                and limits is not None
                and limits[0] <= value.value <= limits[1]
            ):
                target = context
            elif (1 << 63) <= value.value < (1 << 64):
                target = astx.UInt64()
            contextualize_literal(value, target)
            analyzer.visit(value)
        type_ = analyzer._expr_type(value)
        if isinstance(type_, FailedInferenceType):
            failed_operand = True
        elif type_ is None or integer_bounds(type_) is None:
            analyzer.context.diagnostics.add(
                f"argument {index} of call to 'range' requires a "
                f"fixed-width integer, got {display_type_name(type_)}",
                node=value,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        else:
            result[argument.name] = type_
    return None if failed_operand else result


@private
@typechecked
def resolve_range_call(
    analyzer: SemanticAnalyzerCore, node: astx.FunctionCall
) -> None:
    """
    title: Bind range operands once through the ordinary named-call machinery.
    summary: One positional operand denotes stop; two or three denote start,
      stop, step. With an explicit stop keyword, a positional operand denotes
      start. Named start defaults to zero and step to one; stop is required.
      Duplicate, unknown and missing names follow ordinary call diagnostics.
      Infer the element type from the endpoints or use an explicit integer
      element type with checked output. The step has an independent, checked
      integer domain.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
    """
    errors_before = len(analyzer.context.diagnostics.diagnostics)
    positional = tuple(node.args)
    template_args = astx.get_template_args(node) or ()
    if len(template_args) > 1 or len(positional) > len(RANGE_PARAMETERS):
        analyzer.context.diagnostics.add(
            "range expects stop or start, stop[, step] and at most one "
            "element type",
            node=node,
            code=DiagnosticCodes.SEMANTIC_CALL_ARITY,
        )
        return
    explicit = template_args[0] if template_args else None
    if explicit is not None and integer_bounds(explicit) is None:
        analyzer.context.diagnostics.add(
            "range() element type must be a fixed-width integer",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return
    names = (
        ("stop",)
        if len(positional) == 1
        and not any(item.name == "stop" for item in node.keywords)
        else RANGE_PARAMETERS
    )
    keywords = []
    for name, value in zip(names, positional):
        keyword = astx.KeywordArgument(name, value)
        keyword.loc = value.loc
        keywords.append(keyword)
    normalized = astx.FunctionCall(
        "range", [], keywords=(*keywords, *node.keywords)
    )
    normalized.loc = node.loc
    actual_types = range_operand_types(analyzer, normalized.keywords, explicit)
    if (
        actual_types is None
        or len(analyzer.context.diagnostics.diagnostics) != errors_before
    ):
        return
    zero = astx.LiteralInt32(0)
    one = astx.LiteralInt32(1)
    analyzer.visit(zero)
    analyzer.visit(one)
    stop = actual_types.get("stop", astx.Int32())
    start = actual_types.get("start", stop)
    step = actual_types.get("step", astx.Int32())
    element = explicit or (
        start
        if type(start) is type(stop)
        else lossless_common_numeric_type(start, stop)
    )
    result_type = astx.RangeType(element)
    prototype = astx.FunctionPrototype(
        "range",
        args=astx.Arguments(
            astx.Argument("stop", stop),
            astx.Argument(
                "start", actual_types.get("start", astx.Int32()), default=zero
            ),
            astx.Argument("step", step, default=one),
        ),
        return_type=result_type,
    )
    signature = analyzer.factory.make_function_signature(
        prototype,
        calling_convention=CallingConvention.IRX_DEFAULT,
        is_variadic=False,
        is_extern=False,
        symbol_name="range",
    )
    function = analyzer.factory.make_function(
        "irx.builtins", prototype, signature=signature
    )
    resolution = validate_call(
        analyzer.context.diagnostics,
        function=function,
        arg_types=[
            analyzer._expr_type(argument.value)
            for argument in normalized.keywords
        ],
        node=normalized,
    )
    if len(analyzer.context.diagnostics.diagnostics) != errors_before:
        return
    if element is None:
        analyzer.context.diagnostics.add(
            "range() bounds have no lossless common integer type; "
            "select a result with range<T>(...) or explicitly cast a bound",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return
    limits = (
        None
        if is_lossless_numeric_conversion(start, element)
        and is_lossless_numeric_conversion(stop, element)
        else integer_bounds(element)
    )
    max_width_types = (astx.Int64, astx.UInt64)
    wide = any(
        isinstance(type_, max_width_types) for type_ in (start, stop, step)
    ) or (limits is not None and isinstance(element, max_width_types))
    analyzer._semantic(node).range_construction = ResolvedRangeConstruction(
        resolution, 128 if wide else 64, limits
    )
    analyzer._set_type(node, result_type)


@private
@typechecked
def resolve_range_index(
    analyzer: SemanticAnalyzerCore,
    node: astx.SubscriptExpr,
    range_type: astx.RangeType,
) -> None:
    """
    title: Validate one nonnegative integer index without exposing
      storage.
    summary: Slicing is unsupported. Bounds failures raise IndexError,
      including for empty ranges. Integer indices may be signed or
      unsigned through 64 bits; bounds are checked before multiplication
      or element narrowing.
    parameters:
      analyzer: Semantic analyzer resolving the operation.
      node: Syntax node to process.
      range_type: Analyzed type of the indexed range.
    """
    analyzer._set_type(node, None)
    if node.is_slice:
        analyzer.context.diagnostics.add(
            "range slicing is unsupported; use one integer index",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return
    analyzer.visit(node.index)
    type_ = analyzer._expr_type(node.index)
    if type_ is None or integer_bounds(type_) is None:
        analyzer.context.diagnostics.add(
            "range access requires one integer index through 64 bits; "
            "slicing is unsupported",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return
    analyzer._semantic(node).range_access = True
    analyzer._set_type(node, range_type.element_type)
