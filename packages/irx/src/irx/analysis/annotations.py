# mypy: disable-error-code=no-redef

"""
title: Resolve source annotation contracts before nominal class analysis.
"""

from __future__ import annotations

import copy
import hashlib
import json

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from graphlib import CycleError, TopologicalSorter
from typing import cast

import astx

from plum import dispatch
from public import private

from irx.analysis.bindings import VisibleBindings
from irx.analysis.context import SemanticContext
from irx.analysis.facts import FactKey, SemanticFact
from irx.analysis.module_interfaces import ParsedModule
from irx.analysis.module_symbols import qualified_class_name
from irx.analysis.resolved_nodes import (
    FailedInferenceType,
    SemanticBinding,
    SemanticInfo,
)
from irx.analysis.session import CompilationSession
from irx.analysis.types import clone_type, normalize_nullable_shorthand
from irx.diagnostics import (
    DiagnosticRelatedInformation,
    source_location_from_loc,
)
from irx.typecheck import typechecked


@private
class AnnotationSite(Enum):
    """
    title: Position at which the concrete type must be usable.
    """

    FIELD = "field"
    LOCAL = "local"
    PARAMETER = "parameter"
    RETURN = "return"
    ALIAS = "alias"
    TEMPLATE = "template"
    NESTED = "nested"


Key = tuple[str, str]


@private
@typechecked
@dataclass(frozen=True)
class BoundAnnotation(SemanticFact):
    """
    title: Ordered concrete arguments for a declared annotation pattern.
    attributes:
      contract_key: Module key and contract name.
      alternative_index: Index of the matched pattern.
      arguments: Ordered type arguments.
    """

    contract_key: Key
    alternative_index: int
    arguments: tuple[tuple[str | None, astx.DataType], ...]

    def validate(self) -> None:
        """
        title: Require a selected pattern and distinct named type slots.
        """
        if not all(self.contract_key) or self.alternative_index < 0:
            raise ValueError("invalid annotation contract identity or pattern")
        names = [name for name, _ in self.arguments if name is not None]
        if (
            not self.arguments
            or not all(names)
            or len(names) != len(set(names))
        ):
            raise ValueError(
                "annotation bindings require distinct named slots"
            )

    def dependencies(self) -> tuple[astx.AST, ...]:
        """
        title: Expose the concrete types used by this specialization.
        returns: The concrete AST type for each argument.
        """
        return tuple(argument for _, argument in self.arguments)


BOUND_ANNOTATION = FactKey("irx.annotations", BoundAnnotation)


@private
@typechecked
def bind_annotation(
    contract: astx.AnnotationContractDecl,
    use: astx.AnnotationApply,
    context: SemanticContext,
) -> BoundAnnotation | None:
    """
    title: Match normalized type arguments against a registered contract.
    parameters:
      contract: Declaration that defines the argument slots.
      use: Located use of the class annotation.
      context: State of the current semantic analysis.
    returns: Matched pattern and ordered argument bindings.
    """
    resolver = context.annotations
    assert resolver is not None
    slots = contract.alternatives[0].slots
    if len(slots) != len(use.arguments):
        context.diagnostics.add(
            f"'{contract.name}' expects {len(slots)} type argument(s), "
            f"got {len(use.arguments)}",
            node=use.arguments[len(slots)]
            if len(use.arguments) > len(slots)
            else use,
            related=(
                DiagnosticRelatedInformation(
                    "contract declared here", contract
                ),
            ),
        )
        return None
    return BoundAnnotation(
        resolver.contract_keys[id(contract)],
        0,
        tuple(
            (slot.name, normalize_nullable_shorthand(arg))
            for slot, arg in zip(slots, use.arguments, strict=True)
        ),
    )


@private
@typechecked
def resolve_annotation(
    use: astx.AnnotationApply,
    context: SemanticContext,
    *,
    site: AnnotationSite,
) -> astx.DataType | None:
    """
    title: Select the nominal class and bind its concrete argument list.
    parameters:
      use: Located use of the class annotation.
      context: State of the current semantic analysis.
      site: Position in which the resolved type is used.
    returns: Concrete class type on success.
    """
    resolver = context.annotations
    module = context.current_module_key
    assert resolver is not None and module is not None
    key = resolver.lookup(module, use.target.parts)
    if key not in resolver.classes or key not in resolver.contracts_for_class:
        context.diagnostics.add(
            f"'{'.'.join(use.target.parts)}' requires a class with an "
            f"annotation contract in this {site.value} annotation",
            node=use.target,
            related=resolver.related(key),
        )
        return None
    bound = bind_annotation(resolver.contracts_for_class[key], use, context)
    if bound is None:
        return None
    return resolver.specialize(key, bound, use)


