"""
title: Declaration block visitors.
summary: Handle modules, blocks, and local variable declarations
  during declaration analysis.
"""

from __future__ import annotations

from typing import cast

import astx

from irx.analysis.arrow_conversion import arrow_local
from irx.analysis.borrows import check_borrow_access, resolve_borrow_source
from irx.analysis.class_lifecycle import class_local
from irx.analysis.file_io import resolve_file_local
from irx.analysis.flow import flow_outcomes
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.inference import resolve_initializer_type
from irx.analysis.local_moves import LocalOwnershipCheck, OwnershipState
from irx.analysis.module_initialization import CallableStartupSlot
from irx.analysis.module_storage import resolve_module_storage
from irx.analysis.ownership import (
    list_resource_ownership,
    local_list_move_source,
    resource_ownership,
    string_resource_ownership,
    symbol_resource_ownership,
    transfer_resource_ownership,
)
from irx.analysis.resolved_nodes import (
    FailedInferenceType,
    OwnershipKind,
    OwnershipTransferKind,
    ResolvedBorrow,
    ResolvedGeneratorFunction,
    ResourceKind,
    ResourceOwnership,
    SemanticSymbol,
)
from irx.analysis.types import (
    class_resource_kind,
    is_boolean_type,
    is_numeric_type,
    is_sequence_element,
    is_string_type,
    same_type,
)
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@typechecked
class DeclarationBlockVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Declaration visitors for modules, blocks, and local declarations
    """

    def _resolve_local_resource_ownership(
        self,
        node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
        symbol: SemanticSymbol,
    ) -> None:
        """
        title: Attach the ownership contract for one local declaration.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        """
        self._semantic(node).resource_ownership = None
        function = self.context.current_function
        if (
            function is not None
            and isinstance(
                function.signature.metadata.get("generator"),
                ResolvedGeneratorFunction,
            )
            and not (
                is_numeric_type(symbol.type_)
                or is_boolean_type(symbol.type_)
                or is_sequence_element(symbol.type_)
                or isinstance(
                    symbol.type_,
                    (
                        astx.ListType,
                        astx.Bytes,
                        astx.RuntimeSetType,
                        astx.GeneratorType,
                    ),
                )
                or is_string_type(symbol.type_)
            )
        ):
            self.context.diagnostics.add(
                "non-scalar locals in generators require lifecycle cleanup",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if isinstance(symbol.type_, astx.DataFrameType | astx.SeriesType):
            arrow_local(cast(SemanticAnalyzerCore, self), node, symbol)
            return
        if isinstance(node, CallableStartupSlot):
            # Module startup assigns this initially empty slot. The entry
            # wrapper releases its receiver after main or failed startup.
            return
        if class_resource_kind(symbol.type_) is not None:
            class_local(cast(SemanticAnalyzerCore, self), node, symbol)
            return
        if isinstance(symbol.type_, astx.FileType):
            resolve_file_local(cast(SemanticAnalyzerCore, self), node, symbol)
            return
        if is_string_type(symbol.type_):
            self._resolve_local_string_ownership(node, symbol)
            return
        if isinstance(symbol.type_, astx.GeneratorType):
            ownership = resource_ownership(node.value)
            function = self.context.current_function
            if (
                ownership is None
                or ownership.kind is not OwnershipKind.OWNED
                or function is None
                or isinstance(
                    function.signature.metadata.get("generator"),
                    ResolvedGeneratorFunction,
                )
            ):
                self.context.diagnostics.add(
                    "generator locals require a fresh owned iterator "
                    "in an ordinary function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return
            assert node.value is not None
            self._set_resource_ownership(
                node.value,
                transfer_resource_ownership(
                    ownership,
                    owner_symbol_id=symbol.symbol_id,
                    transfer_kind=OwnershipTransferKind.MOVE,
                ),
            )
            self._set_resource_ownership(
                node,
                ResourceOwnership(
                    ResourceKind.GENERATOR,
                    OwnershipKind.OWNED,
                    owner_symbol_id=symbol.symbol_id,
                ),
            )
            return
        if not isinstance(
            symbol.type_, (astx.ListType, astx.Bytes, astx.RuntimeSetType)
        ):
            return
        function = self.context.current_function
        if function is None:
            self.context.diagnostics.add(
                f"module-level owned list '{node.name}' requires module "
                "lifecycle cleanup, which is not supported yet",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        generator = function.signature.metadata.get("generator")
        is_generator = isinstance(generator, ResolvedGeneratorFunction)

        value = node.value
        if value is None or isinstance(value, astx.Undefined):
            if is_generator:
                self.context.diagnostics.add(
                    "owned list locals in generators require generator "
                    "lifecycle cleanup, which is not supported yet",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return
            self._set_resource_ownership(
                node,
                list_resource_ownership(
                    OwnershipKind.OWNED,
                    owner_symbol_id=symbol.symbol_id,
                ),
            )
            return

        initializer_ownership = resource_ownership(value)
        if initializer_ownership is None:
            self.context.diagnostics.add(
                f"list initializer for '{node.name}' is missing ownership "
                "metadata",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if initializer_ownership.kind is OwnershipKind.BORROWED:
            source = local_list_move_source(value)
            if source is None:
                self.context.diagnostics.add(
                    f"list initializer for '{node.name}' would copy borrowed "
                    "storage; local list copies are not supported",
                    node=value,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                    notes=("create a new list or move an owned local",),
                )
                return
            if not check_borrow_access(
                self.context, source, value, write=True, read_checked=True
            ):
                return
            if source.symbol_id in self.context.active_list_iteration_owners:
                self.context.diagnostics.add(
                    f"cannot move list '{source.name}' while it is "
                    "being iterated",
                    node=value,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return
            self.context.local_list_moves += 1
            self._semantic(
                node
            ).resolved_resource_store = list_resource_ownership(
                OwnershipKind.OWNED,
                owner_symbol_id=symbol.symbol_id,
                source_symbol_id=source.symbol_id,
                transfer_kind=OwnershipTransferKind.MOVE,
            )
        if initializer_ownership.kind is OwnershipKind.STATIC:
            self.context.diagnostics.add(
                f"static list storage cannot initialize dynamic list local "
                f"'{node.name}'",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                notes=(
                    "use the literal directly for indexing or iteration, or "
                    "initialize the local from a dynamic list producer",
                ),
            )
            return
        if is_generator:
            self.context.diagnostics.add(
                "owned list locals in generators require generator "
                "lifecycle cleanup, which is not supported yet",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return

        if initializer_ownership.kind is OwnershipKind.OWNED:
            self._set_resource_ownership(
                value,
                transfer_resource_ownership(
                    initializer_ownership,
                    owner_symbol_id=symbol.symbol_id,
                    transfer_kind=OwnershipTransferKind.MOVE,
                ),
            )
        self._set_resource_ownership(
            node,
            list_resource_ownership(
                OwnershipKind.OWNED,
                owner_symbol_id=symbol.symbol_id,
            ),
        )

    def _resolve_local_string_ownership(
        self,
        node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
        symbol: SemanticSymbol,
    ) -> None:
        """
        title: Attach the ownership contract for one local string declaration.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        """
        function = self.context.current_function
        is_generator = function is not None and isinstance(
            function.signature.metadata.get("generator"),
            ResolvedGeneratorFunction,
        )
        tracks_storage = (
            function is not None and not is_generator and symbol.is_mutable
        )
        static_binding = (
            OwnershipKind.OWNED_OR_STATIC
            if tracks_storage
            else OwnershipKind.STATIC
        )

        value = node.value
        if value is None or isinstance(value, astx.Undefined):
            self._set_resource_ownership(
                node,
                string_resource_ownership(
                    static_binding,
                    owner_symbol_id=symbol.symbol_id,
                ),
            )
            return

        initializer_ownership = resource_ownership(value)
        if initializer_ownership is None:
            self.context.diagnostics.add(
                f"string initializer for '{node.name}' is missing ownership "
                "metadata",
                node=value,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if initializer_ownership.kind is OwnershipKind.BORROWED:
            source_symbol = getattr(
                getattr(value, "semantic", None),
                "resolved_symbol",
                None,
            )
            source_ownership = (
                symbol_resource_ownership(source_symbol)
                if isinstance(source_symbol, SemanticSymbol)
                else None
            )
            if (
                isinstance(source_symbol, SemanticSymbol)
                and source_ownership is not None
                and source_ownership.kind is OwnershipKind.STATIC
            ):
                self._set_resource_ownership(
                    node,
                    string_resource_ownership(
                        static_binding,
                        owner_symbol_id=symbol.symbol_id,
                        source_symbol_id=source_symbol.symbol_id,
                    ),
                )
                return
            if source_ownership is None or source_ownership.kind not in {
                OwnershipKind.OWNED,
                OwnershipKind.OWNED_OR_STATIC,
            }:
                self.context.diagnostics.add(
                    f"string initializer for '{node.name}' would alias "
                    "borrowed storage",
                    node=value,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                    notes=("initialize from a literal or a local string",),
                )
                return
            initializer_ownership = string_resource_ownership(
                OwnershipKind.OWNED,
                owner_symbol_id=symbol.symbol_id,
                transfer_kind=OwnershipTransferKind.COPY,
            )
        if initializer_ownership.kind is OwnershipKind.STATIC:
            self._set_resource_ownership(
                node,
                string_resource_ownership(
                    static_binding,
                    owner_symbol_id=symbol.symbol_id,
                    source_symbol_id=initializer_ownership.source_symbol_id,
                ),
            )
            return

        if function is None:
            self.context.diagnostics.add(
                f"module-level owned string '{node.name}' requires module "
                "lifecycle cleanup, which is not supported yet",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if is_generator:
            self.context.diagnostics.add(
                "owned string locals in generators require generator "
                "lifecycle cleanup, which is not supported yet",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return

        self._set_resource_ownership(
            value,
            transfer_resource_ownership(
                initializer_ownership,
                owner_symbol_id=symbol.symbol_id,
                transfer_kind=(
                    OwnershipTransferKind.COPY
                    if initializer_ownership.transfer_kind
                    is OwnershipTransferKind.COPY
                    else OwnershipTransferKind.MOVE
                ),
            ),
        )
        self._set_resource_ownership(
            node,
            string_resource_ownership(
                (
                    OwnershipKind.OWNED_OR_STATIC
                    if tracks_storage
                    else OwnershipKind.OWNED
                ),
                owner_symbol_id=symbol.symbol_id,
            ),
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, module: astx.Module) -> None:
        """
        title: Visit Module nodes.
        parameters:
          module: Module to process.
        """
        with self.context.in_module(module.name):
            self.analyze_module_contents(module, predeclared=False)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, block: astx.Block) -> None:
        """
        title: Visit Block nodes.
        summary: Check resolved ownership operations on the function body.
        parameters:
          block: Block of statements.
        """
        function = self.context.current_function
        definition = function.definition if function is not None else None
        moves = self.context.local_list_moves
        self._set_type(block, None)
        self._predeclare_block_structs(block)
        for node in block.nodes:
            if isinstance(node, astx.Block):
                with self.context.scope("block"):
                    self.visit(node)
            else:
                self.visit(node)
        self._semantic(block).flow_outcomes = flow_outcomes(block)
        if (
            definition is not None
            and definition.body is block
            and (
                self.context.local_list_moves != moves
                or self.context.borrow_accesses
            )
        ):
            LocalOwnershipCheck(
                self.context.diagnostics, self.context.borrow_accesses
            ).visit(block, OwnershipState())

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.BorrowDeclaration) -> None:
        """
        title: Bind a local name to a validated source place.
        parameters:
          node: Borrow declaration to resolve.
        """
        info = self._semantic(node)
        info.resolved_borrow = None
        info.resolved_symbol = None
        place = resolve_borrow_source(
            cast(SemanticAnalyzerCore, self), node.value, node.access
        )
        if place is not None and not isinstance(node.type_, astx.InferredType):
            declared = self._resolve_declared_type(node.type_, node=node)
            if isinstance(declared, FailedInferenceType):
                place = None
            elif not same_type(declared, place.type_):
                self.context.diagnostics.add(
                    "a borrow must have the exact type of its source place",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                place = None
        scope = self.context.scopes.current
        if scope is None:
            return
        target = self.registry.declare_local(
            node.name,
            place.type_ if place is not None else FailedInferenceType(),
            is_mutable=node.access is astx.BorrowAccess.exclusive,
            declaration=node,
            kind="borrow",
        )
        if scope.symbols.get(node.name) is target:
            self._set_symbol(node, target)
            if place is not None:
                scope.borrows.add(target.symbol_id)
                info.resolved_borrow = ResolvedBorrow(
                    target, place, node.access
                )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.BorrowRetarget) -> None:
        """
        title: Validate a new place before ending the original borrow.
        parameters:
          node: Borrow retargeting statement to resolve.
        """
        info = self._semantic(node)
        info.resolved_borrow = None
        self._set_type(node, None)
        target = self.context.scopes.resolve(node.target.name)
        if target is None or not isinstance(
            target.declaration, astx.BorrowDeclaration
        ):
            self.context.diagnostics.add(
                "retargeting requires an existing borrow binding",
                node=node.target,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if isinstance(target.type_, FailedInferenceType):
            return
        if not any(
            target.symbol_id in scope.borrows
            for scope in self.context.scopes.function_scopes
        ):
            self.context.diagnostics.add(
                "retargeting requires a borrow declared in this function",
                node=node.target,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        if (
            target.declaration.mutability is astx.MutabilityKind.constant
            or target.declaration.access is not node.access
        ):
            self.context.diagnostics.add(
                "retargeting requires a mutable binding and the original "
                "borrow mode",
                node=node.target,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return
        place = resolve_borrow_source(
            cast(SemanticAnalyzerCore, self),
            node.source,
            node.access,
            retarget=target,
        )
        if place is None:
            return
        if not same_type(target.type_, place.type_):
            self.context.diagnostics.add(
                "retargeting requires the original source type",
                node=node.source,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return
        borrow = ResolvedBorrow(target, place, node.access)
        info.resolved_borrow = borrow
        self._set_symbol(node.target, target)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(
        self, node: astx.VariableDeclaration | astx.InlineVariableDeclaration
    ) -> None:
        """
        title: Resolve declaration types before storage publication.
        parameters:
          node: Syntax node to process.
        """
        analyzer = cast(SemanticAnalyzerCore, self)
        self._semantic(node).resolved_resource_store = None
        resolved_type = resolve_initializer_type(analyzer, node)
        if resolved_type is None:
            return
        symbol = self.registry.declare_local(
            node.name,
            resolved_type,
            is_mutable=node.mutability != astx.MutabilityKind.constant,
            declaration=node,
        )
        self._set_symbol(node, symbol)
        if isinstance(resolved_type, FailedInferenceType) or isinstance(
            self._expr_type(node.value), FailedInferenceType
        ):
            return
        self._resolve_local_resource_ownership(node, symbol)
        resolve_module_storage(analyzer, node, symbol)
