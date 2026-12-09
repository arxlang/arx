"""
title: Type helpers for semantic analysis.
summary: Provide the small AST-type predicates and promotion helpers that
  the semantic analyzer reuses across many node visitors.
attributes:
  _BIT_WIDTHS: Bit widths.
"""

from __future__ import annotations

from copy import copy
from dataclasses import replace
from typing import cast

import astx

from plum import dispatch
from public import private, public

from irx.analysis.numeric_policy import (
    is_lossless_numeric_conversion,
    lossless_common_numeric_type,
)
from irx.analysis.resolved_nodes import (
    ParameterPassingKind,
    ResourceKind,
    SemanticClassMember,
    SemanticInfo,
)
from irx.typecheck import copy_type, typechecked

INT_TYPES = (astx.Int8, astx.Int16, astx.Int32, astx.Int64)
UINT_TYPES = (astx.UInt8, astx.UInt16, astx.UInt32, astx.UInt64, astx.UInt128)
FLOAT_TYPES = (astx.Float16, astx.Float32, astx.Float64)
STRING_TYPES = (astx.String, astx.UTF8String, astx.UTF8Char)
TEMPORAL_TYPES = (astx.Date, astx.Time, astx.Timestamp, astx.DateTime)
BIT_WIDTH_8 = 8
BIT_WIDTH_16 = 16
BIT_WIDTH_32 = 32
BIT_WIDTH_64 = 64
BIT_WIDTH_128 = 128

_BIT_WIDTHS: dict[type[astx.DataType], int] = {
    astx.Int8: BIT_WIDTH_8,
    astx.UInt8: BIT_WIDTH_8,
    astx.Int16: BIT_WIDTH_16,
    astx.UInt16: BIT_WIDTH_16,
    astx.Int32: BIT_WIDTH_32,
    astx.UInt32: BIT_WIDTH_32,
    astx.Int64: BIT_WIDTH_64,
    astx.UInt64: BIT_WIDTH_64,
    astx.UInt128: BIT_WIDTH_128,
    astx.Float16: BIT_WIDTH_16,
    astx.Float32: BIT_WIDTH_32,
    astx.Float64: BIT_WIDTH_64,
}


CLASS_RESOURCES = frozenset(
    {ResourceKind.CLASS, ResourceKind.WEAK_CLASS, ResourceKind.CALLABLE}
)


@public
@typechecked
def normalize_nullable_shorthand(type_: astx.DataType) -> astx.DataType:
    """
    title: Normalize a single type paired with none in a type annotation.
    parameters:
      type_: Complete type expression, possibly referenced through an alias.
    returns: Nullable storage type or the original type expression.
    """
    if isinstance(type_, astx.UnionType):
        match type_.members:
            case (astx.NoneType(), payload) | (payload, astx.NoneType()) if (
                not isinstance(payload, astx.NoneType)
            ):
                result = astx.NullableType(payload)
                result.loc = type_.loc
                if type_.alias_name is not None:
                    setattr(result, "alias_name", type_.alias_name)
                return result
    return type_


@private
@typechecked
def nullable_class_type(type_: astx.DataType | None) -> astx.ClassType | None:
    """
    title: Unwrap the nominal payload type of a nullable class reference.
    parameters:
      type_: Resolved type to examine.
    returns: Class payload type when the reference is nullable.
    """
    if isinstance(type_, astx.NullableType) and isinstance(
        type_.value_type, astx.ClassType
    ):
        return type_.value_type
    return None


@private
@typechecked
def class_resource_kind(type_: astx.DataType | None) -> ResourceKind | None:
    """
    title: Identify the lifetime contract for one class reference.
    parameters:
      type_: Resolved type to examine.
    returns: Strong or weak resource category, if applicable.
    """
    if isinstance(type_, astx.TupleType) and any(
        tuple_element_resource(cast(astx.DataType, item)) is not None
        for item in type_.element_types
    ):
        return ResourceKind.CLASS
    if isinstance(type_, astx.CallableType):
        return ResourceKind.CALLABLE
    if isinstance(type_, astx.WeakClassType):
        return ResourceKind.WEAK_CLASS
    if (
        isinstance(type_, astx.ClassType)
        or nullable_class_type(type_) is not None
    ):
        return ResourceKind.CLASS
    return None


@private
@typechecked
def tuple_element_resource(type_: astx.DataType) -> ResourceKind | None:
    """
    title: Resolve the lifetime operation for an immutable tuple slot.
    parameters:
      type_: The concrete type stored in the slot.
    returns: Owned resource category or None for a value stored inline.
    """
    if is_string_type(type_):
        return ResourceKind.STRING
    if isinstance(type_, (astx.ListType, astx.Bytes, astx.RuntimeSetType)):
        return ResourceKind.LIST
    if isinstance(type_, astx.SeriesType):
        return ResourceKind.SERIES
    if isinstance(type_, astx.DataFrameType):
        return ResourceKind.DATAFRAME
    return class_resource_kind(type_)


@private
@typechecked
def tuple_element_supported(type_: astx.DataType) -> bool:
    """
    title: Check whether a tuple can carry this value across a return.
    parameters:
      type_: Resolved position type.
    returns: Whether the value has a supported layout and lifetime.
    """
    return (
        is_numeric_type(type_)
        or is_boolean_type(type_)
        or is_temporal_type(type_)
        or isinstance(type_, astx.TupleType)
        or tuple_element_resource(type_) is not None
    )


@public
@dispatch
@typechecked
def sequence_element_type(type_: astx.DataType | None) -> astx.DataType | None:
    """
    title: Return the exact element contract for a supported sized source.
    parameters:
      type_: Type expression to process.
    returns: The exact element contract for a supported sized source.
    """
    del type_
    return None


@copy_type(sequence_element_type)
@dispatch
@typechecked
def sequence_element_type(type_: astx.Bytes) -> astx.DataType:
    """
    title: Resolve immutable octets without mutable-list coercion.
    parameters:
      type_: Type expression to process.
    returns: Resolved immutable octets without mutable-list coercion.
    """
    del type_
    return astx.UInt8()


@copy_type(sequence_element_type)
@dispatch
@typechecked
def sequence_element_type(type_: astx.RuntimeSetType) -> astx.DataType | None:
    """
    title: Resolve the dense key storage of a runtime set.
    parameters:
      type_: Set type analyzed for iteration.
    returns: The type of each key.
    """
    return cast(astx.DataType, type_.element_type)


@copy_type(sequence_element_type)
@dispatch
@typechecked
def sequence_element_type(type_: astx.ListType) -> astx.DataType | None:
    """
    title: Resolve a homogeneous list element without widening it.
    parameters:
      type_: Type expression to process.
    returns: Resolved a homogeneous list element without widening it.
    """
    if len(type_.element_types) == 1 and isinstance(
        type_.element_types[0], astx.DataType
    ):
        return type_.element_types[0]
    return None


@copy_type(sequence_element_type)
@dispatch
@typechecked
def sequence_element_type(type_: astx.TensorType) -> astx.DataType | None:
    """
    title: Resolve rank-one tensors, deferring unknown rank to a checked
      adapter.
    parameters:
      type_: Type expression to process.
    returns: Resolved rank-one tensors, deferring unknown rank to a checked
      adapter.
    """
    if type_.shape is not None and len(type_.shape) != 1:
        return None
    return type_.element_type