@private
@typechecked
def identity(value: object) -> object:
    """
    title: Encode concrete type structure without aliases or coordinates.
    parameters:
      value: Source node or nested component.
    returns: Canonical structure used to derive a specialization name.
    """
    if isinstance(value, astx.ClassType):
        return ["class", value.module_key, value.resolved_name or value.name]
    if isinstance(value, astx.UnionType):
        return [
            "union",
            sorted(json.dumps(identity(arg)) for arg in value.members),
        ]
    if isinstance(value, astx.DataFrameColumn):
        return [value.name, identity(value.type_), value.nullable]
    if isinstance(value, astx.DataType):
        return [
            type(value).__name__,
            {
                name: identity(item)
                for name, item in vars(value).items()
                if name
                not in {
                    "parent",
                    "loc",
                    "semantic",
                    "name",
                    "ref",
                    "comment",
                    "type_",
                    "kind",
                    "alias_name",
                    "constructor",
                }
            },
        ]
    if isinstance(value, (tuple, list)):
        return [identity(item) for item in value]
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    raise TypeError(f"unsupported annotation component {type(value).__name__}")


@private
@typechecked
def compatible_type_defs(
    left: astx.AnnotationContractDecl, right: astx.AnnotationContractDecl
) -> bool:
    """
    title: Compare positional constraints independently of their local labels.
    parameters:
      left: Selected class definition.
      right: Definition inherited from a base.
    returns: Whether both accept the same ordered argument structure.
    """

    left_slots = left.alternatives[0].slots
    right_slots = right.alternatives[0].slots
    return len(left_slots) == len(right_slots) and all(
        a.kind == b.kind and a.cardinality == b.cardinality
        for a, b in zip(left_slots, right_slots, strict=True)
    )


