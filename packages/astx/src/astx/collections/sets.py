"""
title: Ordered construction of a runtime set.
"""

from __future__ import annotations

from collections.abc import Sequence

from public import public

from astx.base import (
    NO_SOURCE_LOCATION,
    DataType,
    Expr,
    ReprStruct,
    SourceLocation,
)
from astx.tools.typing import typechecked
from astx.types import AnyType


@public
@typechecked
class SetExpr(DataType):
    """
    title: Construct a set from expressions evaluated in source order.
    attributes:
      elements: Expressions contributing keys to the result.
      type_: Type associated with the expression before analysis.
    """

    elements: list[Expr]
    type_: AnyType

    def __init__(
        self,
        elements: Sequence[Expr],
        loc: SourceLocation = NO_SOURCE_LOCATION,
    ) -> None:
        """
        title: Preserve the expressions without inferring their key type.
        parameters:
          elements: Expressions contributing keys to the result.
          loc: Source location of the opening brace.
        """
        super().__init__(loc=loc)
        self.elements = list(elements)
        self.type_ = AnyType()

    def get_struct(self, simplified: bool = False) -> ReprStruct:
        """
        title: Return the ordered structured representation.
        parameters:
          simplified: Whether to request compact output.
        returns: Structured representation of the set expression.
        """
        return self._prepare_struct(
            "SetExpr",
            {
                "elements": [
                    item.get_struct(simplified) for item in self.elements
                ]
            },
            simplified,
        )