@copy_type(sequence_element_type)
@dispatch
@typechecked
def sequence_element_type(type_: astx.SeriesType) -> astx.DataType | None:
    """
    title: Preserve a Series element's scalar width and validity.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: preserve a Series element''s scalar
      width and validity.'
    """
    if type_.element_type is None:
        return None
    return (
        astx.NullableType(type_.element_type)
        if type_.nullable
        else type_.element_type
    )


@copy_type(sequence_element_type)
@dispatch
@typechecked
def sequence_element_type(type_: astx.SequenceType) -> astx.DataType:
    """
    title: Forward an existing sequence's exact element contract.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: forward an existing sequence''s exact
      element contract.'
    """
    return type_.element_type


@private
@typechecked
def supports_function_value_type(type_: astx.DataType) -> bool:
    """
    title: Check whether a value type can cross an indirect Arx call.
    parameters:
      type_: Type of a parameter or result.
    returns: Whether the existing by-value ABI supports this type.
    """
    return (
        is_numeric_type(type_)
        or is_boolean_type(type_)
        or is_string_type(type_)
        or isinstance(type_, astx.Bytes | astx.ClassType | astx.CallableType)
        or (
            isinstance(type_, astx.NullableType)
            and supports_function_value_type(type_.value_type)
        )
    )


@private
@typechecked
def callable_type_identity(type_: astx.DataType) -> tuple[object, ...]:
    """
    title: Identify a resolved type within a callable signature.
    parameters:
      type_: A parameter type, result type, or callable signature.
    returns: A structural identity independent of source spelling and aliases.
    """
    if isinstance(type_, astx.CallableType):
        parameters = (
            None
            if type_.parameter_types is None
            else tuple(map(callable_type_identity, type_.parameter_types))
        )
        result = callable_type_identity(type_.return_type)
        return (
            "callable",
            parameters,
            type_.keyword_labels,
            result,
            type_.captured_slots,
        )
    if isinstance(type_, astx.NullableType):
        return ("nullable", callable_type_identity(type_.value_type))
    if isinstance(type_, astx.ClassType):
        return ("class", type_.qualified_name or type_.name)
    return ("type", type(type_).__name__)


@public
@typechecked
def contains_template_variables(type_: astx.DataType | None) -> bool:
    """
    title: Discover unresolved variables recursively in supported
      annotations.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: discover unresolved variables
      recursively in supported annotations.'
    """
    if isinstance(type_, (astx.AnnotationApply, astx.AnnotationGroup)):
        return any(contains_template_variables(t) for t in type_.arguments)
    if isinstance(type_, astx.TemplateTypeVar):
        return True
    if isinstance(type_, astx.CallableType):
        return any(
            contains_template_variables(item)
            for item in (*(type_.parameter_types or ()), type_.return_type)
        )
    if isinstance(type_, astx.WeakClassType):
        return contains_template_variables(type_.target)
    if isinstance(type_, (astx.ListType, astx.TupleType)):
        return any(
            contains_template_variables(cast(astx.DataType, item))
            for item in type_.element_types
        )
    if isinstance(type_, astx.UnionType):
        return any(contains_template_variables(item) for item in type_.members)
    if isinstance(type_, astx.NullableType):
        return contains_template_variables(type_.value_type)
    if isinstance(type_, astx.GeneratorType):
        return contains_template_variables(type_.yield_type)
    if isinstance(type_, astx.PointerType):
        return contains_template_variables(type_.pointee_type)
    if isinstance(
        type_,
        (
            astx.SequenceType,
            astx.SeriesType,
            astx.TensorType,
            astx.BufferViewType,
            astx.RangeType,
        ),
    ):
        return contains_template_variables(type_.element_type)
    return False


@public
@typechecked
def is_sequence_element(type_: astx.DataType | None) -> bool:
    """
    title: Accept fixed-width numeric scalars, optionally nullable,
      not Boolean.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: accept fixed-width numeric
      scalars, optionally nullable, not Boolean.'
    """
    inner = type_.value_type if isinstance(type_, astx.NullableType) else type_
    return isinstance(
        inner,
        (
            *INT_TYPES,
            astx.UInt8,
            astx.UInt16,
            astx.UInt32,
            astx.UInt64,
            astx.Float32,
            astx.Float64,
        ),
    )


@typechecked
def _same_optional_size(lhs: int | None, rhs: int | None) -> bool:
    """
    title: Return whether optional collection sizes are compatible.
    parameters:
      lhs: Left operand.
      rhs: Right operand.
    returns: Whether optional collection sizes are compatible.
    """
    return lhs is None or rhs is None or lhs == rhs


@typechecked
def _same_optional_shape(
    lhs: tuple[int, ...] | None,
    rhs: tuple[int, ...] | None,
) -> bool:
    """
    title: Return whether optional tensor shapes are compatible.
    parameters:
      lhs: Left operand.
      rhs: Right operand.
    returns: Whether optional tensor shapes are compatible.
    """
    return lhs is None or rhs is None or lhs == rhs


@typechecked
def _target_accepts_known_size(
    target_size: int | None,
    value_size: int | None,
) -> bool:
    """
    title: Return whether a target size accepts a value size.
    parameters:
      target_size: Size of target.
      value_size: Size of value.
    returns: Whether a target size accepts a value size.
    """
    return target_size is None or (
        value_size is not None and target_size == value_size
    )


@typechecked
def _target_accepts_known_shape(
    target_shape: tuple[int, ...] | None,
    value_shape: tuple[int, ...] | None,
) -> bool:
    """
    title: Return whether a target shape accepts a value shape.
    parameters:
      target_shape: Target shape.
      value_shape: Value shape.
    returns: Whether a target shape accepts a value shape.
    """
    return target_shape is None or (
        value_shape is not None and target_shape == value_shape
    )


@typechecked
def _metadata_assignment_compatible(
    target: astx.DataType,
    value: astx.DataType,
) -> bool:
    """
    title: Return whether assignment metadata is statically compatible.
    parameters:
      target: Destination of the operation.
      value: Value to process.
    returns: Whether assignment metadata is statically compatible.
    """
    if isinstance(target, astx.ListType) and isinstance(value, astx.ListType):
        return _target_accepts_known_size(target.size, value.size)
    if isinstance(target, astx.TensorType) and isinstance(
        value,
        astx.TensorType,
    ):
        return _target_accepts_known_shape(target.shape, value.shape)
    if isinstance(target, astx.SeriesType) and isinstance(
        value,
        astx.SeriesType,
    ):
        return _target_accepts_known_size(target.size, value.size)
    if isinstance(target, astx.DataFrameType) and isinstance(
        value,
        astx.DataFrameType,
    ):
        return _target_accepts_known_size(target.row_count, value.row_count)
    return True


@public
@typechecked
def requires_size_check(
    target_size: int | None,
    value_size: int | None,
) -> bool:
    """
    title: Return whether assignment requires a runtime size check.
    parameters:
      target_size: Size of target.
      value_size: Size of value.
    returns: Whether assignment requires a runtime size check.
    """
    return target_size is not None and value_size is None


