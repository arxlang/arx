"""
title: Variable visitor mixins for llvmliteir.
"""

from typing import TYPE_CHECKING, Any, cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import (
    OwnershipKind,
    OwnershipTransferKind,
    ResourceKind,
    SemanticInfo,
)
from irx.analysis.types import class_resource_kind, is_string_type
from irx.builder.core import (
    VisitorCore,
    semantic_assignment_key,
    semantic_symbol_key,
)
from irx.builder.diagnostics import (
    raise_lowering_error,
    raise_lowering_internal_error,
    require_semantic_metadata,
)
from irx.builder.list_storage import list_storage_call, owns_receivers
from irx.builder.lowering.classes import ClassVisitorMixin
from irx.builder.lowering.collection_access import lower_collection_access
from irx.builder.lowering.metadata import lower_metadata_query
from irx.builder.runtime import safe_pop
from irx.builder.state import CleanupAction
from irx.builder.text_cache import (
    bind_text_query_cache,
    clear_text_query_caches,
)
from irx.builtins.collections.list import (
    LIST_DESTROY_SYMBOL,
)
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.backend import Visitor


@typechecked
class VariableVisitorMixin(ClassVisitorMixin):
    """
    title: Lower variable declarations and references to LLVM.
    """

    @private
    def register_generator_cleanup(
        self,
        node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
        storage: ir.Value,
    ) -> None:
        """
        title: Release one validated lexical owner of scalar iterator state.
        parameters:
          node: Syntax node to process.
          storage: Storage.
        """
        if not isinstance(self._resolved_ast_type(node), astx.GeneratorType):
            return
        ownership = require_semantic_metadata(
            resource_ownership(node),
            node=node,
            metadata="resource_ownership",
            context="generator local cleanup",
        )
        owner = require_semantic_metadata(
            ownership.owner_symbol_id,
            node=node,
            metadata="owner_symbol_id",
            context="generator local cleanup",
        )
        free = self.require_runtime_symbol("libc", "free")

        def release_iterator() -> None:
            """
            title: Drop the lexical owner of a scalar-only generator.
            """
            value = self._llvm.ir_builder.load(storage)
            frame = self._llvm.ir_builder.extract_value(value, 0)
            self._llvm.ir_builder.call(free, [frame])

        self.cleanup_stack.append(
            CleanupAction(
                release_iterator,
                owner_symbol_id=owner,
                fallible=False,
            )
        )

    def _register_owned_list_cleanup(
        self,
        node: astx.VariableDeclaration
        | astx.InlineVariableDeclaration
        | astx.Identifier,
        list_ptr: ir.Value,
    ) -> None:
        """
        title: Register lexical cleanup for one semantically owned list local.
        parameters:
          node: Syntax node to process.
          list_ptr: List ptr.
        """
        if not isinstance(
            self._resolved_ast_type(node),
            (astx.ListType, astx.Bytes, astx.RuntimeSetType),
        ):
            return

        ownership = resource_ownership(node)
        if ownership is None:
            raise_lowering_internal_error(
                f"list declaration '{node.name}' is missing ownership "
                "metadata",
                node=node,
            )
        if ownership.kind is OwnershipKind.STATIC:
            return
        if ownership.kind is not OwnershipKind.OWNED:
            raise_lowering_internal_error(
                f"list declaration '{node.name}' reached lowering with "
                f"unsupported {ownership.kind.value} storage",
                node=node,
            )
        if ownership.owner_symbol_id is None:
            raise_lowering_internal_error(
                f"owned list declaration '{node.name}' is missing its "
                "semantic owner id",
                node=node,
            )
        if self._current_generator_frame_ptr is not None:
            raise_lowering_internal_error(
                "owned list locals in generator frames require generator "
                "lifecycle cleanup",
                node=node,
            )

        list_type = self._resolved_ast_type(node)

        def destroy_list() -> None:
            """
            title: Destroy the captured list storage.
            """
            list_storage_call(
                self, node, list_type, LIST_DESTROY_SYMBOL, [list_ptr]
            )

        self.cleanup_stack.append(
            CleanupAction(
                destroy_list,
                owner_symbol_id=ownership.owner_symbol_id,
                fallible=owns_receivers(list_type),
            )
        )

    def _register_owned_string_cleanup(
        self,
        node: astx.VariableDeclaration
        | astx.InlineVariableDeclaration
        | astx.Identifier,
        string_ptr: ir.Value,
    ) -> None:
        """
        title: Register lexical cleanup for one semantically owned string.
        parameters:
          node: Syntax node to process.
          string_ptr: String ptr.
        """
        if not is_string_type(self._resolved_ast_type(node)):
            return
        ownership = resource_ownership(node)
        if ownership is None:
            raise_lowering_internal_error(
                f"string declaration '{node.name}' is missing ownership "
                "metadata",
                node=node,
            )
        if ownership.kind is OwnershipKind.STATIC:
            return
        if (
            ownership.resource_kind is not ResourceKind.STRING
            or ownership.kind
            not in {OwnershipKind.OWNED, OwnershipKind.OWNED_OR_STATIC}
            or ownership.owner_symbol_id is None
        ):
            raise_lowering_internal_error(
                f"string declaration '{node.name}' reached lowering with "
                "an invalid ownership contract",
                node=node,
            )
        if self._current_generator_frame_ptr is not None:
            raise_lowering_internal_error(
                "owned string locals in generator frames require generator "
                "lifecycle cleanup",
                node=node,
            )

        cleanup_ptr = string_ptr
        if ownership.kind is OwnershipKind.OWNED_OR_STATIC:
            # This slot contains only heap storage. A null entry means the
            # binding currently points to a literal or other static data.
            pointee = self._llvm.INT8_TYPE.as_pointer()
            cleanup_ptr = self.create_entry_block_alloca(
                f"{node.name}.owned_string", pointee
            )
            info = resource_ownership(
                node.value if not isinstance(node, astx.Identifier) else None
            )
            owned = (
                self._llvm.ir_builder.load(string_ptr)
                if info is not None and info.kind is OwnershipKind.OWNED
                else ir.Constant(pointee, None)
            )
            self._llvm.ir_builder.store(owned, cleanup_ptr)
            self.named_values[f"string.owner:{ownership.owner_symbol_id}"] = (
                cleanup_ptr
            )

        free_fn = self.require_runtime_symbol("libc", "free")

        def destroy_string() -> None:
            """
            title: Release the current heap generation of the local string.
            """
            pointer = self._llvm.ir_builder.load(
                cleanup_ptr, name=f"{node.name}_string_cleanup"
            )
            if ownership.kind is OwnershipKind.OWNED_OR_STATIC:
                self.release_string_generation(pointer)
            else:
                self._llvm.ir_builder.call(free_fn, [pointer])

        self.cleanup_stack.append(
            CleanupAction(
                destroy_string,
                owner_symbol_id=ownership.owner_symbol_id,
                fallible=False,
            )
        )

    @private
    def release_string_generation(self, pointer: ir.Value) -> None:
        """
        title: Release a heap generation when a string binding owns one.
        parameters:
          pointer: Heap address or null for a static generation.
        """
        builder = self._llvm.ir_builder
        owned = builder.icmp_unsigned(
            "!=", pointer, ir.Constant(pointer.type, None)
        )
        with builder.if_then(owned):
            free = self.require_runtime_symbol("libc", "free")
            builder.call(free, [pointer])

    @private
    def store_local_resource(
        self, node: astx.AST, address: ir.Value, value: ir.Value
    ) -> ir.Value:
        """
        title: Commit a prepared local assignment using its ownership plan.
        parameters:
          node: Assignment with resolved resource storage.
          address: Address of the destination binding.
          value: Evaluated and converted new value.
        returns: The value stored in the destination.
        """
        semantic = getattr(node, "semantic", None)
        store = (
            semantic.resolved_resource_store
            if isinstance(semantic, SemanticInfo)
            else None
        )
        if store is not None and store.resource_kind in {
            ResourceKind.LIST,
            ResourceKind.STRING,
        }:
            if store.source_symbol_id == store.owner_symbol_id:
                return value
            if store.resource_kind is ResourceKind.LIST:
                self.clear_moved_list(node, value, store.source_symbol_id)
                list_type = self._resolved_ast_type(node)
                if not owns_receivers(list_type):
                    list_storage_call(
                        self, node, list_type, LIST_DESTROY_SYMBOL, [address]
                    )
                    self._llvm.ir_builder.store(value, address)
                    return value
                previous = self.create_entry_block_alloca(
                    "replaced.list", value.type
                )
                self._llvm.ir_builder.store(
                    self._llvm.ir_builder.load(address), previous
                )
                self._llvm.ir_builder.store(value, address)
                list_storage_call(
                    self,
                    node,
                    list_type,
                    LIST_DESTROY_SYMBOL,
                    [previous],
                )
                return value
            else:
                if store.transfer_kind is OwnershipTransferKind.COPY:
                    value = self._copy_string_to_heap(node, value)
                clear_text_query_caches(cast(VisitorCore, self), address)
                cleanup_ptr = self.named_values.get(
                    f"string.owner:{store.owner_symbol_id}"
                )
                if cleanup_ptr is not None:
                    self.release_string_generation(
                        self._llvm.ir_builder.load(cleanup_ptr)
                    )
                elif store.kind is OwnershipKind.OWNED:
                    free = self.require_runtime_symbol("libc", "free")
                    self._llvm.ir_builder.call(
                        free, [self._llvm.ir_builder.load(address)]
                    )
                if cleanup_ptr is not None:
                    self._llvm.ir_builder.store(
                        value
                        if store.kind is OwnershipKind.OWNED
                        else ir.Constant(value.type, None),
                        cleanup_ptr,
                    )
        self._llvm.ir_builder.store(value, address)
        return value

    @private
    def clear_moved_list(
        self, node: astx.AST, value: ir.Value, source_id: str | None
    ) -> None:
        """
        title: Disarm the original list cleanup after a named move.
        parameters:
          node: Syntax node to process.
          value: Evaluated list descriptor.
          source_id: Resolved source binding, if named.
        """
        if source_id is None:
            return
        source = self.named_values.get(source_id)
        if source is None:
            raise_lowering_internal_error(
                "list move has no resolved source storage", node=node
            )
        self._llvm.ir_builder.store(ir.Constant(value.type, None), source)

    @private
    def prepare_local_initializer(
        self,
        node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
        value: ir.Value,
    ) -> ir.Value:
        """
        title: Prepare a resolved ownership transfer for a new binding.
        parameters:
          node: Declaration with the analyzed initializer.
          value: Evaluated and converted initial value.
        returns: Initial value ready to own its storage.
        """
        semantic = getattr(node, "semantic", None)
        store = (
            semantic.resolved_resource_store
            if isinstance(semantic, SemanticInfo)
            else None
        )
        if store is not None and store.resource_kind is ResourceKind.LIST:
            self.clear_moved_list(node, value, store.source_symbol_id)
        ownership = resource_ownership(node.value)
        if (
            ownership is not None
            and ownership.resource_kind is ResourceKind.STRING
            and ownership.transfer_kind is OwnershipTransferKind.COPY
        ):
            return self._copy_string_to_heap(node, value)
        return value

    @private
    def lower_function_reference(self, node: astx.AST) -> bool:
        """
        title: Emit the address of an analyzed function definition.
        parameters:
          node: Reference to the function.
        returns: Whether the node produced a function value.
        """
        info = getattr(node, "semantic", None)
        if not isinstance(info, SemanticInfo) or not isinstance(
            info.resolved_type, astx.CallableType
        ):
            return False
        if info.resolved_function is None:
            return False
        from irx.builder.lowering.functions import FunctionVisitorMixin  # noqa: PLC0415

        self.result_stack.append(
            cast(FunctionVisitorMixin, self).plain_callable_value(
                info.resolved_function, info.resolved_type
            )
        )
        return True

    @VisitorCore.visit.dispatch
    def visit(self, expr: astx.VariableAssignment) -> None:
        """
        title: Visit VariableAssignment nodes.
        parameters:
          expr: Expression to process.
        """
        var_name = expr.name
        var_key = semantic_assignment_key(expr, var_name)

        if var_key in self.const_vars:
            raise_lowering_internal_error(
                f"assignment to constant '{var_name}' reached lowering",
                node=expr,
            )

        self.visit(expr.value)
        llvm_value = safe_pop(self.result_stack)
        if llvm_value is None:
            raise Exception("codegen: Invalid value in VariableAssignment.")
        llvm_value = self._cast_ast_value(
            llvm_value,
            source_type=self._resolved_ast_type(expr.value),
            target_type=self._resolved_ast_type(expr),
        )

        llvm_var = self.named_values.get(var_key)
        if not llvm_var:
            raise_lowering_internal_error(
                f"assignment target '{var_name}' has no resolved storage",
                node=expr,
            )

        address = self.binding_address(expr, llvm_var)
        self.result_stack.append(
            self.store_local_resource(expr, address, llvm_value)
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.Identifier) -> None:
        """
        title: Visit Identifier nodes.
        parameters:
          node: Syntax node to process.
        """
        info = getattr(node, "semantic", None)
        if isinstance(info, SemanticInfo) and info.static_metadata is not None:
            self.visit(info.static_metadata)
            return
        symbol_key = semantic_symbol_key(node, node.name)
        expr_var = self.named_values.get(symbol_key)
        if expr_var:
            address = self.binding_address(node, expr_var)
            result = self._llvm.ir_builder.load(address, node.name)
            self.result_stack.append(result)
            return

        if self.lower_function_reference(node):
            return
        namespace_value = self._namespace_value(node)
        if namespace_value is not None:
            self.result_stack.append(namespace_value)
            return

        raise_lowering_internal_error(
            f"identifier '{node.name}' has no resolved storage", node=node
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.FieldAccess) -> None:
        """
        title: Visit FieldAccess nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        if self.lower_function_reference(node):
            return
        if lower_metadata_query(
            cast(VisitorCore, self), node
        ) or lower_collection_access(self, node):
            return
        namespace_value = self._namespace_value(node)
        if namespace_value is not None:
            self.visit(node.value)
            _ = safe_pop(self.result_stack)
            self.result_stack.append(namespace_value)
            return

        resolved_module_member_access = getattr(
            getattr(node, "semantic", None),
            "resolved_module_member_access",
            None,
        )
        if resolved_module_member_access is not None:
            raise_lowering_error(
                "module namespace member references are lowerable only when "
                "they resolve to nested namespaces or are used in call "
                "position",
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
                node=node,
                hint=(
                    "use namespace.member(...) for callable members, or "
                    "return/bind a namespace-valued member instead"
                ),
            )

        if (
            isinstance(node.value, astx.FieldAccess)
            and getattr(
                getattr(node, "semantic", None),
                "resolved_class_field_access",
                None,
            )
            is None
        ):
            parent_ptr = self._field_address(node.value)
            parent_value = self._llvm.ir_builder.load(
                parent_ptr,
                f"{node.field_name}_parent",
            )
            resolved = getattr(
                getattr(node, "semantic", None),
                "resolved_field_access",
                None,
            )
            if resolved is None:
                raise Exception("codegen: unresolved field access.")
            result = self._llvm.ir_builder.extract_value(
                parent_value,
                resolved.field.index,
                node.field_name,
            )
            self.result_stack.append(result)
            return

        field_ptr = self._field_address(node)
        result = self._llvm.ir_builder.load(field_ptr, node.field_name)
        self.result_stack.append(self.class_field_value(node, result))

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.BaseFieldAccess) -> None:
        """
        title: Visit BaseFieldAccess nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        field_ptr = self._base_class_field_address(node)
        result = self._llvm.ir_builder.load(field_ptr, node.field_name)
        self.result_stack.append(self.class_field_value(node, result))

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.StaticFieldAccess) -> None:
        """
        title: Visit StaticFieldAccess nodes.
        parameters:
          node: Syntax node to process.
        """
        field_ptr = self._static_class_field_address(node)
        result = self._llvm.ir_builder.load(field_ptr, node.field_name)
        self.result_stack.append(result)

    @private
    def store_borrow_address(
        self, node: astx.BorrowDeclaration | astx.BorrowRetarget
    ) -> None:
        """
        title: Store a validated place address into its local borrow slot.
        parameters:
          node: Borrow declaration or retargeting statement.
        """
        info = getattr(node, "semantic", None)
        borrow = require_semantic_metadata(
            info.resolved_borrow if isinstance(info, SemanticInfo) else None,
            node=node,
            metadata="resolved_borrow",
            context="local borrow",
        )
        core = cast(VisitorCore, self)
        cleanup_depth = len(core.cleanup_stack)
        source = core.lower_borrow_place(node, borrow.place)
        # Complete fallible cleanup of index evaluation before committing
        # the new address. The source binding pins the address itself.
        core._emit_temporary_cleanups(cleanup_depth)
        slot: ir.Value | None
        if isinstance(node, astx.BorrowDeclaration):
            slot = self.create_entry_block_alloca(
                borrow.target.name + ".borrow", source.type
            )
            self.named_values[borrow.target.symbol_id] = slot
        else:
            slot = self.named_values.get(borrow.target.symbol_id)
            if slot is None:
                raise_lowering_internal_error(
                    "borrow binding has no resolved storage", node=node
                )
        self._llvm.ir_builder.store(source, slot)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.BorrowDeclaration) -> None:
        """
        title: Initialize the address stored by a local borrow.
        parameters:
          node: Borrow declaration.
        """
        self.store_borrow_address(node)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.BorrowRetarget) -> None:
        """
        title: Update the address stored by a local borrow.
        parameters:
          node: Borrow retargeting statement.
        """
        self.store_borrow_address(node)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.VariableDeclaration) -> None:
        """
        title: Visit VariableDeclaration nodes.
        summary: Consume analyzed concrete types while source annotations
          may remain inference requests.
        parameters:
          node: Syntax node to process.
        """
        symbol_key = semantic_symbol_key(node, node.name)
        existing_storage = self.named_values.get(symbol_key)
        if existing_storage and self._current_generator_frame_ptr is None:
            raise Exception(f"Identifier already declared: {node.name}")

        type_str = self._resolved_ast_type(node).__class__.__name__.lower()
        llvm_type = self._llvm_type_for_ast_type(self._resolved_ast_type(node))
        if llvm_type is None:
            raise Exception(
                f"codegen: Unknown LLVM type for variable '{node.name}'."
            )
        if node.value is not None and not isinstance(
            node.value, astx.Undefined
        ):
            self.visit(node.value)
            init_val = safe_pop(self.result_stack)
            if init_val is None:
                raise Exception("Initializer code generation failed.")
            init_val = self._cast_ast_value(
                init_val,
                source_type=self._resolved_ast_type(node.value),
                target_type=self._resolved_ast_type(node),
            )
            init_val = self.prepare_local_initializer(node, init_val)

            if type_str == "string":
                alloca = self.create_entry_block_alloca(
                    node.name, "stringascii"
                )
            elif existing_storage is not None:
                alloca = existing_storage
            else:
                alloca = self.create_entry_block_alloca(node.name, llvm_type)
            self._llvm.ir_builder.store(init_val, alloca)
        else:
            if type_str == "string":
                empty_str_type = ir.ArrayType(self._llvm.INT8_TYPE, 1)
                empty_str_global = ir.GlobalVariable(
                    self._llvm.module,
                    empty_str_type,
                    name=f"empty_str_{node.name}",
                )
                empty_str_global.linkage = "internal"
                empty_str_global.global_constant = True
                empty_str_global.initializer = ir.Constant(
                    empty_str_type, bytearray(b"\0")
                )
                init_val = self._llvm.ir_builder.gep(
                    empty_str_global,
                    [
                        ir.Constant(ir.IntType(32), 0),
                        ir.Constant(ir.IntType(32), 0),
                    ],
                    inbounds=True,
                )
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(
                        node.name, "stringascii"
                    )
                )
            elif isinstance(
                self._resolved_ast_type(node),
                (astx.StructType, astx.RangeType),
            ):
                init_val = ir.Constant(llvm_type, None)
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )
            elif isinstance(
                self._resolved_ast_type(node),
                (astx.ListType, astx.Bytes, astx.RuntimeSetType),
            ):
                init_val = cast(Any, self)._empty_list_value_for_type(
                    self._resolved_ast_type(node)
                )
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )
            elif class_resource_kind(
                self._resolved_ast_type(node)
            ) is not None or isinstance(
                self._resolved_ast_type(node),
                astx.DataFrameType | astx.SeriesType,
            ):
                init_val = ir.Constant(llvm_type, None)
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )
            elif isinstance(self._resolved_ast_type(node), astx.GeneratorType):
                init_val = ir.Constant(llvm_type, None)
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )
            elif isinstance(
                self._resolved_ast_type(node),
                astx.DataFrameType | astx.SeriesType,
            ):
                init_val = ir.Constant(llvm_type, None)
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )
            elif "float" in type_str:
                init_val = ir.Constant(self._llvm.get_data_type(type_str), 0.0)
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )
            else:
                init_val = ir.Constant(self._llvm.get_data_type(type_str), 0)
                alloca = (
                    existing_storage
                    if existing_storage is not None
                    else self.create_entry_block_alloca(node.name, llvm_type)
                )

            self._llvm.ir_builder.store(init_val, alloca)

        if node.mutability == astx.MutabilityKind.constant:
            self.const_vars.add(symbol_key)
        self.named_values[symbol_key] = alloca
        if isinstance(self._resolved_ast_type(node), astx.FileType):
            ownership = resource_ownership(node)
            if ownership is None or ownership.owner_symbol_id is None:
                raise_lowering_internal_error(
                    "file local is missing ownership", node=node
                )
            self.file_cleanup(node, init_val, ownership.owner_symbol_id)
        if class_resource_kind(
            self._resolved_ast_type(node)
        ) is not None or isinstance(
            self._resolved_ast_type(node), astx.DataFrameType | astx.SeriesType
        ):
            acquired = self.class_acquire(node, init_val)
            self._llvm.ir_builder.store(acquired, alloca)
            ownership = resource_ownership(node)
            assert ownership is not None
            self.class_cleanup(
                node, alloca, ownership.owner_symbol_id, storage=True
            )
        self._register_owned_list_cleanup(node, alloca)
        self.register_generator_cleanup(node, alloca)
        self._register_owned_string_cleanup(node, alloca)
        bind_text_query_cache(cast(VisitorCore, self), node, alloca)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.InlineVariableDeclaration) -> None:
        """
        title: Visit InlineVariableDeclaration nodes.
        summary: Consume analyzed concrete types while source annotations
          may remain inference requests.
        parameters:
          node: Syntax node to process.
        """
        symbol_key = semantic_symbol_key(node, node.name)
        existing_storage = self.named_values.get(symbol_key)
        if existing_storage and self._current_generator_frame_ptr is None:
            raise Exception(f"Identifier already declared: {node.name}")

        type_str = self._resolved_ast_type(node).__class__.__name__.lower()
        llvm_type = self._llvm_type_for_ast_type(self._resolved_ast_type(node))
        if llvm_type is None:
            raise Exception(
                "codegen: Unknown LLVM type for inline variable "
                f"'{node.name}'."
            )
        if node.value is not None:
            self.visit(node.value)
            init_val = safe_pop(self.result_stack)
            if init_val is None:
                raise Exception("Initializer code generation failed.")
            init_val = self._cast_ast_value(
                init_val,
                source_type=self._resolved_ast_type(node.value),
                target_type=self._resolved_ast_type(node),
            )
            init_val = self.prepare_local_initializer(node, init_val)
        elif isinstance(self._resolved_ast_type(node), astx.StructType):
            init_val = ir.Constant(llvm_type, None)
        elif isinstance(
            self._resolved_ast_type(node),
            (astx.ListType, astx.Bytes, astx.RuntimeSetType),
        ):
            init_val = cast(
                ir.Constant,
                cast(Any, self)._empty_list_value_for_type(
                    self._resolved_ast_type(node)
                ),
            )
        elif class_resource_kind(
            self._resolved_ast_type(node)
        ) is not None or isinstance(
            self._resolved_ast_type(node), astx.DataFrameType | astx.SeriesType
        ):
            init_val = ir.Constant(llvm_type, None)
        elif isinstance(self._resolved_ast_type(node), astx.GeneratorType):
            init_val = ir.Constant(llvm_type, None)
        elif isinstance(
            self._resolved_ast_type(node), astx.DataFrameType | astx.SeriesType
        ):
            init_val = ir.Constant(llvm_type, None)
        elif "float" in type_str:
            init_val = ir.Constant(self._llvm.get_data_type(type_str), 0.0)
        else:
            init_val = ir.Constant(self._llvm.get_data_type(type_str), 0)

        if type_str == "string":
            alloca = self.create_entry_block_alloca(node.name, "stringascii")
        elif existing_storage is not None:
            alloca = existing_storage
        else:
            alloca = self.create_entry_block_alloca(node.name, llvm_type)

        self._llvm.ir_builder.store(init_val, alloca)
        if node.mutability == astx.MutabilityKind.constant:
            self.const_vars.add(symbol_key)
        self.named_values[symbol_key] = alloca
        if isinstance(self._resolved_ast_type(node), astx.FileType):
            ownership = resource_ownership(node)
            if ownership is None or ownership.owner_symbol_id is None:
                raise_lowering_internal_error(
                    "file local is missing ownership", node=node
                )
            self.file_cleanup(node, init_val, ownership.owner_symbol_id)
        if class_resource_kind(
            self._resolved_ast_type(node)
        ) is not None or isinstance(
            self._resolved_ast_type(node), astx.DataFrameType | astx.SeriesType
        ):
            acquired = self.class_acquire(node, init_val)
            self._llvm.ir_builder.store(acquired, alloca)
            ownership = resource_ownership(node)
            assert ownership is not None
            self.class_cleanup(
                node, alloca, ownership.owner_symbol_id, storage=True
            )
        self._register_owned_list_cleanup(node, alloca)
        self.register_generator_cleanup(node, alloca)
        self._register_owned_string_cleanup(node, alloca)
        self.result_stack.append(init_val)
