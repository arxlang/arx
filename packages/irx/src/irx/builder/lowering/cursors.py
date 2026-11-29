"""
title: Checked, closed cursors shared by loops and bounded materialization.
"""

from typing import TYPE_CHECKING, cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.resolved_nodes import CursorProtocol, ResolvedIteration
from irx.builder.core import VisitorCore, semantic_symbol_key
from irx.builder.diagnostics import (
    raise_lowering_error,
    require_lowered_value,
    require_semantic_metadata,
)
from irx.builder.lowering.ranges import range_item
from irx.builder.lowering.sequences import adapt_sequence, read_sequence
from irx.builder.runtime import safe_pop
from irx.builder.state import CleanupAction, ExceptionTarget
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.lowering.control_flow import ControlFlowVisitorMixin
    from irx.builder.lowering.exceptions import ExceptionVisitorMixin


@private
@typechecked
def generator_header_type() -> ir.LiteralStructType:
    """
    title: Share the generator factory, resume, and cursor prefix layout.
    summary: State is i32, followed by exhausted and acquired Boolean slots.
      Scalar captures follow this prefix; no owning captures or suspended
      resources are supported. A closed frame remains allocated until its
      lexical owner releases it, permitting checked rejection rather than
      use after free.
    returns: 'Result of this operation: share the generator factory, resume,
      and cursor prefix layout.'
    """
    return ir.LiteralStructType([ir.IntType(32), ir.IntType(1), ir.IntType(1)])


