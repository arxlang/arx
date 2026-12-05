"""
title: ASTx AST type helpers.
summary: Provide semantic-facing type nodes that extend the upstream ASTx
  type model without coupling them to template metadata helpers.
"""

from __future__ import annotations

from typing import Iterable, cast

from public import public

import astx

from astx.tools.typing import typechecked
from astx.types import AnyType


@typechecked
class UnionType(AnyType):
    """
    title: Finite compile-time union type domain.
    summary: Represent one union of concrete type references that semantic
      analysis may enumerate as a finite type domain.
    attributes:
      members: Members.
      alias_name: Name of alias.
    """

    members: tuple[astx.DataType, ...]
    alias_name: str | None

    def __init__(
        self,
        members: Iterable[astx.DataType],
        *,
        alias_name: str | None = None,
    ) -> None:
        """
        title: Initialize one finite union type.
        parameters:
          members: Members.
          alias_name: Name of alias.
        """
        super().__init__()
        self.members = tuple(members)
        self.alias_name = alias_name

    def __str__(self) -> str:
        """
        title: Render one finite union type as text.
        returns: String representation of this instance.
        """
        if self.alias_name is not None:
            return self.alias_name
        return " | ".join(type(member).__name__ for member in self.members)

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Build one repr structure for a finite union type.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = f"UNION[{self.alias_name or id(self)}]"
        value = cast(
            astx.base.DataTypesStruct,
            [member.get_struct(simplified) for member in self.members],
        )
        return self._prepare_struct(key, value, simplified)


@public
@typechecked
class UniversalTypeBound(AnyType):
    """
    title: Accept any concrete type argument in a template declaration.
    summary: This constraint has no runtime representation.
    """

    def __str__(self) -> str:
        """
        title: Render the universal constraint.
        returns: Explicit bound spelling.
        """
        return "Type"

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Describe the universal constraint independently of spelling.
        parameters:
          simplified: Whether to omit metadata.
        returns: Structural representation of the constraint.
        """
        return self._prepare_struct("UNIVERSAL-TYPE-BOUND", "Type", simplified)


@typechecked
class TemplateTypeVar(AnyType):
    """
    title: Semantic-only template type variable.
    summary: Represent one unresolved template type parameter inside function
      signatures or local declared types before specialization.
    attributes:
      name: Name identifying this declaration.
      bound: Names bound in the function scope.
    """

    name: str
    bound: astx.DataType

    def __init__(self, name: str, *, bound: astx.DataType) -> None:
        """
        title: Initialize one template type variable.
        parameters:
          name: Name identifying the declaration or operation.
          bound: Names bound in the function scope.
        """
        super().__init__()
        self.name = name
        self.bound = bound

    def __str__(self) -> str:
        """
        title: Render one template type variable as text.
        returns: String representation of this instance.
        """
        return self.name

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Build one repr structure for a template type variable.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        key = f"TEMPLATE_TYPE_VAR[{self.name}]"
        value = cast(
            astx.base.DataTypesStruct,
            {
                "name": self.name,
                "bound": self.bound.get_struct(simplified),
            },
        )
        return self._prepare_struct(key, value, simplified)


@typechecked
class GeneratorType(AnyType):
    """
    title: First-class generator object type.
    summary: Represent one stateful generator value that yields values of
      one statically known element type when iterated.
    attributes:
      yield_type: Type of yield.
    """

    yield_type: astx.DataType

    def __init__(self, yield_type: astx.DataType) -> None:
        """
        title: Initialize one generator type.
        parameters:
          yield_type: Type of yield.
        """
        super().__init__()
        self.yield_type = yield_type

    def __str__(self) -> str:
        """
        title: Render one generator type as text.
        returns: String representation of this instance.
        """
        return f"GeneratorType[{self.yield_type}]"

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Build one repr structure for a generator type.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            "GENERATOR-TYPE",
            cast(
                astx.base.ReprStruct,
                {"yield_type": self.yield_type.get_struct(simplified)},
            ),
            simplified,
        )


__all__ = ["GeneratorType", "TemplateTypeVar", "UnionType"]
