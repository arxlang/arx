"""
title: Function visitor mixins for llvmliteir.
"""

from typing import TYPE_CHECKING, Any, Sequence, cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.arrow_conversion import ARROW_RESOURCES
from irx.analysis.extensions.records import CALL_PLAN, CallPlan
from irx.analysis.memory import ClassHandlePlan
from irx.analysis.native_handles import NATIVE_HANDLE, NativeHandleCall
from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import (
    CallingConvention,
    CallResolution,
    ClassHeaderFieldKind,
    FunctionSignature,
    MethodDispatchKind,
    OwnershipEscapeKind,
    OwnershipKind,
    OwnershipTransferKind,
    ParameterPassingKind,
    ResolvedMethodCall,
    ResourceKind,
    ReturnResolution,
    SemanticClass,
    SemanticClassMember,
    SemanticFunction,
    SemanticInfo,
)
from irx.analysis.types import (
    CLASS_RESOURCES,
    callable_method_signature,
    callable_type_identity,
    display_type_name,
)
from irx.builder.core import (
    VisitorCore,
    callable_signature_address,
    semantic_symbol_key,
)
from irx.builder.diagnostics import (
    raise_lowering_error,
    raise_lowering_internal_error,
    require_lowered_value,
    require_semantic_metadata,
)
from irx.builder.extensions.calls import (
    CallLoweringServices,
    CallLoweringVisitor,
    LoweringCall,
)
from irx.builder.list_storage import list_storage_call
from irx.builder.lowering.classes import ClassVisitorMixin
from irx.builder.lowering.collection_access import lower_collection_access
from irx.builder.lowering.materialization import lower_materialization
from irx.builder.lowering.ranges import lower_range_call
from irx.builder.lowering.sequences import adapt_sequence
from irx.builder.lowering.sets import lower_set_operation
from irx.builder.lowering.text import lower_text_operation
from irx.builder.runtime import safe_pop
from irx.builder.runtime.features import declare_external_function
from irx.builder.runtime.file import FILE_ERROR_CAPACITY
from irx.builder.runtime.record_batch_api import is_checked_native_facade
from irx.builder.state import (
    CleanupAction,
    CleanupEmitter,
    CleanupKind,
    PendingReturn,
)
from irx.builder.text_cache import bind_text_query_cache
from irx.builder.types import is_int_type
from irx.builtins.collections.list import (
    LIST_DESTROY_SYMBOL,
)
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.backend import Visitor


