"""
title: Binary-operator visitor mixins for llvmliteir.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import astx

from astx.binary_op import (
    SPECIALIZED_BINARY_OP_EXTRA,
    AddBinOp,
    AssignmentBinOp,
    BitAndBinOp,
    BitOrBinOp,
    BitXorBinOp,
    DivBinOp,
    EqBinOp,
    GeBinOp,
    GtBinOp,
    LeBinOp,
    LeftShiftBinOp,
    LogicalAndBinOp,
    LogicalOrBinOp,
    LtBinOp,
    ModBinOp,
    MulBinOp,
    NeBinOp,
    RightShiftBinOp,
    SubBinOp,
    specialize_binary_op,
)
from llvmlite import ir
from public import private

from irx.analysis.arrow_conversion import ARROW_RESOURCES
from irx.analysis.resolved_nodes import (
    ImplicitConversion,
    OwnershipTransferKind,
    ResolvedOperator,
    ResourceKind,
    SemanticInfo,
)
from irx.analysis.types import CLASS_RESOURCES
from irx.builder.core import (
    VisitorCore,
    semantic_assignment_key,
    semantic_flag,
    semantic_fma_rhs,
    uses_unsigned_semantics,
)
from irx.builder.diagnostics import (
    raise_lowering_internal_error,
    require_lowered_value,
    require_semantic_metadata,
)
from irx.builder.lowering.classes import ClassVisitorMixin
from irx.builder.lowering.list import ListVisitorMixin
from irx.builder.lowering.nullable import NullableVisitorMixin
from irx.builder.lowering.sets import emit_set_comparison, lower_set_operation
from irx.builder.numeric import integer_operation, resolved_integer_operation
from irx.builder.runtime import safe_pop
from irx.builder.types import is_fp_type, is_int_type
from irx.builder.vector import emit_add, emit_int_div, is_vector
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.backend import Visitor


@typechecked
class BinaryOpVisitorMixin(ClassVisitorMixin):
    """
    title: Lower binary operations to LLVM.
    """

    def compound_conversion(
        self,
        node: astx.AugAssign,
        value: ir.Value,
        conversion: ImplicitConversion,
    ) -> ir.Value:
        """
        title: Apply an analyzed lossless scalar compound conversion.
        parameters:
          node: Syntax node to process.
          value: Value to process.
          conversion: Conversion.
        returns: 'Result of this operation: apply an analyzed lossless scalar
          compound conversion.'
        """
        numeric = require_semantic_metadata(
            conversion.numeric,
            node=node,
            metadata="numeric conversion",
            context="compound assignment",
        )
        if not numeric.implicit:
            raise_lowering_internal_error(
                "compound assignment requires a lossless conversion plan",
                node=node,
            )
        return self._cast_ast_value(
            value,
            source_type=numeric.source_type,
            target_type=numeric.target_type,
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.AugAssign) -> None:
        """
        title: Load, compute, and store a resolved scalar compound mutation.
        summary: Snapshot the target before evaluating the RHS once.
          Guards and conversions precede the single store; failure preserves
          the target except for independent RHS effects. Push only the
          stored result.
        parameters:
          node: Syntax node to process.
        """
        if lower_set_operation(cast(VisitorCore, self), node):
            return
        semantic = require_semantic_metadata(
            cast(SemanticInfo | None, getattr(node, "semantic", None)),
            node=node,
            metadata="semantic",
            context="compound assignment",
        )
        plan = require_semantic_metadata(
            semantic.resolved_aug_assignment,
            node=node,
            metadata="resolved_aug_assignment",
            context="compound assignment",
        )
        operation = plan.operation
        require_semantic_metadata(
            operation.computation_type,
            node=node,
            metadata="computation_type",
            context="compound assignment",
        )
        left = require_semantic_metadata(
            operation.lhs_conversion,
            node=node,
            metadata="lhs_conversion",
            context="compound assignment",
        )
        right = require_semantic_metadata(
            operation.rhs_conversion,
            node=node,
            metadata="rhs_conversion",
            context="compound assignment",
        )
        op = operation.op_code
        if op not in {"+", "-", "*", "/", "%"}:
            raise_lowering_internal_error(
                "unsupported resolved compound operator", node=node
            )
        list_store = semantic.resolved_list_store
        depth = len(self.cleanup_stack) if list_store is not None else 0
        if list_store is not None:
            element_type = require_semantic_metadata(
                self._llvm_type_for_ast_type(list_store.element_type),
                node=node,
                metadata="element storage type",
                context="indexed compound assignment",
            )
            address = cast(ListVisitorMixin, self).list_store_address(
                list_store, element_type
            )
        elif isinstance(node.target, astx.FieldAccess):
            address = self._field_address(node.target)
        else:
            address = self.named_values.get(plan.target.symbol_id)
            if address is None:
                raise_lowering_internal_error(
                    "compound assignment target has no resolved storage",
                    node=node,
                )
            address = self.binding_address(node.target, address)
        old = self._llvm.ir_builder.load(address)
        self.visit(node.value)
        rhs = require_lowered_value(
            safe_pop(self.result_stack),
            node=node.value,
            context="compound assignment RHS",
        )
        lhs = self.compound_conversion(node, old, left)
        rhs = self.compound_conversion(node, rhs, right)
        if is_fp_type(lhs.type):
            if op == "%":
                # LLVM frem may become a platform fmod call at link time.
                self.runtime_features.activate("libm")
            instruction = {
                "+": "fadd",
                "-": "fsub",
                "*": "fmul",
                "/": "fdiv",
                "%": "frem",
            }[op]
            result = getattr(self._llvm.ir_builder, instruction)(lhs, rhs)
        elif op in {"+", "-", "*"}:
            result = integer_operation(
                cast(VisitorCore, self), node, lhs, rhs, operation, op
            )
        else:
            self._guard_scalar_integer_divisor(
                node, lhs, rhs, unsigned=operation.flags.unsigned
            )
            instruction = ("u" if operation.flags.unsigned else "s") + (
                "div" if op == "/" else "rem"
            )
            result = getattr(self._llvm.ir_builder, instruction)(lhs, rhs)
        result = self.compound_conversion(node, result, plan.store_conversion)
        if list_store is not None and len(self.cleanup_stack) > depth:
            self._emit_temporary_cleanups(depth)
        self._llvm.ir_builder.store(result, address)
        self.result_stack.append(result)

    def _resolved_binary_variant(self, node: astx.BinaryOp) -> astx.BinaryOp:
        """
        title: Resolved binary variant.
        parameters:
          node: Syntax node to process.
        returns: 'Result of this operation: resolved binary variant.'
        """
        semantic = getattr(node, "semantic", None)
        extras = getattr(semantic, "extras", None)
        if isinstance(extras, dict):
            specialized = extras.get(SPECIALIZED_BINARY_OP_EXTRA)
            if isinstance(specialized, astx.BinaryOp):
                return specialized
        return specialize_binary_op(node)

    def _load_binary_operands(
        self,
        node: astx.BinaryOp,
        *,
        unify_numeric: bool = True,
    ) -> tuple[ir.Value, ir.Value, bool]:
        """
        title: Load binary operands.
        parameters:
          node: Syntax node to process.
          unify_numeric: Whether to use unify numeric.
        returns: Loaded binary operands.
        """
        self.visit(node.lhs)
        llvm_lhs = safe_pop(self.result_stack)
        self.visit(node.rhs)
        llvm_rhs = safe_pop(self.result_stack)

        if llvm_lhs is None or llvm_rhs is None:
            raise Exception("codegen: Invalid lhs/rhs")

        unsigned = uses_unsigned_semantics(node)
        if (
            unify_numeric
            and self._is_numeric_value(llvm_lhs)
            and self._is_numeric_value(llvm_rhs)
        ):
            semantic = require_semantic_metadata(
                getattr(node, "semantic", None),
                node=node,
                metadata="semantic",
                context="binary",
            )
            operation = require_semantic_metadata(
                semantic.resolved_operator,
                node=node,
                metadata="resolved_operator",
                context="numeric operands",
            )
            require_semantic_metadata(
                operation.computation_type,
                node=node,
                metadata="computation_type",
                context="numeric operands",
            )
            unsigned = operation.flags.unsigned
            left = require_semantic_metadata(
                operation.lhs_conversion,
                node=node,
                metadata="lhs_conversion",
                context="numeric operands",
            )
            right = require_semantic_metadata(
                operation.rhs_conversion,
                node=node,
                metadata="rhs_conversion",
                context="numeric operands",
            )
            llvm_lhs = self._cast_ast_value(
                llvm_lhs,
                source_type=require_semantic_metadata(
                    left.source_type,
                    node=node,
                    metadata="lhs_conversion.source_type",
                    context="numeric operands",
                ),
                target_type=require_semantic_metadata(
                    left.target_type,
                    node=node,
                    metadata="lhs_conversion.target_type",
                    context="numeric operands",
                ),
            )
            llvm_rhs = self._cast_ast_value(
                llvm_rhs,
                source_type=require_semantic_metadata(
                    right.source_type,
                    node=node,
                    metadata="rhs_conversion.source_type",
                    context="numeric operands",
                ),
                target_type=require_semantic_metadata(
                    right.target_type,
                    node=node,
                    metadata="rhs_conversion.target_type",
                    context="numeric operands",
                ),
            )

        return llvm_lhs, llvm_rhs, unsigned

    def _emit_vector_add(
        self,
        node: AddBinOp,
        llvm_lhs: ir.Value,
        llvm_rhs: ir.Value,
    ) -> ir.Value | None:
        """
        title: Emit vector add.
        parameters:
          node: Syntax node to process.
          llvm_lhs: LLVM left operand.
          llvm_rhs: LLVM right operand.
        returns: 'Result of this operation: emit vector add.'
        """
        if not (is_vector(llvm_lhs) and is_vector(llvm_rhs)):
            return None

        is_float_vec = is_fp_type(llvm_lhs.type.element)
        prev_fast_math = self._fast_math_enabled
        if is_float_vec and semantic_flag(node, "fast_math"):
            self.set_fast_math(True)
        try:
            if is_float_vec:
                result = self._llvm.ir_builder.fadd(
                    llvm_lhs, llvm_rhs, name="vfaddtmp"
                )
                self._apply_fast_math(result)
            else:
                result = resolved_integer_operation(
                    cast(VisitorCore, self), node, llvm_lhs, llvm_rhs, "+"
                )
        finally:
            self.set_fast_math(prev_fast_math)
        return result

    def _load_boolean_operands(
        self,
        node: astx.BinaryOp,
    ) -> tuple[ir.Value, ir.Value]:
        """
        title: Load Boolean operands for logical operators.
        parameters:
          node: Syntax node to process.
        returns: Loaded boolean operands for logical operators.
        """
        llvm_lhs, llvm_rhs, _unsigned = self._load_binary_operands(
            node,
            unify_numeric=False,
        )
        if (
            not is_int_type(llvm_lhs.type)
            or llvm_lhs.type.width != 1
            or not is_int_type(llvm_rhs.type)
            or llvm_rhs.type.width != 1
        ):
            raise Exception(
                "codegen: logical operator "
                f"'{node.op_code}' must lower Boolean operands."
            )
        return llvm_lhs, llvm_rhs

    def _lower_short_circuit_boolean(
        self,
        node: astx.BinaryOp,
        *,
        short_circuit_value: bool,
        name: str,
    ) -> None:
        """
        title: Lower one left-to-right short-circuit Boolean expression.
        parameters:
          node: Syntax node to process.
          short_circuit_value: Whether to use short circuit value.
          name: Name identifying the declaration or operation.
        """
        self.visit(node.lhs)
        llvm_lhs = safe_pop(self.result_stack)
        if (
            llvm_lhs is None
            or not is_int_type(llvm_lhs.type)
            or llvm_lhs.type.width != 1
        ):
            raise_lowering_internal_error(
                "logical operator lhs must lower to Boolean i1",
                node=node.lhs,
            )

        lhs_block = self._llvm.ir_builder.block
        function = self._llvm.ir_builder.function
        rhs_block = function.append_basic_block(f"logical.{name}.rhs")
        merge_block = function.append_basic_block(f"logical.{name}.merge")
        if short_circuit_value:
            self._llvm.ir_builder.cbranch(
                llvm_lhs,
                merge_block,
                rhs_block,
            )
        else:
            self._llvm.ir_builder.cbranch(
                llvm_lhs,
                rhs_block,
                merge_block,
            )

        self._llvm.ir_builder.position_at_start(rhs_block)
        rhs_cleanup_depth = len(self.cleanup_stack)
        self.visit(node.rhs)
        llvm_rhs = safe_pop(self.result_stack)
        if (
            llvm_rhs is None
            or not is_int_type(llvm_rhs.type)
            or llvm_rhs.type.width != 1
        ):
            raise_lowering_internal_error(
                "logical operator rhs must lower to Boolean i1",
                node=node.rhs,
            )
        # The other path reaches the merge without acquiring these values.
        if len(self.cleanup_stack) > rhs_cleanup_depth:
            self._emit_temporary_cleanups(rhs_cleanup_depth)
        rhs_end_block = self._llvm.ir_builder.block
        if rhs_end_block.is_terminated:
            raise_lowering_internal_error(
                "logical operator rhs terminated its expression block",
                node=node.rhs,
            )
        self._llvm.ir_builder.branch(merge_block)

        self._llvm.ir_builder.position_at_start(merge_block)
        result = self._llvm.ir_builder.phi(
            self._llvm.BOOLEAN_TYPE,
            name=name,
        )
        result.add_incoming(
            ir.Constant(self._llvm.BOOLEAN_TYPE, short_circuit_value),
            lhs_block,
        )
        result.add_incoming(llvm_rhs, rhs_end_block)
        self.result_stack.append(result)

    def _guard_scalar_integer_divisor(
        self,
        node: astx.AST,
        llvm_lhs: ir.Value,
        llvm_rhs: ir.Value,
        *,
        unsigned: bool,
    ) -> None:
        """
        title: Reject zero and unrepresentable signed integer division.
        parameters:
          node: Syntax node to process.
          llvm_lhs: LLVM left operand.
          llvm_rhs: LLVM right operand.
          unsigned: Whether to use unsigned semantics.
        """
        if not is_int_type(llvm_lhs.type) or not is_int_type(llvm_rhs.type):
            raise_lowering_internal_error(
                "integer division guard requires integer operands",
                node=node,
            )
        if llvm_lhs.type != llvm_rhs.type:
            raise_lowering_internal_error(
                "integer division guard requires unified operand types",
                node=node,
            )

        zero = ir.Constant(llvm_rhs.type, 0)
        valid = self._llvm.ir_builder.icmp_unsigned("!=", llvm_rhs, zero)
        self._guard_runtime_condition(
            node,
            valid,
            code="ARX-RUNTIME-ARITHMETIC-001",
            message="integer division or remainder by zero",
            block_name="integer.division.zero",
            exception_role="ZeroDivisionError",
        )
        if not unsigned:
            width = llvm_lhs.type.width
            minimum = ir.Constant(llvm_lhs.type, -(1 << (width - 1)))
            negative_one = ir.Constant(llvm_rhs.type, -1)
            minimum_lhs = self._llvm.ir_builder.icmp_signed(
                "==", llvm_lhs, minimum
            )
            negative_one_rhs = self._llvm.ir_builder.icmp_signed(
                "==", llvm_rhs, negative_one
            )
            overflow = self._llvm.ir_builder.and_(
                minimum_lhs, negative_one_rhs
            )
            self._guard_runtime_condition(
                node,
                self._llvm.ir_builder.not_(overflow),
                code="ARX-RUNTIME-ARITHMETIC-001",
                message="integer division or remainder result overflows",
                block_name="integer.division.overflow",
                exception_role="OverflowError",
            )

    def _emit_vector_sub(
        self,
        node: SubBinOp,
        llvm_lhs: ir.Value,
        llvm_rhs: ir.Value,
    ) -> ir.Value | None:
        """
        title: Emit vector sub.
        parameters:
          node: Syntax node to process.
          llvm_lhs: LLVM left operand.
          llvm_rhs: LLVM right operand.
        returns: 'Result of this operation: emit vector sub.'
        """
        if not (is_vector(llvm_lhs) and is_vector(llvm_rhs)):
            return None

        is_float_vec = is_fp_type(llvm_lhs.type.element)
        prev_fast_math = self._fast_math_enabled
        if is_float_vec and semantic_flag(node, "fast_math"):
            self.set_fast_math(True)
        try:
            if is_float_vec:
                result = self._llvm.ir_builder.fsub(
                    llvm_lhs, llvm_rhs, name="vfsubtmp"
                )
                self._apply_fast_math(result)
            else:
                result = resolved_integer_operation(
                    cast(VisitorCore, self), node, llvm_lhs, llvm_rhs, "-"
                )
        finally:
            self.set_fast_math(prev_fast_math)
        return result

    def _emit_vector_mul(
        self,
        node: MulBinOp,
        llvm_lhs: ir.Value,
        llvm_rhs: ir.Value,
    ) -> ir.Value | None:
        """
        title: Emit vector mul.
        parameters:
          node: Syntax node to process.
          llvm_lhs: LLVM left operand.
          llvm_rhs: LLVM right operand.
        returns: 'Result of this operation: emit vector mul.'
        """
        if not (is_vector(llvm_lhs) and is_vector(llvm_rhs)):
            return None

        is_float_vec = is_fp_type(llvm_lhs.type.element)
        set_fast = is_float_vec and semantic_flag(node, "fast_math")
        if semantic_flag(node, "fma") and is_float_vec:
            fma_rhs_node = semantic_fma_rhs(node)
            if fma_rhs_node is None:
                raise Exception("FMA requires a third operand (fma_rhs)")
            self.visit(fma_rhs_node)
            llvm_fma_rhs = safe_pop(self.result_stack)
            if llvm_fma_rhs is None:
                raise Exception("FMA requires a valid third operand")
            if llvm_fma_rhs.type != llvm_lhs.type:
                raise Exception(
                    f"FMA operand type mismatch: "
                    f"{llvm_lhs.type} vs {llvm_fma_rhs.type}"
                )
            prev_fast_math = self._fast_math_enabled
            if set_fast:
                self.set_fast_math(True)
            try:
                return self._emit_fma(llvm_lhs, llvm_rhs, llvm_fma_rhs)
            finally:
                self.set_fast_math(prev_fast_math)

        prev_fast_math = self._fast_math_enabled
        if set_fast:
            self.set_fast_math(True)
        try:
            if is_float_vec:
                result = self._llvm.ir_builder.fmul(
                    llvm_lhs, llvm_rhs, name="vfmultmp"
                )
                self._apply_fast_math(result)
            else:
                result = resolved_integer_operation(
                    cast(VisitorCore, self), node, llvm_lhs, llvm_rhs, "*"
                )
        finally:
            self.set_fast_math(prev_fast_math)
        return result

    def _emit_vector_div(
        self,
        node: DivBinOp,
        llvm_lhs: ir.Value,
        llvm_rhs: ir.Value,
        *,
        unsigned: bool,
    ) -> ir.Value | None:
        """
        title: Emit vector div.
        parameters:
          node: Syntax node to process.
          llvm_lhs: LLVM left operand.
          llvm_rhs: LLVM right operand.
          unsigned: Whether to use unsigned semantics.
        returns: 'Result of this operation: emit vector div.'
        """
        if not (is_vector(llvm_lhs) and is_vector(llvm_rhs)):
            return None

        is_float_vec = is_fp_type(llvm_lhs.type.element)
        prev_fast_math = self._fast_math_enabled
        if is_float_vec and semantic_flag(node, "fast_math"):
            self.set_fast_math(True)
        try:
            if is_float_vec:
                result = self._llvm.ir_builder.fdiv(
                    llvm_lhs, llvm_rhs, name="vfdivtmp"
                )
                self._apply_fast_math(result)
            else:
                for lane in range(llvm_lhs.type.count):
                    index = ir.Constant(ir.IntType(32), lane)
                    self._guard_scalar_integer_divisor(
                        node,
                        self._llvm.ir_builder.extract_element(llvm_lhs, index),
                        self._llvm.ir_builder.extract_element(llvm_rhs, index),
                        unsigned=unsigned,
                    )
                result = emit_int_div(
                    self._llvm.ir_builder, llvm_lhs, llvm_rhs, unsigned
                )
        finally:
            self.set_fast_math(prev_fast_math)
        return result

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.BinaryOp) -> None:
        """
        title: Visit BinaryOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        if lower_set_operation(cast(VisitorCore, self), node):
            return
        specialized = self._resolved_binary_variant(node)
        if specialized is node:
            raise Exception(f"Binary op {node.op_code} not implemented yet.")
        self.visit(specialized)

    @VisitorCore.visit.dispatch
    def visit(self, node: AssignmentBinOp) -> None:
        """
        title: Visit AssignmentBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        semantic = getattr(node, "semantic", None)
        if (
            isinstance(semantic, SemanticInfo)
            and semantic.resolved_list_store is not None
        ):
            cast(ListVisitorMixin, self).lower_list_store(
                node, semantic.resolved_list_store
            )
            return
        var_lhs = node.lhs
        if not isinstance(
            var_lhs,
            (
                astx.Identifier,
                astx.FieldAccess,
                astx.BaseFieldAccess,
                astx.StaticFieldAccess,
            ),
        ):
            raise Exception("destination of '=' must be a variable or field")

        lhs_name = (
            var_lhs.name
            if isinstance(var_lhs, astx.Identifier)
            else getattr(var_lhs, "field_name", "field")
        )
        lhs_key = semantic_assignment_key(node, lhs_name)
        if isinstance(var_lhs, astx.Identifier) and lhs_key in self.const_vars:
            raise Exception(
                f"Cannot assign to '{lhs_name}': declared as constant"
            )

        managed = (
            semantic.resolved_resource_store if semantic is not None else None
        )
        if (
            managed is not None
            and managed.resource_kind
            in {*CLASS_RESOURCES, ResourceKind.FILE, *ARROW_RESOURCES}
        ) or (semantic is not None and semantic.lifecycle_field_store):
            address = self._lvalue_address(var_lhs)
            self.visit(node.rhs)
            value = require_lowered_value(
                safe_pop(self.result_stack),
                node=node.rhs,
                context="managed assignment",
            )
            assert managed is not None
            if managed.resource_kind is ResourceKind.LIST:
                self.store_local_resource(node, address, value)
                return
            value = self._cast_ast_value(
                value,
                source_type=self._resolved_ast_type(node.rhs),
                target_type=self._resolved_ast_type(node),
            )
            if managed.resource_kind in {*CLASS_RESOURCES, *ARROW_RESOURCES}:
                value = self.class_acquire(node, value)
                previous = self._llvm.ir_builder.load(address)
                # A failing release still consumes the old reference. Publish
                # the new generation before checked rollback can revisit it.
                self._llvm.ir_builder.store(value, address)
                if managed.resource_kind in ARROW_RESOURCES:
                    assert managed.owner_symbol_id is not None
                    self.arrow_release_binding(
                        node, previous, managed.owner_symbol_id
                    )
                    count = self.arrow_reference_count(managed.owner_symbol_id)
                    self._llvm.ir_builder.store(
                        ir.Constant(ir.IntType(64), 1), count
                    )
                else:
                    self.class_operation(node, "release", previous)
            elif managed.resource_kind is ResourceKind.STRING:
                if managed.transfer_kind is OwnershipTransferKind.COPY:
                    value = self._copy_string_to_heap(node, value)
                free = self.require_runtime_symbol("libc", "free")
                self._llvm.ir_builder.call(
                    free, [self._llvm.ir_builder.load(address)]
                )
            if managed.resource_kind not in {
                *CLASS_RESOURCES,
                *ARROW_RESOURCES,
            }:
                self._llvm.ir_builder.store(value, address)
            self.result_stack.append(value)
            return
        self.visit(node.rhs)
        llvm_rhs = safe_pop(self.result_stack)
        if llvm_rhs is None:
            raise Exception("codegen: Invalid rhs expression.")
        llvm_rhs = self._cast_ast_value(
            llvm_rhs,
            source_type=self._resolved_ast_type(node.rhs),
            target_type=self._resolved_ast_type(node),
        )

        llvm_lhs = self._lvalue_address(var_lhs)
        llvm_rhs = self.store_local_resource(node, llvm_lhs, llvm_rhs)
        self.result_stack.append(llvm_rhs)

    @VisitorCore.visit.dispatch
    def visit(self, node: AddBinOp) -> None:
        """
        title: Visit AddBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, _unsigned = self._load_binary_operands(node)

        vector_result = self._emit_vector_add(node, llvm_lhs, llvm_rhs)
        if vector_result is not None:
            self.result_stack.append(vector_result)
            return

        if (
            isinstance(llvm_lhs.type, ir.PointerType)
            and isinstance(llvm_rhs.type, ir.PointerType)
            and llvm_lhs.type.pointee == self._llvm.INT8_TYPE
            and llvm_rhs.type.pointee == self._llvm.INT8_TYPE
        ):
            result = self._handle_string_concatenation(
                node,
                llvm_lhs,
                llvm_rhs,
            )
            self._register_owned_string_temporary(node, result)
        elif is_int_type(llvm_lhs.type):
            result = resolved_integer_operation(
                self, node, llvm_lhs, llvm_rhs, "+"
            )
        else:
            result = emit_add(
                self._llvm.ir_builder, llvm_lhs, llvm_rhs, "addtmp"
            )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: SubBinOp) -> None:
        """
        title: Visit SubBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, _unsigned = self._load_binary_operands(node)

        if self._try_set_binary_op(llvm_lhs, llvm_rhs, node.op_code):
            return

        vector_result = self._emit_vector_sub(node, llvm_lhs, llvm_rhs)
        if vector_result is not None:
            self.result_stack.append(vector_result)
            return

        if is_fp_type(llvm_lhs.type):
            result = self._llvm.ir_builder.fsub(llvm_lhs, llvm_rhs, "subtmp")
            self._apply_fast_math(result)
        else:
            result = resolved_integer_operation(
                self, node, llvm_lhs, llvm_rhs, "-"
            )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: MulBinOp) -> None:
        """
        title: Visit MulBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if TYPE_CHECKING:
            assert isinstance(self, Visitor)
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, _unsigned = self._load_binary_operands(node)

        vector_result = self._emit_vector_mul(node, llvm_lhs, llvm_rhs)
        if vector_result is not None:
            self.result_stack.append(vector_result)
            return

        if is_fp_type(llvm_lhs.type):
            result = self._llvm.ir_builder.fmul(llvm_lhs, llvm_rhs, "multmp")
            self._apply_fast_math(result)
        else:
            result = resolved_integer_operation(
                self, node, llvm_lhs, llvm_rhs, "*"
            )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: DivBinOp) -> None:
        """
        title: Visit DivBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)

        vector_result = self._emit_vector_div(
            node,
            llvm_lhs,
            llvm_rhs,
            unsigned=unsigned,
        )
        if vector_result is not None:
            self.result_stack.append(vector_result)
            return

        if is_fp_type(llvm_lhs.type):
            result = self._llvm.ir_builder.fdiv(llvm_lhs, llvm_rhs, "divtmp")
            self._apply_fast_math(result)
        elif unsigned:
            self._guard_scalar_integer_divisor(
                node,
                llvm_lhs,
                llvm_rhs,
                unsigned=True,
            )
            result = self._llvm.ir_builder.udiv(llvm_lhs, llvm_rhs, "divtmp")
        else:
            self._guard_scalar_integer_divisor(
                node,
                llvm_lhs,
                llvm_rhs,
                unsigned=False,
            )
            result = self._llvm.ir_builder.sdiv(llvm_lhs, llvm_rhs, "divtmp")
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: ModBinOp) -> None:
        """
        title: Visit ModBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)

        if is_vector(llvm_lhs) and is_vector(llvm_rhs):
            raise Exception(f"Vector binop {node.op_code} not implemented.")

        if is_fp_type(llvm_lhs.type) or is_fp_type(llvm_rhs.type):
            result = self._llvm.ir_builder.frem(llvm_lhs, llvm_rhs, "fremtmp")
        elif unsigned:
            self._guard_scalar_integer_divisor(
                node,
                llvm_lhs,
                llvm_rhs,
                unsigned=True,
            )
            result = self._llvm.ir_builder.urem(llvm_lhs, llvm_rhs, "uremtmp")
        else:
            self._guard_scalar_integer_divisor(
                node,
                llvm_lhs,
                llvm_rhs,
                unsigned=False,
            )
            result = self._llvm.ir_builder.srem(llvm_lhs, llvm_rhs, "sremtmp")
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: LogicalAndBinOp) -> None:
        """
        title: Visit LogicalAndBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        self._lower_short_circuit_boolean(
            node,
            short_circuit_value=False,
            name="andtmp",
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: LogicalOrBinOp) -> None:
        """
        title: Visit LogicalOrBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        self._lower_short_circuit_boolean(
            node,
            short_circuit_value=True,
            name="ortmp",
        )

    @private
    def lower_comparison_operand(
        self, node: astx.AST, plan: ResolvedOperator
    ) -> ir.Value | None:
        """
        title: Evaluate a comparison operand in its analyzed representation.
        parameters:
          node: Operand to evaluate.
          plan: Resolved comparison consuming the operand.
        returns: Lowered comparison operand when it has a runtime value.
        """
        if plan.list_equality is not None:
            return cast(ListVisitorMixin, self).list_comparison_value(node)
        self.visit(node)
        return safe_pop(self.result_stack)

    @private
    def emit_chain_comparison(
        self,
        node: astx.AST,
        comparison: ResolvedOperator,
        left: ir.Value | None,
        right: ir.Value | None,
    ) -> ir.Value:
        """
        title: Compare two lowered operands using one analyzed chain step.
        parameters:
          node: Source operand for diagnostics.
          comparison: Resolved adjacent comparison.
          left: Lowered left operand, possibly reused from a previous step.
          right: Lowered right operand.
        returns: Boolean comparison result.
        """
        if comparison.constant_result is not None:
            return ir.Constant(
                self._llvm.BOOLEAN_TYPE, int(comparison.constant_result)
            )
        if left is None or right is None:
            raise_lowering_internal_error(
                "comparison operand has no lowered value", node=node
            )
        if comparison.set_comparison is not None:
            return emit_set_comparison(
                cast(VisitorCore, self), comparison.set_comparison, left, right
            )
        if comparison.list_equality is not None:
            equal = cast(ListVisitorMixin, self).emit_list_equality(
                node, comparison.list_equality, left, right
            )
            if comparison.op_code == "!=":
                return self._llvm.ir_builder.not_(equal, name="list.not.equal")
            return equal
        if comparison.string_comparison:
            return self._handle_string_comparison(
                left, right, comparison.op_code
            )
        if comparison.computation_type is not None:
            lhs = require_semantic_metadata(
                comparison.lhs_conversion,
                node=node,
                metadata="lhs conversion",
                context="comparison chain",
            )
            rhs = require_semantic_metadata(
                comparison.rhs_conversion,
                node=node,
                metadata="rhs conversion",
                context="comparison chain",
            )
            left = self._cast_ast_value(
                left, source_type=lhs.source_type, target_type=lhs.target_type
            )
            right = self._cast_ast_value(
                right, source_type=rhs.source_type, target_type=rhs.target_type
            )
        return self._emit_numeric_compare(
            comparison.op_code,
            left,
            right,
            unsigned=comparison.flags.unsigned,
            name="chain.cmp",
        )

    @VisitorCore.visit.dispatch
    def visit(self, node: astx.CompareOp) -> None:
        """
        title: Evaluate a comparison chain left to right and short circuit.
        parameters:
          node: Analyzed comparison chain.
        """
        info = require_semantic_metadata(
            cast(SemanticInfo | None, getattr(node, "semantic", None)),
            node=node,
            metadata="semantic",
            context="comparison chain",
        )
        plans = info.comparison_chain
        if not plans or len(plans) != len(node.comparators):
            raise_lowering_internal_error(
                "incomplete comparison chain plan", node=node
            )

        builder = self._llvm.ir_builder
        function = builder.function
        merge = function.append_basic_block("chain.merge")
        incoming: list[tuple[ir.Value, ir.Block]] = []
        false = ir.Constant(self._llvm.BOOLEAN_TYPE, 0)
        depth = len(self.cleanup_stack)
        first = plans[0].set_comparison
        left = self.lower_comparison_operand(
            first.operands[0] if first else node.left, plans[0]
        )

        for index, (plan, operand) in enumerate(zip(plans, node.comparators)):
            rhs_depth = len(self.cleanup_stack)
            checked = plan.set_comparison
            right = self.lower_comparison_operand(
                checked.operands[1] if checked else operand, plan
            )
            if builder.block.is_terminated:
                raise_lowering_internal_error(
                    "comparison operand terminated its expression block",
                    node=operand,
                )
            result = self.emit_chain_comparison(operand, plan, left, right)
            if index == len(plans) - 1:
                self._emit_temporary_cleanups(depth)
                if not builder.block.is_terminated:
                    incoming.append((result, builder.block))
                    builder.branch(merge)
                break

            next_step = function.append_basic_block("chain.next")
            if len(self.cleanup_stack) == depth:
                incoming.append((false, builder.block))
                builder.cbranch(result, next_step, merge)
            else:
                stop = function.append_basic_block("chain.stop")
                builder.cbranch(result, next_step, stop)
                builder.position_at_end(stop)
                active = self.cleanup_stack.copy()
                self._emit_temporary_cleanups(depth)
                if not builder.block.is_terminated:
                    incoming.append((false, builder.block))
                    builder.branch(merge)
                self.cleanup_stack[:] = active

            builder.position_at_end(next_step)
            if rhs_depth > depth:
                # Only the right operand survives into the next comparison.
                right_actions = self.cleanup_stack[rhs_depth:]
                self.cleanup_stack[depth:] = (
                    right_actions + self.cleanup_stack[depth:rhs_depth]
                )
                self._emit_temporary_cleanups(depth + len(right_actions))
            left = right

        builder.position_at_end(merge)
        if not incoming:
            raise_lowering_internal_error(
                "comparison chain has no result", node=node
            )
        value = builder.phi(self._llvm.BOOLEAN_TYPE, name="chain.result")
        for result, predecessor in incoming:
            value.add_incoming(result, predecessor)
        self.result_stack.append(value)

    @VisitorCore.visit.dispatch
    def visit(self, node: LtBinOp) -> None:
        """
        title: Visit LtBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)
        if is_vector(llvm_lhs) and is_vector(llvm_rhs):
            raise Exception(f"Vector binop {node.op_code} not implemented.")
        result = self._emit_numeric_compare(
            "<",
            llvm_lhs,
            llvm_rhs,
            unsigned=unsigned,
            name="lttmp",
        )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: GtBinOp) -> None:
        """
        title: Visit GtBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)
        if is_vector(llvm_lhs) and is_vector(llvm_rhs):
            raise Exception(f"Vector binop {node.op_code} not implemented.")
        result = self._emit_numeric_compare(
            ">",
            llvm_lhs,
            llvm_rhs,
            unsigned=unsigned,
            name="gttmp",
        )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: LeBinOp) -> None:
        """
        title: Visit LeBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)
        if is_vector(llvm_lhs) and is_vector(llvm_rhs):
            raise Exception(f"Vector binop {node.op_code} not implemented.")
        result = self._emit_numeric_compare(
            "<=",
            llvm_lhs,
            llvm_rhs,
            unsigned=unsigned,
            name="letmp",
        )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: GeBinOp) -> None:
        """
        title: Visit GeBinOp nodes.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)
        if is_vector(llvm_lhs) and is_vector(llvm_rhs):
            raise Exception(f"Vector binop {node.op_code} not implemented.")
        result = self._emit_numeric_compare(
            ">=",
            llvm_lhs,
            llvm_rhs,
            unsigned=unsigned,
            name="getmp",
        )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: EqBinOp | NeBinOp) -> None:
        """
        title: Lower analyzed equality and inequality comparisons.
        parameters:
          node: Syntax node to process.
        """
        if cast(NullableVisitorMixin, self).lower_column_operation(node):
            return
        semantic = require_semantic_metadata(
            cast(SemanticInfo | None, getattr(node, "semantic", None)),
            node=node,
            metadata="semantic",
            context="equality comparison",
        )
        operation = require_semantic_metadata(
            semantic.resolved_operator,
            node=node,
            metadata="resolved_operator",
            context="equality comparison",
        )
        if operation.constant_result is not None:
            self.result_stack.append(
                ir.Constant(
                    self._llvm.BOOLEAN_TYPE, int(operation.constant_result)
                )
            )
            return
        if operation.list_equality is not None:
            left = self.lower_comparison_operand(node.lhs, operation)
            right = self.lower_comparison_operand(node.rhs, operation)
            self.result_stack.append(
                self.emit_chain_comparison(node, operation, left, right)
            )
            return
        llvm_lhs, llvm_rhs, unsigned = self._load_binary_operands(node)
        if is_vector(llvm_lhs) and is_vector(llvm_rhs):
            raise Exception(f"Vector binop {node.op_code} not implemented.")
        if operation.string_comparison:
            result = self._handle_string_comparison(
                llvm_lhs, llvm_rhs, node.op_code
            )
        else:
            result = self._emit_numeric_compare(
                node.op_code,
                llvm_lhs,
                llvm_rhs,
                unsigned=unsigned,
                name="eqtmp" if node.op_code == "==" else "netmp",
            )
        self.result_stack.append(result)

    @VisitorCore.visit.dispatch
    def visit(self, node: BitAndBinOp | BitOrBinOp | BitXorBinOp) -> None:
        """
        title: Lower bitwise operations and the corresponding set operations.
        parameters:
          node: Syntax node to process.
        """
        semantic = cast(SemanticInfo | None, getattr(node, "semantic", None))
        operation = (
            semantic.resolved_operator if semantic is not None else None
        )
        scalar = (
            operation is not None and operation.computation_type is not None
        )
        lhs, rhs, _unsigned = self._load_binary_operands(
            node, unify_numeric=scalar
        )
        if scalar:
            builder = self._llvm.ir_builder
            emit = {"&": builder.and_, "|": builder.or_, "^": builder.xor}
            self.result_stack.append(emit[node.op_code](lhs, rhs))
            return
        if not self._try_set_binary_op(lhs, rhs, node.op_code):
            raise_lowering_internal_error(
                "bitwise operation requires a resolved integer computation "
                "or a set pair",
                node=node,
            )

    @VisitorCore.visit.dispatch
    def visit(self, node: LeftShiftBinOp | RightShiftBinOp) -> None:
        """
        title: Lower an integer shift with a checked count.
        parameters:
          node: Analyzed shift expression.
        """
        semantic = require_semantic_metadata(
            cast(SemanticInfo | None, getattr(node, "semantic", None)),
            node=node,
            metadata="semantic",
            context="integer shift",
        )
        operation = require_semantic_metadata(
            semantic.resolved_operator,
            node=node,
            metadata="resolved_operator",
            context="integer shift",
        )
        lhs, count, _unsigned = self._load_binary_operands(
            node, unify_numeric=False
        )
        if not isinstance(lhs.type, ir.IntType) or not isinstance(
            count.type, ir.IntType
        ):
            raise_lowering_internal_error(
                "integer shift requires integer storage", node=node
            )
        builder = self._llvm.ir_builder
        # An unsigned comparison excludes signed negative counts too.
        valid = builder.icmp_unsigned(
            "<", count, ir.Constant(count.type, lhs.type.width)
        )
        self._guard_runtime_condition(
            node,
            valid,
            code="ARX-RUNTIME-ARITHMETIC-001",
            message=f"shift count for '{operation.op_code}' is out of range",
            block_name="integer.shift",
            exception_role="OverflowError",
        )
        # LLVM requires equal storage widths after the range check.
        if count.type.width < lhs.type.width:
            count = builder.zext(count, lhs.type)
        elif count.type.width > lhs.type.width:
            count = builder.trunc(count, lhs.type)
        if operation.op_code == "<<":
            shift = builder.shl
        else:
            shift = builder.lshr if operation.flags.unsigned else builder.ashr
        self.result_stack.append(shift(lhs, count))