@public
@typechecked
def requires_shape_check(
    target_shape: tuple[int, ...] | None,
    value_shape: tuple[int, ...] | None,
) -> bool:
    """
    title: Return whether assignment requires a runtime shape check.
    parameters:
      target_shape: Target shape.
      value_shape: Value shape.
    returns: Whether assignment requires a runtime shape check.
    """
    return target_shape is not None and value_shape is None


@public
@typechecked
def clone_type(type_: astx.DataType) -> astx.DataType:
    """
    title: Clone an AST type by class.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: clone an AST type by class.'
    """

    if isinstance(
        type_,
        (
            astx.AnnotationApply,
            astx.AnnotationName,
            astx.AnnotationSpread,
            astx.Literal,
            astx.AnnotationGroup,
            astx.AnnotationEllipsis,
        ),
    ):
        return copy(type_)

    def with_alias(cloned: astx.DataType) -> astx.DataType:
        """
        title: Preserve alias metadata on a cloned type.
        parameters:
          cloned: Cloned.
        returns: 'Result of this operation: preserve alias metadata on a
          cloned type.'
        """
        alias_name = getattr(type_, "alias_name", None)
        if isinstance(alias_name, str):
            setattr(cloned, "alias_name", alias_name)
        return cloned

    if isinstance(type_, astx.CallableType):
        return with_alias(
            astx.CallableType(
                None
                if type_.parameter_types is None
                else tuple(map(clone_type, type_.parameter_types)),
                clone_type(type_.return_type),
                loc=type_.loc,
                keyword_labels=type_.keyword_labels,
                parameter_packs=type_.parameter_packs,
                captured_slots=type_.captured_slots,
            )
        )
    if isinstance(type_, astx.NullableType):
        return with_alias(astx.NullableType(clone_type(type_.value_type)))
    if isinstance(type_, astx.WeakClassType):
        return with_alias(
            astx.WeakClassType(
                clone_type(type_.target),
                constructor=(
                    None
                    if isinstance(type_.target, astx.ClassType)
                    and type_.target.qualified_name is not None
                    else type_.constructor
                ),
            )
        )
    if isinstance(type_, astx.IterationConstraint):
        return astx.IterationConstraint(
            clone_type(type_.element_type),
            requires_iterator=type_.requires_iterator,
        )
    if isinstance(type_, astx.SequenceType):
        return with_alias(astx.SequenceType(clone_type(type_.element_type)))
    if isinstance(type_, astx.RangeType):
        return with_alias(astx.RangeType(clone_type(type_.element_type)))
    if isinstance(type_, astx.ColumnType):
        return with_alias(
            astx.ColumnType(
                type_.column_kind,
                tuple(
                    clone_type(a) if isinstance(a, astx.DataType) else a
                    for a in type_.arguments
                ),
            )
        )
    if isinstance(type_, astx.UnionType):
        cloned_union = astx.UnionType(
            tuple(clone_type(member) for member in type_.members),
            alias_name=type_.alias_name,
        )
        info = getattr(type_, "semantic", None)
        if isinstance(info, SemanticInfo):
            # Immutable records may be shared within this generation, but
            # invalidating the clone must not clear the source's attachments.
            setattr(cloned_union, "semantic", replace(info))
        return cloned_union
    if isinstance(type_, astx.TemplateTypeVar):
        return with_alias(
            astx.TemplateTypeVar(
                type_.name,
                bound=clone_type(type_.bound),
            )
        )
    if isinstance(type_, astx.GeneratorType):
        return with_alias(astx.GeneratorType(clone_type(type_.yield_type)))
    if isinstance(type_, astx.StructType):
        return with_alias(
            astx.StructType(
                type_.name,
                resolved_name=type_.resolved_name,
                module_key=type_.module_key,
                qualified_name=type_.qualified_name,
            )
        )
    if isinstance(type_, astx.ClassType):
        return with_alias(
            astx.ClassType(
                type_.name,
                resolved_name=type_.resolved_name,
                module_key=type_.module_key,
                qualified_name=type_.qualified_name,
                ancestor_qualified_names=type_.ancestor_qualified_names,
            )
        )
    if isinstance(type_, astx.NamespaceType):
        return with_alias(
            astx.NamespaceType(
                type_.namespace_key,
                namespace_kind=type_.namespace_kind,
                display_name=type_.display_name,
            )
        )
    if isinstance(type_, astx.PointerType):
        pointee_type = (
            clone_type(type_.pointee_type)
            if type_.pointee_type is not None
            else None
        )
        return with_alias(astx.PointerType(pointee_type))
    if isinstance(type_, astx.ListType):
        return with_alias(
            astx.ListType(
                [
                    clone_type(cast(astx.DataType, element_type))
                    for element_type in type_.element_types
                ],
                size=type_.size,
            )
        )
    if isinstance(type_, astx.TupleType):
        return with_alias(
            astx.TupleType(
                [
                    clone_type(cast(astx.DataType, element_type))
                    for element_type in type_.element_types
                ]
            )
        )
    if isinstance(type_, astx.SetType):
        return with_alias(
            type(type_)(clone_type(cast(astx.DataType, type_.element_type)))
        )
    if isinstance(type_, astx.DictType):
        return with_alias(
            astx.DictType(
                clone_type(cast(astx.DataType, type_.key_type)),
                clone_type(cast(astx.DataType, type_.value_type)),
            )
        )
    if isinstance(type_, astx.BufferOwnerType):
        return with_alias(type_.__class__())
    if isinstance(type_, astx.FileType):
        return with_alias(astx.FileType())
    if isinstance(type_, astx.OpaqueHandleType):
        return with_alias(astx.OpaqueHandleType(type_.handle_name))
    if isinstance(type_, astx.BufferViewType):
        element_type = (
            clone_type(type_.element_type)
            if type_.element_type is not None
            else None
        )
        return with_alias(astx.BufferViewType(element_type))
    if isinstance(type_, astx.TensorType):
        element_type = (
            clone_type(type_.element_type)
            if type_.element_type is not None
            else None
        )
        return with_alias(astx.TensorType(element_type, shape=type_.shape))
    if isinstance(type_, astx.SeriesType):
        element_type = (
            clone_type(type_.element_type)
            if type_.element_type is not None
            else None
        )
        return with_alias(
            astx.SeriesType(
                element_type,
                nullable=type_.nullable,
                size=type_.size,
            )
        )
    if isinstance(type_, astx.DataFrameType):
        if type_.columns is None:
            return with_alias(astx.DataFrameType(row_count=type_.row_count))
        return with_alias(
            astx.DataFrameType(
                tuple(
                    astx.DataFrameColumn(
                        column.name,
                        clone_type(column.type_),
                        nullable=column.nullable,
                    )
                    for column in type_.columns
                ),
                row_count=type_.row_count,
            )
        )
    return with_alias(type_.__class__())


