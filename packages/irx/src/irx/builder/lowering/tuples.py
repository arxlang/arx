"""
title: Lower immutable tuples and their fixed-position projections.
"""

from __future__ import annotations

from hashlib import sha256
from typing import TYPE_CHECKING, cast

import astx

from llvmlite import ir
from public import private

from irx.analysis.ownership import resource_ownership
from irx.analysis.resolved_nodes import OwnershipTransferKind, ResourceKind
from irx.analysis.types import tuple_element_resource
from irx.builder.diagnostics import require_lowered_value
from irx.builder.list_storage import owns_receivers
from irx.builder.runtime import safe_pop
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.backend import Visitor


@private
@typechecked
def tuple_drop(
    visitor: Visitor, layout: ir.PointerType, members: list[astx.ExprType]
) -> ir.Function:
    """
    title: Emit reverse-order destruction for a tuple's initialized slots.
    parameters:
      visitor: Builder owning the module and registered runtime features.
      layout: Pointer to the tuple's lifetime token and ordered fields.
      members: Resolved field types.
    returns: Native lifetime callback.
    """
    module = visitor._llvm.module
    pointer = visitor._llvm.INT8_TYPE.as_pointer()
    integer = ir.IntType(32)
    zero = ir.Constant(integer, 0)
    # Identical LLVM layouts can have different field destructors.
    plan = tuple(
        (
            tuple_element_resource(cast(astx.DataType, item)),
            owns_receivers(cast(astx.DataType, item)),
        )
        for item in members
    )
    name = (
        "irx.tuple.drop."
        + sha256(f"{layout}:{plan}".encode()).hexdigest()[:16]
    )
    existing = module.globals.get(name)
    if isinstance(existing, ir.Function):
        return existing
    function = ir.Function(
        module,
        ir.FunctionType(integer, [pointer, pointer, pointer]),
        name=name,
    )
    function.linkage = "internal"
    context, raw, error = function.args
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    first = builder.alloca(integer)
    builder.store(zero, first)
    details = builder.gep(
        builder.alloca(ir.ArrayType(ir.IntType(8), 256)), [zero, zero]
    )
    builder.store(ir.Constant(ir.IntType(8), 0), details)
    instance = builder.bitcast(raw, layout)
    completed = builder.call(
        visitor.require_runtime_symbol("class", "irx_class_completed"), [raw]
    )
    for index in reversed(range(len(members))):
        member = cast(astx.DataType, members[index])
        kind = tuple_element_resource(member)
        if kind is None:
            continue
        initialized = builder.icmp_signed(
            ">", completed, ir.Constant(integer, index)
        )
        with builder.if_then(initialized):
            address = builder.gep(
                instance, [zero, ir.Constant(integer, index + 1)]
            )
            value = builder.load(address)
            if kind is ResourceKind.LIST and not owns_receivers(member):
                builder.call(
                    visitor.require_runtime_symbol("list", "irx_list_destroy"),
                    [address],
                )
                continue
            if kind is ResourceKind.STRING:
                builder.call(
                    visitor.require_runtime_symbol("libc", "free"), [value]
                )
                continue
            elif kind is ResourceKind.WEAK_CLASS:
                builder.call(
                    visitor.require_runtime_symbol(
                        "class", "irx_class_weak_release"
                    ),
                    [value],
                )
                continue
            elif kind in (ResourceKind.DATAFRAME, ResourceKind.SERIES):
                handle = (
                    "table"
                    if kind is ResourceKind.DATAFRAME
                    else "chunked_array"
                )
                builder.call(
                    visitor.require_runtime_symbol(
                        "dataframe", f"irx_arrow_{handle}_release"
                    ),
                    [value],
                )
                continue
            token = builder.call(
                visitor.require_runtime_symbol(
                    "exceptions", "irx_exception_cleanup_enter"
                ),
                [context],
            )
            if kind is ResourceKind.LIST:
                status = builder.call(
                    visitor.require_runtime_symbol(
                        "list", "irx_list_callable_destroy"
                    ),
                    [
                        builder.bitcast(address, pointer),
                        context,
                        details,
                        visitor.require_runtime_symbol(
                            "class", "irx_class_release"
                        ),
                    ],
                )
            else:
                if kind is ResourceKind.CALLABLE:
                    value = builder.extract_value(value, 1)
                status = builder.call(
                    visitor.require_runtime_symbol(
                        "class", "irx_class_release"
                    ),
                    [context, builder.bitcast(value, pointer), details],
                )
            builder.call(
                visitor.require_runtime_symbol("class", "irx_class_record"),
                [status, details, first, error],
            )
            builder.call(
                visitor.require_runtime_symbol(
                    "exceptions", "irx_exception_cleanup_leave"
                ),
                [context, token],
            )
    builder.ret(builder.load(first))
    return function


