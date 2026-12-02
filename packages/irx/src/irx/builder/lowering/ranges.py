"""
title: Allocation-free integer range values, length, and checked indexing.
"""

from typing import TYPE_CHECKING, cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.resolved_nodes import ResolvedRangeConstruction, SemanticInfo
from irx.analysis.types import is_unsigned_type
from irx.builder.core import VisitorCore
from irx.builder.diagnostics import (
    require_lowered_value,
    require_semantic_metadata,
)
from irx.builder.runtime import safe_pop
from irx.typecheck import typechecked

WIDE_RANGE_BITS = 128

if TYPE_CHECKING:
    from irx.builder.lowering.functions import FunctionVisitorMixin


@private
@typechecked
def wide_range_length(
    builder: ir.IRBuilder,
    distance: ir.Value,
    stride: ir.Value,
    nonempty: ir.Value,
) -> ir.Value:
    """
    title: Compute a wide range length using a single unsigned i64 division.
    parameters:
      builder: Active LLVM IR builder.
      distance: Clamped nonnegative distance between 64-bit bounds.
      stride: Nonzero magnitude of a stride through 64 bits.
      nonempty: Whether the distance is positive.
    returns: Exact i128 length, including ranges with more than 2**64 items.
    """
    wide = ir.IntType(WIDE_RANGE_BITS)
    narrow = ir.IntType(64)
    one = ir.Constant(wide, 1)
    present = builder.zext(nonempty, wide)
    # For a nonempty range, ceil(distance / stride) is floor(span / stride)
    # plus one. Mixed i64 and u64 bounds can make span 65 bits wide.
    span = builder.sub(distance, present)
    fits = builder.icmp_unsigned("<=", span, ir.Constant(wide, (1 << 64) - 1))
    divisor = builder.trunc(stride, narrow)
    with builder.if_else(fits, likely=True) as (fits_path, wide_path):
        with fits_path:
            fit_quotient = builder.udiv(builder.trunc(span, narrow), divisor)
            fit_result = builder.zext(fit_quotient, wide)
            fit_block = builder.block
        with wide_path:
            dividend = builder.trunc(builder.lshr(span, one), narrow)
            quotient = builder.udiv(dividend, divisor)
            remainder = builder.sub(dividend, builder.mul(quotient, divisor))
            # Reconstruct the omitted low bit and correct the doubled
            # quotient when the restored remainder is at least one stride.
            restored = builder.or_(
                builder.shl(builder.zext(remainder, wide), one),
                builder.and_(span, one),
            )
            extra = builder.icmp_unsigned(">=", restored, stride)
            wide_result = builder.or_(
                builder.shl(builder.zext(quotient, wide), one),
                builder.zext(extra, wide),
            )
            wide_block = builder.block
    count = builder.phi(wide, name="range.quotient")
    count.add_incoming(fit_result, fit_block)
    count.add_incoming(wide_result, wide_block)
    return builder.add(count, present)


@private
@typechecked
def lower_range_call(
    visitor: VisitorCore,
    node: astx.FunctionCall,
    plan: ResolvedRangeConstruction,
) -> None:
    """
    title: Construct a fixed-size range and check the requested element domain.
    parameters:
      visitor: Visitor performing the traversal or lowering.
      node: Syntax node to process.
      plan: Resolved semantic execution plan.
    """
    calls: FunctionVisitorMixin = cast("FunctionVisitorMixin", visitor)
    builder = visitor._llvm.ir_builder
    integer = ir.IntType(plan.arithmetic_width)
    stop, start, step = (
        visitor._cast_value_to_type(
            value, integer, unsigned=is_unsigned_type(parameter.type_)
        )
        for value, parameter in zip(
            calls.lower_bound_call_arguments(plan.call),
            plan.call.signature.parameters,
        )
    )
    zero = ir.Constant(integer, 0)
    one = ir.Constant(integer, 1)
    visitor._guard_runtime_condition(
        node,
        builder.icmp_signed("!=", step, zero),
        code="ARX-RUNTIME-ASSERT-001",
        message="range() step must not be 0",
        block_name="range.step",
        exception_role="AssertionError",
    )
    ascending = builder.icmp_signed(">", step, zero)
    distance = builder.select(
        ascending, builder.sub(stop, start), builder.sub(start, stop)
    )
    stride = builder.select(ascending, step, builder.neg(step))
    positive = builder.icmp_signed(">", distance, zero)
    # Clamp before unsigned division; a wrong-direction interval is empty.
    distance = builder.select(positive, distance, zero)
    length = (
        wide_range_length(builder, distance, stride, positive)
        if plan.arithmetic_width == WIDE_RANGE_BITS
        else builder.udiv(
            builder.add(distance, builder.sub(stride, one)), stride
        )
    )
    if plan.element_limits is not None:
        lower, upper = plan.element_limits
        last = builder.add(start, builder.mul(builder.sub(length, one), step))
        minimum = builder.select(ascending, start, last)
        maximum = builder.select(ascending, last, start)
        fits = builder.and_(
            builder.icmp_signed(">=", minimum, ir.Constant(integer, lower)),
            builder.icmp_signed("<=", maximum, ir.Constant(integer, upper)),
        )
        visitor._guard_runtime_condition(
            node,
            builder.or_(builder.icmp_unsigned("==", length, zero), fits),
            code="ARX-RUNTIME-RANGE-002",
            message="range values exceed the requested integer type",
            block_name="range.elements",
            exception_role="OverflowError",
        )

    storage = cast(
        ir.LiteralStructType,
        require_semantic_metadata(
            visitor._llvm_type_for_ast_type(plan.call.result_type),
            node=node,
            metadata="concrete range type",
            context="range construction",
        ),
    )
    value = ir.Constant(storage, None)
    for index, field in enumerate((start, step, length)):
        value = builder.insert_value(
            value,
            visitor._cast_value_to_type(field, storage.elements[index]),
            index,
        )
    visitor.result_stack.append(value)