@public
@typechecked
def display_type_name(type_: astx.DataType | None) -> str:
    """
    title: Return one stable human-facing type name.
    summary: Include Series element nullability alongside its optional size.
    parameters:
      type_: Type expression to process.
    returns: One stable human-facing type name.
    """
    if type_ is None:
        return "<unknown>"
    alias_name = getattr(type_, "alias_name", None)
    if isinstance(alias_name, str):
        return alias_name
    if isinstance(type_, astx.CallableType):
        result = display_type_name(type_.return_type)
        if type_.parameter_types is None:
            return f"Callable[..., {result}]"
        parameters = ", ".join(
            f"{label}: {display_type_name(param)}"
            if label
            else display_type_name(param)
            for label, param in zip(
                type_.keyword_labels, type_.parameter_types, strict=True
            )
        )
        return f"Callable[[{parameters}], {result}]"
    if isinstance(type_, astx.IterationConstraint):
        kind = "iterator" if type_.requires_iterator else "iterable"
        return f"{kind}[{display_type_name(type_.element_type)}]"
    if (payload := nullable_class_type(type_)) is not None:
        return f"{display_type_name(payload)} | none"
    if isinstance(
        type_,
        astx.NullableType
        | astx.ColumnType
        | astx.SequenceType
        | astx.RangeType,
    ):
        return str(type_)
    if isinstance(type_, astx.UnionType):
        if type_.alias_name is not None:
            return type_.alias_name
        return " | ".join(
            display_type_name(member) for member in type_.members
        )
    if isinstance(type_, astx.UniversalTypeBound):
        return "Type"
    if isinstance(type_, astx.TemplateTypeVar):
        return type_.name
    if isinstance(type_, astx.GeneratorType):
        return f"GeneratorType[{display_type_name(type_.yield_type)}]"
    if isinstance(type_, astx.StructType):
        return type_.qualified_name or type_.name
    if isinstance(type_, astx.ClassType):
        return type_.qualified_name or type_.name
    if isinstance(type_, astx.WeakClassType):
        return f"weak[{display_type_name(type_.target)}]"
    if isinstance(type_, astx.NamespaceType):
        visible_name = type_.display_name or type_.namespace_key
        return f"{type_.namespace_kind.value} namespace '{visible_name}'"
    if isinstance(type_, astx.PointerType):
        if type_.pointee_type is None:
            return "PointerType"
        return f"PointerType[{display_type_name(type_.pointee_type)}]"
    if isinstance(type_, astx.ListType):
        if not type_.element_types:
            if type_.size is not None:
                return f"ListType[{type_.size}]"
            return "ListType"
        parts = [
            display_type_name(cast(astx.DataType, member))
            for member in type_.element_types
        ]
        if type_.size is not None:
            parts.append(str(type_.size))
        return "ListType[" + ", ".join(parts) + "]"
    if isinstance(type_, astx.TupleType):
        if not type_.element_types:
            return "TupleType"
        return (
            "TupleType["
            + ", ".join(
                display_type_name(cast(astx.DataType, member))
                for member in type_.element_types
            )
            + "]"
        )
    if isinstance(type_, astx.SetType):
        element_type = cast(astx.DataType, type_.element_type)
        return f"SetType[{display_type_name(element_type)}]"
    if isinstance(type_, astx.DictType):
        return (
            "DictType["
            f"{display_type_name(cast(astx.DataType, type_.key_type))}, "
            f"{display_type_name(cast(astx.DataType, type_.value_type))}]"
        )
    if isinstance(type_, astx.FileType):
        return "file"
    if isinstance(type_, astx.OpaqueHandleType):
        return type_.handle_name
    if isinstance(type_, astx.BufferViewType):
        if type_.element_type is None:
            return "BufferViewType"
        return f"BufferViewType[{display_type_name(type_.element_type)}]"
    if isinstance(type_, astx.TensorType):
        if type_.element_type is None:
            return "TensorType"
        parts = [display_type_name(type_.element_type)]
        if type_.shape is not None:
            parts.extend(str(dimension) for dimension in type_.shape)
        return "TensorType[" + ", ".join(parts) + "]"
    if isinstance(type_, astx.SeriesType):
        if type_.element_type is None:
            return "SeriesType"
        parts = [display_type_name(type_.element_type)]
        if type_.nullable:
            parts[0] = f"nullable[{parts[0]}]"
        if type_.size is not None:
            parts.append(str(type_.size))
        return "SeriesType[" + ", ".join(parts) + "]"
    if isinstance(type_, astx.DataFrameType):
        if type_.columns is None:
            if type_.row_count is not None:
                return f"DataFrameType[{type_.row_count}]"
            return "DataFrameType"
        parts = [
            f"{column.name}: {display_type_name(column.type_)}"
            for column in type_.columns
        ]
        if type_.row_count is not None:
            parts.append(str(type_.row_count))
        return "DataFrameType[" + ", ".join(parts) + "]"
    return str(type_.__class__.__name__)


