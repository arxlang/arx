"""
title: Validate module startup against the linked program entry point.
"""

import astx

from public import private

from irx.analysis.resolved_nodes import SemanticFunction, SemanticInfo
from irx.diagnostics import DiagnosticBag, DiagnosticCodes
from irx.typecheck import typechecked


@private
@typechecked
def module_initializer(module: astx.Module) -> SemanticFunction | None:
    """
    title: Read the startup function from an analyzed module.
    parameters:
      module: Module to inspect.
    returns: Resolved startup function, if the module has one.
    """
    info = getattr(module, "semantic", None)
    return info.module_initializer if isinstance(info, SemanticInfo) else None


@private
@typechecked
def validate_startup(
    root: astx.Module,
    modules: tuple[astx.Module, ...],
    diagnostics: DiagnosticBag,
) -> None:
    """
    title: Require an executable entry point for reachable startup blocks.
    parameters:
      root: Root module that provides main.
      modules: Reachable modules in dependency order.
      diagnostics: Bag receiving the diagnostic.
    """
    for module in modules:
        initializer = module_initializer(module)
        if initializer is None:
            continue
        if not any(
            isinstance(node, astx.FunctionDef) and node.name == "main"
            for node in root.nodes
        ):
            diagnostics.add(
                "module initialization requires a root function named main",
                node=initializer.definition,
                module_key=initializer.module_key,
                code=DiagnosticCodes.SEMANTIC_UNSUPPORTED_NODE,
            )
        return
