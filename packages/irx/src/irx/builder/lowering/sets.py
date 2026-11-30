"""
title: Lower validated set operations through the native set ABI.
"""

from __future__ import annotations

from typing import cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.resolved_nodes import (
    ResolvedSetOperation,
    SemanticInfo,
    SetAction,
)
from irx.analysis.types import is_boolean_type
from irx.builder.core import VisitorCore
from irx.builder.diagnostics import (
    require_lowered_value,
    require_semantic_metadata,
)
from irx.builder.lowering.exceptions import ExceptionVisitorMixin
from irx.builder.lowering.list import ListVisitorMixin
from irx.builder.runtime import safe_pop
from irx.builtins.collections.list import (
    LIST_DESTROY_SYMBOL,
    LIST_RUNTIME_FEATURE,
)
from irx.typecheck import typechecked


@private
@typechecked
def set_status(visitor: VisitorCore, node: astx.AST, status: ir.Value) -> None:
    """
    title: Transfer an unsuccessful native status to a catchable error.
    parameters:
      visitor: Active LLVM visitor.
      node: Operation providing the diagnostic location.
      status: Status returned by the native set runtime.
    """
    builder = visitor._llvm.ir_builder
    success = builder.function.append_basic_block("set.success")
    failure = builder.function.append_basic_block("set.failure")
    builder.cbranch(
        builder.icmp_signed("==", status, ir.Constant(status.type, 0)),
        success,
        failure,
    )
    builder.position_at_end(failure)
    error = builder.function.append_basic_block("set.error")
    switch = builder.switch(status, error)
    exceptions = cast(ExceptionVisitorMixin, visitor)
    for number, role, message in (
        (1, "ValueError", "invalid set operation"),
        (2, "OverflowError", "set capacity overflow"),
        (4, "KeyError", "set key not found"),
    ):
        destination = builder.function.append_basic_block(f"set.{role}")
        switch.add_case(ir.Constant(status.type, number), destination)
        builder.position_at_end(destination)
        exceptions.raise_runtime_exception(
            node,
            role,
            exceptions.exception_string(message),
            code="ARX-RUNTIME-SET-001",
        )
    builder.position_at_end(error)
    exceptions.raise_runtime_exception(
        node,
        "RuntimeError",
        exceptions.exception_string("set allocation failed"),
        code="ARX-RUNTIME-SET-001",
    )
    builder.position_at_end(success)


@private
@typechecked
def call_set(
    visitor: VisitorCore, operation: str, arguments: list[ir.Value]
) -> ir.Value:
    """
    title: Call one registered set runtime entry point.
    parameters:
      visitor: Active LLVM visitor.
      operation: Name of the resolved native entry point.
      arguments: Native ABI operands.
    returns: Status or scalar result from the native operation.
    """
    symbol = visitor.require_runtime_symbol("set", f"irx_set_{operation}")
    return visitor._llvm.ir_builder.call(symbol, arguments)


@private
@typechecked
def set_key_storage(
    visitor: VisitorCore, node: astx.AST, key_type: astx.DataType
) -> ir.Type:
    """
    title: Return the key ABI type, storing Booleans as canonical octets.
    parameters:
      visitor: Active LLVM visitor.
      node: Operation providing the diagnostic location.
      key_type: Analyzed set key type.
    returns: Native storage type for an element.
    """
    if is_boolean_type(key_type):
        return visitor._llvm.INT8_TYPE
    return require_semantic_metadata(
        visitor._llvm_type_for_ast_type(key_type),
        node=node,
        metadata="set key storage",
        context="runtime set",
    )


@private
@typechecked
def lower_key(
    visitor: VisitorCore,
    node: astx.AST,
    key_type: astx.DataType,
    slot: ir.Value,
) -> ir.Value:
    """
    title: Evaluate and convert one key into addressable typed storage.
    parameters:
      visitor: Active LLVM visitor.
      node: Source expression for the key.
      key_type: Destination key type checked by analysis.
      slot: Storage for the converted key.
    returns: Address of the key cast to the native ABI pointer type.
    """
    visitor.visit(node)
    value = require_lowered_value(
        safe_pop(visitor.result_stack), node=node, context="set key"
    )
    converted = visitor._cast_ast_value(
        value,
        source_type=visitor._resolved_ast_type(node),
        target_type=key_type,
    )
    if is_boolean_type(key_type):
        converted = visitor._llvm.ir_builder.zext(
            converted, visitor._llvm.INT8_TYPE
        )
    visitor._llvm.ir_builder.store(converted, slot)
    return visitor._llvm.ir_builder.bitcast(
        slot, visitor._llvm.INT8_TYPE.as_pointer()
    )