@public
@typechecked
def same_type(lhs: astx.DataType | None, rhs: astx.DataType | None) -> bool:
    """
    title: Return whether two AST types share the same class.
    parameters:
      lhs: Left operand.
      rhs: Right operand.
    returns: Whether two AST types share the same class.
    """
    if lhs is None or rhs is None:
        return False
    if isinstance(lhs, astx.CallableType) and isinstance(
        rhs, astx.CallableType
    ):
        if lhs.parameter_types is None or rhs.parameter_types is None:
            return (
                lhs.parameter_packs == rhs.parameter_packs
                and lhs.parameter_types is rhs.parameter_types
                and same_type(lhs.return_type, rhs.return_type)
            )
        return (
            lhs.captured_slots == rhs.captured_slots
            and lhs.keyword_labels == rhs.keyword_labels
            and len(lhs.parameter_types) == len(rhs.parameter_types)
            and all(
                same_type(left, right)
                for left, right in zip(
                    lhs.parameter_types, rhs.parameter_types, strict=True
                )
            )
            and same_type(lhs.return_type, rhs.return_type)
        )
    if isinstance(lhs, astx.IterationConstraint) and isinstance(
        rhs, astx.IterationConstraint
    ):
        return lhs.requires_iterator == rhs.requires_iterator and same_type(
            lhs.element_type, rhs.element_type
        )
    if isinstance(lhs, astx.SequenceType) and isinstance(
        rhs, astx.SequenceType
    ):
        return same_type(lhs.element_type, rhs.element_type)
    if isinstance(lhs, astx.RangeType) and isinstance(rhs, astx.RangeType):
        return same_type(lhs.element_type, rhs.element_type)
    if isinstance(lhs, astx.WeakClassType) and isinstance(
        rhs, astx.WeakClassType
    ):
        return same_type(lhs.target, rhs.target)
    if isinstance(lhs, astx.NullableType) and isinstance(
        rhs, astx.NullableType
    ):
        return same_type(lhs.value_type, rhs.value_type)
    if isinstance(lhs, astx.ColumnType) and isinstance(rhs, astx.ColumnType):
        return (
            lhs.column_kind == rhs.column_kind
            and len(lhs.arguments) == len(rhs.arguments)
            and all(
                same_type(a, b)
                if isinstance(a, astx.DataType)
                and isinstance(b, astx.DataType)
                else type(a) is type(b) and a == b
                for a, b in zip(lhs.arguments, rhs.arguments)
            )
        )
    if isinstance(lhs, astx.UnionType) and isinstance(rhs, astx.UnionType):
        if len(lhs.members) != len(rhs.members):
            return False
        unmatched_members = list(rhs.members)
        for left_member in lhs.members:
            matched_index = next(
                (
                    index
                    for index, right_member in enumerate(unmatched_members)
                    if same_type(left_member, right_member)
                ),
                None,
            )
            if matched_index is None:
                return False
            unmatched_members.pop(matched_index)
        return True
    if isinstance(lhs, astx.TemplateTypeVar) and isinstance(
        rhs,
        astx.TemplateTypeVar,
    ):
        return lhs.name == rhs.name and same_type(lhs.bound, rhs.bound)
    if isinstance(lhs, astx.GeneratorType) and isinstance(
        rhs,
        astx.GeneratorType,
    ):
        return same_type(lhs.yield_type, rhs.yield_type)
    if isinstance(lhs, astx.StructType) and isinstance(rhs, astx.StructType):
        lhs_identity = lhs.qualified_name or lhs.name
        rhs_identity = rhs.qualified_name or rhs.name
        return lhs_identity == rhs_identity
    if isinstance(lhs, astx.ClassType) and isinstance(rhs, astx.ClassType):
        lhs_identity = lhs.qualified_name or lhs.name
        rhs_identity = rhs.qualified_name or rhs.name
        return lhs_identity == rhs_identity
    if isinstance(lhs, astx.NamespaceType) and isinstance(
        rhs,
        astx.NamespaceType,
    ):
        return (
            lhs.namespace_key == rhs.namespace_key
            and lhs.namespace_kind is rhs.namespace_kind
        )
    if isinstance(lhs, astx.PointerType) and isinstance(rhs, astx.PointerType):
        if lhs.pointee_type is None or rhs.pointee_type is None:
            return lhs.pointee_type is None and rhs.pointee_type is None
        return same_type(lhs.pointee_type, rhs.pointee_type)
    if isinstance(lhs, astx.ListType) and isinstance(rhs, astx.ListType):
        if not _same_optional_size(lhs.size, rhs.size):
            return False
        if len(lhs.element_types) != len(rhs.element_types):
            return False
        return all(
            same_type(
                cast(astx.DataType, left_member),
                cast(astx.DataType, right_member),
            )
            for left_member, right_member in zip(
                lhs.element_types,
                rhs.element_types,
            )
        )
    if isinstance(lhs, astx.TupleType) and isinstance(rhs, astx.TupleType):
        if len(lhs.element_types) != len(rhs.element_types):
            return False
        return all(
            same_type(
                cast(astx.DataType, left_member),
                cast(astx.DataType, right_member),
            )
            for left_member, right_member in zip(
                lhs.element_types,
                rhs.element_types,
            )
        )
    if isinstance(lhs, astx.SetType) and isinstance(rhs, astx.SetType):
        return type(lhs) is type(rhs) and same_type(
            cast(astx.DataType, lhs.element_type),
            cast(astx.DataType, rhs.element_type),
        )
    if isinstance(lhs, astx.DictType) and isinstance(rhs, astx.DictType):
        return same_type(
            cast(astx.DataType, lhs.key_type),
            cast(astx.DataType, rhs.key_type),
        ) and same_type(
            cast(astx.DataType, lhs.value_type),
            cast(astx.DataType, rhs.value_type),
        )
    if isinstance(lhs, astx.FileType) or isinstance(rhs, astx.FileType):
        return isinstance(lhs, astx.FileType) and isinstance(
            rhs, astx.FileType
        )
    if isinstance(lhs, astx.OpaqueHandleType) and isinstance(
        rhs,
        astx.OpaqueHandleType,
    ):
        return lhs.handle_name == rhs.handle_name
    if isinstance(lhs, astx.BufferViewType) and isinstance(
        rhs,
        astx.BufferViewType,
    ):
        if lhs.element_type is None or rhs.element_type is None:
            return True
        return same_type(lhs.element_type, rhs.element_type)
    if isinstance(lhs, astx.TensorType) and isinstance(
        rhs,
        astx.TensorType,
    ):
        if not _same_optional_shape(lhs.shape, rhs.shape):
            return False
        if lhs.element_type is None or rhs.element_type is None:
            return True
        return same_type(lhs.element_type, rhs.element_type)
    if isinstance(lhs, astx.SeriesType) and isinstance(
        rhs,
        astx.SeriesType,
    ):
        if not _same_optional_size(lhs.size, rhs.size):
            return False
        if lhs.element_type is None or rhs.element_type is None:
            return True
        return lhs.nullable == rhs.nullable and same_type(
            lhs.element_type, rhs.element_type
        )
    if isinstance(lhs, astx.DataFrameType) and isinstance(
        rhs,
        astx.DataFrameType,
    ):
        if not _same_optional_size(lhs.row_count, rhs.row_count):
            return False
        if lhs.columns is None or rhs.columns is None:
            return lhs.columns is None and rhs.columns is None
        if len(lhs.columns) != len(rhs.columns):
            return False
        return all(
            left.name == right.name
            and left.nullable == right.nullable
            and same_type(left.type_, right.type_)
            for left, right in zip(lhs.columns, rhs.columns, strict=True)
        )
    return lhs.__class__ is rhs.__class__


@public
@typechecked
def is_integer_type(type_: astx.DataType | None) -> bool:
    """
    title: Is integer type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is integer type.'
    """
    return isinstance(type_, INT_TYPES + UINT_TYPES)


@public
@typechecked
def is_signed_integer_type(type_: astx.DataType | None) -> bool:
    """
    title: Is signed integer type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is signed integer type.'
    """
    return isinstance(type_, INT_TYPES)


@public
@typechecked
def is_unsigned_type(type_: astx.DataType | None) -> bool:
    """
    title: Is unsigned type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is unsigned type.'
    """
    return isinstance(type_, UINT_TYPES)


@public
@typechecked
def is_float_type(type_: astx.DataType | None) -> bool:
    """
    title: Is float type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is float type.'
    """
    return isinstance(type_, FLOAT_TYPES)


@public
@typechecked
def is_numeric_type(type_: astx.DataType | None) -> bool:
    """
    title: Is numeric type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is numeric type.'
    """
    return is_integer_type(type_) or is_float_type(type_)


@public
@typechecked
def is_boolean_type(type_: astx.DataType | None) -> bool:
    """
    title: Is boolean type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is boolean type.'
    """
    return isinstance(type_, astx.Boolean)


@public
@typechecked
def is_string_type(type_: astx.DataType | None) -> bool:
    """
    title: Is string type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is string type.'
    """
    return isinstance(type_, STRING_TYPES)


@public
@typechecked
def is_temporal_type(type_: astx.DataType | None) -> bool:
    """
    title: Is temporal type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is temporal type.'
    """
    return isinstance(type_, TEMPORAL_TYPES)


@public
@typechecked
def is_none_type(type_: astx.DataType | None) -> bool:
    """
    title: Is none type.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: is none type.'
    """
    return isinstance(type_, astx.NoneType)


