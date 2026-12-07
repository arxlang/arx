"""
title: Lower list operations with the element lifetime selected by analysis.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import astx

from llvmlite import ir
from public import private

from irx.builder.base import BuilderVisitor
from irx.builder.protocols import VisitorMixinBase
from irx.builtins.collections.list import list_element_type
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.backend import Visitor


@private
@typechecked
def owns_receivers(type_: astx.DataType | None) -> bool:
    """
    title: Identify a list with callable leaves at any nesting depth.
    parameters:
      type_: Resolved type of the value.
    returns: Whether the list owns captured receivers.
    """
    if not isinstance(type_, astx.ListType):
        return False
    while isinstance(type_, astx.ListType):
        type_ = list_element_type(type_)
    return isinstance(type_, astx.CallableType)


@private
@typechecked
def list_storage_call(
    owner: BuilderVisitor | VisitorMixinBase,
    node: astx.AST,
    type_: astx.DataType | None,
    symbol: str,
    operands: list[ir.Value],
) -> ir.Value:
    """
    title: Invoke the list ABI with checked reference operations for callable
      leaves.
    parameters:
      owner: Lowering visitor emitting this operation.
      node: Source expression for diagnostics.
      type_: Resolved type of the value.
      symbol: Registered list operation.
      operands: List descriptors and element addresses required by the ABI.
    returns: The native operation result after error handling.
    """
    visitor = cast("Visitor", owner)
    builder = visitor._llvm.ir_builder
    if not owns_receivers(type_):
        status = builder.call(
            visitor.require_runtime_symbol("list", symbol), operands
        )
        if not symbol.endswith("_destroy"):
            visitor.check_list_status(node, status)
        return status
    name = symbol.replace("irx_list_", "irx_list_callable_")
    function = visitor.require_runtime_symbol("list", name)
    pointer = visitor._llvm.INT8_TYPE.as_pointer()
    arguments = [builder.bitcast(item, pointer) for item in operands]
    error = visitor.file_error_buffer()
    arguments.extend([visitor.context_value(), error])
    if not symbol.endswith("_destroy"):
        arguments.append(
            visitor.require_runtime_symbol("class", "irx_class_retain")
        )
    arguments.append(
        visitor.require_runtime_symbol("class", "irx_class_release")
    )
    status = builder.call(function, arguments)
    visitor.file_check(node, status, error, code="ARX-RUNTIME-CALLABLE-001")
    return status
