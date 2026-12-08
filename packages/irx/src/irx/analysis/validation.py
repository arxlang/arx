"""
title: Validation helpers for semantic analysis.
summary: Collect the focused validation routines that emit diagnostics for
  assignments, calls, casts, and temporal literals.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import cast

import astx

from public import private

from irx.analysis.borrows import (
    check_call_borrows,
    validate_call_operand_mode,
)
from irx.analysis.call_arguments import argument_slots, call_evaluations
from irx.analysis.resolved_nodes import (
    CallableResolution,
    CallingConvention,
    CallResolution,
    FailedInferenceType,
    FunctionSignature,
    ImplicitConversion,
    ParameterPassingKind,
    ParameterSpec,
    ResolvedCallArguments,
    ResolvedDefaultArgument,
    ResolvedSequenceAccess,
    ReturnResolution,
    SemanticFunction,
)
from irx.analysis.sequences import resolve_sequence_access
from irx.analysis.types import (
    bit_width,
    callable_binding_error,
    callable_type_identity,
    contains_file_type,
    display_type_name,
    is_assignable,
    is_boolean_type,
    is_explicitly_castable,
    is_float_type,
    is_integer_type,
    is_none_type,
    same_type,
    supports_function_value_type,
)
from irx.diagnostics import DiagnosticBag, DiagnosticCodes
from irx.typecheck import typechecked

TIME_PARTS_HOUR_MINUTE = 2
TIME_PARTS_HOUR_MINUTE_SECOND = 3
MAX_HOUR = 23
MAX_MINUTE_SECOND = 59
INT32_MIN = -(2**31)
INT32_MAX = 2**31 - 1
DEFAULT_C_INTEGER_PROMOTION_WIDTH = 32


@typechecked
def _implicit_conversion_note(
    source_type: astx.DataType | None,
    target_type: astx.DataType | None,
) -> tuple[str, ...]:
    """
    title: Describe one rejected implicit conversion when relevant.
    parameters:
      source_type: Type of the source value.
      target_type: Destination type for the conversion.
    returns: 'Result of this operation: describe one rejected implicit
      conversion when relevant.'
    """
    if source_type is None or target_type is None:
        return ()
    if same_type(source_type, target_type):
        return ()
    return (
        "no implicit conversion is defined from "
        f"{display_type_name(source_type)} to "
        f"{display_type_name(target_type)} in this context",
    )


@typechecked
def _callable_mismatch(
    source: astx.DataType | None, target: astx.DataType | None
) -> str:
    """
    title: Explain a rejected conversion to a callable in the primary error.
    parameters:
      source: Value type offered by the expression.
      target: Destination type of the binding, return or argument.
    returns: A diagnostic suffix for a class with incompatible call hooks.
    """
    if isinstance(source, astx.ClassType) and isinstance(
        target, astx.CallableType
    ):
        reason = callable_binding_error(target, source)
        if reason:
            return f" ({reason})"
    return ""


@typechecked
def _callable_resolution(function: SemanticFunction) -> CallableResolution:
    """
    title: Return the canonical callable wrapper for one semantic function.
    parameters:
      function: Function to process.
    returns: The canonical callable wrapper for one semantic function.
    """
    return CallableResolution(function=function, signature=function.signature)


@typechecked
def _is_void_return_sentinel(node: astx.AST | None) -> bool:
    """
    title: Return whether one AST value represents a bare void return.
    parameters:
      node: Syntax node to process.
    returns: Whether one AST value represents a bare void return.
    """
    return node is None or isinstance(node, astx.LiteralNone)


@typechecked
def _is_void_call_value(node: astx.AST | None) -> bool:
    """
    title: Return whether one AST value is the result of a void call.
    parameters:
      node: Syntax node to process.
    returns: Whether one AST value is the result of a void call.
    """
    semantic = getattr(node, "semantic", None)
    resolved_call = getattr(semantic, "resolved_call", None)
    resolved_type = getattr(semantic, "resolved_type", None)
    return resolved_call is not None and is_none_type(resolved_type)


@typechecked
def _variadic_argument_type(
    arg_type: astx.DataType | None,
) -> astx.DataType | None:
    """
    title: Return the normalized type for one C-style variadic argument.
    parameters:
      arg_type: Type of arg.
    returns: The normalized type for one C-style variadic argument.
    """
    if arg_type is None or is_none_type(arg_type):
        return None
    if is_boolean_type(arg_type):
        return astx.Int32()
    if is_integer_type(arg_type) and bit_width(arg_type) < (
        DEFAULT_C_INTEGER_PROMOTION_WIDTH
    ):
        return astx.Int32()
    if isinstance(arg_type, astx.Float16 | astx.Float32):
        return astx.Float64()
    if (
        is_integer_type(arg_type)
        or is_float_type(arg_type)
        or isinstance(
            arg_type,
            (
                astx.String,
                astx.UTF8String,
                astx.UTF8Char,
            ),
        )
    ):
        return arg_type
    return None


@typechecked
def validate_assignment(
    diagnostics: DiagnosticBag,
    *,
    target_name: str,
    target_type: astx.DataType | None,
    value_type: astx.DataType | None,
    node: astx.AST,
) -> None:
    """
    title: Validate an assignment.
    parameters:
      diagnostics: Collected structured diagnostics.
      target_name: Name of target.
      target_type: Destination type for the conversion.
      value_type: Type of the stored value.
      node: Syntax node to process.
    """
    if contains_file_type(target_type) or contains_file_type(value_type):
        if not isinstance(
            node, (astx.VariableDeclaration, astx.InlineVariableDeclaration)
        ) and not getattr(
            getattr(node, "semantic", None), "lifecycle_field_store", False
        ):
            diagnostics.add(
                "file reassignment and copies are unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
    if not is_assignable(target_type, value_type):
        diagnostics.add(
            "cannot assign "
            f"{display_type_name(value_type)} to '{target_name}' of type "
            f"{display_type_name(target_type)}"
            + _callable_mismatch(value_type, target_type),
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            notes=_implicit_conversion_note(value_type, target_type),
        )


@typechecked
def validate_call(
    diagnostics: DiagnosticBag,
    *,
    function: SemanticFunction,
    arg_types: list[astx.DataType | None],
    node: (
        astx.BaseMethodCall
        | astx.FunctionCall
        | astx.MethodCall
        | astx.StaticMethodCall
        | astx.WithStmt
    ),
    binding_function: SemanticFunction | None = None,
    receiver: astx.DataType | None = None,
) -> CallResolution:
    """
    title: Validate a function call.
    summary: Report argument numbers in source evaluation order.
      Bound parameter slots still select expected types and ABI positions.
    parameters:
      diagnostics: Collected structured diagnostics.
      function: Function to process.
      arg_types: Types of arg.
      node: Syntax node to process.
      binding_function: Binding function.
      receiver: Analyzed receiver for an implicit instance invocation.
    returns: 'Result of this operation: validate a function call.'
    """
    signature = function.signature
    slots = argument_slots(function, node, diagnostics)
    evaluations = call_evaluations(node)
    operands: tuple[astx.AST, ...] = evaluations
    if receiver is not None:
        operands = (receiver, *evaluations)
    elif isinstance(node, (astx.MethodCall, astx.BaseMethodCall)):
        operands = (node.receiver, *evaluations)
    check_call_borrows(diagnostics, operands)
    if signature.is_extern:
        for value in evaluations:
            if isinstance(value, astx.LiteralString) and "\x00" in value.value:
                diagnostics.add(
                    "extern string arguments cannot contain NUL",
                    node=value,
                    code=DiagnosticCodes.FFI_INVALID_SIGNATURE,
                )
    types, conversions, sequence_arguments = validate_call_arguments(
        diagnostics,
        signature,
        evaluations,
        slots or (),
        arg_types,
        name=function.name,
    )
    actual = binding_function or function
    visible = tuple(actual.prototype.args.nodes)
    hidden = len(actual.args) - len(visible)
    parameters = actual.args[hidden:] if hidden >= 0 else ()
    defaults = tuple(
        ResolvedDefaultArgument(
            index,
            cast(astx.DataType, parameter.default),
            signature.parameters[index].type_,
        )
        for index, parameter in enumerate(visible)
        if slots is not None
        and index not in slots
        and not isinstance(parameter.default, astx.Undefined)
    )
    plan = (
        None
        if slots is None
        else ResolvedCallArguments(
            evaluations,
            slots,
            defaults,
            parameters,
            actual.args[0] if hidden > 0 else None,
            max(len(visible), max(slots, default=-1) + 1),
        )
    )
    return CallResolution(
        callee=_callable_resolution(function),
        signature=signature,
        resolved_argument_types=types,
        result_type=signature.return_type,
        implicit_conversions=conversions,
        arguments=plan,
        sequence_arguments=sequence_arguments,
    )


@private
@typechecked
def validate_call_arguments(
    diagnostics: DiagnosticBag,
    signature: FunctionSignature,
    evaluations: tuple[astx.DataType, ...],
    slots: tuple[int, ...],
    arg_types: list[astx.DataType | None],
    *,
    name: str,
) -> tuple[
    tuple[astx.DataType | None, ...],
    tuple[ImplicitConversion | None, ...],
    tuple[ResolvedSequenceAccess | None, ...],
]:
    """
    title: Check passing modes and record conversions for supplied arguments.
    parameters:
      diagnostics: Collected diagnostics.
      signature: The callable's ABI.
      evaluations: Argument expressions in source order.
      slots: Bound parameter index for each expression.
      arg_types: Resolved source argument types.
      name: Source name used in call diagnostics.
    returns: Target types, conversions, and any sequence adapters.
    """
    resolved_argument_types: list[astx.DataType | None] = []
    implicit_conversions: list[ImplicitConversion | None] = []
    sequence_arguments: list[ResolvedSequenceAccess | None] = []
    for source_index, (slot, arg_type) in enumerate(zip(slots, arg_types)):
        if isinstance(arg_type, FailedInferenceType):
            resolved_argument_types.append(None)
            implicit_conversions.append(None)
            sequence_arguments.append(None)
            continue
        argument = evaluations[source_index]
        parameter = (
            signature.parameters[slot]
            if slot < len(signature.parameters)
            else None
        )
        passing = (
            parameter.passing_kind
            if parameter is not None
            else ParameterPassingKind.BY_VALUE
        )
        validate_call_operand_mode(
            diagnostics,
            argument,
            passing,
            label=f"argument {source_index + 1} of call to '{name}'",
        )
        if parameter is not None:
            target: astx.DataType | None = parameter.type_
            compatible = (
                is_assignable(target, arg_type)
                if passing is ParameterPassingKind.BY_VALUE
                else same_type(target, arg_type)
            )
            if not compatible:
                diagnostics.add(
                    f"argument {source_index + 1} of call to "
                    f"'{name}' expects "
                    f"{display_type_name(target)} but got "
                    f"{display_type_name(arg_type)}"
                    + _callable_mismatch(arg_type, target),
                    node=evaluations[source_index],
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    notes=_implicit_conversion_note(arg_type, target),
                )
        else:
            target = _variadic_argument_type(arg_type)
            if target is None:
                diagnostics.add(
                    f"variadic argument {source_index + 1} of call to "
                    f"'{name}' uses unsupported type "
                    f"{display_type_name(arg_type)}",
                    node=evaluations[source_index],
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
        resolved_argument_types.append(target)
        adapter = (
            resolve_sequence_access(arg_type, evaluations[source_index])
            if isinstance(target, astx.SequenceType)
            else None
        )
        sequence_arguments.append(adapter)
        if isinstance(target, astx.SequenceType) and adapter is None:
            diagnostics.add(
                "sequence parameters require a matching numeric list, rank- "
                "one tensor, or typed Series; nullable elements require a "
                "nullable contract",
                node=evaluations[source_index],
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        implicit_conversions.append(
            None
            if same_type(target, arg_type) or target is None
            else ImplicitConversion(arg_type, target)
        )
    return (
        tuple(resolved_argument_types),
        tuple(implicit_conversions),
        tuple(sequence_arguments),
    )


@private
@typechecked
def validate_indirect_call(
    diagnostics: DiagnosticBag,
    node: astx.FunctionCall,
    callee: astx.DataType,
    type_: astx.CallableType,
    arg_types: list[astx.DataType | None],
    slots: tuple[int, ...],
) -> CallResolution | None:
    """
    title: Validate a positional call through a typed value.
    parameters:
      diagnostics: Collected diagnostics.
      node: Source call.
      callee: Resolved expression supplying the function value.
      type_: Declared function type.
      arg_types: Resolved source argument types.
      slots: Destination slot for each operand in evaluation order.
    returns: The indirect call plan when arity and call form are valid.
    """
    if (
        node.keywords
        and not any(type_.keyword_labels)
        and type_.captured_slots is None
    ) or astx.get_template_args(node):
        diagnostics.add(
            "function values accept only positional arguments",
            node=node,
            code=DiagnosticCodes.SEMANTIC_CALL_ARITY,
        )
        return None
    evaluations = call_evaluations(node)
    parameters = type_.parameter_types
    indirect_signature = None
    if parameters is None:
        argument_types: list[astx.DataType] = []
        for argument, arg_type in zip(evaluations, arg_types, strict=True):
            if isinstance(arg_type, FailedInferenceType):
                return None
            if arg_type is None or not supports_function_value_type(arg_type):
                diagnostics.add(
                    "calls through Callable[..., R] require concrete "
                    "by-value arguments",
                    node=argument,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return None
            argument_types.append(arg_type)
        parameters = tuple(argument_types)
        indirect_signature = callable_type_identity(
            astx.CallableType(parameters, type_.return_type)
        )
    elif type_.captured_slots is None and len(evaluations) != len(parameters):
        diagnostics.add(
            f"call to '{node.fn}' expects {len(parameters)} "
            f"arguments but got {len(evaluations)}",
            node=node,
            code=DiagnosticCodes.SEMANTIC_CALL_ARITY,
        )
        return None
    signature = FunctionSignature(
        name=node.fn,
        parameters=tuple(
            ParameterSpec(str(index + 1), param)
            for index, param in enumerate(parameters)
        ),
        return_type=type_.return_type,
        calling_convention=CallingConvention.IRX_DEFAULT,
    )
    check_call_borrows(diagnostics, (callee, *evaluations))
    types, conversions, sequence_arguments = validate_call_arguments(
        diagnostics, signature, evaluations, slots, arg_types, name=node.fn
    )
    optional = tuple(
        i
        for i, (_, _, required) in enumerate(type_.captured_slots or ())
        if not required
    )
    deferred = tuple(i for i in optional if i not in slots)
    return CallResolution(
        callee=None,
        signature=signature,
        resolved_argument_types=types,
        result_type=signature.return_type,
        implicit_conversions=conversions,
        arguments=ResolvedCallArguments(
            evaluations, slots, (), (), None, len(parameters), deferred
        ),
        sequence_arguments=sequence_arguments,
        indirect_callee=callee,
        indirect_signature=indirect_signature,
        presence_slots=optional if deferred else (),
    )


@typechecked
def resolve_return(
    diagnostics: DiagnosticBag,
    *,
    function: SemanticFunction,
    value: astx.AST | None,
    value_type: astx.DataType | None,
    node: astx.FunctionReturn,
) -> ReturnResolution:
    """
    title: Validate one return statement.
    parameters:
      diagnostics: Collected structured diagnostics.
      function: Function to process.
      value: Value to process.
      value_type: Type of the stored value.
      node: Syntax node to process.
    returns: 'Result of this operation: validate one return statement.'
    """
    expected_type = function.signature.return_type
    callable_resolution = _callable_resolution(function)
    if is_none_type(expected_type):
        if _is_void_return_sentinel(value) or is_none_type(value_type):
            return ReturnResolution(
                callable=callable_resolution,
                expected_type=expected_type,
                value_type=None,
                returns_void=True,
            )
        diagnostics.add(
            f"void function '{function.name}' cannot return a value of type "
            f"{display_type_name(value_type)}",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_RETURN,
        )
        return ReturnResolution(
            callable=callable_resolution,
            expected_type=expected_type,
            value_type=value_type,
            returns_void=True,
        )

    if _is_void_return_sentinel(value):
        diagnostics.add(
            f"function '{function.name}' must return "
            f"{display_type_name(expected_type)}",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_RETURN,
        )
        return ReturnResolution(
            callable=callable_resolution,
            expected_type=expected_type,
            value_type=None,
            returns_void=False,
        )

    if _is_void_call_value(value):
        diagnostics.add(
            f"return in '{function.name}' cannot use the result of a void "
            "call as a value",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_RETURN,
        )
        return ReturnResolution(
            callable=callable_resolution,
            expected_type=expected_type,
            value_type=value_type,
            returns_void=False,
        )

    if not is_assignable(expected_type, value_type):
        diagnostics.add(
            f"return in '{function.name}' expects "
            f"{display_type_name(expected_type)} but got "
            f"{display_type_name(value_type)}"
            + _callable_mismatch(value_type, expected_type),
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            notes=_implicit_conversion_note(value_type, expected_type),
        )
        return ReturnResolution(
            callable=callable_resolution,
            expected_type=expected_type,
            value_type=value_type,
            returns_void=False,
        )

    implicit_conversion = None
    if not same_type(expected_type, value_type):
        implicit_conversion = ImplicitConversion(value_type, expected_type)
    return ReturnResolution(
        callable=callable_resolution,
        expected_type=expected_type,
        value_type=value_type,
        returns_void=False,
        implicit_conversion=implicit_conversion,
    )


@typechecked
def validate_cast(
    diagnostics: DiagnosticBag,
    *,
    source_type: astx.DataType | None,
    target_type: astx.DataType | None,
    node: astx.AST,
) -> None:
    """
    title: Validate a cast expression.
    parameters:
      diagnostics: Collected structured diagnostics.
      source_type: Type of the source value.
      target_type: Destination type for the conversion.
      node: Syntax node to process.
    """
    if source_type is None or target_type is None:
        return
    if contains_file_type(source_type) or contains_file_type(target_type):
        diagnostics.add(
            "file casts are unsupported",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
        )
        return
    if is_explicitly_castable(source_type, target_type):
        return
    diagnostics.add(
        f"unsupported cast from {display_type_name(source_type)} to "
        f"{display_type_name(target_type)}",
        node=node,
        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
    )


@typechecked
def validate_literal_time(value: str) -> time:
    """
    title: Validate an astx time literal.
    parameters:
      value: Value to process.
    returns: 'Result of this operation: validate an astx time literal.'
    """
    if "." in value:
        raise ValueError("fractional seconds are not supported")
    parts = value.split(":")
    if len(parts) not in {
        TIME_PARTS_HOUR_MINUTE,
        TIME_PARTS_HOUR_MINUTE_SECOND,
    }:
        raise ValueError("invalid time format")
    try:
        parsed = [int(part) for part in parts]
    except ValueError as exc:
        raise ValueError("invalid time format") from exc

    hour, minute = parsed[0], parsed[1]
    second = parsed[2] if len(parsed) == TIME_PARTS_HOUR_MINUTE_SECOND else 0

    if not (0 <= hour <= MAX_HOUR):
        raise ValueError("hour out of range")
    if not (0 <= minute <= MAX_MINUTE_SECOND):
        raise ValueError("minute out of range")
    if not (0 <= second <= MAX_MINUTE_SECOND):
        raise ValueError("second out of range")

    return time(hour, minute, second)


@typechecked
def validate_literal_timestamp(value: str) -> datetime:
    """
    title: Validate an astx timestamp literal.
    parameters:
      value: Value to process.
    returns: 'Result of this operation: validate an astx timestamp literal.'
    """
    if "." in value:
        raise ValueError("fractional seconds are not supported")
    if "Z" in value or "+" in value[10:] or "-" in value[10:]:
        raise ValueError("timezone offsets are not supported")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


@typechecked
def validate_literal_datetime(value: str) -> datetime:
    """
    title: Validate an astx datetime literal.
    parameters:
      value: Value to process.
    returns: 'Result of this operation: validate an astx datetime literal.'
    """
    stripped = value.strip()

    if "T" in stripped:
        date_part, time_part = stripped.split("T", 1)
    elif " " in stripped:
        date_part, time_part = stripped.split(" ", 1)
    else:
        raise ValueError("invalid datetime format")

    if "." in time_part:
        raise ValueError("fractional seconds are not supported")
    if time_part.endswith("Z") or "+" in time_part or "-" in time_part[2:]:
        raise ValueError("timezone offsets are not supported")

    try:
        year_str, month_str, day_str = date_part.split("-")
        year = int(year_str)
        month = int(month_str)
        day = int(day_str)
    except Exception as exc:
        raise ValueError("invalid date part") from exc

    if not (INT32_MIN <= year <= INT32_MAX):
        raise ValueError("year out of 32-bit range")

    try:
        time_parts = time_part.split(":")
        if len(time_parts) not in {
            TIME_PARTS_HOUR_MINUTE,
            TIME_PARTS_HOUR_MINUTE_SECOND,
        }:
            raise ValueError("invalid time part")
        hour = int(time_parts[0])
        minute = int(time_parts[1])
        second = (
            int(time_parts[2])
            if len(time_parts) == TIME_PARTS_HOUR_MINUTE_SECOND
            else 0
        )
    except Exception as exc:
        raise ValueError("invalid time part") from exc

    if not (0 <= hour <= MAX_HOUR):
        raise ValueError("hour out of range")
    if not (0 <= minute <= MAX_MINUTE_SECOND):
        raise ValueError("minute out of range")
    if not (0 <= second <= MAX_MINUTE_SECOND):
        raise ValueError("second out of range")

    try:
        return datetime(year, month, day, hour, minute, second)
    except ValueError as exc:
        raise ValueError("invalid calendar date/time") from exc


@typechecked
def validate_calendar_date(value: str) -> date:
    """
    title: Validate a date component.
    parameters:
      value: Value to process.
    returns: 'Result of this operation: validate a date component.'
    """
    return date.fromisoformat(value)
