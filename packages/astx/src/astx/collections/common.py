"""
title: ASTx shared collection helper AST nodes.
summary: Provide backend-neutral collection query nodes that frontends can
  target when they need common list, tuple, set, or dictionary operations
  without binding directly to one runtime representation.
"""

from __future__ import annotations

from typing import cast

from public import public

import astx

from astx.base import NO_SOURCE_LOCATION, SourceLocation
from astx.tools.typing import typechecked


@typechecked
class CollectionLength(astx.base.DataType):
    """
    title: Common collection length query node.
    summary: Return the logical length of a list, tuple, set, dictionary,
      or string as an Int64 value. String length counts Unicode code points.
    attributes:
      base: Base value or declaration.
      type_: Type associated with this expression.
    """

    base: astx.AST
    type_: astx.Int64

    def __init__(self, base: astx.AST) -> None:
        """
        title: Initialize one collection length query.
        parameters:
          base: Base value or declaration.
        """
        super().__init__()
        self.base = base
        self.type_ = astx.Int64()

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Return the structured representation.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            "CollectionLength",
            cast(
                astx.base.ReprStruct,
                {"base": self.base.get_struct(simplified)},
            ),
            simplified,
        )


@typechecked
class CollectionIsEmpty(astx.base.DataType):
    """
    title: Common collection emptiness query node.
    summary: Return whether a list, tuple, set, or dictionary has no logical
      entries.
    attributes:
      base: Base value or declaration.
      type_: Type associated with this expression.
    """

    base: astx.AST
    type_: astx.Boolean

    def __init__(self, base: astx.AST) -> None:
        """
        title: Initialize one collection emptiness query.
        parameters:
          base: Base value or declaration.
        """
        super().__init__()
        self.base = base
        self.type_ = astx.Boolean()

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Return the structured representation.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            "CollectionIsEmpty",
            cast(
                astx.base.ReprStruct,
                {"base": self.base.get_struct(simplified)},
            ),
            simplified,
        )


@typechecked
class CollectionContains(astx.base.DataType):
    """
    title: Common collection containment query node.
    summary: Return whether a list, tuple, or set contains a value, or whether
      a dictionary contains a key.
    attributes:
      base: Base value or declaration.
      value: Stored value.
      type_: Type associated with this expression.
    """

    base: astx.AST
    value: astx.AST
    type_: astx.Boolean

    def __init__(self, base: astx.AST, value: astx.AST) -> None:
        """
        title: Initialize one collection containment query.
        parameters:
          base: Base value or declaration.
          value: Value to process.
        """
        super().__init__()
        self.base = base
        self.value = value
        self.type_ = astx.Boolean()

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Return the structured representation.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            "CollectionContains",
            cast(
                astx.base.ReprStruct,
                {
                    "base": self.base.get_struct(simplified),
                    "value": self.value.get_struct(simplified),
                },
            ),
            simplified,
        )


@typechecked
class CollectionIndex(astx.base.DataType):
    """
    title: Common sequence index query node.
    summary: Return the first zero-based index of a value in a list or tuple.
      The initial ASTx contract returns -1 when the value is not found.
    attributes:
      base: Base value or declaration.
      value: Stored value.
      type_: Type associated with this expression.
    """

    base: astx.AST
    value: astx.AST
    type_: astx.Int32

    def __init__(self, base: astx.AST, value: astx.AST) -> None:
        """
        title: Initialize one sequence index query.
        parameters:
          base: Base value or declaration.
          value: Value to process.
        """
        super().__init__()
        self.base = base
        self.value = value
        self.type_ = astx.Int32()

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Return the structured representation.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            "CollectionIndex",
            cast(
                astx.base.ReprStruct,
                {
                    "base": self.base.get_struct(simplified),
                    "value": self.value.get_struct(simplified),
                },
            ),
            simplified,
        )


@typechecked
class CollectionCount(astx.base.DataType):
    """
    title: Common sequence count query node.
    summary: Return how many times a value appears in a list or tuple as
      an Int32 value.
    attributes:
      base: Base value or declaration.
      value: Stored value.
      type_: Type associated with this expression.
    """

    base: astx.AST
    value: astx.AST
    type_: astx.Int32

    def __init__(self, base: astx.AST, value: astx.AST) -> None:
        """
        title: Initialize one sequence count query.
        parameters:
          base: Base value or declaration.
          value: Value to process.
        """
        super().__init__()
        self.base = base
        self.value = value
        self.type_ = astx.Int32()

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Return the structured representation.
        parameters:
          simplified: Whether to request the compact representation.
        returns: Structured representation of this node.
        """
        return self._prepare_struct(
            "CollectionCount",
            cast(
                astx.base.ReprStruct,
                {
                    "base": self.base.get_struct(simplified),
                    "value": self.value.get_struct(simplified),
                },
            ),
            simplified,
        )


__all__ = [
    "CollectionContains",
    "CollectionCount",
    "CollectionIndex",
    "CollectionIsEmpty",
    "CollectionLength",
]


@public
@typechecked
class TupleExpr(astx.base.DataType):
    """
    title: A fixed tuple of expressions evaluated in source order.
    attributes:
      elements: Expressions occupying the tuple positions.
      type_: Placeholder until the element types are resolved.
    """

    elements: tuple[astx.base.Expr, ...]
    type_: astx.base.ExprType

    def __init__(
        self,
        elements: tuple[astx.base.Expr, ...],
        loc: SourceLocation = NO_SOURCE_LOCATION,
    ) -> None:
        """
        title: Preserve the tuple positions until semantic analysis.
        parameters:
          elements: Ordered element expressions.
          loc: Source location of the tuple.
        """
        super().__init__(loc=loc)
        self.elements = elements
        self.type_ = astx.types.AnyType()

    def get_struct(self, simplified: bool = False) -> astx.base.ReprStruct:
        """
        title: Represent each tuple element in source order.
        parameters:
          simplified: Select the compact representation.
        returns: Structured tuple expression.
        """
        return self._prepare_struct(
            "TupleExpr",
            {
                "elements": [
                    item.get_struct(simplified) for item in self.elements
                ]
            },
            simplified,
        )
