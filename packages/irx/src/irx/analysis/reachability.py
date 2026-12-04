"""
title: Conservative declaration reachability for opt-in library modules.
summary: Analyze every declaration for validity first. Retain whole referenced
  classes (including virtual methods and destructors), rather than pruning
  methods or guessing calls from syntax. Other modules retain their existing
  exported code.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from datetime import date, time
from decimal import Decimal
from enum import Enum
from typing import cast

import astx

from plum import dispatch
from public import private

from irx.analysis.facts import SemanticFacts
from irx.analysis.module_initialization import module_initializer
from irx.analysis.session import CompilationSession
from irx.typecheck import copy_type, typechecked


@private
@typechecked
class DeclarationReachability:
    """
    title: Follow resolved AST and semantic edges without name rediscovery.
    attributes:
      seen: Seen.
      pending: Pending.
      nominal: Nominal.
    """

    def __init__(self, session: CompilationSession) -> None:
        """
        title: Index resolved nominal type declarations from the session.
        parameters:
          session: Compilation session owning the semantic facts.
        """
        self.seen: set[int] = set()
        self.pending: list[object] = []
        self.nominal: dict[str, astx.AST] = {}
        for bindings in session.visible_bindings.values():
            for binding in bindings.values():
                if binding.class_ is not None:
                    self.nominal[binding.qualified_name] = (
                        binding.class_.declaration
                    )
                if binding.struct is not None:
                    self.nominal[binding.qualified_name] = (
                        binding.struct.declaration
                    )

    def collect(self, roots: list[astx.AST]) -> frozenset[int]:
        """
        title: Compute a cycle-safe closure of resolved declaration
          references.
        parameters:
          roots: Roots.
        returns: Computed a cycle-safe closure of resolved declaration
          references.
        """
        self.pending.extend(roots)
        while self.pending:
            value = self.pending.pop()
            if id(value) in self.seen:
                continue
            self.seen.add(id(value))
            self.visit(value)
        return frozenset(self.seen)

    @dispatch
    def visit(self, value: object) -> None:
        """
        title: Traverse semantic records and reject unknown dependency shapes.
        parameters:
          value: Value to process.
        """
        if is_dataclass(value) and not isinstance(value, type):
            for field in fields(value):
                self.pending.append(getattr(value, field.name))
            return
        if value is None or isinstance(
            value,
            (
                str,
                bytes,
                int,
                float,
                Decimal,
                Enum,
                type,
                astx.SourceLocation,
                date,
                time,
            ),
        ):
            return
        raise TypeError(
            f"unsupported declaration dependency metadata: {type(value)}"
        )

    @copy_type(visit)
    @dispatch
    def visit(self, value: SemanticFacts) -> None:
        """
        title: Traverse provider-declared attachment dependencies.
        parameters:
          value: Value to process.
        """
        self.pending.extend(value.dependencies())

    @copy_type(visit)
    @dispatch
    def visit(self, value: astx.AST) -> None:
        """
        title: Walk children and sidecars, never parent links or import roots.
        parameters:
          value: Value to process.
        """
        if isinstance(value, (astx.ImportStmt, astx.ImportFromStmt)):
            return
        if isinstance(value, (astx.ClassType, astx.StructType)):
            declaration = self.nominal.get(value.qualified_name)
            if declaration is not None:
                self.pending.append(declaration)
        for name, item in vars(value).items():
            if name not in {"parent", "__orig_class__", "irx_owner_module"}:
                self.pending.append(cast(object, item))

    @copy_type(visit)
    @dispatch
    def visit(
        self,
        value: list[object]
        | tuple[object, ...]
        | set[object]
        | frozenset[object],
    ) -> None:
        """
        title: Traverse dependency collections.
        parameters:
          value: Value to process.
        """
        self.pending.extend(value)

    @copy_type(visit)
    @dispatch
    def visit(self, value: dict[object, object]) -> None:
        """
        title: Traverse sidecar maps and expression-bearing literal keys.
        parameters:
          value: Value to process.
        """
        self.pending.extend(value.keys())
        self.pending.extend(value.values())


@private
@typechecked
def plan_declarations(session: CompilationSession) -> frozenset[int] | None:
    """
    title: Keep eager module exports and their lazy-library dependencies.
    parameters:
      session: Compilation session owning the semantic facts.
    returns: 'Result of this operation: keep eager module exports and their
      lazy-library dependencies.'
    """
    # The built-in File class can be pruned when a lazy library pulls it in.
    # A File-only program keeps its existing eager lowering path.
    if not any(
        item.lazy_declarations
        and item.native_file_class is None
        and any(
            not isinstance(node, (astx.ImportStmt, astx.ImportFromStmt))
            for node in item.ast.nodes
        )
        for item in session.modules.values()
    ):
        return None
    roots: list[astx.AST] = []
    for module in session.ordered_modules():
        if module.key == session.root.key or not module.lazy_declarations:
            roots.append(module.ast)
            roots.extend(astx.generated_template_nodes(module.ast))
        else:
            initializer = module_initializer(module.ast)
            if initializer is not None and initializer.definition is not None:
                roots.append(initializer.definition)
    return DeclarationReachability(session).collect(roots)
