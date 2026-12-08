"""
title: Dynamic-list runtime feature declarations.
summary: Declare append, clone, checked status, index, and idempotent storage
  destruction for IRX lists. Language-level cleanup insertion remains owned
  by semantic ownership metadata and lowering.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from llvmlite import ir
from public import private

from irx.builder.runtime.features import (
    ExternalSymbolSpec,
    NativeArtifact,
    RuntimeFeature,
    declare_external_function,
)
from irx.builder.runtime.sequence import declare_sequence_reader
from irx.builtins.collections.list import (
    LIST_APPEND_SYMBOL,
    LIST_AT_SYMBOL,
    LIST_CLONE_SYMBOL,
    LIST_DESTROY_SYMBOL,
    LIST_STATUS_MESSAGE_SYMBOL,
)
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.protocols import VisitorProtocol


@typechecked
def build_list_runtime_feature() -> RuntimeFeature:
    """
    title: Build the dynamic-list runtime feature specification.
    returns: Constructed the dynamic-list runtime feature specification.
    """
    native_root = Path(__file__).resolve().parent / "native"
    return RuntimeFeature(
        name="list",
        symbols={
            **{
                name: ExternalSymbolSpec(
                    name, partial(declare_callable_list_operation, name=name)
                )
                for name in (
                    "irx_list_callable_append",
                    "irx_list_callable_clone",
                    "irx_list_callable_destroy",
                )
            },
            "irx_list_sequence_read": ExternalSymbolSpec(
                "irx_list_sequence_read",
                partial(
                    declare_sequence_reader, name="irx_list_sequence_read"
                ),
            ),
            LIST_APPEND_SYMBOL: ExternalSymbolSpec(
                LIST_APPEND_SYMBOL,
                _declare_list_append,
            ),
            LIST_AT_SYMBOL: ExternalSymbolSpec(
                LIST_AT_SYMBOL,
                _declare_list_at,
            ),
            LIST_CLONE_SYMBOL: ExternalSymbolSpec(
                LIST_CLONE_SYMBOL,
                declare_list_clone,
            ),
            LIST_DESTROY_SYMBOL: ExternalSymbolSpec(
                LIST_DESTROY_SYMBOL,
                _declare_list_destroy,
            ),
            LIST_STATUS_MESSAGE_SYMBOL: ExternalSymbolSpec(
                LIST_STATUS_MESSAGE_SYMBOL,
                declare_list_status_message,
            ),
        },
        artifacts=(
            NativeArtifact(
                kind="c_source",
                path=native_root / "irx_list_runtime.c",
                include_dirs=(native_root,),
                compile_flags=("-std=c99",),
            ),
        ),
        metadata={
            "canonical_name": "list",
            "symbols": (
                LIST_APPEND_SYMBOL,
                LIST_AT_SYMBOL,
                LIST_CLONE_SYMBOL,
                LIST_DESTROY_SYMBOL,
                LIST_STATUS_MESSAGE_SYMBOL,
            ),
            "limitations": (
                "numeric, Boolean, string, and recursive list storage",
                "borrowed and static list values cannot be moved into owned "
                "locals",
                "owned list locals in generators are not supported yet",
            ),
        },
    )


@typechecked
def _list_llvm_type(visitor: VisitorProtocol) -> ir.LiteralStructType:
    """
    title: Return the canonical lowered list ABI type.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: The canonical lowered list ABI type.
    """
    return ir.LiteralStructType(
        [
            visitor._llvm.INT8_TYPE.as_pointer(),
            visitor._llvm.INT64_TYPE,
            visitor._llvm.INT64_TYPE,
            visitor._llvm.INT64_TYPE,
            visitor._llvm.INT32_TYPE,
        ]
    )


@typechecked
def _declare_list_append(visitor: VisitorProtocol) -> ir.Function:
    """
    title: Declare the dynamic-list append helper.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: 'Result of this operation: declare the dynamic-list
      append helper.'
    """
    fn_type = ir.FunctionType(
        visitor._llvm.INT32_TYPE,
        [
            _list_llvm_type(visitor).as_pointer(),
            visitor._llvm.INT8_TYPE.as_pointer(),
        ],
    )
    return declare_external_function(
        visitor._llvm.module,
        LIST_APPEND_SYMBOL,
        fn_type,
    )


@typechecked
def _declare_list_at(visitor: VisitorProtocol) -> ir.Function:
    """
    title: Declare the dynamic-list indexed-access helper.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: 'Result of this operation: declare the dynamic-list indexed-access
      helper.'
    """
    fn_type = ir.FunctionType(
        visitor._llvm.INT32_TYPE,
        [
            _list_llvm_type(visitor).as_pointer(),
            visitor._llvm.INT64_TYPE,
            visitor._llvm.INT8_TYPE.as_pointer().as_pointer(),
        ],
    )
    return declare_external_function(
        visitor._llvm.module,
        LIST_AT_SYMBOL,
        fn_type,
    )


@private
@typechecked
def declare_list_clone(visitor: VisitorProtocol) -> ir.Function:
    """
    title: Declare the checked clone for one borrowed list and fresh output.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: Registered declaration for the native list clone operation.
    """
    pointer = _list_llvm_type(visitor).as_pointer()
    return declare_external_function(
        visitor._llvm.module,
        LIST_CLONE_SYMBOL,
        ir.FunctionType(visitor._llvm.INT32_TYPE, [pointer, pointer]),
    )


@typechecked
def _declare_list_destroy(visitor: VisitorProtocol) -> ir.Function:
    """
    title: Declare the idempotent dynamic-list storage destructor.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: 'Result of this operation: declare the idempotent dynamic-list
      storage destructor.'
    """
    fn_type = ir.FunctionType(
        visitor._llvm.VOID_TYPE,
        [_list_llvm_type(visitor).as_pointer()],
    )
    return declare_external_function(
        visitor._llvm.module,
        LIST_DESTROY_SYMBOL,
        fn_type,
    )


@private
@typechecked
def declare_list_status_message(visitor: VisitorProtocol) -> ir.Function:
    """
    title: Declare the non-throwing status diagnostic accessor.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: 'Result of this operation: declare the non-throwing
      status diagnostic accessor.'
    """
    fn_type = ir.FunctionType(
        visitor._llvm.INT8_TYPE.as_pointer(),
        [visitor._llvm.INT32_TYPE],
    )
    return declare_external_function(
        visitor._llvm.module,
        LIST_STATUS_MESSAGE_SYMBOL,
        fn_type,
    )


@private
@typechecked
def declare_callable_list_operation(
    visitor: VisitorProtocol, *, name: str
) -> ir.Function:
    """
    title: Declare list storage operations with checked receiver retain and
      release callbacks.
    parameters:
      visitor: Visitor providing the module and target ABI.
      name: Name used in diagnostics or symbol lookup.
    returns: The registered LLVM declaration for this list operation.
    """
    pointer = visitor._llvm.INT8_TYPE.as_pointer()
    integer = visitor._llvm.INT32_TYPE
    retain = ir.FunctionType(integer, [pointer, pointer]).as_pointer()
    release = ir.FunctionType(
        integer, [pointer, pointer, pointer]
    ).as_pointer()
    args = (
        [pointer, pointer, pointer, release]
        if name.endswith("_destroy")
        else [pointer, pointer, pointer, pointer, retain, release]
    )
    return declare_external_function(
        visitor._llvm.module, name, ir.FunctionType(integer, args)
    )
