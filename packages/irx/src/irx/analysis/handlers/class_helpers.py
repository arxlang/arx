"""
title: Shared class-member semantic helpers.
summary: Provide reusable class-member formatting and owner-resolution helpers
  for declaration and expression visitor mixins.
"""

from __future__ import annotations

from irx.analysis.handlers.base import SemanticVisitorMixinBase
from irx.analysis.resolved_nodes import SemanticClass, SemanticClassMember
from irx.analysis.types import display_type_name
from irx.typecheck import typechecked

CLASS_QUALIFIED_NAME_SEPARATOR = "::class::"


@typechecked
class ClassMemberFormattingVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Shared class-member semantic helpers.
    """

    def _member_owner_module_key(
        self,
        member: SemanticClassMember,
    ) -> str:
        """
        title: Return the module key for one declaring class member.
        parameters:
          member: Member.
        returns: The module key for one declaring class member.
        """
        return member.owner_qualified_name.partition(
            CLASS_QUALIFIED_NAME_SEPARATOR
        )[0]

    def _member_declaring_class(
        self,
        member: SemanticClassMember,
    ) -> SemanticClass | None:
        """
        title: Return the declaring class for one resolved class member.
        parameters:
          member: Member.
        returns: The declaring class for one resolved class member.
        """
        return self.context.get_class(
            self._member_owner_module_key(member),
            member.owner_name,
        )

    def _member_display_name(
        self,
        member: SemanticClassMember,
    ) -> str:
        """
        title: Return one class member name with its declaring owner.
        parameters:
          member: Member.
        returns: One class member name with its declaring owner.
        """
        return f"{member.owner_name}.{member.name}"

    def _format_method_signature(
        self,
        member: SemanticClassMember,
    ) -> str:
        """
        title: Return one human-facing method signature string.
        parameters:
          member: Member.
        returns: One human-facing method signature string.
        """
        if member.signature is None:
            return member.name
        parameters = ", ".join(
            parameter.passing_kind.borrow_prefix
            + display_type_name(parameter.type_)
            for parameter in member.signature.parameters
        )
        suffix = " static" if member.is_static else ""
        params = (
            member.lowered_function.template_params
            if member.lowered_function is not None
            else ()
        )
        template = (
            "<"
            + ", ".join(display_type_name(param.bound) for param in params)
            + ">"
            if params
            else ""
        )
        return (
            f"{member.name}{template}({parameters}) -> "
            f"{display_type_name(member.signature.return_type)}{suffix}"
        )