@typechecked
class FunctionVisitorMixin(ClassVisitorMixin):
    """
    title: Lower function definitions and calls to LLVM.
    attributes:
      call_visitor: Call visitor.
      call_services: Call services.
    """

    call_visitor: CallLoweringVisitor
    call_services: CallLoweringServices

    def emit_operation(
        self, node: astx.FunctionCall | astx.MethodCall
    ) -> bool:
        """
        title: Select specialized emission from semantic plan type, not syntax.
        parameters:
          node: Syntax node to process.
        returns: 'Result of this operation: select specialized emission from
          semantic plan type, not syntax.'
        """
        info = getattr(node, "semantic", None)
        if not isinstance(info, SemanticInfo):
            return False
        function = info.resolved_function
        plan: CallPlan | None
        if function is not None and function.signature.operation is not None:
            plan = info.facts.require(CALL_PLAN, node=node)
        else:
            plan = info.facts.get(CALL_PLAN)
        if plan is None:
            return False
        self.call_visitor.visit(plan, LoweringCall(node, self.call_services))
        return True

    def _register_call_result_cleanup(
        self,
        node: astx.AST,
        result: ir.Value,
    ) -> None:
        """
        title: Materialize and register cleanup for one owned list call result.
        parameters:
          node: Syntax node to process.
          result: Result of the operation.
        """
        ownership = resource_ownership(node)
        if ownership is None or ownership.kind is not OwnershipKind.OWNED:
            return
        if (
            ownership.transfer_kind is OwnershipTransferKind.MOVE
            or ownership.escape_kind is OwnershipEscapeKind.RETURN
        ):
            return
        if ownership.resource_kind is ResourceKind.GENERATOR:
            frame = self._llvm.ir_builder.extract_value(result, 0)
            free = self.require_runtime_symbol("libc", "free")

            def release_iterator() -> None:
                """
                title: Drop the owned scalar-only iterator frame.
                """
                self._llvm.ir_builder.call(free, [frame])

            self.cleanup_stack.append(
                CleanupAction(release_iterator, fallible=False)
            )
            return
        if ownership.resource_kind is ResourceKind.STRING:
            self._register_owned_string_temporary(node, result)
            return
        if ownership.resource_kind in {*CLASS_RESOURCES, *ARROW_RESOURCES}:
            self.class_cleanup(node, result)
            return
        if ownership.resource_kind is not ResourceKind.LIST:
            raise_lowering_internal_error(
                "call result has an unsupported owned resource kind",
                node=node,
            )
        current_block = self._llvm.ir_builder.block
        result_ptr = self.create_entry_block_alloca(
            "owned_list_call_result",
            result.type,
        )
        initializer_builder = ir.IRBuilder(
            self._llvm.ir_builder.function.entry_basic_block
        )
        initializer_builder.position_after(result_ptr)
        initializer_builder.store(
            cast(Any, self)._empty_list_value_for_type(
                self._resolved_ast_type(node)
            ),
            result_ptr,
        )
        self._llvm.ir_builder.position_at_end(current_block)
        self._llvm.ir_builder.store(result, result_ptr)
        self._register_owned_list_temporary(node, result_ptr)

    def _return_cleanup_exclusions(
        self,
        node: astx.FunctionReturn,
    ) -> frozenset[str]:
        """
        title: Return owner ids moved out through one return statement.
        parameters:
          node: Syntax node to process.
        returns: Owner ids moved out through one return statement.
        """
        ownership = resource_ownership(node)
        if ownership is None:
            return frozenset()
        if (
            ownership.transfer_kind is not OwnershipTransferKind.MOVE
            or ownership.escape_kind is not OwnershipEscapeKind.RETURN
            or ownership.source_symbol_id is None
        ):
            return frozenset()
        return frozenset({ownership.source_symbol_id})

    def _semantic_function(
        self,
        node: astx.AST,
        *,
        label: str,
    ) -> SemanticFunction:
        """
        title: Return the resolved semantic function for one node.
        parameters:
          node: Syntax node to process.
          label: Label.
        returns: The resolved semantic function for one node.
        """
        semantic = getattr(node, "semantic", None)
        function = getattr(semantic, "resolved_function", None)
        return require_semantic_metadata(
            cast(SemanticFunction | None, function),
            node=node,
            metadata="resolved_function",
            context=label,
        )

    def _semantic_signature(
        self,
        node: astx.AST,
        *,
        label: str,
    ) -> FunctionSignature:
        """
        title: Return the resolved semantic signature for one node.
        parameters:
          node: Syntax node to process.
          label: Label.
        returns: The resolved semantic signature for one node.
        """
        return self._semantic_function(node, label=label).signature

    def _semantic_call_resolution(
        self,
        node: astx.FunctionCall,
    ) -> CallResolution:
        """
        title: Return the resolved semantic call metadata for one call.
        parameters:
          node: Syntax node to process.
        returns: The resolved semantic call metadata for one call.
        """
        semantic = getattr(node, "semantic", None)
        resolution = getattr(semantic, "resolved_call", None)
        return require_semantic_metadata(
            cast(CallResolution | None, resolution),
            node=node,
            metadata="resolved_call",
            context=f"call to '{node.fn}'",
        )

    def _semantic_method_call(
        self,
        node: astx.BaseMethodCall | astx.MethodCall | astx.StaticMethodCall,
    ) -> ResolvedMethodCall:
        """
        title: Return the resolved semantic method-call metadata for one call.
        parameters:
          node: Syntax node to process.
        returns: The resolved semantic method-call metadata for one call.
        """
        semantic = getattr(node, "semantic", None)
        resolution = getattr(semantic, "resolved_method_call", None)
        return require_semantic_metadata(
            cast(ResolvedMethodCall | None, resolution),
            node=node,
            metadata="resolved_method_call",
            context="method call lowering",
        )

    def _lower_explicit_call_arguments(
        self,
        *,
        args: Sequence[astx.AST],
        resolution: CallResolution,
        label: str,
    ) -> list[ir.Value]:
        """
        title: Lower one semantically validated explicit call argument list.
        parameters:
          args: Arguments supplied to the operation.
          resolution: Resolution.
          label: Label.
        returns: Lowered one semantically validated explicit call argument
          list.
        """
        llvm_args: list[ir.Value] = []
        for index, arg in enumerate(args):
            self.visit(arg)
            llvm_arg = require_lowered_value(
                safe_pop(self.result_stack),
                node=arg,
                context=f"argument {index + 1} of {label}",
            )
            if isinstance(arg, astx.BorrowArgument):
                llvm_args.append(llvm_arg)
                continue
            self.class_pin(arg, llvm_arg)
            target_type = (
                resolution.resolved_argument_types[index]
                if index < len(resolution.resolved_argument_types)
                else None
            )
            if isinstance(target_type, astx.SequenceType):
                plan = require_semantic_metadata(
                    resolution.sequence_arguments[index]
                    if index < len(resolution.sequence_arguments)
                    else None,
                    node=arg,
                    metadata="sequence adapter",
                    context="call argument",
                )
                llvm_args.append(
                    adapt_sequence(
                        cast(VisitorCore, self), arg, llvm_arg, plan
                    )
                )
                continue
            llvm_args.append(
                self._cast_ast_value(
                    llvm_arg,
                    source_type=self._resolved_ast_type(arg),
                    target_type=target_type,
                )
            )
        return llvm_args

    def _bind_temporary_call_symbol(
        self,
        *,
        symbol_name: str,
        symbol_id: str,
        llvm_value: ir.Value,
        saved_bindings: dict[str, Any | None],
    ) -> None:
        """
        title: Bind one temporary symbol while lowering default arguments.
        parameters:
          symbol_name: Name of symbol.
          symbol_id: Identifier for symbol.
          llvm_value: LLVM value.
          saved_bindings: Saved bindings.
        """
        if symbol_id not in saved_bindings:
            saved_bindings[symbol_id] = self.named_values.get(symbol_id)
        alloca = self.create_entry_block_alloca(symbol_name, llvm_value.type)
        self._llvm.ir_builder.store(llvm_value, alloca)
        self.named_values[symbol_id] = alloca

    def _restore_temporary_call_bindings(
        self,
        saved_bindings: dict[str, Any | None],
    ) -> None:
        """
        title: Restore the temporary symbol bindings used for one call.
        parameters:
          saved_bindings: Saved bindings.
        """
        for symbol_id, previous in saved_bindings.items():
            if previous is None:
                self.named_values.pop(symbol_id, None)
                continue
            self.named_values[symbol_id] = previous

    def lower_bound_call_arguments(
        self,
        resolution: CallResolution,
        *,
        receiver_value: ir.Value | None = None,
    ) -> list[ir.Value]:
        """
        title: Evaluate in source order, fill defaults, then assemble ABI
          slots.
        parameters:
          resolution: Resolution.
          receiver_value: Receiver value.
        returns: 'Result of this operation: evaluate in source order, fill
          defaults, then assemble ABI slots.'
        """
        if resolution.callee is None:
            raise_lowering_internal_error(
                "bound call has no resolved declaration", node=None
            )
        declaration = resolution.callee.function.prototype
        plan = require_semantic_metadata(
            resolution.arguments,
            node=declaration,
            metadata="arguments",
            context="bound call",
        )
        explicit = self._lower_explicit_call_arguments(
            args=plan.evaluations,
            resolution=resolution,
            label="bound call",
        )
        values: list[ir.Value | None] = [None] * plan.argument_count
        for index, value in zip(plan.indices, explicit):
            values[index] = value
        saved: dict[str, Any | None] = {}
        defaults = {item.index: item for item in plan.defaults}
        try:
            if plan.receiver is not None and plan.defaults:
                if receiver_value is None:
                    raise_lowering_internal_error(
                        "method defaults require a resolved receiver",
                        node=declaration,
                    )
                self._bind_temporary_call_symbol(
                    symbol_name=plan.receiver.name,
                    symbol_id=plan.receiver.symbol_id,
                    llvm_value=receiver_value,
                    saved_bindings=saved,
                )
            for index in range(len(resolution.signature.parameters)):
                default = defaults.get(index)
                if default is not None:
                    self.visit(default.expression)
                    value = require_lowered_value(
                        safe_pop(self.result_stack),
                        node=default.expression,
                        context="default call argument",
                    )
                    self.class_pin(default.expression, value)
                    values[index] = self._cast_ast_value(
                        value,
                        source_type=self._resolved_ast_type(
                            default.expression
                        ),
                        target_type=default.type_,
                    )
                value = values[index]
                if value is None:
                    raise_lowering_internal_error(
                        "bound call contains an unpopulated parameter slot",
                        node=declaration,
                    )
                if plan.defaults and index < len(plan.parameters):
                    symbol = plan.parameters[index]
                    self._bind_temporary_call_symbol(
                        symbol_name=symbol.name,
                        symbol_id=symbol.symbol_id,
                        llvm_value=value,
                        saved_bindings=saved,
                    )
            if any(value is None for value in values):
                raise_lowering_internal_error(
                    "bound call contains an unpopulated variadic slot",
                    node=declaration,
                )
            return [cast(ir.Value, value) for value in values]
        finally:
            self._restore_temporary_call_bindings(saved)

    def _indirect_method_callee(
        self,
        *,
        node: astx.AST,
        method_resolution: ResolvedMethodCall,
        receiver_value: ir.Value,
    ) -> ir.Value:
        """
        title: Lower one dispatch-table lookup for an instance method.
        parameters:
          node: Syntax node to process.
          method_resolution: Method resolution.
          receiver_value: Receiver value.
        returns: Lowered one dispatch-table lookup for an instance method.
        """
        return self.virtual_method_pointer(
            node,
            method_resolution.receiver_class,
            method_resolution.member,
            receiver_value,
            method_resolution.function,
        )

    def virtual_method_pointer(
        self,
        node: astx.AST,
        receiver_class: SemanticClass | None,
        member: SemanticClassMember,
        receiver_value: ir.Value,
        function: SemanticFunction,
    ) -> ir.Value:
        """
        title: Read the effective method pointer from an evaluated receiver.
        parameters:
          node: Source expression for diagnostics.
          receiver_class: Static class providing the dispatch layout.
          member: Selected class method declaration.
          receiver_value: Source value being captured or stored.
          function: Resolved target function.
        returns: The function pointer in the effective dispatch slot.
        """
        if receiver_class is None or receiver_class.layout is None:
            raise_lowering_internal_error(
                "method call is missing receiver class layout metadata",
                node=node,
            )
        dispatch_header = next(
            (
                field
                for field in receiver_class.layout.header_fields
                if field.kind is ClassHeaderFieldKind.DISPATCH_TABLE
            ),
            None,
        )
        if dispatch_header is None or member.dispatch_slot is None:
            raise_lowering_internal_error(
                "method call is missing dispatch slot metadata",
                node=node,
            )
        dispatch_addr = self._llvm.ir_builder.gep(
            receiver_value,
            [
                ir.Constant(self._llvm.INT32_TYPE, 0),
                ir.Constant(
                    self._llvm.INT32_TYPE,
                    dispatch_header.storage_index,
                ),
            ],
            inbounds=True,
            name=f"{member.name}_dispatch_addr",
        )
        dispatch_raw = self._llvm.ir_builder.load(
            dispatch_addr,
            f"{member.name}_dispatch",
        )
        dispatch_type = ir.ArrayType(
            self._llvm.OPAQUE_POINTER_TYPE,
            receiver_class.layout.dispatch_table_size,
        )
        dispatch_ptr = self._llvm.ir_builder.bitcast(
            dispatch_raw,
            dispatch_type.as_pointer(),
            name=f"{member.name}_dispatch_ptr",
        )
        callee_addr = self._llvm.ir_builder.gep(
            dispatch_ptr,
            [
                ir.Constant(self._llvm.INT32_TYPE, 0),
                ir.Constant(
                    self._llvm.INT32_TYPE,
                    member.dispatch_slot,
                ),
            ],
            inbounds=True,
            name=f"{member.name}_slot",
        )
        callee_raw = self._llvm.ir_builder.load(
            callee_addr,
            f"{member.name}_raw",
        )
        function_ptr_type = self._llvm_function_type_for_signature(
            function.signature
        ).as_pointer()
        return self._llvm.ir_builder.bitcast(
            callee_raw,
            function_ptr_type,
            name=f"{member.name}_callee",
        )

    def bound_callable_value(
        self,
        value: ir.Value,
        source: astx.ClassType,
        target: astx.CallableType,
    ) -> ir.Value:
        """
        title: Capture a checked call hook and its receiver in one callable
          value.
        parameters:
          value: Source value being captured or stored.
          source: Resolved class of the captured receiver.
          target: Required callable signature.
        returns: The bound callable using the selected method.
        """
        info = getattr(source, "semantic", None)
        assert isinstance(info, SemanticInfo)
        member = info.bound_callables[callable_type_identity(target)]
        function = member.lowered_function
        assert function is not None
        self.class_operation(
            source, "require", value, resource=ResourceKind.CLASS
        )
        address = (
            self.virtual_method_pointer(
                source, info.resolved_class, member, value, function
            )
            if member.dispatch_slot is not None
            else self._declare_semantic_function(function)
        )
        signature = (
            target
            if target.parameter_types is not None
            else callable_method_signature(member)
        )
        assert signature is not None
        return self.pack_callable(signature, address, value)

    def pack_callable(
        self,
        signature: astx.CallableType,
        code: ir.Value,
        receiver: ir.Value,
    ) -> ir.Value:
        """
        title: Assemble a checked entry point, receiver, and signature marker.
        parameters:
          signature: Concrete signature to check after erasure.
          code: Entry point using the receiver-aware ABI.
          receiver: Captured receiver or a null pointer for a free function.
        returns: The internal callable aggregate.
        """
        opaque = self._llvm.OPAQUE_POINTER_TYPE
        builder = self._llvm.ir_builder
        marker = callable_signature_address(
            self._llvm.module, callable_type_identity(signature)
        )
        value = ir.Constant(
            ir.LiteralStructType([opaque, opaque, opaque]), None
        )
        packed = builder.insert_value(value, builder.bitcast(code, opaque), 0)
        packed = builder.insert_value(
            packed, builder.bitcast(receiver, opaque), 1
        )
        return builder.insert_value(packed, marker, 2)

    def convert_callable(
        self,
        value: ir.Value,
        source: astx.CallableType,
        target: astx.CallableType,
    ) -> ir.Value:
        """
        title: Select the runtime entry for a checked callable conversion.
        summary: Code and receiver keep their ordinary ABI. For an optional
          capture, the third word holds its owner's presence-aware entry.
          Erasure restores the ordinary signature marker.
        parameters:
          value: Current three-word callable value.
          source: Resolved source signature.
          target: Checked destination signature.
        returns: Callable aggregate for the destination.
        """
        builder = self._llvm.ir_builder
        if (
            target.captured_slots is not None
            and source.captured_slots is None
            and any(not required for _, _, required in target.captured_slots)
        ):
            info = getattr(source, "semantic", None)
            origin = (
                info.resolved_function
                if isinstance(info, SemanticInfo)
                else None
            )
            owner = (
                getattr(origin.prototype, "semantic", None) if origin else None
            )
            entry = require_semantic_metadata(
                owner.default_adapter
                if isinstance(owner, SemanticInfo)
                else None,
                node=source,
                metadata="default_adapter",
                context="callable capture",
            )
            pointer = self._declare_semantic_function(entry)
            return builder.insert_value(
                value,
                builder.bitcast(pointer, self._llvm.OPAQUE_POINTER_TYPE),
                2,
            )
        if source.captured_slots is not None and target.captured_slots is None:
            signature = (
                target
                if target.parameter_types is not None
                else astx.CallableType(
                    source.parameter_types,
                    source.return_type,
                    keyword_labels=tuple(
                        name if mode == "keyword" else None
                        for name, mode, _ in source.captured_slots
                    ),
                )
            )
        elif (
            target.parameter_types is not None
            and source.keyword_labels != target.keyword_labels
        ):
            signature = target
        else:
            return value
        marker = callable_signature_address(
            self._llvm.module, callable_type_identity(signature)
        )
        return builder.insert_value(value, marker, 2)

    def plain_callable_value(
        self, function: SemanticFunction, type_: astx.CallableType
    ) -> ir.Value:
        """
        title: Adapt a plain function to the internal receiver-aware calling
          convention.
        parameters:
          function: Resolved target function.
          type_: Resolved type of the value.
        returns: A callable with a null receiver and a checked adapter.
        """
        target = self._declare_semantic_function(function)
        name = "irx.callable." + target.name
        adapter = self._llvm.module.globals.get(name)
        opaque = self._llvm.OPAQUE_POINTER_TYPE
        if adapter is None:
            signature = target.function_type
            context, *arguments = signature.args
            adapter = ir.Function(
                self._llvm.module,
                ir.FunctionType(
                    signature.return_type, [context, opaque, *arguments]
                ),
                name,
            )
            adapter.linkage = "internal"
            builder = ir.IRBuilder(adapter.append_basic_block("entry"))
            builder.ret(
                builder.call(target, [adapter.args[0], *adapter.args[2:]])
            )
        return self.pack_callable(type_, adapter, ir.Constant(opaque, None))

    def _semantic_return_resolution(
        self,
        node: astx.FunctionReturn,
    ) -> ReturnResolution:
        """
        title: Return the resolved semantic return metadata for one return.
        parameters:
          node: Syntax node to process.
        returns: The resolved semantic return metadata for one return.
        """
        semantic = getattr(node, "semantic", None)
        resolution = getattr(semantic, "resolved_return", None)
        return require_semantic_metadata(
            cast(ReturnResolution | None, resolution),
            node=node,
            metadata="resolved_return",
            context="return lowering",
        )

    def _apply_calling_convention(
        self,
        signature: FunctionSignature,
    ) -> None:
        """
        title: Preserve semantic calling-convention intent in lowering.
        parameters:
          signature: Resolved callable signature.
        """
        if signature.calling_convention in {
            CallingConvention.IRX_DEFAULT,
            CallingConvention.C,
        }:
            return
        raise_lowering_internal_error(
            "unsupported semantic calling convention "
            f"'{signature.calling_convention.value}'",
            node=None,
        )

    def _llvm_function_type_for_signature(
        self,
        signature: FunctionSignature,
    ) -> ir.FunctionType:
        """
        title: Return the LLVM function type for one semantic signature.
        parameters:
          signature: Resolved callable signature.
        returns: The LLVM function type for one semantic signature.
        """
        args_type: list[ir.Type] = []
        bytes_abi = signature.ffi is not None and signature.ffi.byte_buffers
        for parameter in signature.parameters:
            if bytes_abi and isinstance(parameter.type_, astx.Bytes):
                args_type.extend(
                    (self._llvm.INT8_TYPE.as_pointer(), self._llvm.INT64_TYPE)
                )
                continue
            llvm_type = self._llvm_type_for_ast_type(parameter.type_)
            if llvm_type is None:
                raise_lowering_error(
                    "cannot lower parameter "
                    f"'{parameter.name}' of '{signature.name}' with type "
                    f"{display_type_name(parameter.type_)}",
                    code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
                )
            args_type.append(
                llvm_type
                if parameter.passing_kind is ParameterPassingKind.BY_VALUE
                else llvm_type.as_pointer()
            )

        return_type = self._llvm_type_for_ast_type(signature.return_type)
        if return_type is None:
            raise_lowering_error(
                "cannot lower return type "
                f"{display_type_name(signature.return_type)} for "
                f"'{signature.name}'",
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        self._apply_calling_convention(signature)
        if signature.exception_abi:
            args_type.insert(0, ir.IntType(8).as_pointer())
            if not isinstance(return_type, ir.VoidType):
                args_type.append(return_type.as_pointer())
            return_type = ir.IntType(32)
        elif bytes_abi and isinstance(signature.return_type, astx.Bytes):
            pointer = self._llvm.INT8_TYPE.as_pointer()
            args_type.extend(
                (
                    pointer.as_pointer(),
                    self._llvm.INT64_TYPE.as_pointer(),
                    pointer,
                )
            )
            return_type = self._llvm.INT32_TYPE
        return ir.FunctionType(
            return_type,
            args_type,
            signature.is_variadic,
        )

    def _declare_semantic_function(
        self,
        function: SemanticFunction,
    ) -> ir.Function:
        """
        title: Declare or reuse one LLVM function from semantic metadata.
        parameters:
          function: Function to process.
        returns: 'Result of this operation: declare or reuse one LLVM function
          from semantic metadata.'
        """
        function_key = function.symbol_id
        existing = self.llvm_functions_by_symbol_id.get(function_key)
        if existing is not None:
            return existing

        signature = function.signature
        fn_type = self._llvm_function_type_for_signature(signature)
        llvm_name = self.llvm_function_name_for_node(
            function.prototype,
            function.name,
        )
        fn: ir.Function | None = None
        declared_feature_name: str | None = None
        for feature_name in signature.required_runtime_features:
            if self.runtime_features.feature_declares_symbol(
                feature_name,
                signature.symbol_name,
            ):
                fn = self.require_runtime_symbol(
                    feature_name,
                    signature.symbol_name,
                )
                declared_feature_name = feature_name
                checked = is_checked_native_facade(
                    signature.symbol_name,
                    feature_name,
                    self.runtime_features.feature(feature_name).metadata.get(
                        "checked_facade_abi"
                    ),
                )
                expected = fn_type
                if checked:
                    arguments = list(fn_type.args)
                    if not isinstance(fn_type.return_type, ir.VoidType):
                        arguments.append(fn_type.return_type.as_pointer())
                    arguments.append(ir.IntType(8).as_pointer())
                    expected = ir.FunctionType(ir.IntType(32), arguments)
                if fn.function_type != expected:
                    raise_lowering_error(
                        f"runtime feature '{feature_name}' declares symbol "
                        f"'{signature.symbol_name}' with an incompatible "
                        "LLVM signature",
                        code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
                        node=function.prototype,
                    )
                break

        for feature_name in signature.required_runtime_features:
            if feature_name == declared_feature_name:
                continue
            self.activate_runtime_feature(feature_name)

        if fn is None:
            global_value = self._llvm.module.globals.get(llvm_name)
            if global_value is not None:
                if not isinstance(global_value, ir.Function):
                    raise_lowering_internal_error(
                        f"global '{llvm_name}' is not a function",
                        node=function.prototype,
                    )
                if global_value.function_type != fn_type:
                    raise_lowering_error(
                        f"function '{llvm_name}' already exists with an "
                        "incompatible LLVM signature",
                        code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
                        node=function.prototype,
                    )
                fn = global_value
            else:
                fn = ir.Function(self._llvm.module, fn_type, llvm_name)
                if signature.is_extern or function.definition is None:
                    fn.linkage = "external"

        offset = int(signature.exception_abi)
        if offset:
            fn.args[0].name = "context"
        index = offset
        for position, symbol in enumerate(function.args):
            fn.args[index].name = symbol.name
            index += 1
            if (
                signature.ffi is not None
                and signature.ffi.byte_buffers
                and isinstance(
                    signature.parameters[position].type_, astx.Bytes
                )
            ):
                fn.args[index].name = f"{symbol.name}.length"
                index += 1
        if offset and not isinstance(signature.return_type, astx.NoneType):
            fn.args[-1].name = "result_out"
        self.llvm_function_signatures[fn.name] = signature

        self.function_protos[function_key] = function.prototype
        self.llvm_functions_by_symbol_id[function_key] = fn
        return fn

    @private
    def check_indirect_signature(
        self,
        node: astx.FunctionCall,
        value: ir.Value,
        signature: tuple[object, ...],
    ) -> ir.Value:
        """
        title: Verify an erased callable before using its native pointer.
        parameters:
          node: Source call.
          value: Erased callable and its stored signature marker.
          signature: Required signature resolved from the supplied arguments.
        returns: Function pointer available on the successful path.
        """
        builder = self._llvm.ir_builder
        actual = builder.extract_value(value, 2)
        expected = callable_signature_address(self._llvm.module, signature)
        self._guard_runtime_condition(
            node,
            builder.icmp_unsigned("==", actual, expected),
            code="ARX-RUNTIME-CALLABLE-001",
            message="arguments do not match the stored Callable signature",
            block_name="callable.signature",
            exception_role="TypeError",
        )
        return builder.extract_value(value, 0)

    @VisitorCore.visit.dispatch
    def visit(self, node: NativeHandleCall) -> None:
        """
        title: Call a checked adapter and guard each output before use.
        parameters:
          node: Generated call inside a native class method.
        """
        info: SemanticInfo = require_semantic_metadata(
            getattr(node, "semantic", None),
            node=node,
            metadata="native class adapter",
            context="native class",
        )
        plan = info.facts.require(NATIVE_HANDLE, node=node)
        visitor = cast("Visitor", self)
        for feature in plan.features:
            self.activate_runtime_feature(feature)
        builder = self._llvm.ir_builder
        arguments = []
        for operand in node.args:
            self.visit(operand)
            arguments.append(
                require_lowered_value(
                    safe_pop(self.result_stack),
                    node=operand,
                    context=plan.symbol,
                )
            )
        types: list[ir.Type] = [
            ir.IntType(int(name[1:])) for name in plan.parameters
        ]
        i32 = ir.IntType(32)
        if plan.role == "release":
            release = declare_external_function(
                self._llvm.module,
                plan.symbol,
                ir.FunctionType(ir.VoidType(), types),
            )
            with builder.if_then(
                builder.icmp_signed(
                    ">", arguments[0], ir.Constant(ir.IntType(64), 0)
                )
            ):
                builder.call(release, arguments)
            return
        output = None
        if plan.result:
            result_type = ir.IntType(int(plan.result[1:]))
            output = self.create_entry_block_alloca(
                "native.output", result_type
            )
            if plan.role == "create":
                builder.store(ir.Constant(result_type, 0), output)
            arguments.append(output)
            types.append(result_type.as_pointer())
        adapter = declare_external_function(
            self._llvm.module, plan.symbol, ir.FunctionType(i32, types)
        )
        extensions = {
            index: ("signext" if scalar.startswith("i") else "zeroext",)
            for index, scalar in enumerate(plan.parameters)
            if scalar in {"i8", "i16", "u8", "u16"}
        }
        for index, (attribute,) in extensions.items():
            adapter.args[index].add_attribute(attribute)
        status = builder.call(adapter, arguments, arg_attrs=extensions)
        with builder.if_then(
            builder.icmp_signed("!=", status, ir.Constant(i32, 0)),
            likely=False,
        ):
            message = visitor.file_error_buffer()
            formatter = self.require_runtime_symbol("libc", "snprintf")
            builder.call(
                formatter,
                [
                    message,
                    ir.Constant(
                        formatter.function_type.args[1], FILE_ERROR_CAPACITY
                    ),
                    visitor.exception_string(
                        f"{plan.symbol} failed with status %d"
                    ),
                    status,
                ],
            )
            visitor.raise_runtime_exception(
                node,
                "RuntimeError",
                message,
                code="ARX-RUNTIME-NATIVE-CLASS-001",
            )
        if output is not None:
            value = builder.load(output)
            if plan.role == "create":
                with builder.if_then(
                    builder.icmp_signed(
                        "<=", value, ir.Constant(value.type, 0)
                    ),
                    likely=False,
                ):
                    visitor.raise_runtime_exception(
                        node,
                        "RuntimeError",
                        visitor.exception_string(
                            f"{plan.symbol} returned an invalid token"
                        ),
                        code="ARX-RUNTIME-NATIVE-CLASS-001",
                    )
            self.result_stack.append(value)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.FunctionCall) -> None:
        """
        title: Visit FunctionCall nodes.
        parameters:
          node: Syntax node to process.
        """
        depth = len(self.cleanup_stack)
        self.lower_function_call(node)
        cast(VisitorCore, self).end_collection_loans(depth)

    @private
    def lower_function_call(
        self, node: astx.FunctionCall, result_node: astx.AST | None = None
    ) -> None:
        """
        title: Emit a resolved call with any projected collection loans live.
        parameters:
          node: Analyzed call.
          result_node: Original expression owning a projected field call.
        """
        if lower_set_operation(cast(VisitorCore, self), node):
            return
        if lower_text_operation(cast(VisitorCore, self), node):
            return
        info = getattr(node, "semantic", None)
        if (
            isinstance(info, SemanticInfo)
            and info.range_construction is not None
        ):
            lower_range_call(
                cast(VisitorCore, self), node, info.range_construction
            )
            return
        if isinstance(info, SemanticInfo) and info.materialization is not None:
            lower_materialization(
                cast(VisitorCore, self), node, info.materialization
            )
            return
        if (
            isinstance(info, SemanticInfo)
            and info.collection_length is not None
        ):
            self.visit(info.collection_length)
            return
        if isinstance(info, SemanticInfo) and info.resolved_method_call:
            method = info.resolved_method_call
            receiver = method.receiver
            if receiver is None:
                receiver = next(iter(node.args))
            result = self.lower_instance_method(node, receiver, method)
            if result is not None:
                self._register_call_result_cleanup(result_node or node, result)
                self.result_stack.append(result)
            return
        if self.emit_operation(node):
            return
        semantic = getattr(node, "semantic", None)
        if (
            isinstance(semantic, SemanticInfo)
            and semantic.resolved_class_construction is not None
        ):
            self.lower_class_construct(
                node, semantic.resolved_class_construction
            )
            return
        if (
            isinstance(semantic, SemanticInfo)
            and semantic.resolved_file_open is not None
        ):
            self.lower_file_open(node)
            return
        resolution = self._semantic_call_resolution(node)
        callee_f: ir.Value
        if resolution.indirect_callee is not None:
            target = resolution.indirect_callee
            self.visit(target)
            value = require_lowered_value(
                safe_pop(self.result_stack), node=target, context="callee"
            )
            self.class_pin(target, value)
            plan = require_semantic_metadata(
                resolution.arguments,
                node=node,
                metadata="arguments",
                context="indirect call",
            )
            llvm_args = self._lower_explicit_call_arguments(
                args=plan.evaluations,
                resolution=resolution,
                label="indirect call",
            )
            ordered = dict(zip(plan.indices, llvm_args, strict=True))
            llvm_args = [ordered[i] for i in sorted(ordered)]
            if resolution.presence_slots:
                llvm_args = [
                    ordered[i]
                    if i in ordered
                    else ir.Constant(
                        self._llvm_type_for_ast_type(p.type_), None
                    )
                    for i, p in enumerate(resolution.signature.parameters)
                ]
                llvm_args.extend(
                    ir.Constant(ir.IntType(1), i in ordered)
                    for i in resolution.presence_slots
                )
            if resolution.indirect_signature is not None:
                code = self.check_indirect_signature(
                    node, value, resolution.indirect_signature
                )
            else:
                code = self._llvm.ir_builder.extract_value(
                    value, 2 if resolution.presence_slots else 0
                )
            receiver = self._llvm.ir_builder.extract_value(value, 1)
            abi = self._llvm_function_type_for_signature(resolution.signature)
            context, *arguments = abi.args
            if resolution.presence_slots:
                parameter_count = len(resolution.signature.parameters)
                arguments[parameter_count:parameter_count] = [
                    ir.IntType(1)
                ] * len(resolution.presence_slots)
            else:
                arguments.insert(0, self._llvm.OPAQUE_POINTER_TYPE)
                llvm_args.insert(0, receiver)
            pointer_type = ir.FunctionType(
                abi.return_type, [context, *arguments]
            ).as_pointer()
            callee_f = self._llvm.ir_builder.bitcast(code, pointer_type)
        else:
            callee = require_semantic_metadata(
                resolution.callee,
                node=node,
                metadata="callee",
                context="direct call",
            )
            callee_f = self._declare_semantic_function(callee.function)
            llvm_args = self.lower_bound_call_arguments(resolution)
        self._apply_calling_convention(resolution.signature)
        result = self.emit_resolved_call(
            node, callee_f, resolution.signature, llvm_args
        )
        if result is None:
            return
        self._register_call_result_cleanup(result_node or node, result)
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.BorrowArgument) -> None:
        """
        title: Pass the checked address of the caller's borrowed place.
        parameters:
          node: Resolved borrow operand.
        """
        info = getattr(node, "semantic", None)
        place = require_semantic_metadata(
            info.call_borrow_place if isinstance(info, SemanticInfo) else None,
            node=node,
            metadata="call_borrow_place",
            context="call borrow",
        )
        self.result_stack.append(
            cast(VisitorCore, self).lower_borrow_place(node, place)
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.MethodCall) -> None:
        """
        title: Visit MethodCall nodes.
        parameters:
          node: Syntax node to process.
        """
        depth = len(self.cleanup_stack)
        self.lower_method_call(node)
        cast(VisitorCore, self).end_collection_loans(depth)

    @private
    def lower_method_call(self, node: astx.MethodCall) -> None:
        """
        title: Emit a resolved call with any projected collection loans live.
        parameters:
          node: Analyzed call.
        """
        if lower_set_operation(cast(VisitorCore, self), node):
            return
        info = getattr(node, "semantic", None)
        if (
            isinstance(info, SemanticInfo)
            and info.field_invocation is not None
        ):
            self.lower_function_call(info.field_invocation, node)
            return
        if isinstance(info, SemanticInfo) and info.materialization is not None:
            lower_materialization(
                cast(VisitorCore, self), node, info.materialization
            )
            return
        if lower_collection_access(cast(VisitorCore, self), node):
            return
        if lower_text_operation(cast(VisitorCore, self), node):
            return
        if self.emit_operation(node):
            return
        semantic = getattr(node, "semantic", None)
        if (
            isinstance(semantic, SemanticInfo)
            and semantic.resolved_class_construction is not None
        ):
            self.lower_class_construct(
                node, semantic.resolved_class_construction
            )
            return
        if (
            isinstance(semantic, SemanticInfo)
            and semantic.resolved_file_operation is not None
        ):
            self.lower_file_method(node)
            return
        module_member = getattr(
            semantic,
            "resolved_module_member_access",
            None,
        )
        if module_member is not None:
            resolution = require_semantic_metadata(
                cast(
                    CallResolution | None,
                    getattr(semantic, "resolved_call", None),
                ),
                node=node,
                metadata="resolved_call",
                context=(
                    f"module namespace call '{module_member.member_name}'"
                ),
            )
            function = require_semantic_metadata(
                cast(
                    SemanticFunction | None,
                    getattr(semantic, "resolved_function", None),
                ),
                node=node,
                metadata="resolved_function",
                context=(
                    f"module namespace call '{module_member.member_name}'"
                ),
            )
            callee = self._declare_semantic_function(function)
            self.visit(node.receiver)
            _ = safe_pop(self.result_stack)
            llvm_args = self.lower_bound_call_arguments(resolution)
            self._apply_calling_convention(function.signature)
            result = self.emit_resolved_call(
                node, callee, function.signature, llvm_args
            )
            if result is None:
                return
            self._register_call_result_cleanup(node, result)
            self.result_stack.append(result)
            return

        result = self.lower_instance_method(
            node, node.receiver, self._semantic_method_call(node)
        )
        if result is not None:
            self._register_call_result_cleanup(node, result)
            self.result_stack.append(result)

    @private
    def lower_instance_method(
        self,
        node: astx.AST,
        receiver: astx.AST,
        method_resolution: ResolvedMethodCall,
    ) -> ir.Value | None:
        """
        title: Emit a bound instance call through its checked result ABI.
        parameters:
          node: Source call for diagnostics.
          receiver: Expression evaluated once to supply the receiver.
          method_resolution: Resolved receiver, dispatch, and call metadata.
        returns: Result value read on success when the method returns one.
        """
        self.visit(receiver)
        receiver_value = require_lowered_value(
            safe_pop(self.result_stack),
            node=receiver,
            context=f"receiver for '{method_resolution.member.name}'",
        )
        self.class_operation(receiver, "require", receiver_value)
        self.class_pin(receiver, receiver_value)
        receiver_parameter_type = (
            method_resolution.function.signature.parameters[0].type_
            if method_resolution.function.signature.parameters
            else None
        )
        lowered_receiver = self._cast_ast_value(
            receiver_value,
            source_type=self._resolved_ast_type(receiver),
            target_type=receiver_parameter_type,
        )
        llvm_args = self.lower_bound_call_arguments(
            method_resolution.call,
            receiver_value=lowered_receiver,
        )
        lowered_args = [lowered_receiver, *llvm_args]
        callee: ir.Value
        if method_resolution.dispatch_kind is MethodDispatchKind.INDIRECT:
            callee = self._indirect_method_callee(
                node=node,
                method_resolution=method_resolution,
                receiver_value=receiver_value,
            )
        else:
            callee = self._declare_semantic_function(
                method_resolution.function
            )
        self._apply_calling_convention(method_resolution.function.signature)
        return self.emit_resolved_call(
            node, callee, method_resolution.function.signature, lowered_args
        )

    @private
    def lower_class_copy(
        self,
        node: astx.AST,
        source: astx.DataType,
        method: ResolvedMethodCall,
    ) -> None:
        """
        title: Publish a copy after any receiver temporary has been released.
        parameters:
          node: Standard-library copy call.
          source: Resolved copy receiver.
          method: Bound copy hook.
        """
        depth = len(self.cleanup_stack)
        result = require_lowered_value(
            self.lower_instance_method(node, source, method),
            node=node,
            context="class copy",
        )
        self.publish_class_result(node, result, depth)

    @private
    def lower_class_handle(
        self, node: astx.AST, plan: ClassHandlePlan
    ) -> None:
        """
        title: Emit a checked conversion to or from a weak class handle.
        parameters:
          node: Memory operation for diagnostics and result type.
          plan: Analysis-selected operation and operand.
        """
        depth = len(self.cleanup_stack)
        self.visit(plan.source)
        source = require_lowered_value(
            safe_pop(self.result_stack),
            node=node,
            context="class handle operand",
        )
        pointer = self._llvm.OPAQUE_POINTER_TYPE
        output = self.create_entry_block_alloca("class.handle", pointer)
        error = self.file_error_buffer()
        function = self.require_runtime_symbol(
            "class", f"irx_class_{plan.operation.name}"
        )
        builder = self._llvm.ir_builder
        status = builder.call(
            function, [self.class_raw(source), output, error]
        )
        self.file_check(node, status, error, code="ARX-RUNTIME-CLASS-001")
        result_type = require_semantic_metadata(
            self._llvm_type_for_ast_type(self._resolved_ast_type(node)),
            node=node,
            metadata="result type",
            context="class handle conversion",
        )
        result = builder.bitcast(builder.load(output), result_type)
        self.publish_class_result(node, result, depth)

    @private
    def publish_class_result(
        self, node: astx.AST, result: ir.Value, depth: int
    ) -> None:
        """
        title: Guard the new reference until operand cleanup succeeds.
        parameters:
          node: Operation publishing the result.
          result: Owned strong or weak reference.
          depth: Cleanup depth before evaluating the operand.
        """
        rollback = self.class_cleanup(node, result, lexical=True)
        self._emit_temporary_cleanups(depth)
        self.cleanup_stack.remove(rollback)
        self._register_call_result_cleanup(node, result)
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.BaseMethodCall) -> None:
        """
        title: Visit BaseMethodCall nodes.
        parameters:
          node: Syntax node to process.
        """
        method_resolution = self._semantic_method_call(node)
        self.visit(node.receiver)
        receiver_value = require_lowered_value(
            safe_pop(self.result_stack),
            node=node.receiver,
            context=(
                f"receiver for '{method_resolution.class_.name}."
                f"{method_resolution.member.name}'"
            ),
        )
        self.class_operation(node.receiver, "require", receiver_value)
        self.class_pin(node.receiver, receiver_value)
        receiver_parameter_type = (
            method_resolution.function.signature.parameters[0].type_
            if method_resolution.function.signature.parameters
            else None
        )
        lowered_receiver = self._cast_ast_value(
            receiver_value,
            source_type=self._resolved_ast_type(node.receiver),
            target_type=receiver_parameter_type,
        )
        llvm_args = self.lower_bound_call_arguments(
            method_resolution.call,
            receiver_value=lowered_receiver,
        )
        lowered_args = [lowered_receiver, *llvm_args]
        callee = self._declare_semantic_function(method_resolution.function)
        self._apply_calling_convention(method_resolution.function.signature)
        result = self.emit_resolved_call(
            node, callee, method_resolution.function.signature, lowered_args
        )
        if result is None:
            return
        self._register_call_result_cleanup(node, result)
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.StaticMethodCall) -> None:
        """
        title: Visit StaticMethodCall nodes.
        parameters:
          node: Syntax node to process.
        """
        method_resolution = self._semantic_method_call(node)
        callee = self._declare_semantic_function(method_resolution.function)
        llvm_args = self.lower_bound_call_arguments(method_resolution.call)
        self._apply_calling_convention(method_resolution.function.signature)
        result = self.emit_resolved_call(
            node, callee, method_resolution.function.signature, llvm_args
        )
        if result is None:
            return
        self._register_call_result_cleanup(node, result)
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.FunctionDef) -> None:
        """
        title: Visit FunctionDef nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        function = self._semantic_function(
            node,
            label="function definition",
        )
        generator = getattr(
            getattr(node, "semantic", None),
            "resolved_generator_function",
            None,
        )
        if generator is not None:
            cast(Any, self)._lower_generator_function(node, generator)
            return
        signature = function.signature
        function_key = function.symbol_id
        fn = self._declare_semantic_function(function)
        if function_key in self._emitted_function_bodies:
            self.result_stack.append(fn)
            return

        basic_block = fn.append_basic_block("entry")
        self._llvm.ir_builder = ir.IRBuilder(basic_block)
        previous_return_type = self._current_function_return_type
        previous_signature = self._current_function_signature
        previous_cleanups = self.cleanup_stack
        self.cleanup_stack = []
        previous_construction = self.class_construction_stack
        self.class_construction_stack = []
        self._current_function_return_type = signature.return_type
        self._current_function_signature = signature
        previous_exception_state = (
            self.exception_context,
            self.exception_result_slot,
            self.exception_targets,
            self.pending_returns,
        )
        self.exception_context = (
            fn.args[0] if signature.exception_abi else None
        )
        self.exception_result_slot = (
            fn.args[-1]
            if signature.exception_abi
            and not isinstance(signature.return_type, astx.NoneType)
            else None
        )
        self.exception_targets = []
        self.pending_returns = []

        try:
            hidden_parameter_count = len(function.args) - len(
                function.prototype.args.nodes
            )
            offset = int(signature.exception_abi)
            source_args = fn.args[offset : offset + len(function.args)]
            for idx, llvm_arg in enumerate(source_args):
                arg_symbol = function.args[idx]
                arg_type = self._llvm_type_for_ast_type(
                    signature.parameters[idx].type_
                )
                if arg_type is None:
                    parameter_type_name = display_type_name(
                        signature.parameters[idx].type_
                    )
                    parameter_node = (
                        function.prototype.args.nodes[
                            idx - hidden_parameter_count
                        ]
                        if idx >= hidden_parameter_count
                        else function.prototype
                    )
                    raise_lowering_error(
                        "cannot lower parameter "
                        f"'{arg_symbol.name}' of '{function.name}' with "
                        f"type {parameter_type_name}",
                        code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
                        node=parameter_node,
                    )
                storage: ir.Value = llvm_arg
                if (
                    signature.parameters[idx].passing_kind
                    is ParameterPassingKind.BY_VALUE
                ):
                    storage = self._llvm.ir_builder.alloca(
                        arg_type,
                        name=arg_symbol.name,
                    )
                    self._llvm.ir_builder.store(llvm_arg, storage)
                if idx < hidden_parameter_count:
                    symbol_key = arg_symbol.symbol_id
                else:
                    symbol_key = semantic_symbol_key(
                        function.prototype.args.nodes[
                            idx - hidden_parameter_count
                        ],
                        arg_symbol.symbol_id,
                    )
                self.named_values[symbol_key] = storage
                if idx >= hidden_parameter_count:
                    argument = function.prototype.args.nodes[
                        idx - hidden_parameter_count
                    ]
                    bind_text_query_cache(self, argument, storage)
                    ownership = resource_ownership(argument)
                    if (
                        ownership is not None
                        and ownership.resource_kind
                        in {*CLASS_RESOURCES, *ARROW_RESOURCES}
                        and ownership.kind is OwnershipKind.OWNED
                    ):
                        self.class_acquire(argument, llvm_arg)
                        self.class_cleanup(
                            argument, storage, symbol_key, storage=True
                        )
                if idx == 0 and signature.metadata.get("is_class_initializer"):
                    self.class_construction_stack = [llvm_arg]

            self.visit(node.body)
            if not self._llvm.ir_builder.block.is_terminated:
                if isinstance(signature.return_type, astx.NoneType):
                    self._emit_active_cleanups()
                    if not self._llvm.ir_builder.block.is_terminated:
                        self.emit_success_return(None)
                else:
                    raise_lowering_internal_error(
                        f"function '{function.name}' reached lowering "
                        "without a terminating return",
                        node=node,
                        notes=(
                            "semantic analysis should reject reachable "
                            "non-void fallthrough before lowering",
                        ),
                    )
        finally:
            self.cleanup_stack = previous_cleanups
            self.class_construction_stack = previous_construction
            self._current_function_return_type = previous_return_type
            self._current_function_signature = previous_signature
            (
                self.exception_context,
                self.exception_result_slot,
                self.exception_targets,
                self.pending_returns,
            ) = previous_exception_state

        self._emitted_function_bodies.add(function_key)
        self.result_stack.append(fn)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.FunctionPrototype) -> None:
        """
        title: Visit FunctionPrototype nodes.
        parameters:
          node: Syntax node to process.
        """
        function = self._semantic_function(
            node,
            label="function prototype",
        )
        if function.signature.operation is not None:
            return
        fn = self._declare_semantic_function(function)
        self.result_stack.append(fn)

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.FunctionReturn) -> None:
        """
        title: Visit FunctionReturn nodes.
        parameters:
          node: Syntax node to process.
        """
        if self._current_generator_frame_ptr is not None:
            if node.value is not None and not isinstance(
                node.value, astx.LiteralNone
            ):
                depth = len(self.result_stack)
                self.visit(node.value)
                del self.result_stack[depth:]
            cast(Any, self)._emit_generator_stop(node)
            return
        return_resolution = self._semantic_return_resolution(node)
        if return_resolution.returns_void:
            if node.value is not None and not isinstance(
                node.value, astx.LiteralNone
            ):
                depth = len(self.result_stack)
                self.visit(node.value)
                del self.result_stack[depth:]
            self._emit_active_cleanups()
            if not self._llvm.ir_builder.block.is_terminated:
                completed_cleanups = self.cleanup_stack
                self.cleanup_stack = []
                try:
                    self.abandon_pending_returns()
                    self.emit_success_return(None)
                finally:
                    self.cleanup_stack = completed_cleanups
            return

        if node.value is not None:
            self.visit(node.value)
            retval = require_lowered_value(
                safe_pop(self.result_stack),
                node=node.value,
                context="return expression",
            )
        else:
            retval = None

        if retval is None:
            raise_lowering_internal_error(
                "return expression did not lower to a value",
                node=node,
            )

        retval = self._cast_ast_value(
            retval,
            source_type=self._resolved_ast_type(node.value),
            target_type=return_resolution.expected_type,
        )
        return_ownership = resource_ownership(node)
        preserve_source = (
            return_ownership is not None
            and return_ownership.source_symbol_id is not None
            and return_ownership.resource_kind
            in {ResourceKind.STRING, *CLASS_RESOURCES, *ARROW_RESOURCES}
            and (
                bool(self.pending_returns)
                or any(
                    item.kind is CleanupKind.FINALLY
                    for item in self.cleanup_stack
                )
            )
        )
        if (
            return_ownership is not None
            and return_ownership.resource_kind
            in {
                *CLASS_RESOURCES,
                *ARROW_RESOURCES,
            }
            and (
                preserve_source
                or return_ownership.transfer_kind
                is not OwnershipTransferKind.MOVE
            )
        ):
            self.class_operation(node, "retain", retval)
        if (
            return_ownership is not None
            and return_ownership.resource_kind is ResourceKind.STRING
            and (
                preserve_source
                or return_ownership.transfer_kind is OwnershipTransferKind.COPY
            )
        ):
            retval = self._copy_string_to_heap(node, retval)
        elif (
            return_ownership is not None
            and return_ownership.kind is OwnershipKind.OWNED_OR_STATIC
        ):
            # The result ABI always transfers a heap pointer. Reuse the
            # current owner or copy a static generation before committing.
            owner = require_semantic_metadata(
                self.named_values.get(
                    f"string.owner:{return_ownership.source_symbol_id}"
                ),
                node=node,
                metadata="string owner slot",
                context="return string local",
            )
            builder = self._llvm.ir_builder
            heap_pointer = builder.load(owner)
            is_static = builder.icmp_unsigned(
                "==", heap_pointer, ir.Constant(retval.type, None)
            )
            result = self.create_entry_block_alloca(
                "return.string", retval.type
            )
            builder.store(retval, result)
            with builder.if_then(is_static):
                builder.store(self._copy_string_to_heap(node, retval), result)
            retval = builder.load(result)
        fn_return_type = self._llvm_type_for_ast_type(
            return_resolution.expected_type
        )
        if (
            isinstance(fn_return_type, ir.IntType)
            and fn_return_type.width == 1
        ):
            if is_int_type(retval.type) and retval.type.width != 1:
                retval = self._llvm.ir_builder.trunc(retval, ir.IntType(1))
        previous_pending = self.pending_returns
        actions: list[CleanupEmitter] = []
        if return_ownership is not None:
            if return_ownership.resource_kind in {
                *CLASS_RESOURCES,
                *ARROW_RESOURCES,
            }:
                actions.append(
                    lambda: self.class_operation(node, "release", retval)
                )
            elif return_ownership.resource_kind is ResourceKind.STRING:
                free = self.require_runtime_symbol("libc", "free")

                def abandon_string() -> None:
                    """
                    title: Release a string result whose return was replaced.
                    """
                    self._llvm.ir_builder.call(free, [retval])

                actions.append(abandon_string)
            elif return_ownership.resource_kind is ResourceKind.LIST:
                returned_list = self.create_entry_block_alloca(
                    "return.list", retval.type
                )
                self._llvm.ir_builder.store(retval, returned_list)

                def abandon_list() -> None:
                    """
                    title: Destroy a moved list whose return was replaced.
                    """
                    list_storage_call(
                        self,
                        node,
                        return_resolution.expected_type,
                        LIST_DESTROY_SYMBOL,
                        [returned_list],
                    )

                actions.append(abandon_list)
        restore_depth = None
        if (
            return_ownership is not None
            and return_ownership.resource_kind is ResourceKind.LIST
            and return_ownership.transfer_kind is OwnershipTransferKind.MOVE
            and return_ownership.source_symbol_id is not None
        ):
            restore_depth = next(
                (
                    index
                    for index, action in enumerate(self.cleanup_stack)
                    if action.owner_symbol_id
                    == return_ownership.source_symbol_id
                ),
                None,
            )
        completion = PendingReturn(
            tuple(actions),
            tuple(self.exception_targets),
            tuple(self.loop_stack),
            restore_depth,
        )
        self.pending_returns = [*previous_pending, completion]
        original_cleanups = self.cleanup_stack
        exclusions = (
            frozenset()
            if preserve_source
            else self._return_cleanup_exclusions(node)
        )
        self.cleanup_stack = [
            CleanupAction(
                lambda: None,
                owner_symbol_id=item.owner_symbol_id,
                fallible=False,
            )
            if item.owner_symbol_id in exclusions
            else item
            for item in original_cleanups
        ]
        try:
            self._emit_active_cleanups()
            if not self._llvm.ir_builder.block.is_terminated:
                self.cleanup_stack = []
                self.abandon_pending_returns(tuple(previous_pending))
                self.emit_success_return(retval)
        finally:
            self.pending_returns = previous_pending
            self.cleanup_stack = original_cleanups
