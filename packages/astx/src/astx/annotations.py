"""
title: Declarations that contribute to a module's annotation scope.
"""

from dataclasses import dataclass
from typing import Literal

from public import public

from astx.base import (
    ASTKind,
    DataType,
    ReprStruct,
    SourceLocation,
    StatementType,
)
from astx.tools.typing import typechecked
from astx.types import AnyType


@public
@typechecked
class TypeDescriptorType(AnyType):
    """
    title: Immutable metadata identifying one complete concrete type.
    """


@public
@typechecked
class SchemaMapType(AnyType):
    """
    title: Immutable ordered mapping from field names to type descriptors.
    """


@public
@typechecked
class TypeAliasDecl(StatementType):
    """
    title: Associate a module-local spelling with a resolved type.
    attributes:
      kind: Alias declaration kind.
      name: Local annotation spelling.
      target: Concrete target type.
    """

    def __init__(
        self, name: str, target: DataType, *, loc: SourceLocation
    ) -> None:
        """
        title: Keep the declared name, target and physical source together.
        parameters:
          name: Declared name.
          target: Resolved target type.
          loc: Physical declaration location.
        """
        super().__init__(loc=loc)
        self.kind: ASTKind = ASTKind.TypeAliasDeclKind
        self.name: str = name
        self.target: DataType = target

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Represent the declared name and its concrete target.
        parameters:
          simplified: Whether to render the compact representation.
        returns: Structural representation of the alias.
        """
        return self._prepare_struct(
            f"TypeAliasDecl[{self.name}]",
            self.target.get_struct(simplified),
            simplified,
        )


AnnotationArgument = DataType


@public
@typechecked
@dataclass(frozen=True)
class AnnotationSlot:
    """
    title: Describe a required position and its optional name.
    attributes:
      name: Optional source label for the position.
      kind: Node or slot kind.
      cardinality: Number of arguments the slot accepts.
      loc: Physical source coordinates.
      children: Slots within a nested bracket group.
      value_type: Declared type of a compile-time value parameter.
      bound: Constraint on a type argument.
      bound_loc: Position of an explicit constraint.
    """

    name: str | None
    kind: Literal["Any", "Value", "Field", "Group", "..."]
    cardinality: Literal["required", "*", "+"]
    loc: SourceLocation
    children: tuple["AnnotationSlot", ...] = ()
    value_type: DataType | None = None
    bound: DataType | None = None
    bound_loc: SourceLocation | None = None

    def render(self) -> str:
        """
        title: Render a whole slot including its nesting and cardinality.
        returns: Compact representation of the slot.
        """
        kind = str(self.kind)
        if self.kind == "Group":
            kind = (
                "[" + ", ".join(slot.render() for slot in self.children) + "]"
            )
        elif self.bound is not None:
            kind = str(self.bound)
        elif self.value_type is not None:
            kind += f"[{type(self.value_type).__name__}]"
        prefix = f"{self.name}: " if self.name else ""
        repeat = "" if self.cardinality == "required" else self.cardinality
        return prefix + kind + repeat


@public
@typechecked
@dataclass(frozen=True)
class AnnotationPattern:
    """
    title: Preserve the positional order of contract slots.
    attributes:
      slots: Required positions in declaration order.
    """

    slots: tuple[AnnotationSlot, ...]


@public
@typechecked
class AnnotationContractDecl(StatementType):
    """
    title: Declare an importable annotation shape.
    attributes:
      kind: Node or slot kind.
      name: Source declaration name.
      alternatives: Ordered argument patterns.
    """

    def __init__(
        self,
        name: str,
        alternatives: tuple[AnnotationPattern, ...],
        *,
        loc: SourceLocation,
    ) -> None:
        """
        title: Record a named annotation contract.
        parameters:
          name: Source declaration name.
          alternatives: Ordered argument patterns.
          loc: Physical source coordinates.
        """
        super().__init__(loc=loc)
        self.kind: ASTKind = ASTKind.AnnotationContractDeclKind
        self.name: str = name
        self.alternatives: tuple[AnnotationPattern, ...] = alternatives

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render ordered patterns independently of source locations.
        parameters:
          simplified: Whether to use the compact AST representation.
        returns: Structural representation of the annotation.
        """
        return self._prepare_struct(
            f"AnnotationContract[{self.name}]",
            [
                [slot.render() for slot in pattern.slots]
                for pattern in self.alternatives
            ],
            simplified,
        )


