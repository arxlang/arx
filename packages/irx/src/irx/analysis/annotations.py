"""
title: Resolve source annotation contracts before nominal class analysis.
attributes:
  INTEGER_LITERALS: Literal node constructors for supported integer value
    slots.
"""

from __future__ import annotations

import copy
import hashlib
import json

from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from graphlib import CycleError, TopologicalSorter
from typing import cast

import astx

from plum import dispatch
from public import private

from irx.analysis.bindings import VisibleBindings
from irx.analysis.builtin_classes import validate_collection_interface
from irx.analysis.collection_base import CollectionBaseField
from irx.analysis.context import SemanticContext
from irx.analysis.extensions.invalidation import source_nodes
from irx.analysis.facts import FactKey, SemanticFact
from irx.analysis.module_interfaces import (
    ParsedModule,
    validate_table_io_registration,
)
from irx.analysis.module_symbols import qualified_class_name
from irx.analysis.native_handles import (
    SCALAR_NAMES,
    SCALARS,
    NativeHandleOperation,
    materialize_handle,
)
from irx.analysis.numeric_policy import integer_bounds
from irx.analysis.parameter_capture import (
    CapturedPack,
    CapturedParams,
    pack_reference,
)
from irx.analysis.resolved_nodes import (
    FailedInferenceType,
    SemanticBinding,
    SemanticInfo,
    StaticMetadata,
    StaticValueSequence,
    TypeDescriptor,
)
from irx.analysis.session import CompilationSession
from irx.analysis.sets import supports_set_key
from irx.analysis.type_bounds import check_type_bound
from irx.analysis.types import (
    contains_template_variables,
    display_type_name,
    normalize_nullable_shorthand,
)
from irx.builtins.collections.dataframe import checked_dataframe_column
from irx.builtins.collections.list import (
    list_element_type,
    list_supports_owned_element,
)
from irx.builtins.collections.tensor import (
    TensorAnnotationError,
    checked_tensor_type,
    default_tensor_literal,
)
from irx.diagnostics import (
    DiagnosticCodes,
    DiagnosticRelatedInformation,
    source_location_from_loc,
)
from irx.native import BuiltinClassBinding, NativeHandleClassBinding
from irx.typecheck import copy_type, typechecked


@private
@typechecked
class AnnotationSite(Enum):
    """
    title: Position at which the concrete type must be usable.
    """

    FIELD = "field"
    LOCAL = "local"
    PARAMETER = "parameter"
    RETURN = "return"
    ALIAS = "alias"
    TEMPLATE = "template"
    NESTED = "nested"


INTEGER_LITERALS: dict[type[astx.DataType], type[astx.Literal]] = {
    astx.Int8: astx.LiteralInt8,
    astx.UInt8: astx.LiteralUInt8,
    astx.Int16: astx.LiteralInt16,
    astx.UInt16: astx.LiteralUInt16,
    astx.Int32: astx.LiteralInt32,
    astx.UInt32: astx.LiteralUInt32,
    astx.Int64: astx.LiteralInt64,
    astx.UInt64: astx.LiteralUInt64,
}
Key = tuple[str, str]


@private
@typechecked
@dataclass(frozen=True)
class BoundAnnotation(SemanticFact):
    """
    title: Ordered concrete arguments for a declared annotation pattern.
    attributes:
      contract_key: Module key and contract name.
      alternative_index: Index of the matched pattern.
      arguments: Ordered type arguments.
    """

    contract_key: Key
    alternative_index: int
    arguments: tuple[tuple[str | None, astx.DataType], ...]

    def validate(self) -> None:
        """
        title: Require a selected pattern and distinct named type slots.
        """
        if not all(self.contract_key) or self.alternative_index < 0:
            raise ValueError("invalid annotation contract identity or pattern")
        names = [name for name, _ in self.arguments if name is not None]
        if (
            not self.arguments
            or not all(names)
            or len(names) != len(set(names))
        ):
            raise ValueError(
                "annotation bindings require distinct named slots"
            )

    def dependencies(self) -> tuple[astx.AST, ...]:
        """
        title: Expose the concrete types used by this specialization.
        returns: The concrete AST type for each argument.
        """
        return tuple(argument for _, argument in self.arguments)


BOUND_ANNOTATION = FactKey("irx.annotations", BoundAnnotation)


@private
@typechecked
def bind_annotation(
    key: Key,
    use: astx.AnnotationApply,
    context: SemanticContext,
) -> BoundAnnotation | None:
    """
    title: Match normalized arguments against the owning class parameters.
    parameters:
      key: Module and name of the class declaring the slots.
      use: Located use of the class annotation.
      context: State of the current semantic analysis.
    returns: Matched pattern and ordered argument bindings.
    """
    resolver = context.annotations
    assert resolver is not None
    contract = resolver.contracts_for_class[key]
    candidates = contract.alternatives
    selected = 0
    if len(candidates) > 1:
        pivot, branches = resolver.selectors[id(contract)]
        if pivot < len(use.arguments) and branches:
            kind = argument_kind(use.arguments[pivot], use.labels[pivot])
            selected = branches.get(kind, 0)
        else:
            # Distinct lengths and nested groups need their complete prefix.
            scores = [pattern_prefix(pattern, use) for pattern in candidates]
            selected = max(range(len(scores)), key=scores.__getitem__)
    arguments: list[tuple[str | None, astx.DataType]] = []
    if not match_slots(
        contract, candidates[selected].slots, use, arguments, context
    ):
        return None
    return BoundAnnotation(key, selected, tuple(arguments))


@private
@typechecked
def slot_at(
    slots: tuple[astx.AnnotationSlot, ...], index: int
) -> astx.AnnotationSlot | None:
    """
    title: Return the constraint at an argument position, including a repeated
      tail.
    parameters:
      slots: Ordered slots of one bracket group.
      index: Zero-based argument position.
    returns: Matching declared slot, if present.
    """
    if index < len(slots):
        return slots[index]
    return slots[-1] if slots and slots[-1].cardinality != "required" else None


@private
@typechecked
def argument_kind(item: astx.DataType, label: str | None) -> str:
    """
    title: Classify a source argument without interpreting a value or binding
      a name.
    parameters:
      item: Argument supplied at this position.
      label: Optional source field name.
    returns: Structural argument kind.
    """
    if isinstance(item, SymbolicEntry):
        return item.slot.kind
    if isinstance(item, astx.AnnotationEllipsis):
        kind = "..."
    elif isinstance(item, astx.AnnotationGroup):
        kind = "Group"
    elif isinstance(item, astx.Literal):
        kind = "Value"
    else:
        kind = "Any"
    if label is None:
        return kind
    return "Field" if kind == "Any" else "invalid"


@private
@typechecked
def pattern_prefix(
    pattern: astx.AnnotationPattern,
    group: astx.AnnotationGroup | astx.AnnotationApply,
) -> tuple[int, ...]:
    """
    title: Rank by the position of the first mismatch, including nested groups.
    parameters:
      pattern: Declared argument pattern.
      group: Source argument group.
    returns: Ordered mismatch position or complete match length.
    """
    size = len(group.arguments)
    end = 0
    for slot, start, end in slot_ranges(pattern.slots, group.labels):
        if start == end and slot.cardinality != "*":
            return (start,)
        for index in range(start, end):
            item = group.arguments[index]
            if argument_kind(item, group.labels[index]) != slot.kind:
                return (index,)
            if isinstance(item, astx.AnnotationGroup):
                inner = pattern_prefix(
                    astx.AnnotationPattern(slot.children), item
                )
                if inner != (len(item.arguments) + 1,):
                    return (index, *inner)
    return (end + int(end == size),)


@private
@typechecked
def slot_ranges(
    slots: tuple[astx.AnnotationSlot, ...],
    labels: tuple[str | None, ...],
) -> Iterator[tuple[astx.AnnotationSlot, int, int]]:
    """
    title: Partition entries at the first label when two packs share a group.
    parameters:
      slots: Validated pattern for this group.
      labels: Aligned source names, with None for positional entries.
    returns: Each declared slot and its half-open argument range.
    """
    end = 0
    for i, slot in enumerate(slots):
        start = end
        if slot.cardinality == "required":
            end = min(start + 1, len(labels))
        elif i == len(slots) - 1:
            end = len(labels)
        else:
            while end < len(labels) and labels[end] is None:
                end += 1
        yield slot, start, end


@private
@typechecked
def patterns_overlap(
    left: tuple[astx.AnnotationSlot, ...],
    right: tuple[astx.AnnotationSlot, ...],
) -> bool:
    """
    title: Check the shortest shared positional and named sequences.
    parameters:
      left: First slot sequence.
      right: Second slot sequence.
    returns: Whether any argument list can match both patterns.
    """
    for named in (False, True):
        first, second = (
            tuple(s for s in seq if (s.kind == "Field") == named)
            for seq in (left, right)
        )
        size = max(
            sum(s.cardinality != "*" for s in seq) for seq in (first, second)
        )
        for index in range(size):
            a, b = slot_at(first, index), slot_at(second, index)
            if a is None or b is None or a.kind != b.kind:
                return False
            if a.kind == "Group" and not patterns_overlap(
                a.children, b.children
            ):
                return False
    return True


@private
@typechecked
def match_slots(
    contract: astx.AnnotationContractDecl,
    slots: tuple[astx.AnnotationSlot, ...],
    group: astx.AnnotationGroup | astx.AnnotationApply,
    result: list[tuple[str | None, astx.DataType]],
    context: SemanticContext,
) -> bool:
    """
    title: Bind one bracket group without flattening nested argument lists.
    parameters:
      contract: Annotation definition being applied.
      slots: Slots declared for this bracket group.
      group: Located argument group.
      result: Ordered bindings accumulated for this specialization.
      context: Current semantic analysis.
    returns: Whether every slot matched.
    """
    repeated = bool(slots and slots[-1].cardinality != "required")
    minimum = sum(s.cardinality != "*" for s in slots)
    size = len(group.arguments)

    if (
        isinstance(group, astx.AnnotationGroup)
        and group.entry_kind is not None
        and not size
        and not any(s.kind == group.entry_kind for s in slots)
    ):
        context.diagnostics.add("incompatible empty pack kind", node=group)
        return False

    def arity_error() -> bool:
        """
        title: Report the first extra argument or the closing bracket.
        returns: False after recording the arity diagnostic.
        """
        context.diagnostics.add(
            f"'{contract.name}' expects {'at least ' if repeated else ''}"
            f"{minimum} type argument(s), got {size}",
            node=group.arguments[len(slots)] if size > len(slots) else group,
            source=source_location_from_loc(group.end_loc)
            if size < minimum
            else None,
            related=(
                DiagnosticRelatedInformation(
                    "contract declared here", contract
                ),
            ),
        )
        return False

    for slot, index, end in slot_ranges(slots, group.labels):
        if index == end and slot.cardinality != "*":
            if size >= minimum:
                context.diagnostics.add(
                    f"missing annotation argument for '{slot.name}'",
                    node=group,
                    source=source_location_from_loc(group.end_loc),
                )
                return False
            return arity_error()
        if slot.cardinality == "required":
            item = group.arguments[index]
            if (
                slot.kind == "Group"
                and isinstance(item, astx.AnnotationGroup)
                and group.labels[index] is None
            ):
                if not match_slots(
                    contract, slot.children, item, result, context
                ):
                    return False
                continue
            arg = match_slot(slot, item, group.labels[index], context)
            if arg is not None and slot.kind == "Field":
                arg = astx.AnnotationGroup(
                    (arg,), (group.labels[index],), loc=item.loc
                )
                arg.entry_kind = slot.kind
        else:
            labels = group.labels[index:end]
            items = group.arguments[index:end]
            if slot.cardinality == "+" and all(
                isinstance(item, SymbolicEntry)
                and item.slot.cardinality == "*"
                for item in items
            ):
                context.diagnostics.add(
                    f"forwarded pack may be empty for '{slot.name}'",
                    node=items[0],
                )
                return False
            entries = []
            seen: set[str] = set()
            locations = group.label_locs[index:end]
            for item, label, location in zip(
                items, labels, locations, strict=True
            ):
                if slot.kind == "Field" and label is not None:
                    if label in seen:
                        context.diagnostics.add(
                            f"duplicate keyword in annotation pack: '{label}'",
                            node=item if item.loc.line > 0 else group,
                            source=source_location_from_loc(location)
                            if location
                            else None,
                        )
                        return False
                    seen.add(label)
                entry = match_slot(slot, item, label, context)
                if entry is None:
                    return False
                entries.append(entry)
            arg = astx.AnnotationGroup(
                tuple(entries), labels, loc=group.loc, label_locs=locations
            )
            arg.entry_kind = slot.kind
            arg.entry_type = slot.value_type
        if arg is None:
            return False
        if isinstance(arg, astx.AnnotationGroup) and arg.entry_kind == "Field":
            arg.field_positions = {
                label: index
                for index, label in enumerate(arg.labels)
                if label is not None
            }
        result.append((slot.name, arg))
    if not repeated and size > len(slots):
        return arity_error()
    return True


