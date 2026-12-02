"""
title: Libm runtime feature declarations.
"""

from __future__ import annotations

import sys

from typing import TYPE_CHECKING

from llvmlite import ir

from irx.builder.runtime.features import (
    ExternalSymbolSpec,
    RuntimeFeature,
    declare_external_function,
)
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.builder.protocols import VisitorProtocol


@typechecked
def build_libm_runtime_feature() -> RuntimeFeature:
    """
    title: Build the libm runtime feature specification.
    returns: Constructed the libm runtime feature specification.
    """
    return RuntimeFeature(
        name="libm",
        symbols={
            "sqrt": ExternalSymbolSpec("sqrt", _declare_sqrt),
        },
        # The Windows C runtime already provides the math symbols.
        linker_flags=() if sys.platform == "win32" else ("-lm",),
    )


@typechecked
def _declare_sqrt(visitor: VisitorProtocol) -> ir.Function:
    """
    title: Declare sqrt.
    parameters:
      visitor: Visitor performing the traversal or lowering.
    returns: 'Result of this operation: declare sqrt.'
    """
    fn_type = ir.FunctionType(
        visitor._llvm.DOUBLE_TYPE,
        [visitor._llvm.DOUBLE_TYPE],
    )
    return declare_external_function(visitor._llvm.module, "sqrt", fn_type)