@public
@typechecked
class AnnotationName(AnyType):
    """
    title: Refer to an annotation by its spelling in the source scope.
    attributes:
      kind: Node or slot kind.
      parts: Ordered path segments from the source.
      module_only: Whether the name resolves in the module namespace.
    """

    def __init__(
        self,
        parts: tuple[str, ...],
        *,
        loc: SourceLocation,
        module_only: bool = False,
    ) -> None:
        """
        title: Preserve the qualified path and its physical location.
        parameters:
          parts: Ordered path segments from the source.
          loc: Physical source coordinates.
          module_only: Resolve an ordinary name outside the template scope.
        """
        super().__init__(loc=loc)
        if not parts or not all(parts):
            raise ValueError(
                "an annotation name requires nonempty path segments"
            )
        self.kind: ASTKind = ASTKind.AnnotationNameKind
        self.parts: tuple[str, ...] = parts
        self.module_only: bool = module_only

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render a qualified annotation reference.
        parameters:
          simplified: Whether to use the compact AST representation.
        returns: Structural representation of the annotation.
        """
        return self._prepare_struct(
            "AnnotationName", ".".join(self.parts), simplified
        )


@public
@typechecked
class FieldTypeQuery(AnyType):
    """
    title: Query the declared type of an instance field in receiver scope.
    attributes:
      field_name: Name of the selected field.
    """

    def __init__(self, field_name: str, *, loc: SourceLocation) -> None:
        """
        title: Preserve the selected member and its diagnostic location.
        parameters:
          field_name: Field on the enclosing receiver.
          loc: Source location of the field name.
        """
        super().__init__(loc=loc)
        self.field_name: str = field_name

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render the receiver field query.
        parameters:
          simplified: Whether to use compact output.
        returns: The declared field selection.
        """
        return self._prepare_struct(
            "FieldTypeQuery", self.field_name, simplified
        )


@public
@typechecked
class AnnotationEllipsis(AnyType):
    """
    title: A literal ellipsis within an annotation application.
    attributes:
      kind: Structural kind of the literal marker.
    """

    def __init__(self, *, loc: SourceLocation) -> None:
        """
        title: Preserve the location of the runtime marker.
        parameters:
          loc: Location of the first dot.
        """
        super().__init__(loc=loc)
        self.kind: ASTKind = ASTKind.EllipsisKind

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render a literal annotation marker.
        parameters:
          simplified: Whether to render the compact representation.
        returns: The literal ellipsis.
        """
        return self._prepare_struct("AnnotationEllipsis", "...", simplified)


@public
@typechecked
class AnnotationSpread(AnyType):
    """
    title: Spread a local pack into its enclosing static argument list.
    attributes:
      name: Name of the local pack.
      named: Whether the entries carry labels.
      kind: Static spread node kind.
    """

    def __init__(self, name: str, named: bool, *, loc: SourceLocation) -> None:
        """
        title: Retain the binder name and the written spread kind.
        parameters:
          name: Name following the stars.
          named: Whether the source used two stars.
          loc: Start of the spread.
        """
        super().__init__(loc=loc)
        self.name: str = name
        self.named: bool = named
        self.kind: ASTKind = ASTKind.AnnotationSpreadKind

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render the static spread with its stars.
        parameters:
          simplified: Whether to omit node metadata.
        returns: Structured representation of the spread.
        """
        return self._prepare_struct(
            "AnnotationSpread",
            ("**" if self.named else "*") + self.name,
            simplified,
        )


