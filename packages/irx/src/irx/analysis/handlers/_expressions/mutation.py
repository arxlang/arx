"""
title: Expression mutation helpers.
summary: Resolve assignment and mutation targets, including class-field
  mutation handling.
"""

from __future__ import annotations

from typing import cast

import astx

from irx.analysis.borrows import check_borrow_access
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.handlers.class_helpers import (
    ClassMemberFormattingVisitorMixin,
)
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.ownership import (
    list_resource_ownership,
    local_list_move_source,
    resource_ownership,
    string_resource_ownership,
    symbol_resource_ownership,
    transfer_resource_ownership,
)
from irx.analysis.resolved_nodes import (
    OwnershipKind,
    OwnershipTransferKind,
    SemanticClassMember,
    SemanticInfo,
    SemanticSymbol,
)
from irx.analysis.types import is_string_type
from irx.analysis.validation import validate_assignment
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@typechecked
class ExpressionMutationVisitorMixin(ClassMemberFormattingVisitorMixin):
    """
    title: Expression helpers for assignment and mutation targets
    """

    def _class_member_target_symbol(
        self,
        target: astx.AST,
        member: SemanticClassMember,
        target_type: astx.DataType | None,
    ) -> SemanticSymbol:
        """
        title: Build one variable-like symbol for a resolved class field
          target.
        parameters:
          target: Destination of the operation.
          member: Member.
          target_type: Destination type for the conversion.
        returns: Constructed one variable-like symbol for a resolved class
          field target.
        """
        declaring_class = self._member_declaring_class(member)
        module_key = (
            declaring_class.module_key
            if declaring_class is not None
            else self._member_owner_module_key(member)
        )
        symbol_type = member.type_ or cast(astx.DataType, target_type)
        symbol_kind = (
            "class_static_field" if member.is_static else "class_field"
        )
        return self.factory.make_variable_symbol(
            module_key,
            self._member_display_name(member),
            symbol_type,
            is_mutable=member.is_mutable,
            declaration=target,
            kind=symbol_kind,
        )

    def _resolve_mutation_target(
        self,
        target: astx.AST,
        *,
        node: astx.AST,
        action: str,
        invalid_message: str,
        require_reassignment: bool = True,
    ) -> tuple[SemanticSymbol, str, astx.DataType | None] | None:
        """
        title: Resolve a binding-write or owned-object mutation target.
        summary: Rebinding requires symbol or member mutability. In-place
          object operations may opt out but must still validate ownership
          and domain restrictions before authorizing a store.
        parameters:
          target: Destination of the operation.
          node: Syntax node to process.
          action: Action.
          invalid_message: Invalid message.
          require_reassignment: Whether to use require reassignment.
        returns: Resolved a binding-write or owned-object mutation target.
        """
        target_type = self._expr_type(target)
        if isinstance(target_type, (astx.SequenceType, astx.GeneratorType)):
            self.context.diagnostics.add(
                "sequence borrows and iterator bindings cannot be reassigned",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return None
        if isinstance(target, astx.Identifier):
            symbol = cast(
                SemanticInfo, getattr(target, "semantic", SemanticInfo())
            ).resolved_symbol
            if symbol is None:
                self.context.diagnostics.add(
                    invalid_message,
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
                return None
            target_name = symbol.name
            if not check_borrow_access(
                self.context,
                symbol,
                target,
                write=True,
                read_checked=True,
            ):
                return None
            if require_reassignment and not symbol.is_mutable:
                self.context.diagnostics.add(
                    f"Cannot {action} '{target_name}': declared as constant",
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
            return symbol, target_name, target_type

        if isinstance(target, astx.FieldAccess):
            semantic = getattr(target, "semantic", None)
            class_field_access = getattr(
                semantic,
                "resolved_class_field_access",
                None,
            )
            if class_field_access is not None:
                member = class_field_access.member
                target_name = self._member_display_name(member)
                symbol = self._class_member_target_symbol(
                    target,
                    member,
                    target_type,
                )
                if require_reassignment and not member.is_mutable:
                    message = (
                        f"Cannot {action} '{target_name}': "
                        "declared as constant"
                    )
                    self.context.diagnostics.add(
                        message,
                        node=node,
                        code=(
                            DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET
                        ),
                    )
                return symbol, target_name, target_type

            if isinstance(
                target.value,
                (astx.BaseFieldAccess, astx.StaticFieldAccess),
            ):
                self.context.diagnostics.add(
                    invalid_message.replace(
                        "a variable or field",
                        "a direct variable or field",
                    ),
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
                )
                return None

            symbol = self._root_assignment_symbol(target)
            target_name = target.field_name
            if symbol is None:
                self.context.diagnostics.add(
                    invalid_message,
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
                return None
            if require_reassignment and not symbol.is_mutable:
                self.context.diagnostics.add(
                    f"Cannot {action} '{symbol.name}': declared as constant",
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
            return symbol, target_name, target_type

        if isinstance(target, astx.BaseFieldAccess):
            resolved_access = getattr(
                getattr(target, "semantic", None),
                "resolved_base_class_field_access",
                None,
            )
            if resolved_access is None:
                self.context.diagnostics.add(
                    invalid_message,
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
                return None
            member = resolved_access.member
            target_name = self._member_display_name(member)
            symbol = self._class_member_target_symbol(
                target,
                member,
                target_type,
            )
            if require_reassignment and not member.is_mutable:
                self.context.diagnostics.add(
                    f"Cannot {action} '{target_name}': declared as constant",
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
            return symbol, target_name, target_type

        if isinstance(target, astx.StaticFieldAccess):
            resolved_access = getattr(
                getattr(target, "semantic", None),
                "resolved_static_class_field_access",
                None,
            )
            if resolved_access is None:
                self.context.diagnostics.add(
                    invalid_message,
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
                return None
            member = resolved_access.member
            target_name = self._member_display_name(member)
            symbol = self._class_member_target_symbol(
                target,
                member,
                target_type,
            )
            if require_reassignment and not member.is_mutable:
                self.context.diagnostics.add(
                    f"Cannot {action} '{target_name}': declared as constant",
                    node=node,
                    code=(DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET),
                )
            return symbol, target_name, target_type

        self.context.diagnostics.add(
            invalid_message,
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
        )
        return None

    def _resolve_list_assignment_ownership(
        self,
        node: astx.AST,
        value: astx.AST,
        symbol: SemanticSymbol,
        *,
        target_name: str,
        target_type: astx.DataType | None,
        is_local: bool,
    ) -> None:
        """
        title: Validate and record one dynamic-list replacement transfer.
        summary: Replacing an actively iterated owner would invalidate the
          loop's borrowed storage. Reject it before authorizing a transfer,
          even on the last iteration or immediately before returning. Other
          bindings and replacement after iteration retain the existing move
          contract.
        parameters:
          node: Syntax node to process.
          value: Value to process.
          symbol: Resolved symbol for the operation.
          target_name: Name of target.
          target_type: Destination type for the conversion.
          is_local: Whether is local.
        """
        if not isinstance(
            target_type, (astx.ListType, astx.Bytes, astx.RuntimeSetType)
        ):
            return
        field_store = symbol.kind == "class_field" and isinstance(
            target_type, astx.ListType
        )
        self._semantic(node).lifecycle_field_store = field_store
        if field_store:
            self._set_type(node, astx.NoneType())
        if not is_local and not field_store:
            self.context.diagnostics.add(
                f"cannot assign list storage to field '{target_name}': "
                "object-field ownership and destruction are not supported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return

        target_ownership = symbol_resource_ownership(symbol)
        value_ownership = resource_ownership(value)
        if not field_store and (
            target_ownership is None
            or target_ownership.kind is not OwnershipKind.OWNED
        ):
            self.context.diagnostics.add(
                f"cannot replace list '{target_name}' because its storage "
                "is not locally owned",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        source = local_list_move_source(value)
        if value_ownership is None or (
            value_ownership.kind is not OwnershipKind.OWNED and source is None
        ):
            self.context.diagnostics.add(
                f"assignment to list '{target_name}' requires an owned "
                "value; borrowed and static list copies are not supported",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return

        source_id = source.symbol_id if source is not None else None
        if source is not None and source_id != symbol.symbol_id:
            if not check_borrow_access(
                self.context, source, value, write=True, read_checked=True
            ):
                return
        if (
            source_id != symbol.symbol_id
            and symbol.symbol_id in self.context.active_list_iteration_owners
        ):
            self.context.diagnostics.add(
                f"cannot replace list '{target_name}' while it is being "
                "iterated; move the replacement after the loop or use a "
                "different binding",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if (
            source is not None
            and source_id != symbol.symbol_id
            and source_id in self.context.active_list_iteration_owners
        ):
            self.context.diagnostics.add(
                f"cannot move list '{source.name}' while it is being iterated",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return

        if source is None:
            self._set_resource_ownership(
                value,
                transfer_resource_ownership(
                    value_ownership,
                    owner_symbol_id=symbol.symbol_id,
                    transfer_kind=OwnershipTransferKind.MOVE,
                ),
            )
        elif source_id != symbol.symbol_id:
            self.context.local_list_moves += 1
        self._semantic(node).resolved_resource_store = list_resource_ownership(
            OwnershipKind.OWNED,
            owner_symbol_id=symbol.symbol_id,
            source_symbol_id=source_id,
            transfer_kind=OwnershipTransferKind.MOVE,
        )
        self._set_resource_ownership(
            node,
            list_resource_ownership(
                OwnershipKind.BORROWED,
                owner_symbol_id=symbol.symbol_id,
                transfer_kind=OwnershipTransferKind.BORROW,
            ),
        )

    def _resolve_string_assignment_ownership(
        self,
        node: astx.AST,
        value: astx.AST,
        symbol: SemanticSymbol,
        *,
        target_name: str,
        target_type: astx.DataType | None,
        is_local: bool,
        copy_borrowed: bool = False,
    ) -> None:
        """
        title: Validate and record one string pointer replacement.
        parameters:
          node: Syntax node to process.
          value: Value to process.
          symbol: Resolved symbol for the operation.
          target_name: Name of target.
          target_type: Destination type for the conversion.
          is_local: Whether is local.
          copy_borrowed: Preserve borrowed values in implicit loop updates
            by copying into the loop's owned slot.
        """
        if not is_string_type(target_type):
            return
        value_ownership = resource_ownership(value)
        if value_ownership is None:
            self.context.diagnostics.add(
                f"string assignment to '{target_name}' is missing value "
                "ownership metadata",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        value_kind = value_ownership.kind
        transfer = OwnershipTransferKind.NONE
        source_id: str | None = None
        if value_kind is OwnershipKind.BORROWED:
            source = self._semantic(value).resolved_symbol
            source_ownership = symbol_resource_ownership(source)
            if source_ownership is not None and source is not None:
                source_id = source.symbol_id
                if source_ownership.kind is OwnershipKind.STATIC:
                    value_kind = OwnershipKind.STATIC
                elif source_ownership.kind in {
                    OwnershipKind.OWNED,
                    OwnershipKind.OWNED_OR_STATIC,
                }:
                    value_kind = OwnershipKind.OWNED
                    transfer = OwnershipTransferKind.COPY
            if value_kind is OwnershipKind.BORROWED and copy_borrowed:
                value_kind = OwnershipKind.OWNED
                transfer = OwnershipTransferKind.COPY
        elif value_kind is OwnershipKind.OWNED:
            transfer = OwnershipTransferKind.MOVE
        if not is_local:
            if value_kind is OwnershipKind.OWNED:
                self.context.diagnostics.add(
                    f"cannot assign owned string storage to field "
                    f"'{target_name}': object-field destruction is not "
                    "supported",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            return

        target_ownership = symbol_resource_ownership(symbol)
        if target_ownership is None or not (
            value_kind is not OwnershipKind.BORROWED
            and (
                target_ownership.kind is OwnershipKind.OWNED_OR_STATIC
                or target_ownership.kind is value_kind
            )
        ):
            self.context.diagnostics.add(
                f"assignment to string '{target_name}' requires a local "
                "string or compatible static storage",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return

        if transfer is OwnershipTransferKind.MOVE:
            self._set_resource_ownership(
                value,
                transfer_resource_ownership(
                    value_ownership,
                    owner_symbol_id=symbol.symbol_id,
                    transfer_kind=transfer,
                ),
            )
        self._semantic(
            node
        ).resolved_resource_store = string_resource_ownership(
            value_kind,
            owner_symbol_id=symbol.symbol_id,
            source_symbol_id=source_id,
            transfer_kind=transfer,
        )
        self._set_resource_ownership(
            node,
            string_resource_ownership(
                OwnershipKind.BORROWED,
                owner_symbol_id=symbol.symbol_id,
                transfer_kind=OwnershipTransferKind.BORROW,
            ),
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.VariableAssignment) -> None:
        """
        title: Visit VariableAssignment nodes.
        parameters:
          node: Syntax node to process.
        """
        self._semantic(node).resolved_resource_store = None
        symbol = self.context.scopes.resolve(node.name)
        contextualize_literal(
            node.value, symbol.type_ if symbol is not None else None
        )
        self.visit(node.value)
        if symbol is None:
            self.context.diagnostics.add(
                f"cannot assign to unresolved name '{node.name}'",
                node=node,
                code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
            )
            return
        if not check_borrow_access(self.context, symbol, node, write=True):
            return
        if isinstance(symbol.type_, (astx.SequenceType, astx.GeneratorType)):
            self.context.diagnostics.add(
                "sequence borrows and iterator bindings cannot be reassigned",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if not symbol.is_mutable:
            self.context.diagnostics.add(
                f"Cannot assign to '{node.name}': declared as constant",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_ASSIGNMENT_TARGET,
            )
        if self._require_value_expression(
            node.value,
            context=f"Assignment to '{node.name}'",
        ):
            validate_assignment(
                self.context.diagnostics,
                target_name=node.name,
                target_type=symbol.type_,
                value_type=self._expr_type(node.value),
                node=node,
            )
        self._set_symbol(node, symbol)
        self._set_assignment(node, symbol)
        self._set_type(node, symbol.type_)
        self._resolve_list_assignment_ownership(
            node,
            node.value,
            symbol,
            target_name=node.name,
            target_type=symbol.type_,
            is_local=True,
        )
        self._resolve_string_assignment_ownership(
            node,
            node.value,
            symbol,
            target_name=node.name,
            target_type=symbol.type_,
            is_local=True,
        )