@private
@typechecked
def set_test_result(
    visitor: VisitorCore, result: ir.Value, *, negate: bool
) -> ir.Value:
    """
    title: Convert a native predicate into an Arx Boolean.
    parameters:
      visitor: Active LLVM visitor.
      result: Zero or one from the runtime.
      negate: Whether the semantic predicate inverts this result.
    returns: Lowered Boolean value.
    """
    return visitor._llvm.ir_builder.icmp_signed(
        "==" if negate else "!=", result, ir.Constant(result.type, 0)
    )


@private
@typechecked
def emit_set_comparison(
    visitor: VisitorCore,
    plan: ResolvedSetOperation,
    left: ir.Value,
    right: ir.Value,
) -> ir.Value:
    """
    title: Compare two set descriptors already evaluated in source order.
    parameters:
      visitor: Active LLVM visitor.
      plan: Resolved comparison plan.
      left: Lowered source-order left descriptor.
      right: Lowered source-order right descriptor.
    returns: Lowered Boolean value.
    """
    builder = visitor._llvm.ir_builder
    if plan.action is SetAction.CONTAINS:
        left = visitor._cast_ast_value(
            left,
            source_type=visitor._resolved_ast_type(plan.operands[0]),
            target_type=plan.key_type,
        )
        if is_boolean_type(plan.key_type):
            left = builder.zext(left, visitor._llvm.INT8_TYPE)
    first = visitor.create_entry_block_alloca("set.left", left.type)
    second = visitor.create_entry_block_alloca("set.right", right.type)
    builder.store(left, first)
    builder.store(right, second)
    if plan.action is SetAction.CONTAINS:
        key = builder.bitcast(first, visitor._llvm.INT8_TYPE.as_pointer())
        result = call_set(visitor, "contains", [second, key])
        return set_test_result(visitor, result, negate=plan.negate)
    if plan.reverse:
        first, second = second, first
    opcode = ir.Constant(visitor._llvm.INT32_TYPE, int(plan.code))
    result = call_set(visitor, "compare", [opcode, first, second])
    return set_test_result(visitor, result, negate=plan.negate)


@private
@typechecked
def lower_set_construction(
    visitor: VisitorCore, node: astx.AST, plan: ResolvedSetOperation
) -> None:
    """
    title: Evaluate set inputs and publish an owned descriptor on success.
    parameters:
      visitor: Active LLVM visitor.
      node: Set expression producing an owner.
      plan: Validated construction or set algebra operation.
    """
    lists = cast(ListVisitorMixin, visitor)
    builder = visitor._llvm.ir_builder
    output = visitor.create_entry_block_alloca(
        "set.result", lists._llvm_list_type()
    )
    builder.store(lists._empty_list_value_for_type(plan.result_type), output)
    cleanup = lists.track_list_construction(output)
    if plan.action is SetAction.BUILD:
        llvm_key = set_key_storage(visitor, node, plan.key_type)
        slot = visitor.create_entry_block_alloca("set.key", llvm_key)
        for operand in plan.operands:
            depth = len(visitor.cleanup_stack)
            key = lower_key(visitor, operand, plan.key_type, slot)
            set_status(
                visitor, operand, call_set(visitor, "add", [output, key])
            )
            visitor._emit_temporary_cleanups(depth)
    else:
        inputs = [
            lists._list_pointer_for_call(operand, name="set.operand")
            for operand in plan.operands
        ]
        if plan.action is SetAction.FROM_COLLECTION:
            boolean = ir.Constant(
                visitor._llvm.INT32_TYPE, int(is_boolean_type(plan.key_type))
            )
            status = call_set(visitor, "from_list", [*inputs, output, boolean])
        else:
            if len(inputs) == 1:
                inputs.append(ir.Constant(output.type, None))
            opcode = ir.Constant(visitor._llvm.INT32_TYPE, int(plan.code))
            status = call_set(visitor, "combine", [opcode, *inputs, output])
        set_status(visitor, node, status)
    visitor.cleanup_stack.remove(cleanup)
    visitor._register_owned_list_temporary(node, output)
    visitor.result_stack.append(builder.load(output))


