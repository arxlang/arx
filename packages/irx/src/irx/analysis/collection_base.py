"""
title: Describe a native collection embedded in a nominal class instance.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import astx

from public import private

from irx.analysis.resolved_nodes import (
    OwnershipKind,
    ResolvedClassFieldAccess,
    ResourceKind,
    ResourceOwnership,
    SemanticInfo,
)
from irx.native import BuiltinClassBinding
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.handlers.base import SemanticAnalyzerCore


@private
@typechecked
class CollectionBaseField(astx.VariableDeclaration):
    """
    title: Compiler-owned collection descriptor in the class layout.
    attributes:
      provider: Native implementation selected by the base declaration.
    """

    provider: BuiltinClassBinding

    def __init__(
        self,
        type_: astx.DataType,
        provider: BuiltinClassBinding,
        loc: astx.SourceLocation,
    ) -> None:
        """
        title: Keep the native class identity on its single storage field.
        parameters:
          type_: Canonical collection storage type.
          provider: Registered declaration of the native base.
          loc: Native base selection.
        """
        super().__init__(
            "$collection",
            type_,
            mutability=astx.MutabilityKind.mutable,
            loc=loc,
        )
        self.provider = provider


@private
@typechecked
class CollectionBaseAccess(astx.FieldAccess):
    """
    title: Checked projection of a native base for one operation or loan.
    attributes:
      access: Shared or exclusive access to the descriptor.
      loc: Location of the source receiver.
      semantic: Checked layout and ownership of the base projection.
    """

    access: astx.BorrowAccess
    loc: astx.SourceLocation
    semantic: SemanticInfo

    def __init__(
        self,
        receiver: astx.AST,
        resolution: ResolvedClassFieldAccess,
        access: astx.BorrowAccess,
    ) -> None:
        """
        title: Pin one receiver and borrow its embedded collection descriptor.
        parameters:
          receiver: Previously analyzed class receiver.
          resolution: Checked native field layout.
          access: Required loan mode.
        """
        super().__init__(receiver, resolution.member.name)
        self.access = access
        self.loc = receiver.loc
        self.semantic = SemanticInfo()
        self.semantic.resolved_class_field_access = resolution
        self.semantic.resolved_type = resolution.member.type_
        self.semantic.resource_ownership = ResourceOwnership(
            ResourceKind.LIST, OwnershipKind.BORROWED
        )


@private
@typechecked
def collection_base_access(
    analyzer: SemanticAnalyzerCore,
    receiver: astx.AST,
    access: astx.BorrowAccess,
    *,
    method: str | None = None,
    unless_overridden: str | None = None,
) -> CollectionBaseAccess | None:
    """
    title: Select a native operation from the class's inherited layout.
    parameters:
      analyzer: Active semantic analyzer.
      receiver: Already analyzed receiver.
      access: Required loan mode.
      method: Optional method to look up on the native base.
      unless_overridden: Prefer an explicit class protocol hook.
    returns: Checked storage projection when the native base supplies it.
    """
    type_ = analyzer._expr_type(receiver)
    if not isinstance(type_, astx.ClassType):
        return None
    cls = analyzer._resolve_class_from_type(
        type_, node=receiver, unknown_message="unknown class {name}"
    )
    if cls is None or cls.layout is None:
        return None
    if unless_overridden in cls.method_groups:
        return None
    field = cls.layout.visible_field_slots.get("$collection")
    if field is None or not isinstance(
        field.member.declaration, CollectionBaseField
    ):
        return None
    methods = field.member.declaration.provider.declaration.methods
    if method is not None and (
        method in cls.method_groups
        or not any(prototype.name == method for prototype in methods)
    ):
        return None
    return CollectionBaseAccess(
        receiver, ResolvedClassFieldAccess(cls, field.member, field), access
    )


@private
@typechecked
def collection_operand(
    analyzer: SemanticAnalyzerCore,
    operand: astx.DataType,
    *,
    sets_only: bool = False,
) -> astx.DataType:
    """
    title: Select a read-only base for a native operand.
    parameters:
      analyzer: Semantic analyzer with the checked receiver type.
      operand: Previously analyzed expression.
      sets_only: Project only native set storage for an operator.
    returns: Original operand or a checked native base projection.
    """
    if isinstance(analyzer._expr_type(operand), astx.ClassType):
        base = collection_base_access(
            analyzer, operand, astx.BorrowAccess.read_only
        )
        if base is not None and (
            not sets_only
            or isinstance(analyzer._expr_type(base), astx.RuntimeSetType)
        ):
            return base
    return operand