@public
@typechecked
def is_type_member(
    target: astx.DataType | None,
    value: astx.DataType | None,
) -> bool:
    """
    title: Return whether a value type is a member of a target type.
    parameters:
      target: Destination of the operation.
      value: Value to process.
    returns: Whether a value type is a member of a target type.
    """
    if target is None or value is None:
        return False
    if isinstance(target, astx.UnionType) and isinstance(
        value,
        astx.UnionType,
    ):
        return all(
            any(
                is_type_member(target_member, value_member)
                for target_member in target.members
            )
            for value_member in value.members
        )
    if isinstance(target, astx.UnionType):
        return any(is_type_member(member, value) for member in target.members)
    if isinstance(value, astx.UnionType):
        return all(is_type_member(target, member) for member in value.members)
    return same_type(target, value)


@public
@typechecked
def bit_width(type_: astx.DataType | None) -> int:
    """
    title: Return the nominal bit width for numeric types.
    parameters:
      type_: Type expression to process.
    returns: The nominal bit width for numeric types.
    """
    if type_ is None:
        return 0
    return _BIT_WIDTHS.get(type(type_), 0)


@public
@typechecked
def float_promotion_width_for_integer_width(width: int) -> int:
    """
    title: Select raw LLVM storage width, not a lossless language promotion.
    parameters:
      width: Bit width or display width.
    returns: 'Result of this operation: select raw LLVM storage width, not
      a lossless language promotion.'
    """
    if width <= BIT_WIDTH_16:
        return BIT_WIDTH_16
    if width <= BIT_WIDTH_32:
        return BIT_WIDTH_32
    return BIT_WIDTH_64


@public
@typechecked
def common_numeric_type(
    lhs: astx.DataType | None,
    rhs: astx.DataType | None,
) -> astx.DataType | None:
    """
    title: Return a widened numeric type shared by both operands.
    parameters:
      lhs: Left operand.
      rhs: Right operand.
    returns: A widened numeric type shared by both operands.
    """
    if lhs is None or rhs is None:
        return None
    if not is_numeric_type(lhs) or not is_numeric_type(rhs):
        return None

    return lossless_common_numeric_type(lhs, rhs)


@public
@typechecked
def union_storage_type(type_: astx.UnionType) -> astx.DataType | None:
    """
    title: Select a lossless untagged union representation during analysis.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: select a lossless untagged union
      representation during analysis.'
    """
    members = tuple(type_.members)
    if not members:
        return None
    storage: astx.DataType | None = members[0]
    for member in members[1:]:
        if same_type(storage, member):
            continue
        if is_string_type(storage) and is_string_type(member):
            storage = astx.UTF8String()
            continue
        storage = common_numeric_type(storage, member)
        if storage is None:
            return None
    return storage


@public
@typechecked
def is_explicitly_castable(
    source: astx.DataType | None,
    target: astx.DataType | None,
) -> bool:
    """
    title: Return whether an explicit Cast expression is allowed.
    parameters:
      source: Source input to process.
      target: Destination of the operation.
    returns: Whether an explicit Cast expression is allowed.
    """
    if (
        contains_sequence(source)
        or contains_sequence(target)
        or contains_bytes(source)
        or contains_bytes(target)
    ):
        return False
    if source is None or target is None:
        return True
    if isinstance(source, astx.NoneType) and isinstance(
        target, astx.NullableType
    ):
        return True
    if isinstance(target, astx.NullableType):
        return is_explicitly_castable(
            source.value_type
            if isinstance(source, astx.NullableType)
            else source,
            target.value_type,
        )
    if isinstance(source, astx.NullableType):
        payload = nullable_class_type(source)
        return (
            payload is not None
            and isinstance(target, astx.ClassType)
            and is_assignable(target, payload)
        )
    if isinstance(source, astx.UnionType):
        source = union_storage_type(source)
        if source is None:
            return False
    if isinstance(target, astx.UnionType):
        target = union_storage_type(target)
        if target is None:
            return False
    if isinstance(source, (astx.SeriesType, astx.TensorType)) or isinstance(
        target, (astx.SeriesType, astx.TensorType)
    ):
        return same_type(source, target)
    if is_assignable(target, source):
        return True
    if (is_numeric_type(source) or is_boolean_type(source)) and (
        is_numeric_type(target) or is_boolean_type(target)
    ):
        return True
    if isinstance(target, (astx.String, astx.UTF8String)):
        return (
            is_string_type(source)
            or is_numeric_type(source)
            or (is_boolean_type(source))
        )
    return False


@private
@typechecked
def callable_method_signature(
    member: SemanticClassMember,
) -> astx.CallableType | None:
    """
    title: Describe an ordinary public bound method with a checked ABI.
    parameters:
      member: Selected class method declaration.
    returns: The visible signature, or none for an unsupported method.
    """
    signature = member.signature
    declaration = member.declaration
    if (
        signature is None
        or member.is_static
        or member.visibility != astx.VisibilityKind.public
        or not isinstance(declaration, astx.FunctionDef)
        or astx.is_template_node(declaration.prototype)
        or member.lowered_function is None
        or not member.lowered_function.signature.exception_abi
        or any(
            p.passing_kind is not ParameterPassingKind.BY_VALUE
            or not supports_function_value_type(p.type_)
            for p in signature.parameters
        )
    ):
        return None
    return astx.CallableType(
        tuple(p.type_ for p in signature.parameters),
        signature.return_type,
        keyword_labels=tuple(
            (p.keyword_label or p.name) if p.keyword_only else None
            for p in declaration.prototype.args.nodes
        ),
    )


@private
@typechecked
def accepts_callable_parameters(
    target: astx.CallableType, params: tuple[astx.Argument, ...]
) -> bool:
    """
    title: Check required positional and named slots against a declaration.
    parameters:
      target: Callable contract selected by the receiving expression.
      params: Parameters providing the actual parameter modes and labels.
    returns: Whether the declaration accepts every call allowed by the target.
    """
    if target.parameter_types is None:
        return True
    if target.captured_slots is not None:
        from irx.analysis.parameter_capture import slot_contract  # noqa: PLC0415

        return (
            target.captured_slots == slot_contract(tuple(params))
            and len(params) == len(target.parameter_types)
            and all(
                same_type(p.type_, t)
                for p, t in zip(params, target.parameter_types, strict=True)
            )
        )
    return len(params) == len(target.parameter_types) and all(
        same_type(expected, param.type_)
        and (
            not param.keyword_only
            if label is None
            else not param.positional_only
            and (param.keyword_label or param.name) == label
        )
        for expected, label, param in zip(
            target.parameter_types, target.keyword_labels, params, strict=True
        )
    )