@private
@typechecked
def lower_set_operation(visitor: VisitorCore, node: astx.AST) -> bool:
    """
    title: Emit a set operation only when analysis supplied its plan.
    parameters:
      visitor: Active LLVM visitor.
      node: Expression being lowered.
    returns: Whether a resolved set operation was emitted.
    """
    info = getattr(node, "semantic", None)
    plan = (
        info.resolved_set_operation if isinstance(info, SemanticInfo) else None
    )
    if plan is None:
        return False
    action = plan.action
    if action in {
        SetAction.BUILD,
        SetAction.COMBINE,
        SetAction.FROM_COLLECTION,
    }:
        lower_set_construction(visitor, node, plan)
        return True

    builder = visitor._llvm.ir_builder
    lists = cast(ListVisitorMixin, visitor)
    llvm_key = set_key_storage(visitor, node, plan.key_type)
    operands = plan.operands
    if action is SetAction.CONTAINS and plan.reverse:
        slot = visitor.create_entry_block_alloca("set.key", llvm_key)
        key = lower_key(visitor, operands[0], plan.key_type, slot)
        receiver = lists._list_pointer_for_call(
            operands[1], name="set.receiver"
        )
        result = call_set(visitor, "contains", [receiver, key])
        visitor.result_stack.append(
            set_test_result(visitor, result, negate=plan.negate)
        )
        return True

    receiver = lists._list_pointer_for_call(operands[0], name="set.receiver")
    if action is SetAction.CLEAR:
        builder.call(
            visitor.require_runtime_symbol(
                LIST_RUNTIME_FEATURE, LIST_DESTROY_SYMBOL
            ),
            [receiver],
        )
    elif action is SetAction.IS_EMPTY:
        length = builder.extract_value(builder.load(receiver), 1)
        visitor.result_stack.append(
            builder.icmp_signed("==", length, ir.Constant(length.type, 0))
        )
    elif action is SetAction.POP:
        slot = visitor.create_entry_block_alloca("set.removed", llvm_key)
        raw = builder.bitcast(slot, visitor._llvm.INT8_TYPE.as_pointer())
        set_status(visitor, node, call_set(visitor, "pop", [receiver, raw]))
        value = builder.load(slot)
        if is_boolean_type(plan.key_type):
            value = builder.trunc(value, visitor._llvm.BOOLEAN_TYPE)
        visitor._register_owned_string_temporary(node, value)
        visitor.result_stack.append(value)
    elif action in {SetAction.COMPARE, SetAction.UPDATE}:
        other = lists._list_pointer_for_call(operands[1], name="set.argument")
        opcode = ir.Constant(visitor._llvm.INT32_TYPE, int(plan.code))
        if action is SetAction.UPDATE:
            set_status(
                visitor,
                node,
                call_set(visitor, "update", [opcode, receiver, other]),
            )
        else:
            args = [other, receiver] if plan.reverse else [receiver, other]
            result = call_set(visitor, "compare", [opcode, *args])
            visitor.result_stack.append(
                set_test_result(visitor, result, negate=plan.negate)
            )
    else:
        slot = visitor.create_entry_block_alloca("set.key", llvm_key)
        key = lower_key(visitor, operands[1], plan.key_type, slot)
        if action is SetAction.CONTAINS:
            result = call_set(visitor, "contains", [receiver, key])
            visitor.result_stack.append(
                set_test_result(visitor, result, negate=False)
            )
        elif action is SetAction.ADD:
            set_status(
                visitor, node, call_set(visitor, "add", [receiver, key])
            )
        else:
            required = ir.Constant(
                visitor._llvm.INT32_TYPE, int(action is SetAction.REMOVE)
            )
            set_status(
                visitor,
                node,
                call_set(visitor, "discard", [receiver, key, required]),
            )
    return True