@private
@typechecked
def lower_tuple(
    visitor: Visitor, node: astx.TupleExpr | astx.LiteralTuple
) -> None:
    """
    title: Evaluate tuple elements left to right with rollback on failure.
    parameters:
      visitor: Active lowering visitor.
      node: Checked tuple expression.
    """
    type_ = visitor._resolved_ast_type(node)
    assert isinstance(type_, astx.TupleType)
    layout = visitor._llvm_type_for_ast_type(type_)
    assert layout is not None
    builder = visitor._llvm.ir_builder
    integer = ir.IntType(32)
    zero = ir.Constant(integer, 0)
    value: ir.Value
    if isinstance(layout, ir.PointerType):
        output = visitor.create_entry_block_alloca(
            "tuple.result", visitor._llvm.INT8_TYPE.as_pointer()
        )
        error = visitor.file_error_buffer()
        end = builder.gep(ir.Constant(layout, None), [ir.Constant(integer, 1)])
        size = builder.ptrtoint(end, visitor._llvm.SIZE_T_TYPE)
        drop = tuple_drop(visitor, layout, type_.element_types)
        status = builder.call(
            visitor.require_runtime_symbol("class", "irx_class_create"),
            [size, drop, output, error],
        )
        visitor.file_check(
            node,
            status,
            error,
            code="ARX-RUNTIME-CLASS-001",
            cleanup_temporaries=True,
        )
        raw = builder.load(output)
        value = builder.bitcast(raw, layout)
        rollback = visitor.class_cleanup(node, value)
    else:
        value = ir.Constant(layout, None)
    for index, (element, member) in enumerate(
        zip(node.elements, type_.element_types, strict=True)
    ):
        visitor.visit(element)
        field = require_lowered_value(
            safe_pop(visitor.result_stack),
            node=element,
            context="tuple element",
        )
        if not isinstance(layout, ir.PointerType):
            value = builder.insert_value(value, field, index)
            continue
        address = builder.gep(value, [zero, ir.Constant(integer, index + 1)])
        kind = tuple_element_resource(cast(astx.DataType, member))
        if kind is ResourceKind.LIST:
            source = visitor.create_entry_block_alloca(
                "tuple.list", field.type
            )
            builder.store(field, source)
            visitor.clone_list_into(
                element, source, address, list_type=cast(astx.DataType, member)
            )
        else:
            if kind is ResourceKind.STRING:
                field = visitor._copy_string_to_heap(element, field)
            elif kind is not None:
                visitor.class_operation(
                    element, "retain", field, resource=kind
                )
            builder.store(field, address)
        builder.call(
            visitor.require_runtime_symbol("class", "irx_class_complete"),
            [raw],
        )
    if isinstance(layout, ir.PointerType):
        ownership = resource_ownership(node)
        if (
            ownership is not None
            and ownership.transfer_kind is OwnershipTransferKind.MOVE
        ):
            visitor.cleanup_stack.remove(rollback)
    visitor.result_stack.append(value)


@private
@typechecked
def lower_tuple_index(
    visitor: Visitor, node: astx.SubscriptExpr, index: int
) -> None:
    """
    title: Project a checked constant position and preserve its lifetime.
    parameters:
      visitor: Active lowering visitor.
      node: Checked subscript.
      index: Normalized zero-based position.
    """
    visitor.visit(node.value)
    base = require_lowered_value(
        safe_pop(visitor.result_stack),
        node=node.value,
        context="tuple indexing",
    )
    builder = visitor._llvm.ir_builder
    if not isinstance(base.type, ir.PointerType):
        visitor.result_stack.append(builder.extract_value(base, index))
        return
    visitor.class_operation(node.value, "require", base)
    address = builder.gep(
        base,
        [
            ir.Constant(ir.IntType(32), 0),
            ir.Constant(ir.IntType(32), index + 1),
        ],
    )
    member = visitor._resolved_ast_type(node)
    assert member is not None
    kind = tuple_element_resource(member)
    value = builder.load(address)
    if kind is ResourceKind.LIST:
        output = visitor.create_entry_block_alloca(
            "tuple.list.copy", value.type
        )
        visitor.clone_list_into(node, address, output)
        visitor._register_owned_list_temporary(node, output)
        value = builder.load(output)
    elif kind is ResourceKind.STRING:
        value = visitor._copy_string_to_heap(node, value)
        visitor._register_owned_string_temporary(node, value)
    elif kind is not None:
        visitor.class_operation(node, "retain", value)
        ownership = resource_ownership(node)
        if (
            ownership is None
            or ownership.transfer_kind is not OwnershipTransferKind.MOVE
        ):
            visitor.class_cleanup(node, value)
    visitor.result_stack.append(value)