@private
@typechecked
def range_item(
    visitor: VisitorCore,
    value: ir.Value,
    index: ir.Value,
    element: ir.Type,
) -> ir.Value:
    """
    title: Compute an element after a caller has proved index below length.
    parameters:
      visitor: Visitor performing the traversal or lowering.
      value: Value to process.
      index: Index selecting the item.
      element: LLVM type for the resolved element.
    returns: Computed an element after a caller has proved index below length.
    """
    builder = visitor._llvm.ir_builder
    start = builder.extract_value(value, 0)
    step = builder.extract_value(value, 1)
    # The element fits by construction. Only the low bits of its exact value
    # are needed, even for large indices or a negative stride.
    index = visitor._cast_value_to_type(index, start.type)
    wide = builder.add(start, builder.mul(index, step))
    return visitor._cast_value_to_type(wide, element)


@private
@typechecked
def lower_range_query(
    visitor: VisitorCore, node: astx.CollectionLength | astx.SubscriptExpr
) -> bool:
    """
    title: Consume range access metadata without materializing any values.
    parameters:
      visitor: Visitor performing the traversal or lowering.
      node: Syntax node to process.
    returns: 'Result of this operation: consume range access metadata
      without materializing any values.'
    """
    info = getattr(node, "semantic", None)
    base = node.base if isinstance(node, astx.CollectionLength) else node.value
    if not isinstance(info, SemanticInfo) or not info.range_access:
        if isinstance(visitor._resolved_ast_type(base), astx.RangeType):
            require_semantic_metadata(
                None, node=node, metadata="range_access", context="range query"
            )
        return False
    visitor.visit(base)
    value = require_lowered_value(
        safe_pop(visitor.result_stack), node=base, context="range value"
    )
    builder = visitor._llvm.ir_builder
    length = builder.extract_value(value, 2)
    if isinstance(node, astx.CollectionLength):
        result_type = ir.IntType(64)
        if length.type != result_type:
            visitor._guard_runtime_condition(
                node,
                builder.icmp_unsigned(
                    "<=", length, ir.Constant(length.type, (1 << 63) - 1)
                ),
                code="ARX-RUNTIME-RANGE-003",
                message="range length exceeds i64",
                block_name="range.length",
                exception_role="OverflowError",
            )
        visitor.result_stack.append(
            visitor._cast_value_to_type(length, result_type)
        )
        return True
    visitor.visit(node.index)
    index = require_lowered_value(
        safe_pop(visitor.result_stack), node=node.index, context="range index"
    )
    index = visitor._cast_value_to_type(
        index,
        length.type,
        unsigned=is_unsigned_type(visitor._resolved_ast_type(node.index)),
    )
    visitor._guard_runtime_condition(
        node,
        builder.icmp_unsigned("<", index, length),
        code="ARX-RUNTIME-RANGE-001",
        message="range index out of bounds",
        block_name="range.index",
        exception_role="IndexError",
    )
    element = require_semantic_metadata(
        visitor._llvm_type_for_ast_type(visitor._resolved_ast_type(node)),
        node=node,
        metadata="concrete range element type",
        context="range indexing",
    )
    visitor.result_stack.append(range_item(visitor, value, index, element))
    return True