@private
@typechecked
class SymbolicEntry(astx.TemplateTypeVar):
    """
    title: Represent a repeated domain during base validation.
    attributes:
      slot: Declared width, bound and cardinality of the source pack.
    """

    def __init__(self, slot: astx.AnnotationSlot) -> None:
        """
        title: Preserve the domain and minimum length of a forwarded pack.
        parameters:
          slot: Source binder in the derived declaration.
        """
        super().__init__(
            slot.name or "", bound=slot.bound or astx.UniversalTypeBound()
        )
        self.slot: astx.AnnotationSlot = slot


@private
@typechecked
class ForwardedInteger(astx.TemplateTypeVar):
    """
    title: Represent the full range of an integer slot in a base mapping.
    """


@private
@typechecked
def static_text_error(value: str) -> str | None:
    """
    title: Validate a decoded key against the language string representation.
    parameters:
      value: Decoded key or field label.
    returns: A diagnostic when the key cannot be represented losslessly.
    """
    if "\0" in value:
        return "static string contains NUL"
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return "static string requires valid Unicode scalar values"
    return None


@private
@typechecked
def match_slot(
    slot: astx.AnnotationSlot,
    arg: astx.DataType,
    label: str | None,
    context: SemanticContext,
) -> astx.DataType | None:
    """
    title: Check an individual type, compile-time value, or named field.
    parameters:
      slot: Declared slot and its constraints.
      arg: Argument supplied at this position.
      label: Optional field name at this position.
      context: Current semantic analysis.
    returns: Normalized argument on success.
    """
    if (
        slot.kind == "Field"
        and label is not None
        and (error := static_text_error(label))
    ):
        context.diagnostics.add(error, node=arg)
        return None
    if isinstance(arg, SymbolicEntry):
        if slot.cardinality == "required" or slot.kind != arg.slot.kind:
            context.diagnostics.add(
                "incompatible pack forwarding in base arguments "
                f"for '{slot.name}'",
                node=arg,
            )
            return None
        if arg.slot.value_type is not None:
            forwarded = ForwardedInteger(arg.name, bound=arg.slot.value_type)
            forwarded.loc = arg.loc
            return match_slot(slot, forwarded, label, context)
    if (
        slot.kind == "..."
        and isinstance(arg, astx.AnnotationEllipsis)
        and label is None
    ):
        return arg
    if isinstance(arg, ForwardedInteger):
        source = integer_bounds(arg.bound)
        dest = integer_bounds(slot.value_type) if slot.value_type else None
        if (
            slot.kind == "Value"
            and label is None
            and source
            and dest
            and dest[0] <= source[0]
            and source[1] <= dest[1]
        ):
            return arg
    elif (
        slot.kind == "Value"
        and label is None
        and isinstance(arg, astx.Literal)
        and type(arg.value) is int
    ):
        if slot.value_type is not None:
            bounds = integer_bounds(slot.value_type)
            if bounds is not None and bounds[0] <= arg.value <= bounds[1]:
                factory = INTEGER_LITERALS.get(type(slot.value_type))
                if factory is not None:
                    return factory(arg.value, loc=arg.loc)
    elif (
        (slot.kind == "Field" and label is not None)
        or (slot.kind == "Any" and label is None)
    ) and not isinstance(
        arg, (astx.AnnotationGroup, astx.Literal, astx.AnnotationEllipsis)
    ):
        actual = normalize_nullable_shorthand(arg)
        if slot.bound is not None:
            if isinstance(
                actual,
                (
                    astx.UniversalTypeBound,
                    astx.InferredType,
                    astx.IterationConstraint,
                ),
            ):
                context.diagnostics.add(
                    f"'{slot.name}' requires a concrete type argument",
                    node=arg,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return None
            domain = (
                actual.bound
                if isinstance(actual, astx.TemplateTypeVar)
                else actual
            )
            choices = (
                domain.members
                if isinstance(actual, astx.TemplateTypeVar)
                and isinstance(domain, astx.UnionType)
                else (domain,)
            )
            if not all(
                check_type_bound(slot.bound, choice) for choice in choices
            ):
                context.diagnostics.add(
                    f"argument '{display_type_name(domain)}' does not satisfy "
                    f"bound '{display_type_name(slot.bound)}' "
                    f"for '{slot.name}'",
                    node=arg,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    related=(
                        DiagnosticRelatedInformation(
                            "bound declared here",
                            source=source_location_from_loc(
                                slot.bound_loc or slot.loc
                            ),
                        ),
                    ),
                )
                return None
        return actual
    detail = ""
    if isinstance(arg, astx.AnnotationGroup) and arg.entry_kind is not None:
        detail = ", bare pack forwarding requires a group"
    if slot.kind == "Any" and isinstance(arg, astx.Literal):
        detail = ", argument must be a type"
    if slot.value_type is not None:
        detail = f" in the range of {display_type_name(slot.value_type)}"
    context.diagnostics.add(
        f"expected {slot.kind} annotation argument for "
        f"'{slot.name or slot.kind}'{detail}",
        node=arg,
        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        related=(
            DiagnosticRelatedInformation(
                "slot declared here",
                source=source_location_from_loc(slot.bound_loc or slot.loc),
            ),
        ),
    )
    return None


@private
@typechecked
def resolve_annotation(
    use: astx.AnnotationApply,
    context: SemanticContext,
    *,
    site: AnnotationSite,
    target: Key | None = None,
) -> astx.DataType | None:
    """
    title: Select the nominal class and bind its concrete argument list.
    parameters:
      use: Located use of the class annotation.
      context: State of the current semantic analysis.
      site: Position in which the resolved type is used.
      target: Nominal binding already selected by expression lookup.
    returns: Concrete class type on success.
    """
    resolver = context.annotations
    module = context.current_module_key
    assert resolver is not None and module is not None
    key = target or resolver.lookup(module, use.target.parts)
    builtin = resolver.builtins.get(key)
    if builtin is not None and builtin.family == "dataframe":
        context.diagnostics.add(
            "use bare dataframe and specify column types with "
            "dataframe(schema={...})",
            node=use,
        )
        return None
    if key not in resolver.contracts_for_class:
        context.diagnostics.add(
            f"'{'.'.join(use.target.parts)}' requires a class with an "
            f"annotation contract in this {site.value} annotation",
            node=use.target,
            related=resolver.related(key),
        )
        return None
    bound = bind_annotation(key, use, context)
    if bound is None:
        return None
    builtin = resolver.builtins.get(key)
    if builtin is None and any(
        contains_template_variables(arg) for arg in use.arguments
    ):
        return use
    if builtin is None:
        return resolver.specialize(key, bound, use)
    return native_collection_type(builtin, bound, use, context, site)


@private
@typechecked
def native_collection_type(
    builtin: BuiltinClassBinding,
    bound: BoundAnnotation,
    use: astx.AnnotationApply,
    context: SemanticContext,
    site: AnnotationSite,
) -> astx.DataType | None:
    """
    title: Select native storage for a bound class or inherited base.
    parameters:
      builtin: Registered representation provider.
      bound: Arguments checked against the declaration's contract.
      use: Located annotation application.
      context: Semantic state for diagnostics.
      site: Position where the annotation is used.
    returns: Canonical storage type, or None after an invalid key.
    """
    normalized: astx.DataType
    element = bound.arguments[0][1]
    if builtin.family == "tensor":
        dims = bound.arguments[1][1]
        if (
            isinstance(dims, astx.AnnotationEllipsis)
            and site is not AnnotationSite.PARAMETER
        ):
            context.diagnostics.add(
                "Runtime-layout tensor types using '...' are only "
                "supported in function parameter annotations.",
                node=dims,
            )
            return None
        dimensions = (
            dims.arguments if isinstance(dims, astx.AnnotationGroup) else ()
        )
        try:
            normalized = checked_tensor_type(
                element,
                tuple(cast(astx.LiteralInt64, dim).value for dim in dimensions)
                if dimensions
                else None,
            )
        except TensorAnnotationError as error:
            context.diagnostics.add(
                str(error), node=use.arguments[error.position]
            )
            return None
    elif builtin.family == "list":
        normalized = astx.ListType([element])
    elif supports_set_key(element):
        normalized = astx.RuntimeSetType(element)
    else:
        context.diagnostics.add(
            "set keys must be integers, Booleans or strings",
            node=use.arguments[0],
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return None
    normalized.loc = use.loc
    return normalized


@private
@typechecked
def identity(value: object, *, descriptor: bool = False) -> object:
    """
    title: Encode concrete type structure without aliases or coordinates.
    parameters:
      value: Source node or nested component.
      descriptor: Require a concrete, inspectable type at every level.
    returns: Canonical structure used to derive a specialization name.
    """
    if (
        descriptor
        and isinstance(value, astx.DataType)
        and not isinstance(
            value,
            (
                astx.Integer,
                astx.Floating,
                astx.Boolean,
                astx.String,
                astx.NoneType,
                astx.Date,
                astx.Time,
                astx.Timestamp,
                astx.DateTime,
                astx.Bytes,
                astx.NullableType,
                astx.ColumnType,
                astx.UnionType,
                astx.ListType,
                astx.RuntimeSetType,
                astx.SequenceType,
                astx.RangeType,
                astx.SeriesType,
                astx.TensorType,
                astx.DataFrameType,
                astx.ClassType,
                astx.StructType,
                astx.TypeDescriptorType,
                astx.SchemaMapType,
                astx.CallableType,
            ),
        )
    ):
        raise ValueError(f"unsupported descriptor kind {type(value).__name__}")
    if isinstance(value, astx.Literal):
        return ["value", type(value.type_).__name__, value.value]
    if isinstance(value, CapturedPack):
        return ["captured-pack", value.entry_kind, identity(value.capture)]
    if isinstance(value, CapturedParams):
        return [
            "params",
            value.slots,
            value.supplied,
            value.positional,
            [identity(t) for t in value.arguments],
        ]
    if isinstance(value, astx.AnnotationGroup):
        return [
            "group",
            value.entry_kind,
            value.labels,
            [identity(arg, descriptor=descriptor) for arg in value.arguments],
        ]
    if isinstance(value, astx.ClassType):
        return ["class", value.module_key, value.resolved_name or value.name]
    if isinstance(value, astx.StructType):
        return ["struct", value.module_key, value.resolved_name or value.name]
    if isinstance(value, astx.UnionType):
        return [
            "union",
            sorted(
                json.dumps(identity(arg, descriptor=descriptor))
                for arg in value.members
            ),
        ]
    if isinstance(value, astx.DataFrameColumn):
        return [
            value.name,
            identity(value.type_, descriptor=descriptor),
            value.nullable,
        ]
    if isinstance(value, astx.DataType):
        return [
            type(value).__name__,
            {
                name: identity(item, descriptor=descriptor)
                for name, item in vars(value).items()
                if name
                not in {
                    "parent",
                    "loc",
                    "semantic",
                    "name",
                    "ref",
                    "comment",
                    "type_",
                    "kind",
                    "alias_name",
                    "label_locs",
                    "end_loc",
                    "constructor",
                }
            },
        ]
    if isinstance(value, (tuple, list)):
        return [identity(item, descriptor=descriptor) for item in value]
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    raise TypeError(f"unsupported annotation component {type(value).__name__}")


@private
@typechecked
def describe_type(
    type_: astx.DataType, site: astx.AST, context: SemanticContext
) -> TypeDescriptor:
    """
    title: Identify the concrete type independently of spelling and location.
    parameters:
      type_: Resolved type selected in the declaring lexical environment.
      site: Expression requesting its metadata.
      context: Current analysis and diagnostics.
    returns: Canonical descriptor used by type and schema values.
    """
    type_ = normalize_nullable_shorthand(type_)
    try:
        key = identity(type_, descriptor=True)
    except (TypeError, ValueError) as error:
        context.diagnostics.add(
            str(error), node=site, code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
        )
        return TypeDescriptor("invalid", False)
    return TypeDescriptor(
        json.dumps(key, sort_keys=True, separators=(",", ":")),
        isinstance(type_, (astx.NullableType, astx.NoneType))
        or (
            isinstance(type_, astx.UnionType)
            and any(isinstance(t, astx.NoneType) for t in type_.members)
        ),
    )


@private
@typechecked
def parameter_leaves(
    slots: tuple[astx.AnnotationSlot, ...],
) -> Iterator[astx.AnnotationSlot]:
    """
    title: Enumerate bindings across nested groups in declaration order.
    parameters:
      slots: Entries in the current group.
    returns: The leaves of the parameter pattern.
    """
    for slot in slots:
        if slot.children:
            yield from parameter_leaves(slot.children)
        else:
            yield slot


@private
@typechecked
@dataclass
class AnnotationResolver:
    """
    title: Own the annotation namespace and concrete classes for
      one compilation.
    attributes:
      context: State of the current semantic analysis.
      classes: Nominal class declarations keyed by their owning module.
      contracts_for_class: Parameters local to each class declaration
        scope.
      aliases: Local import spellings mapped to declaration identities.
      namespaces: Module aliases mapped to resolved module keys.
      generated: Completed concrete class declarations.
      origins: Source class for each concrete class.
      record_fields: Labels explicitly expanded in each concrete
        record layout.
      applications: Concrete arguments indexed by nominal class identity.
      pending: Classes generated during function specialization.
      completed: Checked layouts awaiting insertion into their module.
      prepared: Whether initial module preparation has finished.
      active: Classes currently undergoing specialization.
      declarations: Located declarations used for related diagnostics.
      type_aliases: Type aliases indexed by module and name.
      resolving_aliases: Alias identities active during target resolution.
      builtins: Native collection providers keyed by canonical class
        identity.
      handles: Registered package class interfaces.
      handle_classes: Validated wrappers keyed by scalar specialization.
      native_operations: Adapter plans keyed by generated call identity.
      selectors: Distinct argument kinds indexed at a shared position.
      conditional_slots: Names absent from at least one alternative.
      derived_classes: Plain classes with resolved generic or imported
        bases.
      callable_scopes: Class bindings by prepared method contract
        identity.
    """

    context: SemanticContext
    declarations: dict[Key, astx.AST] = field(default_factory=dict)
    type_aliases: dict[Key, astx.TypeAliasDecl] = field(default_factory=dict)
    resolving_aliases: set[Key] = field(default_factory=set)
    native_operations: dict[int, NativeHandleOperation] = field(
        default_factory=dict
    )
    handles: dict[Key, NativeHandleClassBinding] = field(default_factory=dict)
    handle_classes: dict[Key, dict[tuple[str, ...], astx.ClassDefStmt]] = (
        field(default_factory=dict)
    )
    builtins: dict[Key, BuiltinClassBinding] = field(default_factory=dict)
    classes: dict[Key, astx.ClassDefStmt] = field(default_factory=dict)
    derived_classes: dict[Key, astx.ClassDefStmt] = field(default_factory=dict)
    selectors: dict[int, tuple[int, dict[str, int]]] = field(
        default_factory=dict
    )
    conditional_slots: dict[int, set[str]] = field(default_factory=dict)
    contracts_for_class: dict[Key, astx.AnnotationContractDecl] = field(
        default_factory=dict
    )
    aliases: dict[Key, Key] = field(default_factory=dict)
    namespaces: dict[Key, str] = field(default_factory=dict)
    generated: dict[Key, astx.ClassDefStmt] = field(default_factory=dict)
    applications: dict[Key, BoundAnnotation] = field(default_factory=dict)
    pending: list[Key] = field(default_factory=list)
    prepared: bool = False
    completed: list[Key] = field(default_factory=list)
    origins: dict[Key, Key] = field(default_factory=dict)
    record_fields: dict[Key, frozenset[str]] = field(default_factory=dict)
    active: dict[Key, Key] = field(default_factory=dict)

    callable_scopes: dict[int, dict[str, astx.DataType]] = field(
        default_factory=dict
    )

    def related(self, key: Key) -> tuple[DiagnosticRelatedInformation, ...]:
        """
        title: Identify the original declaration when a binding is invalid.
        parameters:
          key: Module and declaration name.
        returns: Location of the declaration, when available.
        """
        node = self.declarations.get(key)
        if node is None:
            return ()
        return (DiagnosticRelatedInformation("declared here", node, key[0]),)

    def lookup(self, module: str, parts: tuple[str, ...]) -> Key:
        """
        title: Resolve direct, renamed and module-qualified references.
        parameters:
          module: Canonical module key for name lookup.
          parts: Ordered path segments from the source.
        returns: Canonical module and declaration name.
        """
        if len(parts) > 1:
            module = self.namespaces.get((module, ".".join(parts[:-1])), "")
        local = (module, parts[-1])
        return self.aliases.get(local, local)

    def base_key(self, module: str, base: astx.ClassType) -> Key:
        """
        title: Resolve a base in its declaring module.
        parameters:
          module: Module containing the derived class.
          base: Base class reference.
        returns: Canonical class key.
        """
        if base.module_key is not None:
            return base.module_key, base.resolved_name or base.name
        return self.lookup(module, tuple(base.name.split(".")))

    def register_type_defs(self, bindings: VisibleBindings) -> set[str]:
        """
        title: Compute effective class contracts in dependency order.
        parameters:
          bindings: Module bindings that expose unspecialized classes.
        returns: Modules that contain classes with effective contracts.
        """
        children: dict[Key, list[Key]] = defaultdict(list)
        candidates: dict[Key, None] = {}
        for key, cls in self.classes.items():
            if cls.annotation_contract is not None:
                if not isinstance(
                    cls.annotation_contract, astx.AnnotationContractDecl
                ):
                    self.context.diagnostics.add(
                        "class parameters must be declared locally",
                        node=cls,
                        module_key=key[0],
                    )
                    continue
                candidates[key] = None
                validate_contract(cls.annotation_contract, self.context)
            for base in cls.bases.nodes:
                children[self.base_key(key[0], base)].append(key)

        # Leave ordinary classes and their inheritance diagnostics to the
        # existing nominal analysis. Only contract users need elaboration.
        self.context.diagnostics.raise_if_errors()
        pending = [*candidates, *self.builtins]
        while pending:
            for child in children.get(pending.pop(), ()):
                if child not in candidates:
                    candidates[child] = None
                    pending.append(child)

        order: TopologicalSorter[Key] = TopologicalSorter()
        for key in candidates:
            deps = [
                self.base_key(key[0], base)
                for base in self.classes[key].bases.nodes
            ]
            order.add(key, *(dep for dep in deps if dep in candidates))
        try:
            for key in order.static_order():
                self.register_class_type_def(key, bindings)
        except CycleError as error:
            cycle = cast(list[Key], error.args[1])
            key = cycle[0]
            cls = self.classes[key]
            self.context.diagnostics.add(
                "cyclic class type definition or inheritance: "
                + " -> ".join(name for _, name in cycle),
                node=cls.annotation_contract or cls,
                module_key=key[0],
            )
        return {module for module, _ in self.contracts_for_class}

    def register_class_type_def(
        self, key: Key, bindings: VisibleBindings
    ) -> None:
        """
        title: Register local parameters and require explicit base arguments.
        parameters:
          key: Class being checked.
          bindings: Module-visible type definition metadata.
        """
        cls = self.classes[key]
        local = cls.annotation_contract
        for base in cls.bases.nodes:
            base_key = self.base_key(key[0], base)
            inherited = self.contracts_for_class.get(base_key)
            if isinstance(base, astx.SpecializedBase):
                continue
            if inherited is None:
                continue
            self.context.diagnostics.add(
                f"generic base '{base.name}' requires explicit arguments",
                node=base,
                module_key=key[0],
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                related=self.related(base_key),
            )
            return
        if local is not None:
            names = {
                slot.name
                for pattern in local.alternatives
                for slot in parameter_leaves(pattern.slots)
            }
            for base in cls.bases:
                if base.name.split(".")[0] in names:
                    self.context.diagnostics.add(
                        f"class binder shadows base '{base.name}'",
                        node=base,
                        module_key=key[0],
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
            kinds = {
                s.name: str(s.kind)
                for pattern in local.alternatives
                for s in parameter_leaves(pattern.slots)
                if s.name and s.cardinality != "required"
            }
            for attribute in cls.attributes:
                spread = attribute.type_
                if isinstance(spread, astx.AnnotationSpread) and (
                    not spread.named or kinds.get(spread.name) != "Field"
                ):
                    self.context.diagnostics.add(
                        "class field expansion requires a named schema pack",
                        node=spread,
                        module_key=key[0],
                    )
            for method in cls.methods:
                with self.context.in_module(key[0]):
                    validate_pack_parameters(
                        method.prototype, kinds, self.context
                    )
                for param in astx.get_template_params(method.prototype):
                    if param.name in names:
                        self.context.diagnostics.add(
                            "method parameter shadows class binder "
                            f"'{param.name}'",
                            module_key=key[0],
                            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                            source=source_location_from_loc(param.loc),
                            node=method,
                        )
            conditional = self.conditional_slots.get(id(local))
            if conditional:
                self.check_conditional_members(cls, conditional)
            self.contracts_for_class[key] = local
            bindings.bind(
                cls.name,
                SemanticBinding(
                    "annotation_class",
                    key[0],
                    qualified_class_name(*key),
                    type_def=local,
                    annotation_class_key=key,
                ),
                node=cls,
                module_key=key[0],
            )

    def check_conditional_members(
        self, cls: astx.ClassDefStmt, conditional: set[str]
    ) -> None:
        """
        title: Require each referenced slot to exist in every alternative.
        parameters:
          cls: Class whose member annotations use the contract.
          conditional: Slot names unavailable in some alternatives.
        """
        pending: list[object] = [cls.attributes, cls.methods, cls.bases]
        seen: set[int] = set()
        while pending:
            value = pending.pop()
            if id(value) in seen:
                continue
            seen.add(id(value))
            name = None
            if (
                isinstance(value, astx.AnnotationName)
                and not value.module_only
                and len(value.parts) == 1
            ):
                name = value.parts[0]
            elif isinstance(
                value,
                (astx.AnnotationSpread, astx.TemplateValueRef),
            ) or (isinstance(value, astx.PackExpansion) and value.template):
                name = value.name
            if isinstance(value, astx.AST) and name in conditional:
                self.context.diagnostics.add(
                    f"slot '{name}' is not bound on every alternative",
                    node=value,
                )
            elif isinstance(value, astx.AST):
                pending.extend(
                    child
                    for name, child in vars(value).items()
                    if name not in {"parent", "semantic"}
                )
            elif isinstance(value, (list, tuple)):
                pending.extend(value)
            elif isinstance(value, astx.TemplateParam):
                pending.append(value.bound)
            elif isinstance(value, astx.DataFrameColumn):
                pending.append(value.type_)

    def prepare_handle(
        self,
        key: Key,
        handle: NativeHandleClassBinding,
        symbols: dict[str, tuple[str, ...]],
    ) -> None:
        """
        title: Validate declared specializations in their owning scope.
        parameters:
          key: Declaring module and class name.
          handle: Package-owned interface binding.
          symbols: ABI signatures already claimed in this compilation.
        """
        cls = handle.declaration
        contract = self.contracts_for_class.get(key)
        prepared = self.handle_classes.setdefault(key, {})
        for spec in handle.specializations:
            slots: dict[str, astx.DataType] = {}
            if any(arg not in SCALARS for arg in spec.arguments):
                self.context.diagnostics.add(
                    "unsupported native class type argument", node=cls
                )
                continue
            if contract is not None:
                use = astx.AnnotationApply(
                    astx.AnnotationName((key[1],), loc=cls.loc),
                    tuple(SCALARS[s]() for s in spec.arguments),
                    loc=cls.loc,
                )
                bound = bind_annotation(key, use, self.context)
                if bound is None:
                    continue
                slots = {
                    name: t for name, t in bound.arguments if name is not None
                }
            elif spec.arguments:
                self.context.diagnostics.add(
                    "plain native classes require empty arguments", node=cls
                )
                continue
            tree = AnnotationTree(self, key[0], slots)
            methods = tuple(
                cast(
                    astx.FunctionPrototype, tree.rewrite(copy.deepcopy(proto))
                )
                for proto in cls.methods
            )
            wrapper = materialize_handle(
                handle,
                spec,
                methods,
                symbols,
                self.native_operations,
                self.context,
            )
            prepared[spec.arguments] = wrapper
            if contract is None:
                self.generated[key] = wrapper

    def record_destination(
        self, result: astx.VariableDeclaration | astx.InlineVariableDeclaration
    ) -> None:
        """
        title: Remember the nominal destination for a contextual constructor.
        parameters:
          result: Local declaration after type substitution.
        """
        if isinstance(result.type_, astx.ClassType):
            concrete = result.type_
            origin = self.origins.get(
                (concrete.module_key or "", concrete.name)
            )
            if origin and isinstance(
                result.value,
                (astx.FunctionCall, astx.ClassConstruct, astx.MethodCall),
            ):
                self.context.annotation_constructors[id(result.value)] = (
                    qualified_class_name(*origin),
                    concrete,
                )

    def check_base_mappings(self) -> None:
        """
        title: Check explicit domains in declaration scope even if unused.
        """
        for key, original in self.contracts_for_class.items():
            if not any(
                s.bound is not None
                and not isinstance(s.bound, astx.UniversalTypeBound)
                for a in original.alternatives
                for s in parameter_leaves(a.slots)
            ):
                continue
            tree = AnnotationTree(self, key[0])
            with self.context.in_module(key[0]):
                updated = copy.copy(original)
                updated.alternatives = tuple(
                    astx.AnnotationPattern(
                        tuple(
                            tree.resolve_bound(slot) for slot in pattern.slots
                        )
                    )
                    for pattern in original.alternatives
                )
            if id(original) in self.selectors:
                self.selectors[id(updated)] = self.selectors[id(original)]
            self.contracts_for_class[key] = updated
        self.context.diagnostics.raise_if_errors()
        for key, contract in self.contracts_for_class.items():
            cls = self.classes.get(key)
            if cls is None or not any(
                isinstance(base, astx.SpecializedBase) for base in cls.bases
            ):
                continue
            for pattern in contract.alternatives:
                symbolic: dict[str, astx.DataType] = {}
                for slot in parameter_leaves(pattern.slots):
                    if slot.name is None:
                        continue
                    if slot.cardinality != "required":
                        group = astx.AnnotationGroup(
                            (SymbolicEntry(slot),),
                            (
                                f"${slot.name}"
                                if slot.kind == "Field"
                                else None,
                            ),
                            loc=slot.loc,
                        )
                        group.entry_kind = slot.kind
                        symbolic[slot.name] = group
                    elif slot.value_type is not None:
                        symbolic[slot.name] = ForwardedInteger(
                            slot.name, bound=slot.value_type
                        )
                    elif isinstance(
                        slot.bound, (astx.UniversalTypeBound, astx.UnionType)
                    ):
                        symbolic[slot.name] = astx.TemplateTypeVar(
                            slot.name, bound=slot.bound
                        )
                    else:
                        symbolic[slot.name] = (
                            slot.bound
                            or astx.TemplateTypeVar(
                                slot.name, bound=astx.UniversalTypeBound()
                            )
                        )
                tree = AnnotationTree(self, key[0], symbolic)
                with self.context.in_module(key[0]):
                    for base in cls.bases:
                        if not isinstance(base, astx.SpecializedBase):
                            continue
                        base_key = self.base_key(key[0], base)
                        if base_key not in self.contracts_for_class:
                            self.context.diagnostics.add(
                                f"'{base.name}' requires a generic base",
                                node=base,
                            )
                            continue
                        use = tree.application(base.application)
                        if use is not None:
                            bind_annotation(base_key, use, self.context)

    def concrete_bases(
        self, module: str, cls: astx.ClassDefStmt
    ) -> astx.ClassDefStmt | None:
        """
        title: Share the concrete base list for a plain class across queries.
        parameters:
          module: Module that declares the class.
          cls: Class whose direct bases are needed.
        returns: Source class or its view with resolved bases.
        """
        if not any(
            isinstance(base, astx.SpecializedBase) or "." in base.name
            for base in cls.bases
        ):
            return cls
        key = (module, cls.name)
        if key not in self.derived_classes:
            view = self.prepare_bases(
                copy.deepcopy(cls), AnnotationTree(self, module)
            )
            if view is None:
                return None
            self.derived_classes[key] = view
        return self.derived_classes[key]

    def prepare_bases(
        self,
        declaration: astx.ClassDefStmt,
        tree: AnnotationTree,
    ) -> astx.ClassDefStmt | None:
        """
        title: Resolve direct bases in the derived declaration's environment.
        parameters:
          declaration: Private copy of the derived class.
          tree: Derived type and value bindings.
        returns: Declaration with concrete bases after successful binding.
        """
        nominal_bases: list[astx.ClassType] = []
        native_base = False
        for base in declaration.bases:
            base_key = self.base_key(tree.module, base)
            type_def = self.contracts_for_class.get(base_key)
            if type_def is None:
                if isinstance(base, astx.SpecializedBase):
                    self.context.diagnostics.add(
                        f"'{base.name}' requires a generic base declaration",
                        node=base,
                    )
                    return None
                nominal_bases.append(
                    astx.ClassType(base_key[1], module_key=base_key[0])
                    if "." in base.name
                    else base
                )
                continue
            assert isinstance(base, astx.SpecializedBase)
            use = tree.application(base.application)
            if use is None:
                return None
            base_bound = bind_annotation(base_key, use, self.context)
            if base_bound is None:
                return None
            provider = self.builtins.get(base_key)
            if provider is not None:
                if provider.family in {"tensor", "dataframe"}:
                    self.context.diagnostics.add(
                        f"unsupported native base {provider.family}",
                        node=base,
                    )
                    return None
                storage = native_collection_type(
                    provider,
                    base_bound,
                    use,
                    self.context,
                    AnnotationSite.FIELD,
                )
                if storage is None:
                    return None
                if native_base or (
                    isinstance(storage, astx.ListType)
                    and not list_supports_owned_element(
                        list_element_type(storage)
                    )
                ):
                    self.context.diagnostics.add(
                        "native collection base must be unique "
                        "and have an owned element type",
                        node=base,
                    )
                    return None
                declaration.attributes.nodes.insert(
                    0,
                    CollectionBaseField(storage, provider, base.loc),
                )
                native_base = True
                continue
            concrete_base = self.specialize(base_key, base_bound, use)
            if concrete_base is None:
                return None
            concrete_base.loc = base.loc
            nominal_bases.append(concrete_base)
        declaration.bases.nodes = nominal_bases
        return declaration

    def specialize(
        self,
        key: Key,
        bound: BoundAnnotation,
        use: astx.AnnotationApply,
    ) -> astx.ClassType | None:
        """
        title: Materialize one independently checked nominal class layout.
        parameters:
          key: Module and declaration name.
          bound: Resolved arguments for this class application.
          use: Located use of the class annotation.
        returns: Concrete nominal reference, or None after a diagnostic.
        """
        arguments = [identity(t) for _, t in bound.arguments]
        encoded = json.dumps(
            [bound.alternative_index, arguments]
            if len(self.contracts_for_class[key].alternatives) > 1
            else arguments,
            sort_keys=True,
            separators=(",", ":"),
        )
        name = key[1] + "$" + hashlib.sha256(encoded.encode()).hexdigest()
        concrete = (key[0], name)
        if concrete not in self.generated and key in self.handle_classes:
            arguments = tuple(
                SCALAR_NAMES.get(type(t), "") for _, t in bound.arguments
            )
            wrapper = self.handle_classes[key].get(arguments)
            if wrapper is None:
                self.context.diagnostics.add(
                    f"no native class specialization for '{key[1]}' "
                    "and these arguments",
                    node=use,
                    related=self.related(key),
                )
                return None
            wrapper.name = name
            self.origins[concrete] = key
            info = SemanticInfo()
            info.facts = info.facts.with_fact(BOUND_ANNOTATION, bound)
            setattr(wrapper, "semantic", info)
            self.generated[concrete] = wrapper
        if concrete not in self.generated and self.active.get(key) != concrete:
            if key in self.active:
                self.context.diagnostics.add(
                    "recursive annotation specialization", node=use
                )
                return None
            checkpoint = self.context.diagnostics.checkpoint()
            self.active[key] = concrete
            self.origins[concrete] = key
            try:
                declaration = copy.deepcopy(self.classes[key])
                declaration.name = name
                declaration.annotation_contract = None
                with self.context.in_module(key[0]):
                    tree = AnnotationTree(
                        self,
                        key[0],
                        {
                            label: value
                            for label, value in bound.arguments
                            if label is not None
                        },
                    )
                    fields = tree.expand_fields(declaration)
                    if self.prepare_bases(declaration, tree) is None:
                        return None
                    prepared = cast(
                        astx.ClassDefStmt, tree.rewrite(declaration)
                    )
                if self.context.diagnostics.has_errors_since(checkpoint):
                    return None
                info = SemanticInfo()
                info.facts = info.facts.with_fact(BOUND_ANNOTATION, bound)
                setattr(prepared, "semantic", info)
                self.generated[concrete] = prepared
                if fields is not None:
                    self.record_fields[concrete] = fields
            finally:
                del self.active[key]
                if concrete not in self.generated:
                    del self.origins[concrete]
        if concrete in self.generated and concrete not in self.applications:
            self.applications[concrete] = bound
            if self.prepared:
                self.pending.append(concrete)
        return astx.ClassType(
            name,
            module_key=key[0],
            qualified_name=qualified_class_name(*concrete),
        )


@private
@typechecked
@dataclass
class AnnotationTree:
    """
    title: Prepare a copy-on-write view of affected declarations.
    attributes:
      resolver: Annotation names and specializations for this compilation.
      module: Canonical module key for name lookup.
      slots: Named type slots in declaration order.
      packs: Concrete parameters available for forwarding in this method.
      keyword_fields: Indexed operands for static keyword pack lookups.
      receiver: Concrete class supplying declared field types.
      field_queries: Active dependencies while resolving field annotations.
      loop_labels: Literal names bound by an unrolled schema iteration.
    """

    resolver: AnnotationResolver
    module: str
    slots: dict[str, astx.DataType] = field(default_factory=dict)

    packs: dict[str, tuple[str, tuple[astx.Argument, ...]]] = field(
        default_factory=dict
    )

    keyword_fields: dict[str, dict[str, astx.Argument]] = field(
        default_factory=dict
    )

    loop_labels: dict[str, astx.LiteralString] = field(default_factory=dict)
    receiver: astx.ClassDefStmt | None = None
    field_queries: frozenset[tuple[str, str, str]] = frozenset()

    def field_type(self, query: astx.FieldTypeQuery) -> astx.DataType:
        """
        title: Resolve a field annotation through the specialized receiver.
        parameters:
          query: Located field name in a dependent annotation.
        returns: Concrete declared field type or a diagnosed recovery type.
        """
        if self.receiver is None:
            self.resolver.context.diagnostics.add(
                "a field-type query requires an instance receiver",
                node=query,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            return FailedInferenceType()
        pending = [(self.module, self.receiver)]
        seen: set[Key] = set()
        while pending:
            module, cls = pending.pop()
            if (module, cls.name) in seen:
                continue
            seen.add((module, cls.name))
            for member in cls.attributes:
                if member.name != query.field_name:
                    continue
                return self.declared_field_type(module, cls, member, query)
            view = self.resolver.concrete_bases(module, cls)
            if view is None:
                return FailedInferenceType()
            for base in reversed(list(view.bases)):
                key_ = self.resolver.base_key(module, base)
                parent = self.resolver.generated.get(
                    key_
                ) or self.resolver.classes.get(key_)
                if parent is not None:
                    pending.append((key_[0], parent))
        self.resolver.context.diagnostics.add(
            f"unknown receiver field '{query.field_name}'",
            node=query,
            code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
        )
        return FailedInferenceType()

    def declared_field_type(
        self,
        module: str,
        cls: astx.ClassDefStmt,
        member: astx.VariableDeclaration,
        query: astx.FieldTypeQuery,
    ) -> astx.DataType:
        """
        title: Resolve a selected instance field in its declaring class.
        parameters:
          module: Declaring module of the field.
          cls: Class that owns the field.
          member: Field declaration after specializing its bases.
          query: Source query requesting the field type.
        returns: Concrete storage type or a diagnosed recovery type.
        """
        key = (module, cls.name, member.name)
        if key in self.field_queries:
            self.resolver.context.diagnostics.add(
                f"cyclic field-type query for '{member.name}'",
                node=query,
            )
            return FailedInferenceType()
        if getattr(
            member, "is_static", member.scope is astx.ScopeKind.global_
        ):
            self.resolver.context.diagnostics.add(
                f"static field '{member.name}' requires class access",
                node=query,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            return FailedInferenceType()
        if (
            cls is not self.receiver
            and member.visibility is astx.VisibilityKind.private
        ):
            self.resolver.context.diagnostics.add(
                f"private field '{member.name}' is inaccessible",
                node=query,
            )
            return FailedInferenceType()
        if isinstance(member.type_, astx.InferredType):
            from irx.analysis.analyzer import SemanticAnalyzer  # noqa: PLC0415
            from irx.analysis.inference import resolve_initializer_type  # noqa: PLC0415

            if not isinstance(member.value, astx.Literal):
                self.resolver.context.diagnostics.add(
                    "field inference requires a literal initializer",
                    node=member,
                )
                return FailedInferenceType()
            with self.resolver.context.in_module(module):
                analyzer = SemanticAnalyzer(context=self.resolver.context)
                inferred = resolve_initializer_type(
                    analyzer, copy.deepcopy(member)
                )
            return inferred or FailedInferenceType()
        scope = replace(
            self,
            receiver=cls,
            module=module,
            field_queries=self.field_queries | {key},
        )
        return cast(
            astx.DataType,
            scope.rewrite(member.type_, site=AnnotationSite.FIELD),
        )

    def expand_fields(
        self, declaration: astx.ClassDefStmt
    ) -> frozenset[str] | None:
        """
        title: Materialize declared named spreads as ordinary owned fields.
        parameters:
          declaration: Private copy of the class being specialized.
        returns: Expanded label set, or None for a class without a field
          spread.
        """
        labels: set[str] | None = None
        fields: list[astx.VariableDeclaration] = []
        for member in declaration.attributes:
            spread = member.type_
            if not isinstance(spread, astx.AnnotationSpread):
                fields.append(member)
                continue
            if labels is None:
                labels = set()
            group = self.slots.get(spread.name)
            if (
                not isinstance(group, astx.AnnotationGroup)
                or group.entry_kind != "Field"
            ):
                self.resolver.context.diagnostics.add(
                    "class field expansion requires a named schema pack",
                    node=spread,
                )
                continue
            for label, entry in zip(
                group.labels, group.arguments, strict=True
            ):
                assert label is not None
                labels.add(label)
                fields.append(
                    astx.VariableDeclaration(
                        label,
                        entry,
                        mutability=member.mutability,
                        visibility=member.visibility,
                        loc=spread.loc,
                    )
                )
        declaration.attributes.nodes = fields
        return frozenset(labels) if labels is not None else None

    def mapped_fields(self, value: astx.AnnotationApply) -> astx.DataType:
        """
        title: Apply one unary nominal template to each type in a named pack.
        parameters:
          value: Located MapTypes application.
        returns: Ordered group of concrete field types or a recovery type.
        """
        context = self.resolver.context
        if value.labels == (None, None):
            fields, template = value.arguments
            group = self.argument(fields)
            parts = (
                template.parts
                if isinstance(template, astx.AnnotationName)
                else (
                    (template.name,)
                    if isinstance(template, astx.ClassType)
                    else ()
                )
            )
            key = self.resolver.lookup(self.module, parts) if parts else None
            if isinstance(template, astx.ClassType) and template.module_key:
                key = template.module_key, template.name
            elif len(parts) == 1 and parts[0] in self.slots:
                key = None
            contract = (
                self.resolver.contracts_for_class.get(key) if key else None
            )
            if (
                isinstance(group, astx.AnnotationGroup)
                and group.entry_kind == "Field"
                and contract is not None
                and len(contract.alternatives) == 1
                and len(contract.alternatives[0].slots) == 1
            ):
                slot = contract.alternatives[0].slots[0]
                if slot.kind == "Any" and slot.cardinality == "required":
                    result = copy.copy(group)
                    result.arguments = tuple(
                        resolve_annotation(
                            astx.AnnotationApply(
                                astx.AnnotationName(parts, loc=template.loc),
                                (entry,),
                                loc=value.loc,
                            ),
                            context,
                            site=AnnotationSite.FIELD,
                            target=key,
                        )
                        or FailedInferenceType()
                        for entry in group.arguments
                    )
                    return result
        context.diagnostics.add(
            "MapTypes requires a named schema and a unary type template",
            node=value,
        )
        return FailedInferenceType()

    def expand_schema_loop(
        self, loop: astx.ForInLoopStmt, group: astx.AnnotationGroup
    ) -> astx.Block:
        """
        title: Check a separate body for each concrete column label.
        parameters:
          loop: Source iteration in a specialized method.
          group: Named schema in declaration order.
        returns: Scoped statements with each label bound to its static string.
        """
        result = astx.Block(loc=loop.loc)
        if (
            not isinstance(loop.target, astx.Identifier)
            or loop.target.name in self.slots
        ):
            self.resolver.context.diagnostics.add(
                "schema iteration requires a fresh label name",
                node=loop.target,
            )
            return result
        pending: list[object] = [loop.body]
        while pending:
            node = pending.pop()
            if isinstance(node, (astx.BreakStmt, astx.ContinueStmt)):
                self.resolver.context.diagnostics.add(
                    "break and continue cannot target a static schema loop",
                    node=node,
                )
                return result
            if isinstance(
                node,
                (
                    astx.WhileStmt,
                    astx.ForCountLoopStmt,
                    astx.ForRangeLoopStmt,
                    astx.ForInLoopStmt,
                ),
            ):
                continue
            if isinstance(node, astx.AST):
                pending.extend(
                    child
                    for name, child in vars(node).items()
                    if name not in {"semantic", "parent", "irx_owner_module"}
                )
            elif isinstance(node, (tuple, list)):
                pending.extend(node)
        for label in group.labels:
            assert label is not None
            literal = astx.LiteralString(label, loc=loop.target.loc)
            tree = replace(
                self,
                loop_labels=self.loop_labels | {loop.target.name: literal},
            )
            result.nodes.append(
                cast(astx.Block, tree.rewrite(copy.deepcopy(loop.body)))
            )
        return result

    def resolve_bound(self, slot: astx.AnnotationSlot) -> astx.AnnotationSlot:
        """
        title: Resolve each local constraint in declaration scope.
        parameters:
          slot: One source parameter or group.
        returns: Parameter with resolved member constraints.
        """
        if slot.children:
            return replace(
                slot,
                children=tuple(self.resolve_bound(s) for s in slot.children),
            )
        if slot.bound is None:
            return slot
        bound = self.argument(slot.bound)
        members = (
            bound.members if isinstance(bound, astx.UnionType) else (bound,)
        )
        if any(isinstance(t, astx.IterationConstraint) for t in members):
            self.resolver.context.diagnostics.add(
                "structural class bounds are unsupported", node=bound
            )
        if isinstance(bound, astx.UnionType) and (
            not members
            or any(isinstance(t, astx.UniversalTypeBound) for t in members)
        ):
            self.resolver.context.diagnostics.add(
                "union requires concrete members, use 'Type' alone", node=bound
            )
        return replace(slot, bound=bound)

    def prepare_callable(self, method: astx.FunctionDef) -> astx.FunctionDef:
        """
        title: Retain class bindings until invocation.
        parameters:
          method: Callable with a local pattern.
        returns: Declaration with constraints resolved in lexical scope.
        """
        contract = method.prototype.template_contract
        assert contract is not None
        if not self.slots:
            validate_pack_parameters(
                method.prototype, {}, self.resolver.context
            )
        if len(contract.alternatives) != 1 or any(
            slot.name is None
            for slot in parameter_leaves(contract.alternatives[0].slots)
        ):
            self.resolver.context.diagnostics.add(
                "callable requires one named template pattern", node=contract
            )
            return method
        prepared = copy.copy(contract)
        prepared.alternatives = tuple(
            astx.AnnotationPattern(
                tuple(self.resolve_bound(s) for s in pattern.slots)
            )
            for pattern in contract.alternatives
        )
        # The receiver is concrete now. The method's own packs stay symbolic
        # until a call supplies them. Resolve field queries before registering
        # the method's signature, including queries inside nested types.
        fields = {
            id(node): self.field_type(node)
            for node in source_nodes(method)
            if isinstance(node, astx.FieldTypeQuery)
        }
        if fields:
            result = copy.deepcopy(method, fields)
        else:
            result = copy.copy(method)
            result.prototype = copy.copy(method.prototype)
        result.prototype.template_contract = prepared
        params = astx.pattern_parameters(prepared.alternatives[0])
        astx.set_template_params(result, params)
        astx.set_template_params(result.prototype, params)
        if self.slots:
            self.resolver.callable_scopes[id(prepared)] = self.slots
        return result

    def expand_method(self, method: astx.FunctionDef) -> astx.FunctionDef:
        """
        title: Expand the method signature and bind forwarding names within
          its body.
        parameters:
          method: Source method before specialization.
        returns: Method with a concrete signature and forwarding sites.
        """
        result = copy.copy(method)
        result.prototype = self.expand_prototype(method.prototype)
        result.body = cast(astx.Block, self.rewrite(method.body))
        return result

    def expand_prototype(
        self, source: astx.FunctionPrototype
    ) -> astx.FunctionPrototype:
        """
        title: Expand visible parameters and record their operands.
        parameters:
          source: Signature containing starred parameters.
        returns: Concrete signature for checking and lowering.
        """
        args = astx.Arguments()
        packs: dict[str, tuple[str, tuple[astx.Argument, ...]]] = {}
        names = {p.name for p in source.args if p.pack is None}
        if source.receiver_name:
            names.add(source.receiver_name)
        declared: set[str] = set()
        for param in source.args:
            if param.name in declared:
                self.resolver.context.diagnostics.add(
                    f"duplicate parameter '{param.name}'", node=param
                )
            declared.add(param.name)
            if param.pack is None:
                args.append(cast(astx.Argument, self.rewrite(param)))
                continue
            bound = self.slots.get(pack_reference(param.type_) or "")
            if not isinstance(bound, astx.AnnotationGroup) or (
                bound.entry_kind != ("Field" if param.pack == "**" else "Any")
            ):
                self.resolver.context.diagnostics.add(
                    "parameter pack kind does not match its annotation",
                    node=param,
                )
                continue
            expanded = []
            for index, (label, entry) in enumerate(
                zip(bound.labels, bound.arguments, strict=True)
            ):
                name = f"{param.name}${index}"
                if label in names:
                    self.resolver.context.diagnostics.add(
                        f"keyword pack collides with '{label}'", node=param
                    )
                arg = astx.Argument(
                    name, entry, loc=param.loc, mutability=param.mutability
                )
                arg.positional_only = label is None
                arg = cast(astx.Argument, self.rewrite(arg))
                arg.keyword_only = label is not None
                arg.keyword_label = label
                expanded.append(arg)
                args.append(arg)
                names.add(label or name)
            packs[param.name] = param.pack, tuple(expanded)
        self.packs = packs
        self.keyword_fields = {
            name: {
                arg.keyword_label: arg
                for arg in args
                if arg.keyword_label is not None
            }
            for name, (kind, args) in packs.items()
            if kind == "**"
        }
        prototype = copy.copy(source)
        prototype.template_contract = None
        prototype.args = args
        prototype.return_type = cast(
            astx.types.AnyType,
            self.rewrite(prototype.return_type, site=AnnotationSite.RETURN),
        )
        return prototype

    def expand_operands(
        self, operands: Sequence[astx.AST]
    ) -> tuple[astx.AST, ...]:
        """
        title: Forward concrete pack parameters in the call's source order.
        parameters:
          operands: Call operands in source order.
        returns: Concrete call operands in source order.
        """
        result: list[astx.AST] = []
        for operand in operands:
            keyword = isinstance(operand, astx.KeywordArgument)
            value = (
                operand.value
                if isinstance(operand, astx.KeywordArgument)
                else operand
            )
            if not isinstance(value, astx.PackExpansion):
                result.append(cast(astx.DataType, self.rewrite(operand)))
                continue
            pack = None if value.template else self.packs.get(value.name)
            static = self.slots.get(value.name) if value.template else None
            if (
                pack is None
                and not keyword
                and isinstance(static, astx.AnnotationGroup)
                and static.entry_kind == "Value"
            ):
                for item in static.arguments:
                    literal = copy.copy(item)
                    literal.loc = value.loc
                    result.append(literal)
                continue
            if (
                pack is None
                and isinstance(static, astx.AnnotationGroup)
                and (
                    (static.entry_kind == "Field" and keyword)
                    or (static.entry_kind == "Any" and not keyword)
                )
            ):
                for label, entry in zip(
                    static.labels, static.arguments, strict=True
                ):
                    descriptor = StaticMetadata(
                        describe_type(entry, value, self.resolver.context),
                        value.loc,
                    )
                    result.append(
                        astx.KeywordArgument(label, descriptor, loc=value.loc)
                        if label is not None
                        else descriptor
                    )
                continue
            if pack is None or (pack[0] == "**") != keyword:
                self.resolver.context.diagnostics.add(
                    "unknown or incompatible forwarded pack", node=value
                )
                continue
            for param in pack[1]:
                identifier = astx.Identifier(param.name, loc=value.loc)
                result.append(
                    astx.KeywordArgument(
                        param.keyword_label or param.name,
                        identifier,
                        loc=value.loc,
                    )
                    if keyword
                    else identifier
                )
        return tuple(result)

    @dispatch
    def argument(self, value: astx.DataType) -> astx.DataType:
        """
        title: Reject expression nodes supplied in an annotation slot.
        parameters:
          value: Source node or nested component.
        returns: Resolved type or an error recovery type.
        """
        self.resolver.context.diagnostics.add(
            "annotation argument must be a type", node=value
        )
        return FailedInferenceType()

    @copy_type(argument)
    @dispatch
    def argument(self, value: astx.Literal) -> astx.DataType:
        """
        title: Preserve literals for the consuming value constraint.
        parameters:
          value: Located annotation argument.
        returns: Literal to check against the slot kind and width.
        """
        return value

    @copy_type(argument)
    @dispatch
    def argument(self, value: astx.types.AnyType) -> astx.DataType:
        """
        title: Resolve nominal argument identities in the use scope.
        parameters:
          value: Source node or nested component.
        returns: Resolved type or an error recovery type.
        """
        result = self.rewrite(value, argument=True)
        assert isinstance(result, astx.DataType)
        return result

    def project(
        self, group: astx.AnnotationGroup, key: astx.AST
    ) -> astx.DataType:
        """
        title: Project one concrete type from a bound pack in source order.
        parameters:
          group: Bound positional types or named schema.
          key: Static key expression at the projection.
        returns: Selected type or a located diagnostic recovery type.
        """
        name = pack_reference(key) if isinstance(key, astx.DataType) else None
        if isinstance(key, astx.TemplateValueRef):
            name = key.name
        bound = self.slots.get(name, key) if name is not None else key
        if group.entry_kind == "Field":
            if isinstance(bound, (astx.LiteralString, astx.LiteralUTF8String)):
                invalid = static_text_error(bound.value)
                index = group.field_positions.get(bound.value)
                if invalid is None and index is not None:
                    return group.arguments[index]
                message = invalid or f"unknown schema key '{bound.value}'"
            else:
                message = "schema type projection requires a static string key"
        elif isinstance(bound, astx.Literal) and type(bound.value) is int:
            if 0 <= bound.value < len(group.arguments):
                return group.arguments[bound.value]
            message = "type pack index out of bounds"
        else:
            message = "positional type projection requires a static integer"
        self.resolver.context.diagnostics.add(
            message, node=bound, code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
        )
        return FailedInferenceType()

    def application(
        self, value: astx.AnnotationApply
    ) -> astx.AnnotationApply | None:
        """
        title: Resolve argument types and forwarded values in lexical scope.
        parameters:
          value: Source application.
        returns: Application with substituted arguments after success.
        """
        context = self.resolver.context
        checkpoint = context.diagnostics.checkpoint()
        use = self.expand_static(value)
        if context.diagnostics.has_errors_since(checkpoint):
            return None
        return cast(astx.AnnotationApply, use)

    def expand_static(
        self, value: astx.AnnotationApply | astx.AnnotationGroup
    ) -> astx.AnnotationApply | astx.AnnotationGroup:
        """
        title: Expand spreads and keep bare packs grouped.
        parameters:
          value: Static operands in written order.
        returns: Application or group with resolved entries and labels.
        """
        arguments: list[astx.DataType] = []
        labels: list[str | None] = []
        locations: list[astx.SourceLocation | None] = []
        for item, label, location in zip(
            value.arguments, value.labels, value.label_locs, strict=True
        ):
            if isinstance(item, astx.AnnotationSpread):
                pack = self.slots.get(item.name)
                if (
                    label is not None
                    or not isinstance(pack, astx.AnnotationGroup)
                    or item.named != (pack.entry_kind == "Field")
                ):
                    self.resolver.context.diagnostics.add(
                        f"unknown or incompatible static spread '{item.name}'",
                        node=item,
                    )
                    continue
                for arg in pack.arguments:
                    entry = copy.copy(arg)
                    entry.loc = item.loc
                    arguments.append(entry)
                labels.extend(pack.labels)
                locations.extend(
                    item.loc if field is not None else None
                    for field in pack.labels
                )
            else:
                resolved = self.argument(item)
                if label is not None and resolved is not item:
                    resolved = copy.copy(resolved)
                    resolved.loc = item.loc
                arguments.append(resolved)
                labels.append(label)
                locations.append(location)
        if len(arguments) == len(value.arguments) and all(
            a is b for a, b in zip(arguments, value.arguments)
        ):
            return value
        result = copy.copy(value)
        result.arguments = tuple(arguments)
        result.labels = tuple(labels)
        result.label_locs = tuple(locations)
        return result

    def rewrite(
        self,
        value: object,
        *,
        argument: bool = False,
        site: AnnotationSite = AnnotationSite.NESTED,
    ) -> object:
        """
        title: Resolve annotations and share unmodified syntax with the source.
        parameters:
          value: Source node or nested component.
          argument: Whether nominal names must be resolved in the use scope.
          site: Position in which the resolved type is used.
        returns: Original value or a view with resolved annotation nodes.
        """
        context = self.resolver.context
        if isinstance(value, astx.ClassDefStmt) and self.receiver is not value:
            return replace(self, receiver=value).rewrite(value, site=site)
        if (
            isinstance(value, astx.FunctionDef)
            and self.receiver is not None
            and value.prototype.receiver_name is None
        ):
            return replace(self, receiver=None).rewrite(value, site=site)
        if isinstance(value, astx.FieldTypeQuery):
            return self.field_type(value)
        if (
            isinstance(value, astx.CallableType)
            and value.parameter_packs is not None
        ):
            positional, named = (
                self.slots.get(n) for n in value.parameter_packs
            )
            result = cast(astx.DataType, self.rewrite(value.return_type))
            if isinstance(positional, CapturedPack) and isinstance(
                named, CapturedPack
            ):
                return astx.CallableType(
                    positional.capture.arguments,
                    result,
                    loc=value.loc,
                    captured_slots=positional.capture.slots,
                )
            if isinstance(positional, astx.AnnotationGroup) and isinstance(
                named, astx.AnnotationGroup
            ):
                return astx.CallableType(
                    (*positional.arguments, *named.arguments),
                    result,
                    loc=value.loc,
                    keyword_labels=(*positional.labels, *named.labels),
                )
            context.diagnostics.add(
                "callable packs must come from the same declared group",
                node=value,
            )
            return FailedInferenceType()
        if isinstance(value, astx.ForInLoopStmt) and isinstance(
            value.iterable, astx.TemplateValueRef
        ):
            schema = self.slots.get(value.iterable.name)
            if (
                isinstance(schema, astx.AnnotationGroup)
                and schema.entry_kind == "Field"
            ):
                return self.expand_schema_loop(value, schema)
        if (
            isinstance(value, astx.FunctionDef)
            and value.prototype.template_contract is not None
        ):
            return self.prepare_callable(value)
        if isinstance(value, astx.FunctionDef) and any(
            p.pack for p in value.prototype.args
        ):
            return replace(self, packs={}, keyword_fields={}).expand_method(
                value
            )
        if isinstance(value, (list, tuple)) and any(
            isinstance(entry, astx.PackExpansion)
            or (
                isinstance(entry, astx.KeywordArgument)
                and isinstance(entry.value, astx.PackExpansion)
            )
            for entry in value
        ):
            return self.expand_operands(value)
        if isinstance(value, astx.AnnotationGroup):
            return self.expand_static(value)
        if (
            isinstance(value, astx.TemplateTypeVar)
            and value.name in self.slots
        ):
            return self.rewrite(
                astx.AnnotationName((value.name,), loc=value.loc),
                argument=argument,
                site=site,
            )
        if isinstance(
            value,
            (
                astx.Argument,
                astx.VariableDeclaration,
                astx.InlineVariableDeclaration,
            ),
        ):
            if (
                not isinstance(value, astx.Argument)
                and value.name in self.packs
            ):
                context.diagnostics.add(
                    f"cannot shadow pack '{value.name}'", node=value
                )
        if isinstance(value, astx.Identifier) and not isinstance(
            value, astx.TemplateValueRef
        ):
            if value.name in self.loop_labels:
                return astx.LiteralString(
                    self.loop_labels[value.name].value, loc=value.loc
                )
        if isinstance(value, astx.SubscriptExpr) and isinstance(
            value.value, astx.Identifier
        ):
            pack = (
                None
                if isinstance(value.value, astx.TemplateValueRef)
                else self.packs.get(value.value.name)
            )
            if pack is not None and pack[0] == "**" and not value.is_slice:
                label = self.rewrite(value.index)
                if isinstance(label, astx.LiteralString):
                    param = self.keyword_fields[value.value.name].get(
                        label.value
                    )
                    if param is not None:
                        return astx.Identifier(param.name, loc=value.loc)
                context.diagnostics.add(
                    "keyword pack access requires a known static label",
                    node=value,
                )
                return FailedInferenceType()
            group = (
                self.slots.get(value.value.name)
                if isinstance(value.value, astx.TemplateValueRef)
                else None
            )
            if (
                isinstance(group, astx.AnnotationGroup)
                and group.entry_kind in {"Field", "Any"}
                and not value.is_slice
            ):
                key = value.index
                if (
                    isinstance(key, astx.TemplateValueRef)
                    and key.name in self.slots
                ):
                    key = self.slots[key.name]
                if group.entry_kind == "Any" or isinstance(key, astx.Literal):
                    entry = self.project(group, key)
                    if isinstance(entry, FailedInferenceType):
                        return entry
                    return StaticMetadata(
                        describe_type(entry, value, self.resolver.context),
                        value.loc,
                    )
        if (
            isinstance(value, astx.TemplateValueRef)
            and value.name in self.slots
        ):
            constant = self.slots[value.name]
            if (
                isinstance(constant, astx.AnnotationGroup)
                and constant.entry_kind == "Value"
                and constant.entry_type is not None
                and all(
                    isinstance(item, astx.Literal)
                    for item in constant.arguments
                )
            ):
                return StaticValueSequence(
                    constant.entry_type,
                    tuple(
                        cast(astx.Literal, item).value
                        for item in constant.arguments
                    ),
                    value.loc,
                )
            if (
                isinstance(constant, astx.AnnotationGroup)
                and constant.entry_kind == "Field"
            ):
                return StaticMetadata(
                    tuple(
                        (
                            label,
                            describe_type(entry, value, self.resolver.context),
                        )
                        for label, entry in zip(
                            constant.labels, constant.arguments, strict=True
                        )
                        if label is not None
                    ),
                    value.loc,
                )
            if not isinstance(constant, (astx.AnnotationGroup, astx.Literal)):
                return StaticMetadata(
                    describe_type(constant, value, context), value.loc
                )
            if isinstance(constant, astx.Literal):
                literal = copy.copy(constant)
                literal.loc = value.loc
                return literal
        if isinstance(value, astx.AnnotationApply):
            target = value.target.parts
            group = (
                self.slots.get(target[0])
                if len(target) == 1 and not value.target.module_only
                else None
            )
            if isinstance(
                group, astx.AnnotationGroup
            ) and group.entry_kind in {"Field", "Any"}:
                if len(value.arguments) != 1 or value.labels != (None,):
                    context.diagnostics.add(
                        "type projection requires one key", node=value
                    )
                    return FailedInferenceType()
                return self.project(group, value.arguments[0])
            if (
                target == ("MapTypes",)
                and target[0] not in self.slots
                and (self.module, target[0]) not in self.resolver.aliases
                and (self.module, target[0]) not in self.resolver.declarations
            ):
                if argument:
                    return self.mapped_fields(value)
                context.diagnostics.add(
                    "MapTypes supplies a named group of field types",
                    node=value,
                )
                return FailedInferenceType()
            if (
                target == ("Map",)
                and "Map" not in self.slots
                and (self.module, "Map") not in self.resolver.aliases
                and (self.module, "Map") not in self.resolver.declarations
            ):
                args = self.expand_static(value)
                if (
                    args.labels == (None, None)
                    and isinstance(args.arguments[0], astx.String)
                    and isinstance(args.arguments[1], astx.TypeDescriptorType)
                ):
                    return astx.SchemaMapType(loc=value.loc)
                context.diagnostics.add(
                    "schema metadata requires Map[str, Type]", node=value
                )
                return FailedInferenceType()
            use = self.application(value)
            if use is None:
                return FailedInferenceType()
            return (
                resolve_annotation(use, context, site=site)
                or FailedInferenceType()
            )
        if isinstance(value, astx.AnnotationName):
            if (
                not value.module_only
                and len(value.parts) == 1
                and value.parts[0] in self.slots
            ):
                slot_value = self.slots[value.parts[0]]
                if isinstance(
                    slot_value, (astx.AnnotationGroup, astx.Literal)
                ):
                    if argument:
                        entry = copy.copy(slot_value)
                        entry.loc = value.loc
                        return entry
                    context.diagnostics.add(
                        "expected a type, got a value or pack", node=value
                    )
                    return FailedInferenceType()
                result_type = copy.copy(slot_value)
                result_type.loc = value.loc
                return result_type
            key = self.resolver.lookup(self.module, value.parts)
            builtin = self.resolver.builtins.get(key)
            if builtin is not None and builtin.family == "dataframe":
                return astx.DataFrameType()
            alias = self.resolver.type_aliases.get(key)
            if alias is not None:
                if key in self.resolver.resolving_aliases:
                    context.diagnostics.add("recursive type alias", node=value)
                    return FailedInferenceType()
                self.resolver.resolving_aliases.add(key)
                try:
                    with context.in_module(key[0]):
                        return AnnotationTree(self.resolver, key[0]).argument(
                            alias.target
                        )
                finally:
                    self.resolver.resolving_aliases.remove(key)
            if (
                key not in self.resolver.classes
                or key in self.resolver.contracts_for_class
            ):
                context.diagnostics.add(
                    f"unknown annotation name '{'.'.join(value.parts)}'",
                    node=value,
                )
                return FailedInferenceType()
            return astx.ClassType(
                key[1],
                module_key=key[0],
                qualified_name=qualified_class_name(*key),
            )
        if isinstance(value, astx.ClassType):
            key = self.resolver.lookup(
                self.module, tuple(value.name.split("."))
            )
            builtin = self.resolver.builtins.get(key)
            if builtin is not None and builtin.family == "dataframe":
                return astx.DataFrameType()
        if isinstance(value, astx.ClassType) and argument:
            key = (
                (value.module_key, value.name)
                if value.module_key
                else self.resolver.lookup(self.module, (value.name,))
            )
            if (
                key not in self.resolver.classes
                and key not in self.resolver.origins
            ) or key in self.resolver.contracts_for_class:
                context.diagnostics.add(
                    f"'{value.name}' requires a concrete class type",
                    node=value,
                )
                return FailedInferenceType()
            return astx.ClassType(
                key[1],
                module_key=key[0],
                qualified_name=qualified_class_name(*key),
            )
        if isinstance(value, (list, tuple)):
            items = [
                self.rewrite(item, argument=argument, site=site)
                for item in value
            ]
            if all(
                left is right for left, right in zip(items, value, strict=True)
            ):
                return value
            return tuple(items) if isinstance(value, tuple) else items
        if isinstance(value, astx.DataFrameColumn):
            item = self.rewrite(value.type_, argument=argument)
            if item is value.type_ and not isinstance(
                item, astx.UnionType | astx.NullableType
            ):
                return value
            try:
                column = checked_dataframe_column(
                    value.name,
                    normalize_nullable_shorthand(cast(astx.DataType, item)),
                )
            except ValueError as error:
                context.diagnostics.add(str(error), node=value.type_)
                return value
            return replace(column, nullable=value.nullable or column.nullable)
        if isinstance(value, astx.TemplateParam):
            bound = self.rewrite(value.bound, site=AnnotationSite.TEMPLATE)
            return (
                value
                if bound is value.bound
                else replace(value, bound=cast(astx.DataType, bound))
            )
        if not isinstance(value, astx.AST):
            return value
        result = value
        for name, child in vars(value).items():
            if name in {
                "parent",
                "semantic",
                "irx_owner_module",
            } or not isinstance(
                child,
                (
                    astx.AST,
                    list,
                    tuple,
                    astx.DataFrameColumn,
                    astx.TemplateParam,
                ),
            ):
                continue
            position = (
                AnnotationSite.NESTED
                if isinstance(value, astx.types.AnyType)
                and not isinstance(value, astx.UnionType)
                else site
            )
            if isinstance(value, astx.Argument):
                position = AnnotationSite.PARAMETER
            elif name == "return_type":
                position = AnnotationSite.RETURN
            elif isinstance(value, astx.TypeAliasDecl):
                position = AnnotationSite.ALIAS
            elif isinstance(value, astx.ClassDefStmt) and name == "attributes":
                position = AnnotationSite.FIELD
            elif (
                isinstance(value, astx.VariableDeclaration)
                and site is not AnnotationSite.FIELD
            ):
                position = AnnotationSite.LOCAL
            if (
                isinstance(value, astx.Cast)
                and name == "type_"
                and child is value.target_type
            ):
                continue
            updated = self.rewrite(
                child,
                argument=argument or name == "astx_template_args",
                site=position,
            )
            if updated is not child:
                if result is value:
                    result = copy.copy(value)
                setattr(result, name, updated)
        if (
            isinstance(result, astx.Cast)
            and isinstance(value, astx.Cast)
            and value.type_ is value.target_type
        ):
            result.type_ = result.target_type
        if (
            isinstance(result, astx.Argument)
            and result.borrow_access is None
            and isinstance(result.type_, (astx.ListType, astx.RuntimeSetType))
        ):
            family = (
                "list" if isinstance(result.type_, astx.ListType) else "set"
            )
            context.diagnostics.add(
                f"{family.capitalize()} parameters require "
                f"&{family}[T] or &&{family}[T].",
                node=result.type_,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if (
            isinstance(result, astx.VariableDeclaration)
            and isinstance(value, astx.VariableDeclaration)
            and isinstance(value.type_, astx.AnnotationApply)
            and isinstance(result.value, astx.Undefined)
        ):
            if (
                isinstance(result.type_, astx.TensorType)
                and result.type_.shape is not None
                and result.mutability is not astx.MutabilityKind.constant
            ):
                result.value = default_tensor_literal(result.type_)
            elif site is AnnotationSite.FIELD:
                pass
            elif isinstance(result.type_, astx.ListType):
                element = list_element_type(result.type_)
                assert element is not None
                result.value = astx.ListCreate(element)
                result.value.loc = result.loc
            elif isinstance(result.type_, astx.RuntimeSetType):
                result.value = astx.SetExpr([], loc=result.loc)
            elif not isinstance(result.type_, FailedInferenceType):
                context.diagnostics.add(
                    "an explicit initializer is required", node=result
                )
        if isinstance(
            result, (astx.VariableDeclaration, astx.InlineVariableDeclaration)
        ):
            self.resolver.record_destination(result)
        return result


@private
@typechecked
def validate_pack_parameters(
    prototype: astx.FunctionPrototype,
    outer: dict[str, str],
    context: SemanticContext,
) -> None:
    """
    title: Validate parameter modes while the declared pack kinds are known.
    parameters:
      prototype: Signature before expansion.
      outer: Pack kinds from the enclosing class.
      context: Diagnostic context in declaration scope.
    """
    kinds = dict(outer)
    local = prototype.template_contract
    if local is not None:
        validate_contract(local, context)
        for pattern in local.alternatives:
            for slot in parameter_leaves(pattern.slots):
                if slot.name and slot.cardinality != "required":
                    kinds[slot.name] = slot.kind
    sources = {
        arg.type_.parameter_packs
        for arg in prototype.args
        if isinstance(arg.type_, astx.CallableType)
        and arg.type_.parameter_packs is not None
    }
    source_names = {name for pair in sources for name in pair}
    origins = {}
    for arg in prototype.args:
        name = pack_reference(arg.type_)
        if arg.pack and name in source_names:
            origins[arg.pack] = name
        if arg.pack is None:
            continue
        kind = kinds.get(name or "")
        if kind != ("Field" if arg.pack == "**" else "Any"):
            context.diagnostics.add(
                "parameter pack kind does not match its annotation", node=arg
            )
    if origins and (origins.get("*"), origins.get("**")) not in sources:
        context.diagnostics.add(
            "both forwarded packs must originate from the same parameter list",
            node=prototype,
        )


@private
@typechecked
def validate_contract(
    node: astx.AnnotationContractDecl, context: SemanticContext
) -> None:
    """
    title: Validate slot names, repetition boundaries and supported value
      constraints.
    parameters:
      node: Annotation declaration to validate.
      context: Current semantic analysis.
    """
    if not node.alternatives or any(not p.slots for p in node.alternatives):
        context.diagnostics.add(
            "a contract requires a nonempty type pattern", node=node
        )
        return
    resolver = context.annotations
    assert resolver is not None
    checkpoint = context.diagnostics.checkpoint()
    common: dict[str, tuple[str, str, type]] = {}
    name_sets: list[set[str]] = []
    for pattern in node.alternatives:
        names: set[str] = set()
        pending = [pattern.slots]
        while pending:
            slots = pending.pop()
            for i, slot in enumerate(slots):
                message = ""
                if slot.name is not None and slot.name in names:
                    message = f"duplicate annotation slot '{slot.name}'"
                elif (
                    slot.value_type is not None and slot.kind != "Value"
                ) or (
                    slot.bound is not None
                    and slot.kind not in {"Any", "Field"}
                ):
                    message = "invalid parameter constraint"
                elif (
                    slot.cardinality != "required"
                    and i != len(slots) - 1
                    and not (
                        i == len(slots) - 2
                        and slot.kind != "Field"
                        and slots[-1].kind == "Field"
                        and slots[-1].cardinality != "required"
                    )
                ):
                    message = "a repeated slot must end its bracket group"
                elif (
                    i and slots[i - 1].kind == "Field" and slot.kind != "Field"
                ):
                    message = "positional slots must precede named slots"
                elif slot.kind == "Group" and not slot.children:
                    message = (
                        "an empty declaration group requires a repeated slot"
                    )
                elif slot.kind == "Value" and (
                    slot.value_type is None
                    or type(slot.value_type) not in INTEGER_LITERALS
                ):
                    message = "Value requires an integer type"
                if message:
                    context.diagnostics.add(
                        message,
                        node=node,
                        source=source_location_from_loc(slot.loc),
                    )
                if slot.name is not None:
                    role = (slot.kind, slot.cardinality, type(slot.value_type))
                    if common.setdefault(slot.name, role) != role:
                        context.diagnostics.add(
                            f"alternatives disagree on slot '{slot.name}'",
                            node=node,
                            source=source_location_from_loc(slot.loc),
                        )
                    names.add(slot.name)
                if slot.children:
                    pending.append(slot.children)
        name_sets.append(names)
    if context.diagnostics.has_errors_since(checkpoint):
        return
    if len(node.alternatives) == 1:
        return
    resolver.conditional_slots[id(node)] = set.union(
        *name_sets
    ) - set.intersection(*name_sets)
    for index, pattern in enumerate(node.alternatives):
        if any(
            patterns_overlap(pattern.slots, other.slots)
            for other in node.alternatives[:index]
        ):
            context.diagnostics.add(
                "overlapping annotation alternatives",
                node=node,
                source=source_location_from_loc(pattern.slots[0].loc),
            )
            return
    resolver.selectors[id(node)] = (0, {})
    for pivot, slots in enumerate(zip(*(p.slots for p in node.alternatives))):
        branches = {slot.kind: index for index, slot in enumerate(slots)}
        if any(slot.cardinality == "*" for slot in slots):
            break
        if len(branches) == len(slots):
            resolver.selectors[id(node)] = (pivot, branches)
            break
        if len(branches) != 1 or slots[0].kind == "Group":
            break


@private
@typechecked
def prepare_annotations(
    modules: Sequence[ParsedModule],
    affected: set[str],
    context: SemanticContext,
    bindings: VisibleBindings,
    session: CompilationSession | None,
) -> dict[str, ParsedModule]:
    """
    title: Collect source names before elaborating any class application.
    parameters:
      modules: Reachable modules in dependency order.
      affected: Module keys containing annotation syntax.
      context: State of the current semantic analysis.
      bindings: Ordinary module-visible declaration tables.
      session: Host-resolved graph for multi-module compilation.
    returns: Prepared source views indexed by module key.
    """
    resolver = AnnotationResolver(context)
    context.annotations = resolver
    for module in modules:
        for alias in module.ast.type_aliases:
            resolver.type_aliases[module.key, alias.name] = alias
            resolver.declarations[module.key, alias.name] = alias
        for node in module.ast.nodes:
            if not isinstance(
                node,
                (
                    astx.AnnotationContractDecl,
                    astx.ClassInterfaceDecl,
                    astx.ClassDefStmt,
                    astx.FunctionPrototype,
                    astx.FunctionDef,
                    astx.VariableDeclaration,
                ),
            ):
                continue
            key = (module.key, node.name)
            previous = resolver.declarations.get(key)
            if previous is not None and (
                isinstance(
                    node,
                    (
                        astx.ClassDefStmt,
                        astx.ClassInterfaceDecl,
                        astx.AnnotationContractDecl,
                    ),
                )
                or isinstance(
                    previous,
                    (
                        astx.AnnotationContractDecl,
                        astx.ClassDefStmt,
                        astx.ClassInterfaceDecl,
                    ),
                )
            ):
                context.diagnostics.add(
                    f"duplicate declaration '{node.name}'",
                    node=node,
                    related=resolver.related(key),
                )
                continue
            resolver.declarations[key] = node
            if isinstance(node, astx.ClassInterfaceDecl):
                implementation = (
                    session.class_bindings.get(id(node)) if session else None
                )
                if isinstance(implementation, BuiltinClassBinding):
                    resolver.builtins[key] = implementation
                elif isinstance(implementation, NativeHandleClassBinding):
                    resolver.handles[key] = implementation
                    resolver.classes[key] = astx.ClassDefStmt(
                        node.name,
                        annotation_contract=node.annotation_contract,
                        loc=node.loc,
                    )
                else:
                    context.diagnostics.add(
                        f"class interface '{node.name}' requires "
                        "an implementation binding",
                        node=node,
                        module_key=module.key,
                    )
                continue
            if isinstance(node, astx.ClassDefStmt):
                resolver.classes[key] = node
                continue
            if not isinstance(node, astx.AnnotationContractDecl):
                continue
            validate_contract(node, context)
            bindings.bind(
                node.name,
                SemanticBinding(
                    "annotation_contract",
                    module.key,
                    qualified_class_name(*key),
                ),
                node=node,
                module_key=module.key,
            )
        if session is not None:
            collect_imports(module, resolver, session)
    context.diagnostics.raise_if_errors()
    for key, builtin in resolver.builtins.items():
        cls = builtin.declaration
        contract = cls.annotation_contract
        if contract is None and builtin.family == "dataframe":
            if validate_collection_interface(builtin, None, context, key[0]):
                bindings.bind(
                    cls.name,
                    SemanticBinding(
                        "annotation_class",
                        key[0],
                        qualified_class_name(*key),
                        builtin_class=builtin,
                    ),
                    node=cls,
                    module_key=key[0],
                )
            continue
        if not isinstance(contract, astx.AnnotationContractDecl):
            context.diagnostics.add(
                "native collection requires local parameters",
                node=cls,
                module_key=key[0],
            )
            continue
        validate_contract(contract, context)
        if not validate_collection_interface(
            builtin, contract, context, key[0]
        ):
            continue
        resolver.contracts_for_class[key] = contract
        bindings.bind(
            cls.name,
            SemanticBinding(
                "annotation_class",
                key[0],
                qualified_class_name(*key),
                type_def=contract,
                builtin_class=builtin,
            ),
            node=cls,
            module_key=key[0],
        )
    affected = affected | resolver.register_type_defs(bindings)
    context.diagnostics.raise_if_errors()
    resolver.check_base_mappings()
    context.diagnostics.raise_if_errors()
    symbols: dict[str, tuple[str, ...]] = {}
    for key, handle in resolver.handles.items():
        with context.in_module(key[0]):
            resolver.prepare_handle(key, handle, symbols)
    if symbols:
        abi_names: dict[type, str] = {**SCALAR_NAMES, astx.NoneType: "void"}
        for module in modules:
            tree = AnnotationTree(resolver, module.key)
            for proto in module.ast.nodes:
                if (
                    not isinstance(proto, astx.FunctionPrototype)
                    or proto.name not in symbols
                    or not getattr(proto, "is_extern", False)
                ):
                    continue
                with context.in_module(module.key):
                    types = (
                        proto.return_type,
                        *(arg.type_ for arg in proto.args),
                    )
                    signature = tuple(
                        abi_names.get(type(tree.rewrite(t)), "") for t in types
                    )
                    if symbols[proto.name] != signature:
                        context.diagnostics.add(
                            "conflicting native ABI for symbol "
                            f"'{proto.name}'",
                            node=proto,
                        )
    context.diagnostics.raise_if_errors()
    views: dict[str, ParsedModule] = {}
    for module in modules:
        if module.key not in affected:
            continue
        view = copy.copy(module.ast)
        with context.in_module(module.key):
            tree = AnnotationTree(resolver, module.key)
            view.type_aliases = cast(
                tuple[astx.TypeAliasDecl, ...], tree.rewrite(view.type_aliases)
            )
            view.nodes = []
            prototypes: dict[int, astx.FunctionPrototype] = {}
            arrow_classes: dict[int, astx.ClassDefStmt] = {}
            for node in module.ast.nodes:
                if isinstance(
                    node,
                    (astx.AnnotationContractDecl, astx.ClassInterfaceDecl),
                ):
                    continue
                if (
                    isinstance(node, astx.ClassDefStmt)
                    and (module.key, node.name) in resolver.contracts_for_class
                ):
                    continue
                source = node
                if isinstance(node, astx.ClassDefStmt):
                    derived = resolver.concrete_bases(module.key, node)
                    if derived is None:
                        continue
                    source = derived
                prepared = cast(astx.AST, tree.rewrite(source))
                view.nodes.append(prepared)
                if module.native_arrow_classes and isinstance(
                    prepared, astx.ClassDefStmt
                ):
                    arrow_classes[id(node)] = prepared
                if module.native_bindings and isinstance(
                    prepared, astx.FunctionPrototype
                ):
                    prototypes[id(node)] = prepared
        prepared_bindings = list(module.native_bindings)
        if prepared_bindings:
            for index, binding in enumerate(module.native_bindings):
                prepared_proto = prototypes.get(id(binding.declaration))
                if prepared_proto is binding.declaration:
                    continue
                if (
                    (binding.memory == "copy" or binding.table_io is not None)
                    and prepared_proto is not None
                    and session is not None
                ):
                    if binding.table_io is not None:
                        try:
                            validate_table_io_registration(
                                prepared_proto, binding.table_io
                            )
                        except ValueError as error:
                            context.diagnostics.add(
                                str(error),
                                node=prepared_proto,
                                module_key=module.key,
                                code=DiagnosticCodes.FFI_INVALID_SIGNATURE,
                            )
                            continue
                    # Move the host capability to the checked prototype.
                    prepared_bindings[index] = replace(
                        binding, declaration=prepared_proto
                    )
                    if binding.memory is not None:
                        session.native_memory[id(prepared_proto)] = (
                            binding.memory
                        )
                        context.native_memory[id(prepared_proto)] = (
                            binding.memory
                        )
                    if binding.table_io is not None:
                        session.native_table_io[id(prepared_proto)] = (
                            binding.table_io
                        )
                        context.native_table_io[id(prepared_proto)] = (
                            binding.table_io
                        )
                    session.native_bindings[id(prepared_proto)] = (
                        binding.features
                    )
                    context.native_bindings[id(prepared_proto)] = (
                        binding.features
                    )
                else:
                    context.diagnostics.add(
                        "class annotations cannot cross a native function ABI",
                        node=binding.declaration,
                    )
            context.diagnostics.raise_if_errors()
        views[module.key] = replace(
            module,
            ast=view,
            class_bindings=(),
            native_bindings=tuple(prepared_bindings),
            native_arrow_classes=tuple(
                arrow_classes[id(cls)] for cls in module.native_arrow_classes
            ),
            native_record_batch_class=arrow_classes.get(
                id(module.native_record_batch_class),
                module.native_record_batch_class,
            ),
        )
    context.diagnostics.raise_if_errors()
    for (module_key, _), declaration in resolver.generated.items():
        views[module_key].ast.nodes.insert(0, declaration)
    resolver.prepared = True
    return views


@private
@typechecked
def collect_imports(
    module: ParsedModule,
    resolver: AnnotationResolver,
    session: CompilationSession,
) -> None:
    """
    title: Index annotation paths using the host-resolved module identities.
    parameters:
      module: Canonical module key for name lookup.
      resolver: Annotation names and specializations for this compilation.
      session: Host-resolved graph for multi-module compilation.
    """
    for node in module.ast.nodes:
        if isinstance(node, astx.ImportStmt):
            for alias in node.names:
                found = session.resolve_import_specifier(
                    module.key, node, alias.name
                )
                if found:
                    resolver.namespaces[
                        module.key, alias.asname or alias.name
                    ] = found.key
        elif isinstance(node, astx.ImportFromStmt):
            spec = "." * node.level + (node.module or "")
            parent = session.resolve_import_specifier(module.key, node, spec)
            if parent:
                for alias in node.names:
                    local = (module.key, alias.asname or alias.name)
                    target = resolver.lookup(parent.key, (alias.name,))
                    resolver.aliases[local] = target
                    child = resolver.namespaces.get(
                        (parent.key, alias.name), f"{parent.key}.{alias.name}"
                    )
                    if child in session.modules:
                        resolver.namespaces[local] = child
