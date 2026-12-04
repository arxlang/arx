"""
title: Public semantic-analysis API entry points.
summary: Expose the stable semantic-analysis entry points that hosts and
  backend lowering call before code generation begins, while keeping the
  concrete analyzer implementation in smaller internal modules.
"""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import astx

from public import public

from irx.analysis.analyzer import SemanticAnalyzer
from irx.analysis.annotations import prepare_annotations
from irx.analysis.extensions.invalidation import invalidate_facts
from irx.analysis.module_initialization import (
    prepare_module_startup,
    validate_startup,
)
from irx.analysis.module_interfaces import (
    ImportResolver,
    ParsedModule,
)
from irx.analysis.reachability import plan_declarations
from irx.analysis.session import CompilationSession
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

__all__ = [
    "SemanticAnalyzer",
    "analyze",
    "analyze_module",
    "analyze_modules",
]


@public
@typechecked
def analyze(node: astx.AST) -> astx.AST:
    """
    title: Analyze one AST root and attach semantic sidecars.
    summary: Run the stable single-root semantic-validation path, attach
      node.semantic sidecars to analyzed nodes, and raise SemanticError
      before lowering when diagnostics exist.
    parameters:
      node: Syntax node to process.
    returns: 'Result of this operation: analyze one AST root and attach
      semantic sidecars.'
    """
    return SemanticAnalyzer().analyze(node)


@public
@typechecked
def analyze_module(module: astx.Module) -> astx.Module:
    """
    title: Analyze an AST module.
    summary: Convenience wrapper around analyze(...) for module roots with
      the same semantic-error boundary and sidecar guarantees.
    parameters:
      module: Module to process.
    returns: 'Result of this operation: analyze an AST module.'
    """
    return cast(astx.Module, analyze(module))


@public
@typechecked
def analyze_modules(
    root: ParsedModule,
    resolver: ImportResolver,
) -> CompilationSession:
    """
    title: Analyze a reachable graph of host-provided parsed modules.
    summary: 'Run the stable multi-module semantic pipeline: expand
      the reachable module graph, predeclare top-level members, resolve
      top-level imports, attach semantic sidecars, and raise SemanticError
      before lowering when diagnostics exist.'
    parameters:
      root: Root module or resource.
      resolver: Host-supplied module resolver.
    returns: 'Result of this operation: analyze a reachable graph
      of host-provided parsed modules.'
    """
    session = CompilationSession(root=root, resolver=resolver)
    session.expand_graph()
    for name in session.native_features:
        if name in session.builtin_features:
            session.diagnostics.add(
                f"native feature '{name}' conflicts with a builtin feature",
                code=DiagnosticCodes.FFI_INVALID_SIGNATURE,
            )
    analyzer = SemanticAnalyzer(session=session)
    if not analyzer.context.exception_declarations:
        from irx.analysis.exception_types import (  # noqa: PLC0415
            builtin_exception_module,
        )

        builtin = builtin_exception_module()
        analyzer.context.exception_declarations = builtin.exception_classes
        analyzer.analyze_parsed_module(builtin, predeclared=False)

    annotation_modules: set[str] = set()
    for parsed_module in session.ordered_modules():
        if invalidate_facts(parsed_module.ast):
            annotation_modules.add(parsed_module.key)
        analyzer._reset_template_analysis_state(parsed_module.ast)
        prepared = prepare_module_startup(
            parsed_module.ast, session.diagnostics, parsed_module.key
        )
        if prepared is not parsed_module.ast:
            session.modules[parsed_module.key] = replace(
                parsed_module, ast=prepared
            )
    if annotation_modules:
        session.modules.update(
            prepare_annotations(
                session.ordered_modules(),
                annotation_modules,
                analyzer.context,
                analyzer.bindings,
                session,
            )
        )
    session.root = session.modules[root.key]
    ordered_modules = session.ordered_modules()

    for parsed_module in ordered_modules:
        with analyzer.context.in_module(parsed_module.key):
            analyzer._predeclare_module_members(parsed_module.ast)

    for parsed_module in ordered_modules:
        with analyzer.context.in_module(parsed_module.key):
            with analyzer.context.scope("module"):
                for node in parsed_module.ast.nodes:
                    if isinstance(
                        node,
                        (astx.ImportStmt, astx.ImportFromStmt),
                    ):
                        analyzer.visit(node)

    for parsed_module in ordered_modules:
        with analyzer.context.in_module(parsed_module.key):
            analyzer._prepare_template_specialization_skeletons(
                parsed_module.ast
            )

    for parsed_module in ordered_modules:
        analyzer.analyze_parsed_module(parsed_module, predeclared=True)

    validate_startup(
        session.root.ast,
        tuple(item.ast for item in ordered_modules),
        session.diagnostics,
    )
    session.diagnostics.raise_if_errors()
    session.lowering_declarations = plan_declarations(session)
    return session