@public
@typechecked
class AnnotationGroup(AnyType):
    """
    title: A bracketed group of positional or named annotation arguments.
    attributes:
      kind: Structural node kind.
      arguments: Entries in source order.
      labels: Field names aligned with the entries.
      field_positions: Index of each label after binding a named pack.
      entry_kind: Constraint of a specialized pack, including an empty pack.
      entry_type: Declared domain of a matched value pack, including empty
        packs.
      end_loc: Location of the closing bracket.
      label_locs: Aligned locations of written labels.
    """

    def __init__(
        self,
        arguments: tuple[DataType, ...],
        labels: tuple[str | None, ...],
        *,
        loc: SourceLocation,
        end_loc: SourceLocation | None = None,
        label_locs: tuple[SourceLocation | None, ...] | None = None,
    ) -> None:
        """
        title: Preserve the group boundary and any keyword labels.
        parameters:
          arguments: Arguments within the brackets.
          labels: Optional field name for each argument.
          loc: Opening bracket location.
          end_loc: Location of the closing bracket.
          label_locs: Aligned locations of written labels.
        """
        super().__init__(loc=loc)
        self.label_locs: tuple[SourceLocation | None, ...] = (
            (None,) * len(arguments) if label_locs is None else label_locs
        )
        if len(self.label_locs) != len(arguments):
            raise ValueError(
                "static label locations must align with arguments"
            )
        self.end_loc: SourceLocation = end_loc or loc
        self.kind: ASTKind = ASTKind.AnnotationGroupKind
        if len(arguments) != len(labels):
            raise ValueError("annotation group entries require aligned labels")
        self.arguments: tuple[DataType, ...] = arguments
        self.labels: tuple[str | None, ...] = labels
        self.field_positions: dict[str, int] = {}
        self.entry_kind: str | None = None
        self.entry_type: DataType | None = None

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render the ordered group.
        parameters:
          simplified: Whether to use the compact representation.
        returns: Grouped annotation arguments.
        """
        return self._prepare_struct(
            "AnnotationGroup",
            [
                {label or "type": arg.get_struct(simplified)}
                for label, arg in zip(self.labels, self.arguments, strict=True)
            ],
            simplified,
        )


@public
@typechecked
class AnnotationApply(AnyType):
    """
    title: Supply ordered arguments to a class annotation.
    attributes:
      kind: Node or slot kind.
      target: Qualified annotation target.
      arguments: Ordered type arguments.
      end_loc: Location of the closing bracket.
      label_locs: Aligned locations of written labels.
      labels: Optional field names aligned with the arguments.
    """

    def __init__(
        self,
        target: AnnotationName,
        arguments: tuple[AnnotationArgument, ...],
        *,
        loc: SourceLocation,
        labels: tuple[str | None, ...] | None = None,
        end_loc: SourceLocation | None = None,
        label_locs: tuple[SourceLocation | None, ...] | None = None,
    ) -> None:
        """
        title: Retain the target and each argument until semantic analysis.
        parameters:
          target: Qualified annotation target.
          arguments: Ordered type arguments.
          loc: Physical source coordinates.
          labels: Optional field names aligned with the arguments.
          end_loc: Location of the closing bracket.
          label_locs: Aligned locations of written labels.
        """
        super().__init__(loc=loc)
        self.label_locs: tuple[SourceLocation | None, ...] = (
            (None,) * len(arguments) if label_locs is None else label_locs
        )
        if len(self.label_locs) != len(arguments):
            raise ValueError(
                "static label locations must align with arguments"
            )
        self.end_loc: SourceLocation = end_loc or loc
        self.kind: ASTKind = ASTKind.AnnotationApplyKind
        self.labels: tuple[str | None, ...] = (
            (None,) * len(arguments) if labels is None else labels
        )
        if len(self.labels) != len(arguments):
            raise ValueError("annotation arguments require aligned labels")
        self.target: AnnotationName = target
        self.arguments: tuple[AnnotationArgument, ...] = arguments

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Render the complete application.
        parameters:
          simplified: Whether to use the compact AST representation.
        returns: Structural representation of the annotation.
        """
        return self._prepare_struct(
            "AnnotationApply",
            {
                "target": self.target.get_struct(simplified),
                "arguments": [
                    {label: item.get_struct(simplified)}
                    if label
                    else item.get_struct(simplified)
                    for label, item in zip(
                        self.labels, self.arguments, strict=True
                    )
                ],
            },
            simplified,
        )
