"""
title: Semantic and native operation vocabulary for runtime sets.
"""

from enum import IntEnum

import astx

from public import private

from irx.typecheck import typechecked


@private
@typechecked
class SetCode(IntEnum):
    """
    title: Set algebra and predicates shared with irx_set_runtime.h.
    """

    COPY = 0
    UNION = 1
    INTERSECTION = 2
    DIFFERENCE = 3
    SYMMETRIC_DIFFERENCE = 4
    EQUAL = 5
    SUBSET = 6
    STRICT_SUBSET = 7
    DISJOINT = 8


@private
@typechecked
def set_element_type(type_: astx.DataType | None) -> astx.DataType | None:
    """
    title: Return the key type of an owned runtime set.
    parameters:
      type_: Analyzed collection type.
    returns: Key type when the collection has runtime set storage.
    """
    if isinstance(type_, astx.RuntimeSetType) and isinstance(
        type_.element_type, astx.DataType
    ):
        return type_.element_type
    return None