@private
@typechecked
class LoweredCursor:
    """
    title: One acquired position with separate value, exhaustion,
      and failure.
    summary: All output reads follow successful advancement. Cleanup
      is registered after acquisition and before any consumer operation
      can fail. Range positions and indexed views are independent;
      one-shot frames reject a second acquisition, including nested
      or previously failed consumption.
    attributes:
      visitor: Visitor performing the traversal or lowering.
      plan: Resolved semantic execution plan.
      protocol: Protocol.
      source: Source input to process.
      item: Item to process.
      element: LLVM type of one cursor item.
      position: Position.
      active: Active.
      length: Number of elements.
      view: View.
      header: Header.
      frame: Frame.
      resume: Resume.
      produced: Produced.
    """

    def __init__(self, visitor: VisitorCore, plan: ResolvedIteration) -> None:
        """
        title: Evaluate once and acquire only a semantically selected protocol.
        parameters:
          visitor: Visitor performing the traversal or lowering.
          plan: Resolved semantic execution plan.
        """
        self.visitor: VisitorCore = visitor
        self.plan: ResolvedIteration = plan
        self.protocol: CursorProtocol = require_semantic_metadata(
            plan.cursor_protocol,
            node=plan.iterable_node,
            metadata="cursor_protocol",
            context="cursor acquisition",
        )
        self.source: ir.Value | None = None
        if plan.class_iteration is not None:
            depth = len(visitor.cleanup_stack)
            visitor.visit(plan.class_iteration.cursor)
            visitor._emit_temporary_cleanups(depth)
        else:
            visitor.visit(plan.iterable_node)
            self.source = require_lowered_value(
                safe_pop(visitor.result_stack),
                node=plan.iterable_node,
                context="cursor input",
            )
        builder = visitor._llvm.ir_builder
        element = require_semantic_metadata(
            visitor._llvm_type_for_ast_type(plan.element_type),
            node=plan.iterable_node,
            metadata="concrete element storage",
            context="cursor acquisition",
        )
        self.element: ir.Type = element
        self.item: ir.Value = visitor.create_entry_block_alloca(
            "cursor.item", element
        )
        self.length: ir.Value | None = None
        if self.protocol is CursorProtocol.RANGE:
            assert self.source is not None
            self.length = builder.extract_value(self.source, 2)
        position_type = (
            self.length.type if self.length is not None else ir.IntType(64)
        )
        self.position: ir.Value = visitor.create_entry_block_alloca(
            "cursor.position", position_type
        )
        self.active: ir.Value = visitor.create_entry_block_alloca(
            "cursor.active", ir.IntType(1)
        )
        self.view: ir.Value | None = None
        self.header: ir.Value | None = None
        self.frame: ir.Value | None = None
        self.resume: ir.Value | None = None
        self.produced: ir.Value | None = None
        if self.protocol is CursorProtocol.CLASS:
            return
        assert self.source is not None
        builder.store(ir.Constant(position_type, 0), self.position)
        builder.store(ir.Constant(ir.IntType(1), 1), self.active)
        if self.protocol is CursorProtocol.INDEXED:
            adapter = require_semantic_metadata(
                plan.sequence_access,
                node=plan.iterable_node,
                metadata="sequence_access",
                context="indexed cursor acquisition",
            )
            self.view = adapt_sequence(
                visitor, plan.iterable_node, self.source, adapter
            )
            self.length = builder.extract_value(self.view, 1)
        elif self.protocol is CursorProtocol.GENERATOR:
            self.frame = builder.extract_value(self.source, 0)
            self.header = builder.bitcast(
                self.frame, generator_header_type().as_pointer()
            )
            acquired = self.header_slot(2)
            visitor._guard_runtime_condition(
                plan.iterable_node,
                builder.not_(builder.load(acquired)),
                code="ARX-RUNTIME-ITERATOR-001",
                message="one-shot iterator has already been acquired",
                block_name="cursor.acquire",
                exception_role="RuntimeError",
            )
            builder.store(ir.Constant(ir.IntType(1), 1), acquired)
            self.produced = visitor.create_entry_block_alloca(
                "cursor.produced", ir.IntType(1)
            )
            signature = ir.FunctionType(
                ir.IntType(32),
                [
                    ir.IntType(8).as_pointer(),
                    self.frame.type,
                    element.as_pointer(),
                    ir.IntType(1).as_pointer(),
                ],
            )
            self.resume = builder.bitcast(
                builder.extract_value(self.source, 1), signature.as_pointer()
            )
        elif self.protocol is not CursorProtocol.RANGE:
            raise_lowering_error(
                "unsupported cursor protocol",
                node=plan.iterable_node,
                code=DiagnosticCodes.LOWERING_TYPE_MISMATCH,
            )
        visitor.cleanup_stack.append(CleanupAction(self.close, fallible=False))

    def header_slot(self, index: int) -> ir.Value:
        """
        title: Address one shared generator lifecycle flag.
        parameters:
          index: Index selecting the item.
        returns: 'Result of this operation: address one shared generator
          lifecycle flag.'
        """
        assert self.header is not None
        return self.visitor._llvm.ir_builder.gep(
            self.header,
            [
                ir.Constant(ir.IntType(32), 0),
                ir.Constant(ir.IntType(32), index),
            ],
            inbounds=True,
        )

    def advance(self) -> ir.Value:
        """
        title: Produce one item or exhaustion, checking failure before output.
        returns: 'Result of this operation: produce one item or exhaustion,
          checking failure before output.'
        """
        visitor = self.visitor
        builder = visitor._llvm.ir_builder
        if self.protocol is CursorProtocol.GENERATOR:
            assert self.frame is not None and self.resume is not None
            assert self.produced is not None
            exceptions: ExceptionVisitorMixin = cast(
                "ExceptionVisitorMixin", visitor
            )
            status = builder.call(
                self.resume,
                [
                    exceptions.context_value(),
                    self.frame,
                    self.item,
                    self.produced,
                ],
            )
            exceptions.propagate_status(self.plan.iterable_node, status)
            return builder.load(self.produced)
        assert self.length is not None and self.source is not None
        index = builder.load(self.position)
        has_item = builder.icmp_unsigned("<", index, self.length)
        with builder.if_then(has_item):
            value = (
                range_item(visitor, self.source, index, self.element)
                if self.protocol is CursorProtocol.RANGE
                else read_sequence(
                    visitor,
                    self.plan.iterable_node,
                    self.require_view(),
                    index,
                    self.plan.element_type,
                )
            )
            builder.store(value, self.item)
            builder.store(
                builder.add(index, ir.Constant(index.type, 1)),
                self.position,
            )
        return has_item

    def advance_to(self, body: ir.Block, exhausted: ir.Block) -> None:
        """
        title: Bind owned items only after successful advancement.
        parameters:
          body: Block entered with a valid item.
          exhausted: Block entered when the cursor is exhausted.
        """
        visitor = self.visitor
        builder = visitor._llvm.ir_builder
        plan = self.plan.class_iteration
        if plan is None:
            builder.cbranch(self.advance(), body, exhausted)
            return

        exceptions = cast("ExceptionVisitorMixin", visitor)
        initial = list(visitor.cleanup_stack)
        failed = builder.function.append_basic_block("cursor.failed")
        stopped = builder.function.append_basic_block("cursor.exhausted")
        propagate = builder.function.append_basic_block("cursor.propagate")
        visitor.exception_targets.append(ExceptionTarget(failed, len(initial)))
        try:
            if self.plan.item_binding is not None:
                visitor.visit(self.plan.item_binding)
            else:
                visitor.visit(plan.next_call)
                value = require_lowered_value(
                    safe_pop(visitor.result_stack),
                    node=plan.next_call,
                    context="cursor item",
                )
                builder.store(value, self.item)
        finally:
            visitor.exception_targets.pop()

        visitor._emit_temporary_cleanups(len(initial))
        builder.branch(body)
        success_actions = visitor.cleanup_stack
        visitor.cleanup_stack = initial
        try:
            builder.position_at_end(failed)
            ctx = exceptions.context_value()
            matches = exceptions.exception_call(
                "matches",
                [
                    ctx,
                    exceptions.exception_string(
                        plan.exhaustion.class_.qualified_name
                    ),
                ],
            )
            builder.cbranch(
                builder.icmp_signed(
                    "!=", matches, ir.Constant(matches.type, 0)
                ),
                stopped,
                propagate,
            )
            builder.position_at_end(stopped)
            token = exceptions.exception_call("handler_enter", [ctx])
            exceptions.exception_call("handler_leave", [ctx, token])
            builder.branch(exhausted)
            builder.position_at_end(propagate)
            exceptions.emit_exception_transfer(plan.next_call)
        finally:
            visitor.cleanup_stack = success_actions

    def require_view(self) -> ir.Value:
        """
        title: Require indexed storage selected during acquisition.
        returns: 'Result of this operation: require indexed storage selected
          during acquisition.'
        """
        assert self.view is not None
        return self.view

    def close(self) -> None:
        """
        title: Idempotently finalize a cursor without freeing borrowed storage.
        """
        builder = self.visitor._llvm.ir_builder
        with builder.if_then(builder.load(self.active)):
            builder.store(ir.Constant(ir.IntType(1), 0), self.active)
            if self.protocol is CursorProtocol.GENERATOR:
                builder.store(
                    ir.Constant(ir.IntType(1), 1), self.header_slot(1)
                )