@private
@typechecked
def callable_binding_error(
    target: astx.CallableType, source: astx.ClassType
) -> str | None:
    """
    title: Resolve a compatible call hook or explain the failed conversion.
    parameters:
      target: Callable signature required by the caller.
      source: Receiver type carrying its resolved class.
    returns: A diagnostic note when the conversion has no unique target.
    """
    if target.captured_slots is not None and any(
        not required for _, _, required in target.captured_slots
    ):
        return "capturing defaults from a bound method is unsupported"
    info = getattr(source, "semantic", None)
    if not isinstance(info, SemanticInfo) or info.resolved_class is None:
        return "callable conversion requires a resolved class"
    members = info.resolved_class.method_groups.get("__call__", ())
    matches = [
        member
        for member in members
        if (signature := callable_method_signature(member)) is not None
        and same_type(target.return_type, signature.return_type)
        and accepts_callable_parameters(
            target,
            tuple(cast(astx.FunctionDef, member.declaration).prototype.args),
        )
    ]
    if len(matches) > 1:
        return "ambiguous __call__ overloads match the callable signature"
    if not matches:
        if any(
            isinstance(member.declaration, astx.FunctionDef)
            and astx.is_template_node(member.declaration.prototype)
            for member in members
        ):
            return "a generic __call__ requires a concrete specialization"
        return (
            "no public by-value __call__ matches the parameter "
            "and result types"
        )
    info.bound_callables[callable_type_identity(target)] = matches[0]
    return None


@public
@typechecked
def is_assignable(
    target: astx.DataType | None,
    value: astx.DataType | None,
) -> bool:
    """
    title: Return whether a value type can be assigned to a target type.
    parameters:
      target: Destination of the operation.
      value: Value to process.
    returns: Whether a value type can be assigned to a target type.
    """
    if target is None or value is None:
        return True
    if isinstance(target, astx.SequenceType):
        element = sequence_element_type(value)
        return is_sequence_element(element) and same_type(
            target.element_type, element
        )
    if isinstance(target, astx.NullableType):
        return is_assignable(
            target.value_type,
            value.value_type
            if isinstance(value, astx.NullableType)
            else value,
        )
    if not _metadata_assignment_compatible(target, value):
        return False
    if isinstance(target, astx.UnionType) and isinstance(
        value,
        astx.UnionType,
    ):
        return all(
            any(
                is_assignable(target_member, value_member)
                for target_member in target.members
            )
            for value_member in value.members
        )
    if isinstance(target, astx.CallableType) and isinstance(
        value, astx.ClassType
    ):
        return callable_binding_error(target, value) is None
    if same_type(target, value):
        return True
    if isinstance(target, astx.CallableType) and isinstance(
        value, astx.CallableType
    ):
        if not same_type(target.return_type, value.return_type):
            return False
        if target.parameter_types is None:
            return target.parameter_packs is None
        info = getattr(value, "semantic", None)
        if isinstance(info, SemanticInfo) and info.resolved_function:
            return accepts_callable_parameters(
                target, tuple(info.resolved_function.prototype.args)
            )
        if value.parameter_types is not None and (
            value.captured_slots is not None
            or target.captured_slots is not None
        ):
            return accepts_callable_parameters(
                target, value.binding_parameters()
            )
        return False
    if isinstance(target, astx.UnionType):
        return any(is_assignable(member, value) for member in target.members)
    if isinstance(value, astx.UnionType):
        return all(is_assignable(target, member) for member in value.members)
    if isinstance(target, astx.TemplateTypeVar):
        return is_assignable(target.bound, value)
    if isinstance(value, astx.TemplateTypeVar):
        return is_assignable(target, value.bound)
    if isinstance(target, astx.GeneratorType) and isinstance(
        value,
        astx.GeneratorType,
    ):
        return is_assignable(target.yield_type, value.yield_type)
    if isinstance(target, astx.ListType) and isinstance(value, astx.ListType):
        if not _target_accepts_known_size(target.size, value.size):
            return False
        if not target.element_types or not value.element_types:
            return True
        target_members = [
            cast(astx.DataType, member) for member in target.element_types
        ]
        value_members = [
            cast(astx.DataType, member) for member in value.element_types
        ]
        # Mutable storage cannot widen in place at a borrow boundary.
        return all(
            any(
                same_type(target_member, value_member)
                for target_member in target_members
            )
            for value_member in value_members
        )
    if isinstance(target, astx.TupleType) and isinstance(
        value,
        astx.TupleType,
    ):
        return same_type(target, value)
    if isinstance(target, astx.RuntimeSetType) or isinstance(
        value, astx.RuntimeSetType
    ):
        return same_type(target, value)
    if isinstance(target, astx.SetType) and isinstance(value, astx.SetType):
        return is_assignable(
            cast(astx.DataType, target.element_type),
            cast(astx.DataType, value.element_type),
        )
    if isinstance(target, astx.DictType) and isinstance(value, astx.DictType):
        return is_assignable(
            cast(astx.DataType, target.key_type),
            cast(astx.DataType, value.key_type),
        ) and is_assignable(
            cast(astx.DataType, target.value_type),
            cast(astx.DataType, value.value_type),
        )
    if isinstance(target, astx.TensorType) and isinstance(
        value,
        astx.TensorType,
    ):
        if not _target_accepts_known_shape(target.shape, value.shape):
            return False
        if target.element_type is None or value.element_type is None:
            return True
        return same_type(target.element_type, value.element_type)
    if isinstance(target, astx.SeriesType) and isinstance(
        value,
        astx.SeriesType,
    ):
        if not _target_accepts_known_size(target.size, value.size):
            return False
        if target.element_type is None or value.element_type is None:
            return True
        return target.nullable == value.nullable and same_type(
            target.element_type,
            value.element_type,
        )
    if isinstance(target, astx.DataFrameType) and isinstance(
        value,
        astx.DataFrameType,
    ):
        if not _target_accepts_known_size(target.row_count, value.row_count):
            return False
        if target.columns is None:
            return True
        if value.columns is None:
            return False
        if len(target.columns) != len(value.columns):
            return False
        return all(
            target_column.name == value_column.name
            and target_column.nullable == value_column.nullable
            and same_type(target_column.type_, value_column.type_)
            for target_column, value_column in zip(
                target.columns,
                value.columns,
                strict=True,
            )
        )
    if isinstance(target, astx.ClassType) and isinstance(
        value, astx.ClassType
    ):
        target_identity = target.qualified_name or target.name
        value_identity = value.qualified_name or value.name
        if value_identity == target_identity:
            return True
        return target_identity in value.ancestor_qualified_names
    if is_integer_type(target) and is_integer_type(value):
        return is_lossless_numeric_conversion(value, target)
    if is_float_type(target) and is_numeric_type(value):
        return is_lossless_numeric_conversion(value, target)
    if is_string_type(target) and is_string_type(value):
        return True
    if is_none_type(target) and is_none_type(value):
        return True
    return False


@public
@typechecked
def contains_file_type(type_: astx.DataType | None) -> bool:
    """
    title: Detect unsupported nested native-file storage.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: detect unsupported nested native-file
      storage.'
    """
    if isinstance(type_, astx.FileType):
        return True
    if isinstance(type_, astx.DataFrameType) and type_.columns is not None:
        return any(
            contains_file_type(column.type_) for column in type_.columns
        )
    for attribute in (
        "element_types",
        "members",
        "element_type",
        "key_type",
        "value_type",
        "yield_type",
        "pointee_type",
        "bound",
    ):
        value: object = getattr(type_, attribute, None)
        if isinstance(value, astx.DataType) and contains_file_type(value):
            return True
        if isinstance(value, (list, tuple)):
            if any(
                isinstance(item, astx.DataType) and contains_file_type(item)
                for item in value
            ):
                return True
    return False


