"""
title: Register typed native entry points for runtime sets.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from irx.builder.runtime.features import (
    ExternalSymbolSpec,
    NativeArtifact,
    RuntimeFeature,
    declare_external_function,
)
from irx.builder.runtime.list.feature import _list_llvm_type
from irx.typecheck import typechecked
from llvmlite import ir
from public import private

if TYPE_CHECKING:
    from irx.builder.protocols import VisitorProtocol


@private
@typechecked
def declare_set_symbol(
    visitor: VisitorProtocol, *, name: str, arguments: tuple[str, ...]
) -> ir.Function:
    """
    title: Declare a checked native set operation.
    parameters:
      visitor: Compiler visitor that owns the LLVM module.
      name: Native symbol name.
      arguments: ABI kind for each parameter.
    returns: The declared native function.
    """
    types: dict[str, ir.Type] = {
        "set": _list_llvm_type(visitor).as_pointer(),
        "key": visitor._llvm.INT8_TYPE.as_pointer(),
        "int": visitor._llvm.INT32_TYPE,
    }
    return declare_external_function(
        visitor._llvm.module,
        name,
        ir.FunctionType(
            visitor._llvm.INT32_TYPE, [types[kind] for kind in arguments]
        ),
    )


@private
@typechecked
def build_set_runtime_feature() -> RuntimeFeature:
    """
    title: Register the mutable set runtime and its shared cleanup dependency.
    returns: Runtime feature for typed sets.
    """
    runtime = Path(__file__).resolve().parent.parent
    names = {
        "add": ("set", "key"),
        "discard": ("set", "key", "int"),
        "contains": ("set", "key"),
        "pop": ("set", "key"),
        "from_list": ("set", "set", "int"),
        "combine": ("int", "set", "set", "set"),
        "update": ("int", "set", "set"),
        "compare": ("int", "set", "set"),
    }
    symbols = {}
    for operation, arguments in names.items():
        name = f"irx_set_{operation}"
        symbols[name] = ExternalSymbolSpec(
            name, partial(declare_set_symbol, name=name, arguments=arguments)
        )
    return RuntimeFeature(
        name="set",
        dependencies=("list",),
        symbols=symbols,
        artifacts=(
            NativeArtifact(
                kind="c_source",
                path=runtime / "sets/native/irx_set_runtime.c",
                include_dirs=(runtime / "list/native",),
                compile_flags=("-std=c99",),
            ),
        ),
    )