@private
@typechecked
@dataclass
class AnnotationResolver:
    """
    title: Own the annotation namespace and concrete classes for
      one compilation.
    attributes:
      context: State of the current semantic analysis.
      classes: Nominal class declarations keyed by their owning module.
      contracts: Source contract declarations.
      contract_keys: Canonical identities of registered contract
        declarations.
      contracts_for_class: Contract selected in each class declaration
        scope.
      aliases: Local import spellings mapped to declaration identities.
      namespaces: Module aliases mapped to resolved module keys.
      generated: Completed concrete class declarations.
      origins: Source class for each concrete class.
      active: Classes currently undergoing specialization.
      declarations: Located declarations used for related diagnostics.
      type_aliases: Type aliases indexed by module and name.
      resolving_aliases: Alias identities active during target resolution.
    """

    context: SemanticContext
    declarations: dict[Key, astx.AST] = field(default_factory=dict)
    type_aliases: dict[Key, astx.TypeAliasDecl] = field(default_factory=dict)
    resolving_aliases: set[Key] = field(default_factory=set)
    classes: dict[Key, astx.ClassDefStmt] = field(default_factory=dict)
    contracts: dict[Key, astx.AnnotationContractDecl] = field(
        default_factory=dict
    )
    contract_keys: dict[int, Key] = field(default_factory=dict)
    contracts_for_class: dict[Key, astx.AnnotationContractDecl] = field(
        default_factory=dict
    )
    aliases: dict[Key, Key] = field(default_factory=dict)
    namespaces: dict[Key, str] = field(default_factory=dict)
    generated: dict[Key, astx.ClassDefStmt] = field(default_factory=dict)
    origins: dict[Key, Key] = field(default_factory=dict)
    active: dict[Key, Key] = field(default_factory=dict)

    def related(self, key: Key) -> tuple[DiagnosticRelatedInformation, ...]:
        """
        title: Identify the original declaration when a binding is invalid.
        parameters:
          key: Module and declaration name.
        returns: Location of the declaration, when available.
        """
        node = self.declarations.get(key)
        if node is None:
            return ()
        return (DiagnosticRelatedInformation("declared here", node, key[0]),)

    def lookup(self, module: str, parts: tuple[str, ...]) -> Key:
        """
        title: Resolve direct, renamed and module-qualified references.
        parameters:
          module: Canonical module key for name lookup.
          parts: Ordered path segments from the source.
        returns: Canonical module and declaration name.
        """
        if len(parts) > 1:
            module = self.namespaces.get((module, ".".join(parts[:-1])), "")
        local = (module, parts[-1])
        return self.aliases.get(local, local)

    def base_key(self, module: str, base: astx.ClassType) -> Key:
        """
        title: Resolve a base in its declaring module.
        parameters:
          module: Module containing the derived class.
          base: Base class reference.
        returns: Canonical class key.
        """
        if base.module_key is not None:
            return base.module_key, base.resolved_name or base.name
        return self.lookup(module, (base.name,))

    def register_type_defs(self, bindings: VisibleBindings) -> set[str]:
        """
        title: Compute effective class contracts in dependency order.
        parameters:
          bindings: Module bindings that expose unspecialized classes.
        returns: Modules that contain classes with effective contracts.
        """
        children: dict[Key, list[Key]] = defaultdict(list)
        targets: dict[Key, Key] = {}
        for key, cls in self.classes.items():
            if cls.annotation_contract is not None:
                targets[key] = self.lookup(
                    key[0], cls.annotation_contract.parts
                )
            for base in cls.bases.nodes:
                children[self.base_key(key[0], base)].append(key)

        # Leave ordinary classes and their inheritance diagnostics to the
        # existing nominal analysis. Only contract users need elaboration.
        candidates = dict.fromkeys(targets)
        pending = list(targets)
        while pending:
            for child in children.get(pending.pop(), ()):
                if child not in candidates:
                    candidates[child] = None
                    pending.append(child)

        order: TopologicalSorter[Key] = TopologicalSorter()
        for key in candidates:
            deps = [
                self.base_key(key[0], base)
                for base in self.classes[key].bases.nodes
            ]
            if key in targets:
                deps.append(targets[key])
            order.add(key, *(dep for dep in deps if dep in candidates))
        try:
            for key in order.static_order():
                self.register_class_type_def(key, targets.get(key), bindings)
        except CycleError as error:
            cycle = cast(list[Key], error.args[1])
            key = cycle[0]
            cls = self.classes[key]
            self.context.diagnostics.add(
                "cyclic class type definition or inheritance: "
                + " -> ".join(name for _, name in cycle),
                node=cls.annotation_contract or cls,
                module_key=key[0],
            )
        return {module for module, _ in self.contracts_for_class}

    def register_class_type_def(
        self, key: Key, target: Key | None, bindings: VisibleBindings
    ) -> None:
        """
        title: Select a definition and validate it against the resolved bases.
        parameters:
          key: Class being checked.
          target: Explicit bracket selection in its declaration scope.
          bindings: Module-visible type definition metadata.
        """
        cls = self.classes[key]
        selected = None
        if target is not None:
            selected = self.contracts.get(
                target
            ) or self.contracts_for_class.get(target)
            if selected is None:
                ref = cls.annotation_contract
                assert ref is not None
                self.context.diagnostics.add(
                    f"'{'.'.join(ref.parts)}' must name an annotation "
                    "contract or a class with a type definition",
                    node=ref,
                    module_key=key[0],
                    related=self.related(target),
                )
                return
        for base in cls.bases.nodes:
            base_key = self.base_key(key[0], base)
            inherited = self.contracts_for_class.get(base_key)
            if inherited is None:
                continue
            if selected is None:
                selected = inherited
            elif selected is not inherited and not compatible_type_defs(
                selected, inherited
            ):
                self.context.diagnostics.add(
                    f"incompatible type definitions '{selected.name}' and "
                    f"'{inherited.name}' for class '{cls.name}'",
                    node=cls.annotation_contract or base,
                    module_key=key[0],
                    related=self.related(base_key),
                )
                return
        if selected is not None:
            self.contracts_for_class[key] = selected
            bindings.bind(
                cls.name,
                SemanticBinding(
                    "annotation_class",
                    key[0],
                    qualified_class_name(*key),
                    type_def=selected,
                ),
                node=cls,
                module_key=key[0],
            )

    def specialize(
        self,
        key: Key,
        bound: BoundAnnotation,
        use: astx.AnnotationApply,
    ) -> astx.ClassType | None:
        """
        title: Materialize one independently checked nominal class layout.
        parameters:
          key: Module and declaration name.
          bound: Resolved arguments for this class application.
          use: Located use of the class annotation.
        returns: Concrete nominal reference, or None after a diagnostic.
        """
        encoded = json.dumps(
            [identity(t) for _, t in bound.arguments],
            sort_keys=True,
            separators=(",", ":"),
        )
        name = key[1] + "$" + hashlib.sha256(encoded.encode()).hexdigest()
        concrete = (key[0], name)
        if concrete not in self.generated and self.active.get(key) != concrete:
            if key in self.active:
                self.context.diagnostics.add(
                    "recursive annotation specialization", node=use
                )
                return None
            checkpoint = self.context.diagnostics.checkpoint()
            self.active[key] = concrete
            self.origins[concrete] = key
            try:
                declaration = copy.deepcopy(self.classes[key])
                declaration.name = name
                declaration.annotation_contract = None
                with self.context.in_module(key[0]):
                    for index, base in enumerate(declaration.bases):
                        base_key = self.base_key(key[0], base)
                        type_def = self.contracts_for_class.get(base_key)
                        if type_def is None:
                            continue
                        base_bound = bind_annotation(
                            type_def, use, self.context
                        )
                        if base_bound is None:
                            return None
                        concrete_base = self.specialize(
                            base_key, base_bound, use
                        )
                        if concrete_base is None:
                            return None
                        declaration.bases.nodes[index] = concrete_base
                    tree = AnnotationTree(
                        self,
                        key[0],
                        {
                            label: value
                            for label, value in bound.arguments
                            if label is not None
                        },
                    )
                    prepared = cast(
                        astx.ClassDefStmt, tree.rewrite(declaration)
                    )
                if self.context.diagnostics.has_errors_since(checkpoint):
                    return None
                info = SemanticInfo()
                info.facts = info.facts.with_fact(BOUND_ANNOTATION, bound)
                setattr(prepared, "semantic", info)
                self.generated[concrete] = prepared
            finally:
                del self.active[key]
                if concrete not in self.generated:
                    del self.origins[concrete]
        return astx.ClassType(
            name,
            module_key=key[0],
            qualified_name=qualified_class_name(*concrete),
        )


