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
    """

    name: str | None
    kind: Literal["Any"]
    cardinality: Literal["required"]
    loc: SourceLocation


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
                [
                    f"{slot.name}: {slot.kind}" if slot.name else slot.kind
                    for slot in pattern.slots
                ]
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
    """

    def __init__(self, parts: tuple[str, ...], *, loc: SourceLocation) -> None:
        """
        title: Preserve the qualified path and its physical location.
        parameters:
          parts: Ordered path segments from the source.
          loc: Physical source coordinates.
        """
        super().__init__(loc=loc)
        if not parts or not all(parts):
            raise ValueError(
                "an annotation name requires nonempty path segments"
            )
        self.kind: ASTKind = ASTKind.AnnotationNameKind
        self.parts: tuple[str, ...] = parts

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
class AnnotationApply(AnyType):
    """
    title: Supply ordered arguments to a class annotation.
    attributes:
      kind: Node or slot kind.
      target: Qualified annotation target.
      arguments: Ordered type arguments.
    """

    def __init__(
        self,
        target: AnnotationName,
        arguments: tuple[AnnotationArgument, ...],
        *,
        loc: SourceLocation,
    ) -> None:
        """
        title: Retain the target and each argument until semantic analysis.
        parameters:
          target: Qualified annotation target.
          arguments: Ordered type arguments.
          loc: Physical source coordinates.
        """
        super().__init__(loc=loc)
        self.kind: ASTKind = ASTKind.AnnotationApplyKind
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
                    item.get_struct(simplified) for item in self.arguments
                ],
            },
            simplified,
        )
