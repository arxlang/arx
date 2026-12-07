"""
title: Dynamic-list visitor mixins for llvmliteir.
"""

from __future__ import annotations

from typing import Any, cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import (
    IterationKind,
    OwnershipKind,
    ResolvedIteration,
    ResolvedListEquality,
    ResolvedListStore,
    ResourceKind,
    SemanticInfo,
    StaticValueSequence,
)
from irx.analysis.types import bit_width, is_string_type, sequence_element_type
from irx.builder.core import VisitorCore, semantic_symbol_key
from irx.builder.diagnostics import (
    raise_lowering_error,
    raise_lowering_internal_error,
    require_lowered_value,
    require_semantic_metadata,
)
from irx.builder.list_storage import list_storage_call, owns_receivers
from irx.builder.lowering.cursors import LoweredCursor
from irx.builder.protocols import VisitorMixinBase
from irx.builder.runtime import safe_pop
from irx.builder.runtime.sequence import sequence_view_type
from irx.builder.state import CleanupAction
from irx.builtins.collections.list import (
    LIST_APPEND_SYMBOL,
    LIST_AT_SYMBOL,
    LIST_CLONE_SYMBOL,
    LIST_DESTROY_SYMBOL,
    LIST_ELEMENT_LIST,
    LIST_ELEMENT_STRING,
    LIST_ELEMENT_TRIVIAL,
    LIST_FIELD_INDICES,
    LIST_RUNTIME_FEATURE,
    LIST_STATUS_MESSAGE_SYMBOL,
    list_element_type,
)
from irx.builtins.collections.sets import set_element_type
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@typechecked
class ListVisitorMixin(VisitorMixinBase):
    """
    title: Dynamic-list visitor mixin.
    """

    @private
    def check_list_status(self, node: astx.AST, status: ir.Value) -> None:
        """
        title: Convert typed list statuses before reading success output slots.
        parameters:
          node: Syntax node to process.
          status: Native operation status.
        """
        function = self._llvm.ir_builder.function
        success = function.append_basic_block("list.success")
        failure = function.append_basic_block("list.failure")
        self._llvm.ir_builder.cbranch(
            self._llvm.ir_builder.icmp_signed(
                "==", status, ir.Constant(status.type, 0)
            ),
            success,
            failure,
        )
        self._llvm.ir_builder.position_at_end(failure)
        message = self._llvm.ir_builder.call(
            self.require_runtime_symbol(
                LIST_RUNTIME_FEATURE, LIST_STATUS_MESSAGE_SYMBOL
            ),
            [status],
        )
        fallback = function.append_basic_block("list.runtime_error")
        switch = self._llvm.ir_builder.switch(status, fallback)
        for number, role in (
            (1, "ValueError"),
            (2, "OverflowError"),
            (4, "IndexError"),
        ):
            block = function.append_basic_block("list." + role)
            switch.add_case(ir.Constant(status.type, number), block)
            self._llvm.ir_builder.position_at_end(block)
            self.raise_runtime_exception(
                node, role, message, code="ARX-RUNTIME-LIST-001"
            )
        self._llvm.ir_builder.position_at_end(fallback)
        self.raise_runtime_exception(
            node, "RuntimeError", message, code="ARX-RUNTIME-LIST-001"
        )
        self._llvm.ir_builder.position_at_end(success)

    def _llvm_list_type(self) -> ir.Type:
        """
        title: Return the canonical lowered list value type.
        returns: The canonical lowered list value type.
        """
        return ir.LiteralStructType(
            [
                self._llvm.INT8_TYPE.as_pointer(),
                self._llvm.INT64_TYPE,
                self._llvm.INT64_TYPE,
                self._llvm.INT64_TYPE,
                self._llvm.INT32_TYPE,
            ]
        )

    def _list_element_llvm_type_from_type(
        self,
        type_: astx.DataType | None,
    ) -> ir.Type:
        """
        title: Return the lowered LLVM type for one concrete list element type.
        parameters:
          type_: Type expression to process.
        returns: The lowered LLVM type for one concrete list element type.
        """
        element_type = sequence_element_type(type_)
        if element_type is None:
            raise Exception(
                "dynamic list lowering requires a single concrete element type"
            )
        llvm_type = self._llvm_type_for_ast_type(element_type)
        if llvm_type is None:
            raise Exception(
                "dynamic list lowering requires a lowerable element type"
            )
        return llvm_type

    def _list_element_llvm_type(self, node: astx.AST) -> ir.Type:
        """
        title: Return the lowered element type for one list-valued AST node.
        parameters:
          node: Syntax node to process.
        returns: The lowered element type for one list-valued AST node.
        """
        return self._list_element_llvm_type_from_type(
            self._resolved_ast_type(node)
        )

    def _resolved_iteration(
        self,
        node: astx.AST,
    ) -> ResolvedIteration | None:
        """
        title: Return one node's resolved iteration sidecar.
        parameters:
          node: Syntax node to process.
        returns: One node's resolved iteration sidecar.
        """
        semantic = getattr(node, "semantic", None)
        iteration = getattr(semantic, "resolved_iteration", None)
        return iteration if isinstance(iteration, ResolvedIteration) else None

    def _list_element_size_from_type(
        self,
        type_: astx.DataType | None,
    ) -> int:
        """
        title: Return the ABI size in bytes for one concrete list type.
        parameters:
          type_: Type expression to process.
        returns: The ABI size in bytes for one concrete list type.
        """
        llvm_type = self._list_element_llvm_type_from_type(type_)
        return cast(
            int,
            llvm_type.get_abi_size(self.target_machine.target_data),
        )

    def _list_element_size(self, node: astx.AST) -> int:
        """
        title: Return the ABI size in bytes for one list element type.
        parameters:
          node: Syntax node to process.
        returns: The ABI size in bytes for one list element type.
        """
        return self._list_element_size_from_type(self._resolved_ast_type(node))

    @private
    def list_value_for_storage(
        self,
        type_: astx.DataType | None,
        data: ir.Constant,
        length: int,
    ) -> ir.Constant:
        """
        title: Build a lowered list descriptor for existing storage.
        parameters:
          type_: Type expression to process.
          data: Pointer to list elements.
          length: Number of elements in the storage.
        returns: A list value with length and capacity matching the storage.
        """
        element_type = list_element_type(type_) or set_element_type(type_)
        element_kind = LIST_ELEMENT_TRIVIAL
        if isinstance(element_type, astx.ListType):
            element_kind = LIST_ELEMENT_LIST
        elif is_string_type(element_type):
            element_kind = LIST_ELEMENT_STRING
        return ir.Constant(
            self._llvm_list_type(),
            [
                data,
                ir.Constant(self._llvm.INT64_TYPE, length),
                ir.Constant(self._llvm.INT64_TYPE, length),
                ir.Constant(
                    self._llvm.INT64_TYPE,
                    self._list_element_size_from_type(type_),
                ),
                ir.Constant(self._llvm.INT32_TYPE, element_kind),
            ],
        )

    def _empty_list_value_for_type(
        self, type_: astx.DataType | None
    ) -> ir.Constant:
        """
        title: Return one zero-length lowered list value for one list type.
        parameters:
          type_: Type expression to process.
        returns: One zero-length lowered list value for one list type.
        """
        return self.list_value_for_storage(
            type_, ir.Constant(self._llvm.INT8_TYPE.as_pointer(), None), 0
        )

    def _empty_list_value(self, node: astx.AST) -> ir.Constant:
        """
        title: Return one zero-length lowered list value.
        parameters:
          node: Syntax node to process.
        returns: One zero-length lowered list value.
        """
        return self._empty_list_value_for_type(self._resolved_ast_type(node))

    def _list_pointer_for_call(self, node: astx.AST, *, name: str) -> ir.Value:
        """
        title: Return an addressable lowered list value for runtime calls.
        parameters:
          node: Syntax node to process.
          name: Name identifying the declaration or operation.
        returns: An addressable lowered list value for runtime calls.
        """
        if isinstance(
            node,
            (
                astx.Identifier,
                astx.FieldAccess,
                astx.BaseFieldAccess,
                astx.StaticFieldAccess,
            ),
        ):
            return self._lvalue_address(node)

        self.visit(node)
        value = safe_pop(self.result_stack)
        llvm_list_type = self._llvm_list_type()
        if value is None or value.type != llvm_list_type:
            raise Exception("dynamic list lowering requires a list value")
        temp = self.create_entry_block_alloca(name, llvm_list_type)
        self._llvm.ir_builder.store(value, temp)
        return temp

    @private
    def list_comparison_value(self, node: astx.AST) -> ir.Value:
        """
        title: Evaluate a list operand once and normalize its representation.
        parameters:
          node: Analyzed list operand.
        returns: Lowered list descriptor.
        """
        self.visit(node)
        value = require_lowered_value(
            safe_pop(self.result_stack), node=node, context="list comparison"
        )
        if isinstance(node, astx.LiteralList):
            view = self._literal_list_pointer_for_runtime(
                base=node, literal_value=value
            )
            return self._llvm.ir_builder.load(view)
        if value.type != self._llvm_list_type():
            raise_lowering_internal_error(
                "list comparison operand has no lowered descriptor", node=node
            )
        return value

    @private
    def emit_list_equality(
        self,
        node: astx.AST,
        plan: ResolvedListEquality,
        left: ir.Value,
        right: ir.Value,
    ) -> ir.Value:
        """
        title: Compare two analyzed list values without copying their storage.
        parameters:
          node: Comparison syntax for diagnostics.
          plan: Validated element storage and comparison domain.
          left: Lowered left list descriptor.
          right: Lowered right list descriptor.
        returns: Whether the list values are equal.
        """
        element_type = require_semantic_metadata(
            self._llvm_type_for_ast_type(plan.element_type),
            node=node,
            metadata="list element storage",
            context="list equality",
        )
        return self.compare_list_elements(
            left,
            right,
            plan.depth,
            element_type,
            string_comparison=plan.string_comparison,
        )

    @private
    def compare_list_elements(
        self,
        left: ir.Value,
        right: ir.Value,
        depth: int,
        element_type: ir.Type,
        *,
        string_comparison: bool,
    ) -> ir.Value:
        """
        title: Compare lengths then walk paired in-bounds elements.
        parameters:
          left: Lowered left list descriptor.
          right: Lowered right list descriptor.
          depth: Remaining analyzed list nesting.
          element_type: LLVM storage type of the scalar leaves.
          string_comparison: Whether scalar equality compares text contents.
        returns: Whether the paired lists are equal.
        """
        builder = self._llvm.ir_builder
        function = builder.function
        entry = builder.block
        loop = function.append_basic_block("list.equal.loop")
        body = function.append_basic_block("list.equal.body")
        done = function.append_basic_block("list.equal.done")
        left_length = builder.extract_value(left, LIST_FIELD_INDICES["length"])
        right_length = builder.extract_value(
            right, LIST_FIELD_INDICES["length"]
        )
        length_matches = builder.icmp_unsigned("==", left_length, right_length)
        storage = self._llvm_list_type() if depth > 1 else element_type
        left_data = builder.bitcast(
            builder.extract_value(left, LIST_FIELD_INDICES["data"]),
            storage.as_pointer(),
        )
        right_data = builder.bitcast(
            builder.extract_value(right, LIST_FIELD_INDICES["data"]),
            storage.as_pointer(),
        )
        builder.cbranch(length_matches, loop, done)

        builder.position_at_end(loop)
        index = builder.phi(self._llvm.INT64_TYPE, name="list.equal.index")
        index.add_incoming(ir.Constant(self._llvm.INT64_TYPE, 0), entry)
        at_end = builder.icmp_unsigned("==", index, left_length)
        builder.cbranch(at_end, done, body)

        builder.position_at_end(body)
        left_item = builder.load(
            builder.gep(left_data, [index], inbounds=True)
        )
        right_item = builder.load(
            builder.gep(right_data, [index], inbounds=True)
        )
        if depth > 1:
            matches = self.compare_list_elements(
                left_item,
                right_item,
                depth - 1,
                element_type,
                string_comparison=string_comparison,
            )
        elif string_comparison:
            matches = self._handle_string_comparison(
                left_item, right_item, "=="
            )
        else:
            matches = self._emit_numeric_compare(
                "==",
                left_item,
                right_item,
                unsigned=False,
                name="list.item.equal",
            )
        next_index = builder.add(index, ir.Constant(self._llvm.INT64_TYPE, 1))
        compared = builder.block
        index.add_incoming(next_index, compared)
        builder.cbranch(matches, loop, done)

        builder.position_at_end(done)
        result = builder.phi(self._llvm.BOOLEAN_TYPE, name="list.equal")
        false = ir.Constant(self._llvm.BOOLEAN_TYPE, 0)
        result.add_incoming(false, entry)
        result.add_incoming(ir.Constant(self._llvm.BOOLEAN_TYPE, 1), loop)
        result.add_incoming(false, compared)
        return result

    def _static_integer_literal_value(self, node: astx.AST) -> int | None:
        """
        title: Return one static integer literal value when present.
        parameters:
          node: Syntax node to process.
        returns: One static integer literal value when present.
        """
        if isinstance(
            node,
            (
                astx.LiteralInt8,
                astx.LiteralInt16,
                astx.LiteralInt32,
                astx.LiteralInteger,
                astx.LiteralInt64,
                astx.LiteralUInt8,
                astx.LiteralUInt16,
                astx.LiteralUInt32,
                astx.LiteralUInt64,
                astx.LiteralUInt128,
            ),
        ):
            return int(node.value)
        return None

    def _load_list_element_via_runtime(
        self,
        *,
        base: astx.AST,
        list_ptr: ir.Value,
        index_node: astx.AST,
    ) -> None:
        """
        title: Load one list element through the shared runtime bounds checks.
        parameters:
          base: Base value or declaration.
          list_ptr: List ptr.
          index_node: Index node.
        """
        self.result_stack.append(
            self._load_list_element_at_index(
                base=base,
                list_ptr=list_ptr,
                index=self.list_index_value(index_node),
            )
        )

    @private
    def list_index_value(self, node: astx.AST) -> ir.Value:
        """
        title: Evaluate an index once and convert it to the list ABI index.
        parameters:
          node: Analyzed index expression.
        returns: Lowered signed 64-bit ABI operand.
        """
        self.visit(node)
        return self._cast_ast_value(
            require_lowered_value(
                safe_pop(self.result_stack), node=node, context="list index"
            ),
            source_type=self._resolved_ast_type(node),
            target_type=astx.Int64(),
        )

    def _load_list_element_at_index(
        self,
        *,
        base: astx.AST,
        list_ptr: ir.Value,
        index: ir.Value,
    ) -> ir.Value:
        """
        title: Load one list element at a lowered Int64 index.
        parameters:
          base: Base value or declaration.
          list_ptr: List ptr.
          index: Index selecting the item.
        returns: Loaded one list element at a lowered Int64 index.
        """
        address = self.list_element_address(
            base, list_ptr, index, self._list_element_llvm_type(base)
        )
        return self._llvm.ir_builder.load(address, name="irx_list_at_load")

    @private
    def list_element_address(
        self,
        node: astx.AST,
        list_ptr: ir.Value,
        index: ir.Value,
        element_type: ir.Type,
    ) -> ir.Value:
        """
        title: Resolve an element address using the checked native list ABI.
        parameters:
          node: Source syntax for diagnostics.
          list_ptr: Address of the list header.
          index: Lowered index operand.
          element_type: Lowered element type.
        returns: Typed element pointer after successful bounds checking.
        """
        output = self.create_entry_block_alloca(
            "list.element.out", self._llvm.OPAQUE_POINTER_TYPE
        )
        status = self._llvm.ir_builder.call(
            self.require_runtime_symbol(LIST_RUNTIME_FEATURE, LIST_AT_SYMBOL),
            [list_ptr, index, output],
            name="irx_list_at_status",
        )
        self.check_list_status(node, status)
        raw_ptr = self._llvm.ir_builder.load(output, name="irx_list_at_ptr")
        return self._llvm.ir_builder.bitcast(
            raw_ptr,
            element_type.as_pointer(),
            name="irx_list_at_typed_ptr",
        )

    @private
    def prepare_list_store_value(
        self, node: astx.BinaryOp, plan: ResolvedListStore
    ) -> tuple[ir.Value, CleanupAction | None]:
        """
        title: Snapshot the assignment value before evaluating any indices.
        parameters:
          node: Analyzed indexed assignment.
          plan: Resolved leaf type and ownership policy.
        returns: Converted value and rollback action for a pending owner.
        """
        builder = self._llvm.ir_builder
        if plan.resource_kind is ResourceKind.LIST:
            original = self._list_pointer_for_call(
                node.rhs, name="list.store.input"
            )
            output = self.create_entry_block_alloca(
                "list.store.copy", self._llvm_list_type()
            )
            self.clone_list_into(
                node, original, output, list_type=plan.element_type
            )
            return builder.load(output), self.track_list_construction(
                output,
                node=node,
                list_type=plan.element_type,
                keep_during_temporary_cleanup=True,
            )

        self.visit(node.rhs)
        value = self._cast_ast_value(
            require_lowered_value(
                safe_pop(self.result_stack),
                node=node.rhs,
                context="list store",
            ),
            source_type=self._resolved_ast_type(node.rhs),
            target_type=plan.element_type,
        )
        if plan.resource_kind is ResourceKind.CALLABLE:
            from irx.builder.lowering.classes import ClassVisitorMixin  # noqa: PLC0415

            classes = cast(ClassVisitorMixin, self)
            classes.class_operation(
                node, "retain", value, resource=ResourceKind.CALLABLE
            )

            def discard() -> None:
                """
                title: Release the replacement if index evaluation fails.
                """
                classes.class_operation(
                    node, "release", value, resource=ResourceKind.CALLABLE
                )

            cleanup = CleanupAction(discard, lexical=True)
            self.cleanup_stack.append(cleanup)
            return value, cleanup
        if plan.resource_kind is not ResourceKind.STRING:
            return value, None
        owned = self._copy_string_to_heap(node, value)
        free = self.require_runtime_symbol("libc", "free")

        def release() -> None:
            """
            title: Free an unpublished replacement string.
            """
            self._llvm.ir_builder.call(free, [owned])

        rollback = CleanupAction(release, fallible=False, lexical=True)
        self.cleanup_stack.append(rollback)
        return owned, rollback

    @private
    def list_store_address(
        self, plan: ResolvedListStore, element_type: ir.Type
    ) -> ir.Value:
        """
        title: Follow a resolved index path to the writable element.
        parameters:
          plan: Analyzed writable storage path.
          element_type: Lowered type of the projected element.
        returns: Checked element address.
        """
        list_ptr = self._lvalue_address(plan.root)
        for index in plan.indices[:-1]:
            list_ptr = self.list_element_address(
                index,
                list_ptr,
                self.list_index_value(index),
                self._llvm_list_type(),
            )
        leaf = plan.indices[-1]
        return self.list_element_address(
            leaf, list_ptr, self.list_index_value(leaf), element_type
        )

    @private
    def lower_list_store(
        self, node: astx.BinaryOp, plan: ResolvedListStore
    ) -> None:
        """
        title: Store into the checked address of an original list element.
        parameters:
          node: Indexed assignment statement.
          plan: Analyzed writable storage path.
        """
        depth = len(self.cleanup_stack)
        value, rollback = self.prepare_list_store_value(node, plan)
        address = self.list_store_address(plan, value.type)
        if len(self.cleanup_stack) > depth:
            self._emit_temporary_cleanups(depth)

        builder = self._llvm.ir_builder
        if plan.resource_kind is ResourceKind.CALLABLE:
            from irx.builder.lowering.classes import ClassVisitorMixin  # noqa: PLC0415

            previous = builder.load(address)
            builder.store(value, address)
            assert rollback is not None
            self.cleanup_stack.remove(rollback)
            cast(ClassVisitorMixin, self).class_operation(
                node, "release", previous, resource=ResourceKind.CALLABLE
            )
            return
        if plan.resource_kind is ResourceKind.LIST:
            list_storage_call(
                self, node, plan.element_type, LIST_DESTROY_SYMBOL, [address]
            )
        elif plan.resource_kind is ResourceKind.STRING:
            free = self.require_runtime_symbol("libc", "free")
            builder.call(free, [builder.load(address)])
        builder.store(value, address)
        if rollback is not None:
            self.cleanup_stack.remove(rollback)

    def _literal_list_pointer_for_runtime(
        self,
        *,
        base: astx.LiteralList,
        literal_value: ir.Value,
    ) -> ir.Value:
        """
        title: Build one transient runtime list view over one literal list.
        parameters:
          base: Base value or declaration.
          literal_value: Literal value.
        returns: Constructed one transient runtime list view over one literal
          list.
        """
        list_type = self._llvm_list_type()
        list_slot = self.create_entry_block_alloca(
            "literal_list_runtime_value", list_type
        )
        zero = ir.Constant(self._llvm.INT32_TYPE, 0)

        def field_ptr(name: str) -> ir.Value:
            """
            title: Return one pointer to one runtime list field.
            parameters:
              name: Name identifying the declaration or operation.
            returns: One pointer to one runtime list field.
            """
            return self._llvm.ir_builder.gep(
                list_slot,
                [
                    zero,
                    ir.Constant(
                        self._llvm.INT32_TYPE,
                        LIST_FIELD_INDICES[name],
                    ),
                ],
                inbounds=True,
                name=f"literal_list_{name}_ptr",
            )

        element_count = len(base.elements)
        if element_count == 0:
            data_ptr = ir.Constant(self._llvm.INT8_TYPE.as_pointer(), None)
        elif isinstance(literal_value.type, ir.ArrayType):
            literal_slot = self.create_entry_block_alloca(
                "literal_list_runtime_storage", literal_value.type
            )
            self._llvm.ir_builder.store(literal_value, literal_slot)
            first_ptr = self._llvm.ir_builder.gep(
                literal_slot,
                [zero, zero],
                inbounds=True,
                name="literal_list_runtime_data",
            )
            data_ptr = self._llvm.ir_builder.bitcast(
                first_ptr,
                self._llvm.INT8_TYPE.as_pointer(),
                name="literal_list_runtime_bytes",
            )
        elif isinstance(literal_value.type, ir.PointerType):
            data_ptr = self._llvm.ir_builder.bitcast(
                literal_value,
                self._llvm.INT8_TYPE.as_pointer(),
                name="literal_list_runtime_bytes",
            )
        else:
            raise Exception(
                "literal list indexing requires array-like storage"
            )

        element_count_i64 = ir.Constant(self._llvm.INT64_TYPE, element_count)
        element_size_i64 = ir.Constant(
            self._llvm.INT64_TYPE,
            self._list_element_size(base),
        )

        self._llvm.ir_builder.store(data_ptr, field_ptr("data"))
        self._llvm.ir_builder.store(
            element_count_i64,
            field_ptr("length"),
        )
        self._llvm.ir_builder.store(
            element_count_i64,
            field_ptr("capacity"),
        )
        self._llvm.ir_builder.store(
            element_size_i64,
            field_ptr("element_size"),
        )
        # Static views borrow their elements and are never destroyed.
        self._llvm.ir_builder.store(
            ir.Constant(self._llvm.INT32_TYPE, 0), field_ptr("element_kind")
        )
        return list_slot

    @private
    def track_list_construction(
        self,
        output: ir.Value,
        *,
        node: astx.AST | None = None,
        list_type: astx.DataType | None = None,
        keep_during_temporary_cleanup: bool = False,
    ) -> CleanupAction:
        """
        title: Roll back initialized elements even for a pending move.
        parameters:
          output: Output destination or generated result.
          keep_during_temporary_cleanup: Keep rollback active while source
            temporaries are cleaned up.
          node: Source expression for diagnostics.
          list_type: Resolved list type describing element ownership.
        returns: 'Result of this operation: roll back initialized elements
          even for a pending move.'
        """
        destroy = self.require_runtime_symbol(
            LIST_RUNTIME_FEATURE, LIST_DESTROY_SYMBOL
        )

        def release() -> None:
            """
            title: Drop the partially constructed list through its native ABI.
            """
            if node is not None and owns_receivers(list_type):
                list_storage_call(
                    self, node, list_type, LIST_DESTROY_SYMBOL, [output]
                )
            else:
                self._llvm.ir_builder.call(destroy, [output])

        action = CleanupAction(
            release,
            fallible=owns_receivers(list_type),
            lexical=keep_during_temporary_cleanup,
        )
        self.cleanup_stack.append(action)
        return action

    @private
    def clone_list_into(
        self,
        node: astx.AST,
        source: ir.Value,
        output: ir.Value,
        *,
        list_type: astx.DataType | None = None,
    ) -> None:
        """
        title: Construct an independent list in a fresh descriptor slot.
        parameters:
          node: Syntax used for native failure diagnostics.
          source: Address of the original dynamic list.
          output: Destination address, with no live owner.
          list_type: Resolved list type describing element ownership.
        """
        builder = self._llvm.ir_builder
        builder.store(ir.Constant(self._llvm_list_type(), None), output)
        list_storage_call(
            self,
            node,
            list_type or self._resolved_ast_type(node),
            LIST_CLONE_SYMBOL,
            [source, output],
        )

    @private
    def lower_list_clone(self, node: astx.AST, source: astx.DataType) -> None:
        """
        title: Copy a borrowed descriptor and publish its independent owner.
        parameters:
          node: List clone call producing the new owner.
          source: Resolved dynamic list expression to evaluate once.
        """
        depth = len(self.cleanup_stack)
        original = self._list_pointer_for_call(source, name="list.clone.input")
        self.publish_list_clone(node, original, depth)

    @private
    def publish_list_clone(
        self, node: astx.AST, original: ir.Value, depth: int
    ) -> None:
        """
        title: Publish a cloned list after releasing the source temporaries.
        parameters:
          node: Analyzed expression producing the new owner.
          original: Address of the dynamic source list.
          depth: Cleanup depth before evaluating the source.
        """
        list_type = self._llvm_list_type()
        output = self.create_entry_block_alloca("list.clone.output", list_type)
        self.clone_list_into(node, original, output)
        rollback = self.track_list_construction(
            output,
            node=node,
            list_type=self._resolved_ast_type(node),
            keep_during_temporary_cleanup=True,
        )
        self._emit_temporary_cleanups(depth)
        self.cleanup_stack.remove(rollback)
        self._register_owned_list_temporary(node, output)
        self.result_stack.append(self._llvm.ir_builder.load(output))

    # Plum adds dispatch dynamically; keep it visible to static API discovery.
    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ListExpr) -> None:
        """
        title: Construct resolved elements in order with rollback cleanup.
        parameters:
          node: Syntax node to process.
        """
        info = cast(
            SemanticInfo,
            require_semantic_metadata(
                getattr(node, "semantic", None),
                node=node,
                metadata="semantic",
                context="list construction",
            ),
        )
        tensor = info.collection_tensor
        if tensor is not None:
            self.visit(tensor)
            return
        element_type = require_semantic_metadata(
            list_element_type(info.resolved_type),
            node=node,
            metadata="concrete list element type",
            context="list construction",
        )
        output = self.create_entry_block_alloca(
            "list.expression", self._llvm_list_type()
        )
        self._llvm.ir_builder.store(self._empty_list_value(node), output)
        cleanup = self.track_list_construction(
            output, node=node, list_type=self._resolved_ast_type(node)
        )
        slot = self.create_entry_block_alloca(
            "list.expression.item", self._list_element_llvm_type(node)
        )
        for item in node.elements:
            element_depth = len(self.cleanup_stack)
            self.visit(item)
            value = safe_pop(self.result_stack)
            if value is None:
                raise_lowering_error(
                    "list element did not produce a value",
                    node=item,
                    code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
                )
            value = self._cast_ast_value(
                value,
                source_type=self._resolved_ast_type(item),
                target_type=element_type,
            )
            self._llvm.ir_builder.store(value, slot)
            raw = self._llvm.ir_builder.bitcast(
                slot, self._llvm.INT8_TYPE.as_pointer()
            )
            list_storage_call(
                self,
                item,
                self._resolved_ast_type(node),
                LIST_APPEND_SYMBOL,
                [output, raw],
            )
            self._emit_temporary_cleanups(element_depth)
        self.cleanup_stack.remove(cleanup)
        self._register_owned_list_temporary(node, output)
        self.result_stack.append(
            self._llvm.ir_builder.load(output, name="list.expression.value")
        )

    def _lower_literal_list_index_via_runtime(
        self,
        *,
        base: astx.LiteralList,
        index_node: astx.AST,
    ) -> None:
        """
        title: Lower one literal-list index through the runtime checks.
        parameters:
          base: Base value or declaration.
          index_node: Index node.
        """
        self.visit(base)
        literal_value = safe_pop(self.result_stack)
        if literal_value is None:
            raise Exception("literal list indexing requires a lowered value")

        list_ptr = self._literal_list_pointer_for_runtime(
            base=base,
            literal_value=literal_value,
        )
        self._load_list_element_via_runtime(
            base=base,
            list_ptr=list_ptr,
            index_node=index_node,
        )

    def _list_pointer_and_length_for_iteration(
        self,
        base: astx.AST,
    ) -> tuple[ir.Value, ir.Value]:
        """
        title: Return an addressable list value and Int64 length for iteration.
        parameters:
          base: Base value or declaration.
        returns: An addressable list value and Int64 length for iteration.
        """
        if isinstance(base, astx.LiteralList):
            self.visit(base)
            literal_value = safe_pop(self.result_stack)
            if literal_value is None:
                raise Exception("literal list iteration requires a value")
            list_ptr = self._literal_list_pointer_for_runtime(
                base=base,
                literal_value=literal_value,
            )
            return (
                list_ptr,
                ir.Constant(self._llvm.INT64_TYPE, len(base.elements)),
            )

        list_ptr = self._list_pointer_for_call(
            base,
            name="irx_list_iter_value",
        )
        length_ptr = self._llvm.ir_builder.gep(
            list_ptr,
            [
                ir.Constant(self._llvm.INT32_TYPE, 0),
                ir.Constant(
                    self._llvm.INT32_TYPE,
                    LIST_FIELD_INDICES["length"],
                ),
            ],
            inbounds=True,
            name="irx_list_iter_length_ptr",
        )
        return (
            list_ptr,
            self._llvm.ir_builder.load(
                length_ptr,
                name="irx_list_iter_length_i64",
            ),
        )

    def _lower_list_subscript(
        self,
        *,
        base: astx.AST,
        index_node: astx.AST,
        result_node: astx.AST,
    ) -> None:
        """
        title: Lower one list indexing operation.
        parameters:
          base: Base value or declaration.
          index_node: Index node.
          result_node: Result node.
        """
        info = getattr(result_node, "semantic", None)
        if (
            isinstance(info, SemanticInfo)
            and info.constant_list_elements is not None
        ):
            list_ptr = self.static_list_read_storage(
                self._resolved_ast_type(base), info.constant_list_elements
            )
            self._load_list_element_via_runtime(
                base=base, list_ptr=list_ptr, index_node=index_node
            )
            return
        if isinstance(base, astx.LiteralList):
            static_index = self._static_integer_literal_value(index_node)
            if static_index is not None and 0 <= static_index < len(
                base.elements
            ):
                self._lower_literal_list_index(
                    base=base,
                    index_node=index_node,
                )
                self.copy_list_string_result(result_node)
                return
            self._lower_literal_list_index_via_runtime(
                base=base,
                index_node=index_node,
            )
            self.copy_list_string_result(result_node)
            return
        if list_element_type(self._resolved_ast_type(base)) is None:
            raise Exception(
                "dynamic list subscript requires a single concrete element "
                "type"
            )

        depth = len(self.cleanup_stack)
        list_ptr = self._list_pointer_for_call(
            base,
            name="irx_list_index_value",
        )
        ownership = resource_ownership(result_node)
        if (
            ownership is not None
            and ownership.resource_kind is ResourceKind.LIST
            and ownership.kind is OwnershipKind.OWNED
        ):
            list_type = self._llvm_list_type()
            child = self.list_element_address(
                result_node,
                list_ptr,
                self.list_index_value(index_node),
                list_type,
            )
            self.publish_list_clone(result_node, child, depth)
            return
        self._load_list_element_via_runtime(
            base=base,
            list_ptr=list_ptr,
            index_node=index_node,
        )
        self.copy_list_string_result(result_node)

    @private
    def clone_list_iteration_item(
        self,
        target: astx.AST,
        list_ptr: ir.Value,
        index: ir.Value,
        destination: ir.Value,
    ) -> None:
        """
        title: Copy a child list into a new loop binding and track its owner.
        parameters:
          target: Analyzed loop or comprehension item.
          list_ptr: Address of the iterable's descriptor.
          index: Checked list ABI index operand.
          destination: Slot for the new item owner.
        """
        child = self.list_element_address(
            target, list_ptr, index, self._llvm_list_type()
        )
        self.clone_list_into(target, child, destination)
        cast(Any, self)._register_owned_list_cleanup(target, destination)

    @private
    def static_list_read_storage(
        self, type_: astx.DataType | None, elements: tuple[int, ...]
    ) -> ir.GlobalVariable:
        """
        title: Emit read-only element data and a descriptor for checked reads.
        parameters:
          type_: Collection type with a resolved integer element.
          elements: Resolved integer values.
        returns: Constant descriptor passed only to the read-only list API.
        """
        element_type = self._list_element_llvm_type_from_type(type_)
        array = ir.Constant(
            ir.ArrayType(element_type, len(elements)),
            [ir.Constant(element_type, value) for value in elements],
        )
        module = self._llvm.module
        storage = ir.GlobalVariable(
            module, array.type, module.get_unique_name("list.literal.data")
        )
        storage.linkage = "internal"
        storage.global_constant = True
        storage.initializer = array
        descriptor = self.list_value_for_storage(
            type_,
            storage.bitcast(self._llvm.INT8_TYPE.as_pointer()),
            len(elements),
        )
        view = ir.GlobalVariable(
            module, descriptor.type, module.get_unique_name("list.literal")
        )
        view.linkage = "internal"
        view.global_constant = True
        view.initializer = descriptor
        return view

    @VisitorCore.visit.dispatch
    def visit(self, node: StaticValueSequence) -> None:
        """
        title: Materialize a read-only sequence over constant module storage.
        parameters:
          node: Specialized value pack with its integer element domain.
        """
        assert isinstance(node.type_, astx.SequenceType)
        storage = self.static_list_read_storage(node.type_, node.value)
        reader = self.require_runtime_symbol("list", "irx_list_sequence_read")
        self.result_stack.append(
            ir.Constant(
                sequence_view_type(),
                [
                    storage.bitcast(self._llvm.INT8_TYPE.as_pointer()),
                    ir.Constant(self._llvm.INT64_TYPE, len(node.value)),
                    reader,
                    ir.Constant(
                        self._llvm.INT32_TYPE,
                        bit_width(node.type_.element_type) // 8,
                    ),
                ],
            )
        )

    @private
    def copy_list_string_result(self, node: astx.AST) -> None:
        """
        title: Detach indexed string storage from a mutable list owner.
        parameters:
          node: Syntax node to process.
        """
        if not is_string_type(self._resolved_ast_type(node)):
            return
        value = safe_pop(self.result_stack)
        if value is None:
            raise_lowering_error(
                "string index did not produce a value",
                node=node,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        pointer = self._copy_string_to_heap(node, value)
        self._register_owned_string_temporary(node, pointer)
        self.result_stack.append(pointer)

    def _lower_literal_list_index(
        self,
        *,
        base: astx.LiteralList,
        index_node: astx.AST,
    ) -> None:
        """
        title: Lower one literal-list indexing operation.
        summary: Use direct GEP lowering only when the caller has already
          proven the index is one known-safe constant within bounds.
        parameters:
          base: Base value or declaration.
          index_node: Index node.
        """
        self.visit(base)
        literal_value = safe_pop(self.result_stack)
        if literal_value is None:
            raise Exception("literal list indexing requires a lowered value")

        self.visit(index_node)
        index = safe_pop(self.result_stack)
        if index is None:
            raise Exception("literal list indexing requires an index value")
        index = self._cast_ast_value(
            index,
            source_type=self._resolved_ast_type(index_node),
            target_type=astx.Int32(),
        )

        zero = ir.Constant(self._llvm.INT32_TYPE, 0)
        if isinstance(literal_value.type, ir.ArrayType):
            literal_slot = self.create_entry_block_alloca(
                "literal_list_index_value", literal_value.type
            )
            self._llvm.ir_builder.store(literal_value, literal_slot)
            element_ptr = self._llvm.ir_builder.gep(
                literal_slot,
                [zero, index],
                inbounds=True,
                name="literal_list_index_ptr",
            )
            self.result_stack.append(
                self._llvm.ir_builder.load(
                    element_ptr,
                    name="literal_list_index_load",
                )
            )
            return

        if isinstance(literal_value.type, ir.PointerType):
            element_ptr = self._llvm.ir_builder.gep(
                literal_value,
                [index],
                inbounds=True,
                name="literal_list_index_ptr",
            )
            self.result_stack.append(
                self._llvm.ir_builder.load(
                    element_ptr,
                    name="literal_list_index_load",
                )
            )
            return

        raise Exception("literal list indexing requires array-like storage")

    def _append_list_comprehension_value(
        self,
        *,
        node: astx.ListComprehension,
        output_ptr: ir.Value,
        element_type: astx.DataType,
    ) -> None:
        """
        title: Append one computed comprehension element to the output list.
        parameters:
          node: Syntax node to process.
          output_ptr: Output ptr.
          element_type: Type of each element.
        """
        element_depth = len(self.cleanup_stack)
        self.visit(node.element)
        value = safe_pop(self.result_stack)
        if value is None:
            raise Exception("list comprehension element did not lower")
        value = self._cast_ast_value(
            value,
            source_type=self._resolved_ast_type(node.element),
            target_type=element_type,
        )

        llvm_element_type = self._llvm_type_for_ast_type(element_type)
        if llvm_element_type is None:
            raise_lowering_error(
                "list comprehension element type is not lowerable",
                node=node.element,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        value_ptr = self.create_entry_block_alloca(
            "irx_list_comprehension_value", llvm_element_type
        )
        self._llvm.ir_builder.store(value, value_ptr)
        raw_value_ptr = self._llvm.ir_builder.bitcast(
            value_ptr,
            self._llvm.INT8_TYPE.as_pointer(),
            name="irx_list_comprehension_bytes",
        )
        list_storage_call(
            self,
            node,
            self._resolved_ast_type(node),
            LIST_APPEND_SYMBOL,
            [output_ptr, raw_value_ptr],
        )
        self._emit_temporary_cleanups(element_depth)

    def _lower_list_comprehension_filters(
        self,
        *,
        node: astx.ListComprehension,
        clauses: list[astx.ComprehensionClause],
        clause_index: int,
        condition_index: int,
        advance_block: ir.Block,
        output_ptr: ir.Value,
        element_type: astx.DataType,
    ) -> None:
        """
        title: Lower one clause's comprehension filters.
        parameters:
          node: Syntax node to process.
          clauses: Clauses.
          clause_index: Index selecting clause.
          condition_index: Index selecting condition.
          advance_block: Advance block.
          output_ptr: Output ptr.
          element_type: Type of each element.
        """
        clause = clauses[clause_index]
        conditions = list(clause.conditions.nodes)
        if condition_index >= len(conditions):
            self._lower_list_comprehension_clause(
                node=node,
                clauses=clauses,
                clause_index=clause_index + 1,
                output_ptr=output_ptr,
                element_type=element_type,
            )
            return

        condition = conditions[condition_index]
        passed_block = self._llvm.ir_builder.function.append_basic_block(
            f"list.comp.{clause_index}.filter.{condition_index}.pass"
        )
        condition_depth = len(self.cleanup_stack)
        self.visit(condition)
        condition_value = cast(Any, self)._lower_boolean_condition(
            safe_pop(self.result_stack),
            node=condition,
            context="list comprehension filter",
        )
        self._emit_temporary_cleanups(condition_depth)
        self._llvm.ir_builder.cbranch(
            condition_value,
            passed_block,
            advance_block,
        )
        self._llvm.ir_builder.position_at_start(passed_block)
        self._lower_list_comprehension_filters(
            node=node,
            clauses=clauses,
            clause_index=clause_index,
            condition_index=condition_index + 1,
            advance_block=advance_block,
            output_ptr=output_ptr,
            element_type=element_type,
        )

    @private
    def lower_class_comprehension_clause(
        self,
        node: astx.ListComprehension,
        clauses: list[astx.ComprehensionClause],
        clause_index: int,
        output_ptr: ir.Value,
        element_type: astx.DataType,
        iteration: ResolvedIteration,
    ) -> None:
        """
        title: Use the shared cursor and release each item after its filters.
        parameters:
          node: List comprehension being lowered.
          clauses: Clauses in source order.
          clause_index: Current clause index.
          output_ptr: List builder being populated.
          element_type: Type of each output item.
          iteration: Resolved class iteration plan.
        """
        visitor = cast(VisitorCore, self)
        depth = len(visitor.cleanup_stack)
        cursor = LoweredCursor(visitor, iteration)
        item_depth = len(visitor.cleanup_stack)
        builder = visitor._llvm.ir_builder
        condition = builder.function.append_basic_block("class.comp.next")
        body = builder.function.append_basic_block("class.comp.item")
        advance = builder.function.append_basic_block("class.comp.advance")
        done = builder.function.append_basic_block("class.comp.done")
        builder.branch(condition)
        builder.position_at_end(condition)
        cursor.advance_to(body, done)
        builder.position_at_end(body)
        self._lower_list_comprehension_filters(
            node=node,
            clauses=clauses,
            clause_index=clause_index,
            condition_index=0,
            advance_block=advance,
            output_ptr=output_ptr,
            element_type=element_type,
        )
        if not builder.block.is_terminated:
            builder.branch(advance)
        builder.position_at_end(advance)
        visitor._emit_active_cleanups(item_depth)
        del visitor.cleanup_stack[item_depth:]
        builder.branch(condition)
        builder.position_at_end(done)
        visitor._emit_active_cleanups(depth)
        del visitor.cleanup_stack[depth:]

    def _lower_list_comprehension_clause(
        self,
        *,
        node: astx.ListComprehension,
        clauses: list[astx.ComprehensionClause],
        clause_index: int,
        output_ptr: ir.Value,
        element_type: astx.DataType,
    ) -> None:
        """
        title: Lower one nested list-comprehension clause.
        parameters:
          node: Syntax node to process.
          clauses: Clauses.
          clause_index: Index selecting clause.
          output_ptr: Output ptr.
          element_type: Type of each element.
        """
        if clause_index >= len(clauses):
            self._append_list_comprehension_value(
                node=node,
                output_ptr=output_ptr,
                element_type=element_type,
            )
            return

        clause = clauses[clause_index]
        iteration = self._resolved_iteration(clause)
        if iteration is None:
            raise_lowering_error(
                "list comprehension clause is missing resolved iteration "
                "metadata",
                node=clause,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        if iteration.kind is IterationKind.CUSTOM:
            self.lower_class_comprehension_clause(
                node,
                clauses,
                clause_index,
                output_ptr,
                element_type,
                iteration,
            )
            return
        if iteration.kind is not IterationKind.LIST:
            raise_lowering_error(
                "list comprehension lowering currently supports only list "
                f"iterables, got {iteration.kind.value}",
                node=clause.iterable,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )

        target_name = cast(str, getattr(clause.target, "name", "item"))
        target_type = (
            iteration.target_symbol.type_
            if iteration.target_symbol is not None
            else iteration.element_type
        )
        target_llvm_type = self._llvm_type_for_ast_type(target_type)
        if target_llvm_type is None:
            raise_lowering_error(
                "list comprehension target type is not lowerable",
                node=clause.target,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        target_addr = self.create_entry_block_alloca(
            target_name,
            target_llvm_type,
        )
        index_addr = self.create_entry_block_alloca(
            f"{target_name}_comp_index",
            self._llvm.INT64_TYPE,
        )
        self._llvm.ir_builder.store(
            ir.Constant(self._llvm.INT64_TYPE, 0),
            index_addr,
        )
        iterable_depth = len(self.cleanup_stack)
        list_ptr, length = self._list_pointer_and_length_for_iteration(
            clause.iterable
        )

        cond_block = self._llvm.ir_builder.function.append_basic_block(
            f"list.comp.{clause_index}.cond"
        )
        body_block = self._llvm.ir_builder.function.append_basic_block(
            f"list.comp.{clause_index}.body"
        )
        advance_block = self._llvm.ir_builder.function.append_basic_block(
            f"list.comp.{clause_index}.advance"
        )
        exit_block = self._llvm.ir_builder.function.append_basic_block(
            f"list.comp.{clause_index}.exit"
        )
        self._llvm.ir_builder.branch(cond_block)

        self._llvm.ir_builder.position_at_start(cond_block)
        current_index = self._llvm.ir_builder.load(
            index_addr,
            name="list_comp_index",
        )
        has_item = self._llvm.ir_builder.icmp_signed(
            "<",
            current_index,
            length,
            name="list_comp_has_item",
        )
        self._llvm.ir_builder.cbranch(has_item, body_block, exit_block)

        iteration_depth = len(self.cleanup_stack)
        self._llvm.ir_builder.position_at_start(body_block)
        body_index = self._llvm.ir_builder.load(
            index_addr,
            name="list_comp_body_index",
        )
        if isinstance(iteration.element_type, astx.ListType):
            self.clone_list_iteration_item(
                clause.target, list_ptr, body_index, target_addr
            )
        else:
            item_value = self._load_list_element_at_index(
                base=clause.iterable,
                list_ptr=list_ptr,
                index=body_index,
            )
            item_value = self._cast_ast_value(
                item_value,
                source_type=iteration.element_type,
                target_type=target_type,
            )
            if is_string_type(iteration.element_type):
                item_value = self._copy_string_to_heap(
                    clause.target, item_value
                )
            self._llvm.ir_builder.store(item_value, target_addr)
            if is_string_type(iteration.element_type):
                cast(Any, self)._register_owned_string_cleanup(
                    clause.target, target_addr
                )
        target_key = semantic_symbol_key(clause.target, target_name)
        with cast(Any, self)._temporary_named_value(
            target_key,
            target_addr,
            is_constant=True,
        ):
            self._lower_list_comprehension_filters(
                node=node,
                clauses=clauses,
                clause_index=clause_index,
                condition_index=0,
                advance_block=advance_block,
                output_ptr=output_ptr,
                element_type=element_type,
            )
        if not self._llvm.ir_builder.block.is_terminated:
            self._llvm.ir_builder.branch(advance_block)

        self._llvm.ir_builder.position_at_start(advance_block)
        self._emit_active_cleanups(iteration_depth)
        del self.cleanup_stack[iteration_depth:]
        next_index = self._llvm.ir_builder.add(
            self._llvm.ir_builder.load(
                index_addr,
                name="list_comp_step_index",
            ),
            ir.Constant(self._llvm.INT64_TYPE, 1),
            name="list_comp_next_index",
        )
        self._llvm.ir_builder.store(next_index, index_addr)
        self._llvm.ir_builder.branch(cond_block)

        self._llvm.ir_builder.position_at_start(exit_block)
        self._emit_temporary_cleanups(iterable_depth)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ListComprehension) -> None:
        """
        title: Visit ListComprehension nodes.
        parameters:
          node: Syntax node to process.
        """
        result_type = self._resolved_ast_type(node)
        element_type = list_element_type(result_type)
        if element_type is None:
            raise_lowering_error(
                "list comprehension requires a concrete element type",
                node=node,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        current_block = self._llvm.ir_builder.block
        output_ptr = self.create_entry_block_alloca(
            "irx_list_comprehension_out",
            self._llvm_list_type(),
        )
        initializer_builder = ir.IRBuilder(
            self._llvm.ir_builder.function.entry_basic_block
        )
        initializer_builder.position_after(output_ptr)
        initializer_builder.store(
            self._empty_list_value_for_type(result_type),
            output_ptr,
        )
        self._llvm.ir_builder.position_at_end(current_block)
        self._llvm.ir_builder.store(
            self._empty_list_value_for_type(result_type),
            output_ptr,
        )
        cleanup = self.track_list_construction(
            output_ptr, node=node, list_type=self._resolved_ast_type(node)
        )
        clauses = list(node.generators.nodes)
        if clauses:
            self._lower_list_comprehension_clause(
                node=node,
                clauses=clauses,
                clause_index=0,
                output_ptr=output_ptr,
                element_type=element_type,
            )
        else:
            self._append_list_comprehension_value(
                node=node,
                output_ptr=output_ptr,
                element_type=element_type,
            )

        self.cleanup_stack.remove(cleanup)
        self._register_owned_list_temporary(node, output_ptr)
        self.result_stack.append(
            self._llvm.ir_builder.load(
                output_ptr,
                name="irx_list_comprehension_result",
            )
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.SetComprehension) -> None:
        """
        title: Visit SetComprehension nodes.
        parameters:
          node: Syntax node to process.
        """
        raise_lowering_error(
            "set comprehension lowering requires the future dynamic set "
            "runtime",
            node=node,
            code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.DictComprehension) -> None:
        """
        title: Visit DictComprehension nodes.
        parameters:
          node: Syntax node to process.
        """
        raise_lowering_error(
            "dict comprehension lowering requires the future dynamic dict "
            "runtime",
            node=node,
            code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.SetExpr) -> None:
        """
        title: Lower runtime set construction from ordered key expressions.
        parameters:
          node: Analyzed set expression.
        """
        from irx.builder.lowering.sets import lower_set_operation  # noqa: PLC0415

        lower_set_operation(cast(VisitorCore, self), node)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ListCreate) -> None:
        """
        title: Visit ListCreate nodes.
        parameters:
          node: Syntax node to process.
        """
        self.result_stack.append(self._empty_list_value(node))

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ListIndex) -> None:
        """
        title: Visit ListIndex nodes.
        parameters:
          node: Syntax node to process.
        """
        self._lower_list_subscript(
            base=node.base,
            index_node=node.index,
            result_node=node,
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ListLength) -> None:
        """
        title: Visit ListLength nodes.
        parameters:
          node: Syntax node to process.
        """
        if isinstance(node.base, astx.LiteralList):
            self.result_stack.append(
                ir.Constant(self._llvm.INT64_TYPE, len(node.base.elements))
            )
            return
        list_ptr = self._list_pointer_for_call(
            node.base,
            name="irx_list_length_value",
        )
        length_ptr = self._llvm.ir_builder.gep(
            list_ptr,
            [
                ir.Constant(self._llvm.INT32_TYPE, 0),
                ir.Constant(
                    self._llvm.INT32_TYPE,
                    LIST_FIELD_INDICES["length"],
                ),
            ],
            inbounds=True,
            name="irx_list_length_ptr",
        )
        length_i64 = self._llvm.ir_builder.load(
            length_ptr,
            name="irx_list_length_i64",
        )
        self.result_stack.append(length_i64)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.ListAppend) -> None:
        """
        title: Visit ListAppend nodes.
        parameters:
          node: Syntax node to process.
        """
        list_ptr = self._lvalue_address(node.base)

        self.visit(node.value)
        value = safe_pop(self.result_stack)
        if value is None:
            raise Exception("dynamic list append requires a value")

        element_type = list_element_type(self._resolved_ast_type(node.base))
        if element_type is None:
            raise Exception(
                "dynamic list append requires a single concrete element type"
            )
        value = self._cast_ast_value(
            value,
            source_type=self._resolved_ast_type(node.value),
            target_type=element_type,
        )

        llvm_element_type = self._list_element_llvm_type(node.base)
        value_ptr = self.create_entry_block_alloca(
            "irx_list_append_value", llvm_element_type
        )
        self._llvm.ir_builder.store(value, value_ptr)
        raw_value_ptr = self._llvm.ir_builder.bitcast(
            value_ptr,
            self._llvm.INT8_TYPE.as_pointer(),
            name="irx_list_append_bytes",
        )

        result = list_storage_call(
            self,
            node,
            self._resolved_ast_type(node.base),
            LIST_APPEND_SYMBOL,
            [list_ptr, raw_value_ptr],
        )
        self.result_stack.append(result)