@private
@typechecked
@dataclass
class AnnotationTree:
    """
    title: Prepare a copy-on-write view of affected declarations.
    attributes:
      resolver: Annotation names and specializations for this compilation.
      module: Canonical module key for name lookup.
      slots: Named type slots in declaration order.
    """

    resolver: AnnotationResolver
    module: str
    slots: dict[str, astx.DataType] = field(default_factory=dict)

    @dispatch
    def argument(self, value: astx.DataType) -> astx.DataType:
        """
        title: Reject expression nodes supplied in an annotation slot.
        parameters:
          value: Source node or nested component.
        returns: Resolved type or an error recovery type.
        """
        self.resolver.context.diagnostics.add(
            "annotation argument must be a type", node=value
        )
        return FailedInferenceType()

    @dispatch
    def argument(self, value: astx.types.AnyType) -> astx.DataType:
        """
        title: Resolve nominal argument identities in the use scope.
        parameters:
          value: Source node or nested component.
        returns: Resolved type or an error recovery type.
        """
        result = self.rewrite(value, argument=True)
        assert isinstance(result, astx.DataType)
        return result

    def rewrite(
        self,
        value: object,
        *,
        argument: bool = False,
        site: AnnotationSite = AnnotationSite.NESTED,
    ) -> object:
        """
        title: Resolve annotations and share unmodified syntax with the source.
        parameters:
          value: Source node or nested component.
          argument: Whether nominal names must be resolved in the use scope.
          site: Position in which the resolved type is used.
        returns: Original value or a view with resolved annotation nodes.
        """
        context = self.resolver.context
        if isinstance(value, astx.AnnotationApply):
            checkpoint = context.diagnostics.checkpoint()
            use = astx.AnnotationApply(
                value.target,
                tuple(self.argument(arg) for arg in value.arguments),
                loc=value.loc,
            )
            if context.diagnostics.has_errors_since(checkpoint):
                return FailedInferenceType()
            return (
                resolve_annotation(use, context, site=site)
                or FailedInferenceType()
            )
        if isinstance(value, astx.AnnotationName):
            if len(value.parts) == 1 and value.parts[0] in self.slots:
                return clone_type(self.slots[value.parts[0]])
            key = self.resolver.lookup(self.module, value.parts)
            alias = self.resolver.type_aliases.get(key)
            if alias is not None:
                if key in self.resolver.resolving_aliases:
                    context.diagnostics.add("recursive type alias", node=value)
                    return FailedInferenceType()
                self.resolver.resolving_aliases.add(key)
                try:
                    with context.in_module(key[0]):
                        return AnnotationTree(self.resolver, key[0]).argument(
                            alias.target
                        )
                finally:
                    self.resolver.resolving_aliases.remove(key)
            if (
                key not in self.resolver.classes
                or key in self.resolver.contracts_for_class
            ):
                context.diagnostics.add(
                    f"unknown annotation name '{'.'.join(value.parts)}'",
                    node=value,
                )
                return FailedInferenceType()
            return astx.ClassType(
                key[1],
                module_key=key[0],
                qualified_name=qualified_class_name(*key),
            )
        if isinstance(value, astx.ClassType) and argument:
            key = (
                (value.module_key, value.name)
                if value.module_key
                else self.resolver.lookup(self.module, (value.name,))
            )
            if (
                key not in self.resolver.classes
                or key in self.resolver.contracts_for_class
            ):
                context.diagnostics.add(
                    f"'{value.name}' requires a concrete class type",
                    node=value,
                )
                return FailedInferenceType()
            return astx.ClassType(
                key[1],
                module_key=key[0],
                qualified_name=qualified_class_name(*key),
            )
        if isinstance(value, (list, tuple)):
            items = [
                self.rewrite(item, argument=argument, site=site)
                for item in value
            ]
            if all(
                left is right for left, right in zip(items, value, strict=True)
            ):
                return value
            return tuple(items) if isinstance(value, tuple) else items
        if isinstance(value, astx.DataFrameColumn):
            item = self.rewrite(value.type_, argument=argument)
            return (
                value
                if item is value.type_
                else replace(value, type_=cast(astx.DataType, item))
            )
        if isinstance(value, astx.TemplateParam):
            bound = self.rewrite(value.bound, site=AnnotationSite.TEMPLATE)
            return (
                value
                if bound is value.bound
                else replace(value, bound=cast(astx.DataType, bound))
            )
        if not isinstance(value, astx.AST):
            return value
        result = value
        for name, child in vars(value).items():
            if name in {
                "parent",
                "semantic",
                "irx_owner_module",
            } or not isinstance(
                child,
                (
                    astx.AST,
                    list,
                    tuple,
                    astx.DataFrameColumn,
                    astx.TemplateParam,
                ),
            ):
                continue
            position = site
            if isinstance(value, astx.Argument):
                position = AnnotationSite.PARAMETER
            elif name == "return_type":
                position = AnnotationSite.RETURN
            elif isinstance(value, astx.TypeAliasDecl):
                position = AnnotationSite.ALIAS
            elif isinstance(value, astx.ClassDefStmt) and name == "attributes":
                position = AnnotationSite.FIELD
            elif (
                isinstance(value, astx.VariableDeclaration)
                and site is not AnnotationSite.FIELD
            ):
                position = AnnotationSite.LOCAL
            updated = self.rewrite(child, argument=argument, site=position)
            if updated is not child:
                if result is value:
                    result = copy.copy(value)
                setattr(result, name, updated)
        if isinstance(
            result, (astx.VariableDeclaration, astx.InlineVariableDeclaration)
        ) and isinstance(result.type_, astx.ClassType):
            concrete = result.type_
            origin = self.resolver.origins.get(
                (concrete.module_key or "", concrete.name)
            )
            if origin and isinstance(
                result.value,
                (astx.FunctionCall, astx.ClassConstruct, astx.MethodCall),
            ):
                context.annotation_constructors[id(result.value)] = (
                    qualified_class_name(*origin),
                    concrete,
                )
        return result


