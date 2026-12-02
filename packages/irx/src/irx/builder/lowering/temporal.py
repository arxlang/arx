# mypy: disable-error-code=attr-defined
# mypy: disable-error-code=untyped-decorator

"""
title: Lower the physical values of analyzed temporal literals.
"""

from typing import cast

import astx

from llvmlite import ir

from irx.analysis.resolved_nodes import SemanticInfo
from irx.builder.core import VisitorCore
from irx.builder.diagnostics import require_semantic_metadata
from irx.builder.protocols import VisitorMixinBase
from irx.typecheck import typechecked


@typechecked
class TemporalVisitorMixin(VisitorMixinBase):
    """
    title: Lower temporal values to LLVM integers.
    """

    @VisitorCore.visit.dispatch
    def visit(
        self,
        node: astx.LiteralDate
        | astx.LiteralTime
        | astx.LiteralDateTime
        | astx.LiteralTimestamp,
    ) -> None:
        """
        title: Materialize the analyzed temporal literal.
        parameters:
          node: Temporal literal to lower.
        """
        info = cast(SemanticInfo | None, getattr(node, "semantic", None))
        value = require_semantic_metadata(
            None if info is None else info.temporal_value,
            node=node,
            metadata="temporal_value",
            context="temporal literal",
        )
        storage = require_semantic_metadata(
            self._llvm_type_for_ast_type(node.type_),
            node=node,
            metadata="type",
            context="temporal literal",
        )
        self.result_stack.append(ir.Constant(storage, value))
