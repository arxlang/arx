"""
title: Membership and forwarding of type arguments.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import astx

from public import private

from irx.analysis.types import same_type
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.handlers.base import SemanticAnalyzerCore


@private
@typechecked
def check_type_bound(
    bound: astx.DataType,
    actual: astx.DataType,
    analyzer: SemanticAnalyzerCore | None = None,
) -> bool:
    """
    title: Check one resolved type against a declaration constraint.
    parameters:
      bound: Universal, finite or structural constraint.
      actual: Resolved argument type.
      analyzer: Semantic environment for protocol checks.
    returns: Whether the argument belongs to the declared domain.
    """
    if isinstance(bound, astx.UniversalTypeBound):
        return True
    if isinstance(bound, astx.UnionType):
        return any(
            check_type_bound(member, actual, analyzer)
            for member in bound.members
        )
    if isinstance(bound, astx.IterationConstraint):
        from irx.analysis.iterables import satisfies_iteration_constraint  # noqa: PLC0415

        return analyzer is not None and satisfies_iteration_constraint(
            analyzer, actual, bound
        )
    return same_type(actual, bound)