@private
@typechecked
def prepare_annotations(
    modules: Sequence[ParsedModule],
    affected: set[str],
    context: SemanticContext,
    bindings: VisibleBindings,
    session: CompilationSession | None,
) -> dict[str, ParsedModule]:
    """
    title: Collect source names before elaborating any class application.
    parameters:
      modules: Reachable modules in dependency order.
      affected: Module keys containing annotation syntax.
      context: State of the current semantic analysis.
      bindings: Ordinary module-visible declaration tables.
      session: Host-resolved graph for multi-module compilation.
    returns: Prepared source views indexed by module key.
    """
    resolver = AnnotationResolver(context)
    context.annotations = resolver
    for module in modules:
        for alias in module.ast.type_aliases:
            resolver.type_aliases[module.key, alias.name] = alias
            resolver.declarations[module.key, alias.name] = alias
        for node in module.ast.nodes:
            if not isinstance(
                node,
                (
                    astx.AnnotationContractDecl,
                    astx.ClassDefStmt,
                    astx.FunctionPrototype,
                    astx.FunctionDef,
                    astx.VariableDeclaration,
                ),
            ):
                continue
            key = (module.key, node.name)
            previous = resolver.declarations.get(key)
            if previous is not None and (
                isinstance(
                    node, (astx.ClassDefStmt, astx.AnnotationContractDecl)
                )
                or key in resolver.contracts
                or key in resolver.classes
            ):
                context.diagnostics.add(
                    f"duplicate declaration '{node.name}'",
                    node=node,
                    related=resolver.related(key),
                )
                continue
            resolver.declarations[key] = node
            if isinstance(node, astx.ClassDefStmt):
                resolver.classes[key] = node
                continue
            if not isinstance(node, astx.AnnotationContractDecl):
                continue
            resolver.contracts[key] = node
            resolver.contract_keys[id(node)] = key
            if len(node.alternatives) != 1 or not node.alternatives[0].slots:
                context.diagnostics.add(
                    "a contract requires a nonempty type pattern",
                    node=node,
                )
                continue
            names: set[str] = set()
            for slot in node.alternatives[0].slots:
                if slot.name is None:
                    continue
                if slot.name in names:
                    context.diagnostics.add(
                        f"duplicate annotation slot '{slot.name}'",
                        node=node,
                        source=source_location_from_loc(slot.loc),
                    )
                names.add(slot.name)
            bindings.bind(
                node.name,
                SemanticBinding(
                    "annotation_contract",
                    module.key,
                    qualified_class_name(*key),
                ),
                node=node,
                module_key=module.key,
            )
        if session is not None:
            collect_imports(module, resolver, session)
    context.diagnostics.raise_if_errors()
    affected = affected | resolver.register_type_defs(bindings)
    context.diagnostics.raise_if_errors()
    views: dict[str, ParsedModule] = {}
    for module in modules:
        if module.key not in affected:
            continue
        view = copy.copy(module.ast)
        with context.in_module(module.key):
            tree = AnnotationTree(resolver, module.key)
            view.type_aliases = cast(
                tuple[astx.TypeAliasDecl, ...], tree.rewrite(view.type_aliases)
            )
            view.nodes = [
                cast(astx.AST, tree.rewrite(node))
                for node in module.ast.nodes
                if not isinstance(node, astx.AnnotationContractDecl)
                and not (
                    isinstance(node, astx.ClassDefStmt)
                    and (module.key, node.name) in resolver.contracts_for_class
                )
            ]
        # Native capabilities are attached to declaration identity. An Arx
        # class application cannot enter a mapped C function signature.
        if module.native_bindings:
            identities = {id(node) for node in view.nodes}
            for binding in module.native_bindings:
                if id(binding.declaration) not in identities:
                    context.diagnostics.add(
                        "class annotations cannot cross a native function ABI",
                        node=binding.declaration,
                    )
            context.diagnostics.raise_if_errors()
        views[module.key] = replace(module, ast=view)
    context.diagnostics.raise_if_errors()
    for (module_key, _), declaration in resolver.generated.items():
        views[module_key].ast.nodes.insert(0, declaration)
    return views


@private
@typechecked
def collect_imports(
    module: ParsedModule,
    resolver: AnnotationResolver,
    session: CompilationSession,
) -> None:
    """
    title: Index annotation paths using the host-resolved module identities.
    parameters:
      module: Canonical module key for name lookup.
      resolver: Annotation names and specializations for this compilation.
      session: Host-resolved graph for multi-module compilation.
    """
    for node in module.ast.nodes:
        if isinstance(node, astx.ImportStmt):
            for alias in node.names:
                found = session.resolve_import_specifier(
                    module.key, node, alias.name
                )
                if found:
                    resolver.namespaces[
                        module.key, alias.asname or alias.name
                    ] = found.key
        elif isinstance(node, astx.ImportFromStmt):
            spec = "." * node.level + (node.module or "")
            parent = session.resolve_import_specifier(module.key, node, spec)
            if parent:
                for alias in node.names:
                    local = (module.key, alias.asname or alias.name)
                    target = resolver.lookup(parent.key, (alias.name,))
                    resolver.aliases[local] = target
                    child = resolver.namespaces.get(
                        (parent.key, alias.name), f"{parent.key}.{alias.name}"
                    )
                    if child in session.modules:
                        resolver.namespaces[local] = child