@private
@typechecked
def lower_cursor_loop(
    visitor: VisitorCore, node: astx.ForInLoopStmt, plan: ResolvedIteration
) -> None:
    """
    title: Keep cursor finalization outside continue and on every exiting edge.
    parameters:
      visitor: Visitor performing the traversal or lowering.
      node: Syntax node to process.
      plan: Resolved semantic execution plan.
    """
    control: ControlFlowVisitorMixin = cast("ControlFlowVisitorMixin", visitor)
    depth = len(visitor.cleanup_stack)
    cursor = LoweredCursor(visitor, plan)
    target = require_semantic_metadata(
        plan.target_symbol,
        node=node,
        metadata="target_symbol",
        context="cursor loop",
    )
    type_ = require_semantic_metadata(
        visitor._llvm_type_for_ast_type(target.type_),
        node=node,
        metadata="target storage",
        context="cursor loop",
    )
    storage = (
        visitor.create_entry_block_alloca(target.name, type_)
        if plan.item_binding is None
        else None
    )
    condition, body, done = control._append_basic_blocks(
        "cursor", "next", "body", "done"
    )
    builder = visitor._llvm.ir_builder
    builder.branch(condition)
    builder.position_at_end(condition)
    with control._loop_scope(break_target=done, continue_target=condition):
        item_depth = len(visitor.cleanup_stack)
        cursor.advance_to(body, done)
        builder.position_at_end(body)
        if plan.item_binding is None:
            item = visitor._cast_ast_value(
                builder.load(cursor.item),
                source_type=plan.element_type,
                target_type=target.type_,
            )
            assert storage is not None
            builder.store(item, storage)
            key = semantic_symbol_key(node.target, target.name)
            with control._temporary_named_value(
                key, storage, is_constant=not target.is_mutable
            ):
                control._discard_child_results(node.body)
        else:
            control._discard_child_results(node.body)
        if not builder.block.is_terminated:
            if plan.item_binding is not None:
                visitor._emit_active_cleanups(item_depth)
            builder.branch(condition)
        del visitor.cleanup_stack[item_depth:]
    builder.position_at_end(done)
    visitor._emit_active_cleanups(depth)
    del visitor.cleanup_stack[depth:]