@public
@typechecked
def contains_bytes(
    type_: astx.DataType | None,
    *,
    include_sets: bool = False,
) -> bool:
    """
    title: Detect nested runtime collections with direct ownership.
    parameters:
      type_: Type expression to process.
      include_sets: Also detect runtime set storage.
    returns: 'Result of this operation: detect unsupported nested byte-buffer
      storage.'
    """
    if isinstance(type_, astx.Bytes) or (
        include_sets and isinstance(type_, astx.RuntimeSetType)
    ):
        return True
    if isinstance(type_, astx.DataFrameType) and type_.columns is not None:
        return any(
            contains_bytes(column.type_, include_sets=include_sets)
            for column in type_.columns
        )
    for attribute in (
        "element_types",
        "members",
        "element_type",
        "key_type",
        "value_type",
        "yield_type",
        "pointee_type",
        "bound",
    ):
        value: object = getattr(type_, attribute, None)
        if isinstance(value, astx.DataType) and contains_bytes(
            value, include_sets=include_sets
        ):
            return True
        if isinstance(value, (list, tuple)):
            if any(
                isinstance(item, astx.DataType)
                and contains_bytes(item, include_sets=include_sets)
                for item in value
            ):
                return True
    return False


@public
@typechecked
def substitute_type(
    type_: astx.DataType, bindings: dict[str, astx.DataType]
) -> astx.DataType:
    """
    title: Recursively substitute concrete template arguments in
      supported types.
    parameters:
      type_: Type expression to process.
      bindings: Bindings.
    returns: 'Result of this operation: recursively substitute concrete
      template arguments in supported types.'
    """
    if isinstance(type_, (astx.AnnotationApply, astx.AnnotationGroup)):
        application = copy(type_)
        application.arguments = tuple(
            substitute_type(t, bindings) for t in type_.arguments
        )
        return application
    if isinstance(type_, astx.CallableType):
        return astx.CallableType(
            None
            if type_.parameter_types is None
            else tuple(
                substitute_type(t, bindings) for t in type_.parameter_types
            ),
            substitute_type(type_.return_type, bindings),
            loc=type_.loc,
            keyword_labels=type_.keyword_labels,
            parameter_packs=type_.parameter_packs,
            captured_slots=type_.captured_slots,
        )
    if isinstance(type_, astx.TemplateTypeVar):
        return clone_type(bindings.get(type_.name, type_))
    if isinstance(type_, astx.ListType):
        return astx.ListType(
            [
                substitute_type(cast(astx.DataType, item), bindings)
                for item in type_.element_types
            ],
            size=type_.size,
        )
    if isinstance(type_, astx.TupleType):
        return astx.TupleType(
            [
                substitute_type(cast(astx.DataType, item), bindings)
                for item in type_.element_types
            ]
        )
    if isinstance(type_, astx.NullableType):
        return astx.NullableType(substitute_type(type_.value_type, bindings))
    if isinstance(type_, astx.WeakClassType):
        return astx.WeakClassType(substitute_type(type_.target, bindings))
    if isinstance(type_, astx.SequenceType):
        return astx.SequenceType(substitute_type(type_.element_type, bindings))
    if isinstance(type_, astx.RangeType):
        return astx.RangeType(substitute_type(type_.element_type, bindings))
    if isinstance(type_, astx.SeriesType):
        return astx.SeriesType(
            None
            if type_.element_type is None
            else substitute_type(type_.element_type, bindings),
            nullable=type_.nullable,
            size=type_.size,
        )
    if isinstance(type_, astx.GeneratorType):
        return astx.GeneratorType(substitute_type(type_.yield_type, bindings))
    if isinstance(type_, astx.UnionType):
        union = astx.UnionType(
            tuple(
                substitute_type(member, bindings) for member in type_.members
            ),
            alias_name=type_.alias_name,
        )
        union.loc = type_.loc
        setattr(
            union,
            "semantic",
            SemanticInfo(numeric_storage=union_storage_type(union)),
        )
        return union
    if isinstance(type_, astx.PointerType):
        pointee_type = (
            substitute_type(type_.pointee_type, bindings)
            if type_.pointee_type is not None
            else None
        )
        return astx.PointerType(pointee_type)
    if isinstance(type_, astx.BufferViewType):
        element_type = (
            substitute_type(type_.element_type, bindings)
            if type_.element_type is not None
            else None
        )
        return astx.BufferViewType(element_type)
    if isinstance(type_, astx.TensorType):
        element_type = (
            substitute_type(type_.element_type, bindings)
            if type_.element_type is not None
            else None
        )
        return astx.TensorType(element_type, shape=type_.shape)
    return clone_type(type_)


@public
@typechecked
def contains_sequence(type_: astx.DataType | None) -> bool:
    """
    title: Find borrowed sequence storage inside supported composite types.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: find borrowed sequence storage inside
      supported composite types.'
    """
    if isinstance(type_, astx.SequenceType):
        return True
    if isinstance(type_, (astx.ListType, astx.TupleType)):
        return any(
            contains_sequence(cast(astx.DataType, t))
            for t in type_.element_types
        )
    if isinstance(type_, astx.UnionType):
        return any(contains_sequence(t) for t in type_.members)
    if isinstance(type_, astx.NullableType):
        return contains_sequence(type_.value_type)
    if isinstance(type_, astx.GeneratorType):
        return contains_sequence(type_.yield_type)
    if isinstance(type_, astx.PointerType):
        return contains_sequence(type_.pointee_type)
    if isinstance(
        type_,
        (astx.SeriesType, astx.TensorType, astx.BufferViewType, astx.SetType),
    ):
        return contains_sequence(
            cast(astx.DataType | None, type_.element_type)
        )
    if isinstance(type_, astx.DictType):
        return contains_sequence(
            cast(astx.DataType, type_.key_type)
        ) or contains_sequence(cast(astx.DataType, type_.value_type))
    return False


@private
@typechecked
def contains_inferred_type(type_: astx.DataType | None) -> bool:
    """
    title: Detect inference requests embedded in unsupported type contexts.
    parameters:
      type_: Type expression to process.
    returns: 'Result of this operation: detect inference requests embedded
      in unsupported type contexts.'
    """
    if isinstance(type_, astx.InferredType):
        return True
    if isinstance(type_, astx.CallableType):
        return any(
            contains_inferred_type(item)
            for item in (*(type_.parameter_types or ()), type_.return_type)
        )
    if isinstance(type_, astx.DataFrameType) and type_.columns is not None:
        if any(
            contains_inferred_type(column.type_) for column in type_.columns
        ):
            return True
    for attribute in (
        "element_types",
        "members",
        "element_type",
        "key_type",
        "value_type",
        "yield_type",
        "pointee_type",
        "bound",
        "arguments",
    ):
        value: object = getattr(type_, attribute, None)
        if isinstance(value, astx.DataType) and contains_inferred_type(value):
            return True
        if isinstance(value, (list, tuple)) and any(
            isinstance(item, astx.DataType) and contains_inferred_type(item)
            for item in value
        ):
            return True
    return False
