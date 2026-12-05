"""
title: Shared semantic-analysis context.
summary: Hold the mutable semantic-analysis state that is shared across node
  visits and, in multi-module mode, across modules in one session.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Generator

import astx

from public import private, public

from irx.analysis.module_interfaces import ModuleKey
from irx.analysis.resolved_nodes import (
    ResolvedExceptionType,
    SemanticClass,
    SemanticFunction,
    SemanticStruct,
    SemanticSymbol,
)
from irx.analysis.scopes import Scope, ScopeStack
from irx.diagnostics import DiagnosticBag
from irx.native import ComputeKernel, MemoryOperation, TableIOOperation
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.annotations import AnnotationResolver


@private
@typechecked
@dataclass(frozen=True)
class BorrowAccessCheck:
    """
    title: Record access to resolved storage for ownership flow analysis.
    attributes:
      node: Source syntax for the access and any diagnostic.
      root: Binding that owns or pins the storage.
      position: Known list element, or unknown or whole-place access.
      write: Whether the access requires exclusivity.
      read_checked: Whether the same access already checked reads.
      formation: Whether the operation requests a new loan.
      retarget: Borrow binding whose previous place is excluded from overlap.
    """

    node: astx.AST
    root: SemanticSymbol
    position: int | None
    write: bool
    read_checked: bool = False
    formation: bool = False
    retarget: SemanticSymbol | None = None


@public
@typechecked
@dataclass
class SemanticContext:
    """
    title: Shared semantic-analysis state.
    summary: Store scopes, diagnostics, module-aware top-level registries,
      and transient current-node context for the analyzer.
    attributes:
      scopes: Scopes.
      module_scopes: Module lexical scopes for on-demand specialization.
      diagnostics: Collected structured diagnostics.
      functions: Functions.
      structs: Structs.
      classes: Classes.
      active_universal_templates: Open templates being checked on this path.
      current_function: Current function.
      current_class: Current class.
      current_module_key: Current module key.
      check_constant_expressions: Whether to use check constant expressions.
      loop_depth: Loop depth.
      active_list_iteration_owners: Active list iteration owners.
      pinned_list_store_roots: List roots with an active indexed address
        and the evaluation context that keeps each address live.
      list_field_operand: Field whose descriptor an immediate operation
        consumes.
      list_index_base: Receiver currently visited for projected list access.
      borrow_accesses: Resolved accesses in the current callable.
      local_list_moves: Number of resolved moves from named list bindings.
      exception_region_depth: Exception region depth.
      native_feature_names: Native feature names.
      native_bindings: Native bindings.
      native_table_io: Native table I/O.
      native_compute: Native compute.
      native_memory: Trusted memory operations by declaration identity.
      exception_declarations: Exception declarations.
      runtime_exception_types: Types of runtime exception.
      _symbol_counter: Symbol counter.
      _method_slot_counter: Method slot counter.
      annotations: Annotation resolver for the current compilation.
      annotation_constructors: Expected concrete types keyed by initializer
        identity.
    """

    scopes: ScopeStack = field(default_factory=ScopeStack)
    diagnostics: DiagnosticBag = field(default_factory=DiagnosticBag)
    functions: dict[tuple[ModuleKey, str], SemanticFunction] = field(
        default_factory=dict
    )
    structs: dict[tuple[ModuleKey, str], SemanticStruct] = field(
        default_factory=dict
    )
    classes: dict[tuple[ModuleKey, str], SemanticClass] = field(
        default_factory=dict
    )
    annotations: AnnotationResolver | None = None
    annotation_constructors: dict[int, tuple[str, astx.ClassType]] = field(
        default_factory=dict
    )
    active_universal_templates: dict[str, tuple[str, ...]] = field(
        default_factory=dict
    )
    current_function: SemanticFunction | None = None
    current_class: SemanticClass | None = None
    current_module_key: ModuleKey | None = None
    check_constant_expressions: bool = True
    loop_depth: int = 0
    active_list_iteration_owners: frozenset[str] = frozenset()
    pinned_list_store_roots: dict[str, str] = field(default_factory=dict)
    list_field_operand: astx.AST | None = None
    list_index_base: astx.Identifier | None = None
    borrow_accesses: dict[int, list[BorrowAccessCheck]] = field(
        default_factory=dict
    )
    local_list_moves: int = 0
    exception_region_depth: int = 0
    native_feature_names: tuple[str, ...] = ()
    native_bindings: dict[int, tuple[str, ...]] = field(default_factory=dict)
    native_table_io: dict[int, TableIOOperation] = field(default_factory=dict)
    native_compute: dict[int, ComputeKernel] = field(default_factory=dict)
    native_memory: dict[int, MemoryOperation] = field(default_factory=dict)
    exception_declarations: tuple[astx.ClassDefStmt, ...] = ()
    runtime_exception_types: dict[str, ResolvedExceptionType] = field(
        default_factory=dict
    )
    module_scopes: dict[ModuleKey, Scope] = field(default_factory=dict)
    _symbol_counter: int = 0
    _method_slot_counter: int = 0

    @contextmanager
    @typechecked
    def list_field_use(self, operand: astx.AST) -> Generator[None, None, None]:
        """
        title: Permit a single projected field at its immediate consumer.
        parameters:
          operand: Operand consumed before a field descriptor can escape.
        returns: Evaluation scope for the direct operand.
        """
        previous = self.list_field_operand
        self.list_field_operand = operand
        try:
            yield
        finally:
            self.list_field_operand = previous

    @contextmanager
    @typechecked
    def list_iteration(
        self, owner_symbol_id: str | None
    ) -> Generator[None, None, None]:
        """
        title: Protect list storage borrowed for iteration.
        summary: Track resolved identity, not spelling. Restore
          the previous set even on failed analysis or nested iteration
          of the same owner. Temporary lists and non-list iterables
          have no named owner to protect. This guards replacement,
          not in-place append or ownership-moving returns.
        parameters:
          owner_symbol_id: Identifier for owner symbol.
        returns: 'Result of this operation: protect list storage
          borrowed for iteration.'
        """
        previous = self.active_list_iteration_owners
        if owner_symbol_id is not None:
            self.active_list_iteration_owners = previous | {owner_symbol_id}
        try:
            yield
        finally:
            self.active_list_iteration_owners = previous

    @contextmanager
    @typechecked
    def pin_list_store_root(
        self, symbol_id: str, *, evaluation: str = "a nested assignment index"
    ) -> Generator[None, None, None]:
        """
        title: Keep a projected storage address live during evaluation.
        parameters:
          symbol_id: Identity of the list binding to protect.
          evaluation: Source of the pending evaluation for diagnostics.
        returns: '...'
        """
        previous = self.pinned_list_store_roots
        self.pinned_list_store_roots = previous | {symbol_id: evaluation}
        try:
            yield
        finally:
            self.pinned_list_store_roots = previous

    @contextmanager
    def constant_diagnostics(
        self, enabled: bool
    ) -> Generator[None, None, None]:
        """
        title: Suppress operation errors in possibly unevaluated branches.
        parameters:
          enabled: Whether to use enabled.
        returns: 'Result of this operation: suppress operation errors in
          possibly unevaluated branches.'
        """
        previous = self.check_constant_expressions
        self.check_constant_expressions = previous and enabled
        try:
            yield
        finally:
            self.check_constant_expressions = previous

    def next_symbol_id(self, prefix: str) -> str:
        """
        title: Return a fresh semantic symbol id.
        summary: Generate a unique semantic id for locals and declarations
          that need stable identity inside one analysis run.
        parameters:
          prefix: Prefix.
        returns: A fresh semantic symbol id.
        """
        self._symbol_counter += 1
        return f"{prefix}:{self._symbol_counter}"

    def next_method_slot(self) -> int:
        """
        title: Return a fresh class-method dispatch slot.
        summary: Generate a deterministic dispatch-table slot index for one
          newly introduced overridable instance method.
        returns: A fresh class-method dispatch slot.
        """
        slot = self._method_slot_counter
        self._method_slot_counter += 1
        return slot

    def register_function(self, function: SemanticFunction) -> None:
        """
        title: Register a top-level function by module and name.
        summary: Store the canonical semantic function object for
          one module-qualified top-level name.
        parameters:
          function: Function to process.
        """
        self.functions[(function.module_key, function.name)] = function

    def get_function(
        self,
        module_key: ModuleKey,
        name: str,
    ) -> SemanticFunction | None:
        """
        title: Return a top-level function by module and name.
        summary: Retrieve the canonical semantic function for one
          module-qualified top-level name.
        parameters:
          module_key: Canonical module identity.
          name: Name identifying the declaration or operation.
        returns: A top-level function by module and name.
        """
        return self.functions.get((module_key, name))

    def register_struct(self, struct: SemanticStruct) -> None:
        """
        title: Register a top-level struct by module and name.
        summary: Store the canonical semantic struct object for one
          module-qualified top-level name.
        parameters:
          struct: Struct.
        """
        self.structs[(struct.module_key, struct.name)] = struct

    def get_struct(
        self,
        module_key: ModuleKey,
        name: str,
    ) -> SemanticStruct | None:
        """
        title: Return a top-level struct by module and name.
        summary: Retrieve the canonical semantic struct for
          one module-qualified top- level name.
        parameters:
          module_key: Canonical module identity.
          name: Name identifying the declaration or operation.
        returns: Structured representation of this node.
        """
        return self.structs.get((module_key, name))

    def register_class(self, class_: SemanticClass) -> None:
        """
        title: Register a top-level class by module and name.
        summary: Store the canonical semantic class object for one
          module-qualified top-level name.
        parameters:
          class_: Class being processed.
        """
        self.classes[(class_.module_key, class_.name)] = class_

    def get_class(
        self,
        module_key: ModuleKey,
        name: str,
    ) -> SemanticClass | None:
        """
        title: Return a top-level class by module and name.
        summary: Retrieve the canonical semantic class for one module-qualified
          top- level name.
        parameters:
          module_key: Canonical module identity.
          name: Name identifying the declaration or operation.
        returns: A top-level class by module and name.
        """
        return self.classes.get((module_key, name))

    @contextmanager
    def scope(self, kind: str) -> Generator[None, None, None]:
        """
        title: Push/pop a scope around a block of work.
        summary: Temporarily add a lexical scope frame while analyzing a
          block of statements.
        parameters:
          kind: Kind of value or operation.
        returns: 'Result of this operation: push/pop a scope around a block
          of work.'
        """
        self.scopes.push(kind)
        try:
            yield
        finally:
            self.scopes.pop()

    @contextmanager
    def in_function(
        self, function: SemanticFunction
    ) -> Generator[None, None, None]:
        """
        title: Temporarily set current_function.
        summary: Remember which function body is being analyzed so return
          and control- flow rules can consult it.
        parameters:
          function: Function to process.
        returns: 'Result of this operation: temporarily set current_function.'
        """
        previous = self.current_function
        previous_accesses = self.borrow_accesses
        self.current_function = function
        self.borrow_accesses = {}
        try:
            yield
        finally:
            self.current_function = previous
            self.borrow_accesses = previous_accesses

    @contextmanager
    def in_class(self, class_: SemanticClass) -> Generator[None, None, None]:
        """
        title: Temporarily set current_class.
        summary: Remember which class declaration is being analyzed
          so inheritance and member-semantics helpers can consult
          the active owner.
        parameters:
          class_: Class being processed.
        returns: 'Result of this operation: temporarily set current_class.'
        """
        previous = self.current_class
        self.current_class = class_
        try:
            yield
        finally:
            self.current_class = previous

    @private
    @contextmanager
    @typechecked
    def specialization_scope(
        self, function: SemanticFunction | SemanticClass
    ) -> Generator[None, None, None]:
        """
        title: Analyze a specialization in its defining lexical environment.
        parameters:
          function: Concrete specialization with its owning module.
        returns: Context that restores the caller after specialization.
        """
        saved_scopes = self.scopes
        saved_class = self.current_class
        saved_control = (
            self.loop_depth,
            self.exception_region_depth,
            self.check_constant_expressions,
            self.local_list_moves,
        )
        scopes = ScopeStack()
        root = self.module_scopes.get(function.module_key)
        if root is not None:
            scopes.push("module").symbols.update(root.symbols)
        self.scopes = scopes
        owner = (
            None
            if isinstance(function, SemanticClass)
            else function.signature.metadata.get("class_name")
        )
        self.current_class = (
            self.get_class(function.module_key, owner)
            if isinstance(owner, str)
            else None
        )
        self.loop_depth = 0
        self.exception_region_depth = 0
        self.check_constant_expressions = True
        try:
            with self.in_module(function.module_key):
                yield
        finally:
            self.scopes = saved_scopes
            self.current_class = saved_class
            (
                self.loop_depth,
                self.exception_region_depth,
                self.check_constant_expressions,
                self.local_list_moves,
            ) = saved_control

    @contextmanager
    def in_module(self, module_key: ModuleKey) -> Generator[None, None, None]:
        """
        title: Temporarily set the current module key.
        summary: Switch the active module identity so registrations
          and diagnostics are attributed to the right module.
        parameters:
          module_key: Canonical module identity.
        returns: 'Result of this operation: temporarily set the current
          module key.'
        """
        previous = self.current_module_key
        previous_diagnostic_key = self.diagnostics.default_module_key
        self.current_module_key = module_key
        self.diagnostics.default_module_key = module_key
        try:
            yield
        finally:
            self.current_module_key = previous
            self.diagnostics.default_module_key = previous_diagnostic_key

    @contextmanager
    def in_loop(self) -> Generator[None, None, None]:
        """
        title: Increase loop depth for loop analysis.
        summary: Mark a temporary loop region so break and continue validation
          can see that loop nesting exists.
        returns: 'Result of this operation: increase loop depth for loop
          analysis.'
        """
        self.loop_depth += 1
        try:
            yield
        finally:
            self.loop_depth -= 1
