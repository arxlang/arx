"""
title: Shared semantic-analyzer core.
summary: Hold analyzer state, semantic sidecar helpers, and shared traversal
  utilities that specialized visitor mixins build on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import astx

from astx.types import AnyType as AstxAnyType
from plum import dispatch

from irx.analysis.bindings import VisibleBindings
from irx.analysis.context import SemanticContext
from irx.analysis.extensions.calls import CallAnalysisVisitor
from irx.analysis.extensions.invalidation import invalidate_facts
from irx.analysis.factories import SemanticEntityFactory
from irx.analysis.module_initialization import (
    CallableStartupSlot,
    prepare_module_startup,
    validate_startup,
)
from irx.analysis.module_interfaces import ModuleKey, ParsedModule
from irx.analysis.numeric_literals import (
    contextualize_literal,
)
from irx.analysis.ownership import (
    resource_ownership,
    string_resource_ownership,
)
from irx.analysis.registry import SemanticRegistry
from irx.analysis.resolved_nodes import (
    CallResolution,
    FailedInferenceType,
    IterationKind,
    OwnershipKind,
    ResolvedAssignment,
    ResolvedBaseClassFieldAccess,
    ResolvedClassConstruction,
    ResolvedClassFieldAccess,
    ResolvedCollectionMethod,
    ResolvedContextManager,
    ResolvedFieldAccess,
    ResolvedGeneratorFunction,
    ResolvedImportBinding,
    ResolvedIteration,
    ResolvedMethodCall,
    ResolvedModuleMemberAccess,
    ResolvedOperator,
    ResolvedStaticClassFieldAccess,
    ResolvedYield,
    ResourceOwnership,
    ReturnResolution,
    SemanticBinding,
    SemanticClass,
    SemanticFlags,
    SemanticFunction,
    SemanticInfo,
    SemanticModule,
    SemanticStruct,
    SemanticSymbol,
    StaticValueSequence,
)
from irx.analysis.session import CompilationSession
from irx.analysis.types import (
    clone_type,
    contains_file_type,
    display_type_name,
    is_assignable,
    is_string_type,
    nullable_class_type,
    supports_function_value_type,
    union_storage_type,
)
from irx.base.visitors.base import BaseVisitor
from irx.base.visitors.protocols import typed_visit
from irx.builtins.collections.list import (
    list_element_type,
    list_supports_owned_element,
)
from irx.diagnostics import DiagnosticCodes, get_node_source_location
from irx.typecheck import typechecked


# Keep the typed helper contract out of the runtime MRO without defining
# type-only classes inside TYPE_CHECKING blocks.
@typechecked
class SemanticVisitorMixinTypingBase:
    """
    title: Type-checking-only base for semantic visitor mixins.
    attributes:
      context: Context for the operation.
      session: Compilation session owning the semantic facts.
      factory: Factory.
      registry: Registry.
      bindings: Bindings.
    """

    context: SemanticContext
    session: CompilationSession | None
    factory: SemanticEntityFactory
    registry: SemanticRegistry
    bindings: VisibleBindings

    def visit(self, node: astx.AST, /) -> None:
        """
        title: Visit AST nodes.
        parameters:
          node: Syntax node to process.
        """
        raise NotImplementedError

    def resolve_annotation_call(
        self,
        binding: SemanticBinding | None,
        node: astx.ClassConstruct | astx.FunctionCall | astx.MethodCall,
    ) -> bool:
        """
        title: Check contextual construction against the resolved callee.
        parameters:
          binding: Callee selected by ordinary name lookup.
          node: Constructor call being checked.
        returns: Whether this call names an annotation declaration.
        """
        raise NotImplementedError

    def resolve_class_construction(
        self,
        node: astx.ClassConstruct | astx.FunctionCall | astx.MethodCall,
        class_: SemanticClass,
    ) -> None:
        """
        title: Resolve a class-valued callable after ordinary symbol lookup.
        parameters:
          node: Syntax node to process.
          class_: Class being processed.
        """
        del class_
        raise NotImplementedError

    def _semantic(self, node: astx.AST) -> SemanticInfo:
        """
        title: Return one node's semantic sidecar.
        parameters:
          node: Syntax node to process.
        returns: One node's semantic sidecar.
        """
        raise NotImplementedError

    def _set_type(
        self,
        node: astx.AST,
        type_: astx.DataType | None,
    ) -> astx.DataType | None:
        """
        title: Attach one resolved type to a node.
        parameters:
          node: Syntax node to process.
          type_: Type expression to process.
        returns: 'Result of this operation: attach one resolved type to a
          node.'
        """
        raise NotImplementedError

    def _set_symbol(
        self,
        node: astx.AST,
        symbol: SemanticSymbol | None,
    ) -> SemanticSymbol | None:
        """
        title: Attach one resolved symbol to a node.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        returns: 'Result of this operation: attach one resolved symbol to
          a node.'
        """
        raise NotImplementedError

    def _set_resource_ownership(
        self,
        node: astx.AST,
        ownership: ResourceOwnership | None,
    ) -> ResourceOwnership | None:
        """
        title: Attach resource ownership metadata to one node.
        parameters:
          node: Syntax node to process.
          ownership: Resolved resource ownership contract.
        returns: 'Result of this operation: attach resource ownership metadata
          to one node.'
        """
        raise NotImplementedError

    def _resolve_call_resource_ownership(
        self,
        node: astx.AST,
        args: list[astx.AST],
        result_type: astx.DataType | None,
    ) -> None:
        """
        title: Resolve resource borrowing and ownership for one call.
        parameters:
          node: Syntax node to process.
          args: Arguments supplied to the operation.
          result_type: Resolved result type.
        """
        del result_type
        raise NotImplementedError

    def _resolve_local_resource_ownership(
        self,
        node: astx.VariableDeclaration | astx.InlineVariableDeclaration,
        symbol: SemanticSymbol,
    ) -> None:
        """
        title: Resolve ownership of an already analyzed local initializer.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        """
        raise NotImplementedError

    def _set_iteration(
        self,
        node: astx.AST,
        iteration: ResolvedIteration | None,
    ) -> ResolvedIteration | None:
        """
        title: Attach one resolved iterable capability.
        parameters:
          node: Syntax node to process.
          iteration: Iteration.
        returns: 'Result of this operation: attach one resolved iterable
          capability.'
        """
        raise NotImplementedError

    def _set_collection_method(
        self,
        node: astx.AST,
        collection_method: ResolvedCollectionMethod | None,
    ) -> None:
        """
        title: Attach one resolved collection method.
        parameters:
          node: Syntax node to process.
          collection_method: Collection method.
        """
        raise NotImplementedError

    def _declare_iteration_target(
        self,
        target: astx.AST,
        element_type: astx.DataType,
        *,
        kind: str,
        iteration_kind: IterationKind,
    ) -> SemanticSymbol | None:
        """
        title: Declare one loop or comprehension target.
        parameters:
          target: Destination of the operation.
          element_type: Type of each element.
          kind: Kind of value or operation.
          iteration_kind: Iteration kind.
        returns: 'Result of this operation: declare one loop or comprehension
          target.'
        """
        raise NotImplementedError

    def _set_function(
        self,
        node: astx.AST,
        function: SemanticFunction | None,
    ) -> SemanticFunction | None:
        """
        title: Attach one resolved function to a node.
        parameters:
          node: Syntax node to process.
          function: Function to process.
        returns: 'Result of this operation: attach one resolved function
          to a node.'
        """
        raise NotImplementedError

    def _set_call(
        self,
        node: astx.AST,
        call: CallResolution | None,
    ) -> CallResolution | None:
        """
        title: Attach one resolved call site.
        parameters:
          node: Syntax node to process.
          call: Call being processed.
        returns: 'Result of this operation: attach one resolved call site.'
        """
        raise NotImplementedError

    def _set_return(
        self,
        node: astx.AST,
        return_resolution: ReturnResolution | None,
    ) -> ReturnResolution | None:
        """
        title: Attach one resolved return site.
        parameters:
          node: Syntax node to process.
          return_resolution: Return resolution.
        returns: 'Result of this operation: attach one resolved return site.'
        """
        raise NotImplementedError

    def _set_generator_function(
        self,
        node: astx.AST,
        generator: ResolvedGeneratorFunction | None,
    ) -> ResolvedGeneratorFunction | None:
        """
        title: Attach one resolved generator-function sidecar.
        parameters:
          node: Syntax node to process.
          generator: Generator.
        returns: 'Result of this operation: attach one resolved
          generator-function sidecar.'
        """
        raise NotImplementedError

    def _set_yield(
        self,
        node: astx.AST,
        yield_resolution: ResolvedYield | None,
    ) -> ResolvedYield | None:
        """
        title: Attach one resolved yield-site sidecar.
        parameters:
          node: Syntax node to process.
          yield_resolution: Yield resolution.
        returns: 'Result of this operation: attach one resolved yield-site
          sidecar.'
        """
        raise NotImplementedError

    def _set_struct(
        self,
        node: astx.AST,
        struct: SemanticStruct | None,
    ) -> SemanticStruct | None:
        """
        title: Attach one resolved struct to a node.
        parameters:
          node: Syntax node to process.
          struct: Struct.
        returns: 'Result of this operation: attach one resolved struct to
          a node.'
        """
        raise NotImplementedError

    def _set_class(
        self,
        node: astx.AST,
        class_: SemanticClass | None,
    ) -> SemanticClass | None:
        """
        title: Attach one resolved class to a node.
        parameters:
          node: Syntax node to process.
          class_: Class being processed.
        returns: 'Result of this operation: attach one resolved class to
          a node.'
        """
        raise NotImplementedError

    def _set_module(
        self,
        node: astx.AST,
        module: SemanticModule | None,
    ) -> SemanticModule | None:
        """
        title: Attach one resolved module to a node.
        parameters:
          node: Syntax node to process.
          module: Module to process.
        returns: 'Result of this operation: attach one resolved module to
          a node.'
        """
        raise NotImplementedError

    def _reset_template_analysis_state(
        self,
        module: astx.Module,
    ) -> None:
        """
        title: Reset per-run template state attached to one module.
        parameters:
          module: Module to process.
        """
        raise NotImplementedError

    def _resolve_template_call_target(
        self,
        function: SemanticFunction,
        arg_types: list[astx.DataType | None],
        node: astx.AST,
    ) -> SemanticFunction | None:
        """
        title: Resolve one template function call target.
        parameters:
          function: Function to process.
          arg_types: Types of arg.
          node: Syntax node to process.
        returns: Resolved one template function call target.
        """
        del function, arg_types, node
        raise NotImplementedError

    def _resolve_template_method_call_target(
        self,
        function: SemanticFunction,
        visible_function: SemanticFunction,
        arg_types: list[astx.DataType | None],
        node: astx.AST,
    ) -> SemanticFunction | None:
        """
        title: Resolve one template method call target.
        parameters:
          function: Function to process.
          visible_function: Visible function.
          arg_types: Types of arg.
          node: Syntax node to process.
        returns: Resolved one template method call target.
        """
        del function, visible_function, arg_types, node
        raise NotImplementedError

    def _specialization_bindings_map(
        self,
        function: SemanticFunction,
    ) -> dict[str, astx.DataType]:
        """
        title: Return one specialization binding map.
        parameters:
          function: Function to process.
        returns: One specialization binding map.
        """
        raise NotImplementedError

    def _specialize_signature(
        self,
        function: SemanticFunction,
        bindings: dict[str, astx.DataType],
    ) -> SemanticFunction:
        """
        title: Return one callable wrapper with substituted types.
        parameters:
          function: Function to process.
          bindings: Bindings.
        returns: One callable wrapper with substituted types.
        """
        raise NotImplementedError

    def _set_imports(
        self,
        node: astx.AST,
        imports: tuple[ResolvedImportBinding, ...],
    ) -> None:
        """
        title: Attach resolved imports to a node.
        parameters:
          node: Syntax node to process.
          imports: Imports.
        """
        raise NotImplementedError

    def _set_flags(self, node: astx.AST, flags: SemanticFlags) -> None:
        """
        title: Attach semantic flags to a node.
        parameters:
          node: Syntax node to process.
          flags: Flags.
        """
        raise NotImplementedError

    def _set_operator(
        self,
        node: astx.AST,
        operator: ResolvedOperator | None,
    ) -> None:
        """
        title: Attach one resolved operator to a node.
        parameters:
          node: Syntax node to process.
          operator: Operator to apply.
        """
        raise NotImplementedError

    def _set_assignment(
        self,
        node: astx.AST,
        symbol: SemanticSymbol | None,
    ) -> None:
        """
        title: Attach one resolved assignment target to a node.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        """
        raise NotImplementedError

    def _set_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        raise NotImplementedError

    def _set_module_member_access(
        self,
        node: astx.AST,
        field_access: ResolvedModuleMemberAccess | None,
    ) -> None:
        """
        title: Attach resolved module-member access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        raise NotImplementedError

    def _set_class_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedClassFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved class-field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        raise NotImplementedError

    def _set_base_class_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedBaseClassFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved base-class field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        raise NotImplementedError

    def _set_static_class_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedStaticClassFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved static class-field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        raise NotImplementedError

    def _set_method_call(
        self,
        node: astx.AST,
        method_call: ResolvedMethodCall | None,
    ) -> None:
        """
        title: Attach resolved method-call metadata.
        parameters:
          node: Syntax node to process.
          method_call: Method call.
        """
        raise NotImplementedError

    def _set_context_manager(
        self,
        node: astx.AST,
        context_manager: ResolvedContextManager | None,
    ) -> None:
        """
        title: Attach resolved context-manager metadata.
        parameters:
          node: Syntax node to process.
          context_manager: Context manager.
        """
        raise NotImplementedError

    def _set_class_construction(
        self,
        node: astx.AST,
        construction: ResolvedClassConstruction | None,
    ) -> None:
        """
        title: Attach resolved class-construction metadata.
        parameters:
          node: Syntax node to process.
          construction: Construction.
        """
        raise NotImplementedError

    def _resolve_struct_from_type(
        self,
        type_: astx.DataType | None,
        *,
        node: astx.AST,
        unknown_message: str,
    ) -> SemanticStruct | None:
        """
        title: Resolve one struct-valued type reference.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
          unknown_message: Unknown message.
        returns: Resolved one struct-valued type reference.
        """
        raise NotImplementedError

    def _resolve_class_from_type(
        self,
        type_: astx.DataType | None,
        *,
        node: astx.AST,
        unknown_message: str,
    ) -> SemanticClass | None:
        """
        title: Resolve one class-valued type reference.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
          unknown_message: Unknown message.
        returns: Resolved one class-valued type reference.
        """
        raise NotImplementedError

    def _resolve_declared_type(
        self,
        type_: astx.DataType,
        *,
        node: astx.AST,
        unknown_message: str = "Unknown type '{name}'",
        storage_required: bool = True,
    ) -> astx.DataType:
        """
        title: Resolve one declared type in place.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
          unknown_message: Unknown message.
          storage_required: Whether to use storage required.
        returns: Resolved one declared type in place.
        """
        raise NotImplementedError

    def _root_assignment_symbol(
        self,
        node: astx.AST | None,
    ) -> SemanticSymbol | None:
        """
        title: Resolve the root symbol for an assignment target chain.
        parameters:
          node: Syntax node to process.
        returns: Resolved the root symbol for an assignment target chain.
        """
        raise NotImplementedError

    def _predeclare_block_structs(self, block: astx.Block) -> None:
        """
        title: Predeclare composite definitions in one block.
        parameters:
          block: Block of statements.
        """
        raise NotImplementedError

    def _current_module_key(self) -> ModuleKey:
        """
        title: Return the current module key.
        returns: The current module key.
        """
        raise NotImplementedError

    def _imports_supported_here(self, node: astx.AST) -> bool:
        """
        title: Return True when imports are allowed here.
        parameters:
          node: Syntax node to process.
        returns: True when imports are allowed here.
        """
        raise NotImplementedError

    def _expr_type(self, node: astx.AST | None) -> astx.DataType | None:
        """
        title: Return one node's resolved expression type.
        parameters:
          node: Syntax node to process.
        returns: One node's resolved expression type.
        """
        raise NotImplementedError

    def _require_value_expression(
        self,
        node: astx.AST | None,
        *,
        context: str,
        fallback: astx.AST | None = None,
    ) -> bool:
        """
        title: Require one expression context to receive a non-void value.
        parameters:
          node: Syntax node to process.
          context: Context for the operation.
          fallback: Enclosing source node when the operand has no location.
        returns: 'Result of this operation: require one expression context
          to receive a non-void value.'
        """
        raise NotImplementedError

    def _argument_has_default(
        self,
        argument: astx.Argument,
    ) -> bool:
        """
        title: Return whether one parameter declares a default value.
        parameters:
          argument: Argument.
        returns: Whether one parameter declares a default value.
        """
        raise NotImplementedError

    def _analyze_parameter_defaults(
        self,
        function: SemanticFunction,
    ) -> None:
        """
        title: Analyze one callable's declared parameter default expressions.
        parameters:
          function: Function to process.
        """
        raise NotImplementedError

    def analyze_module_contents(
        self,
        module: astx.Module,
        *,
        predeclared: bool,
    ) -> None:
        """
        title: Visit one module with optional predeclaration.
        parameters:
          module: Module to process.
          predeclared: Whether to use predeclared.
        """
        raise NotImplementedError

    def _guarantees_return(self, node: astx.AST) -> bool:
        """
        title: Return whether a statement subtree has no normal fallthrough.
        parameters:
          node: Syntax node to process.
        returns: Whether a statement subtree has no normal fallthrough.
        """
        raise NotImplementedError


@typechecked
class SemanticVisitorMixinRuntimeBase:
    """
    title: Runtime-empty base for semantic visitor mixins.
    """


if TYPE_CHECKING:
    SemanticVisitorMixinBase = SemanticVisitorMixinTypingBase
else:
    SemanticVisitorMixinBase = SemanticVisitorMixinRuntimeBase


@typechecked
class SemanticAnalyzerCore(BaseVisitor):
    """
    title: Shared semantic analyzer core.
    summary: Provide shared semantic-analysis state and helper behavior
      for the specialized visitor mixins that implement node-specific
      rules.
    attributes:
      context: Context for the operation.
      call_visitor: Call visitor.
      session: Compilation session owning the semantic facts.
      factory: Factory.
      registry: Registry.
      bindings: Bindings.
    """

    context: SemanticContext
    call_visitor: CallAnalysisVisitor
    session: CompilationSession | None
    factory: SemanticEntityFactory
    registry: SemanticRegistry
    bindings: VisibleBindings

    def __init__(
        self,
        *,
        context: SemanticContext | None = None,
        session: CompilationSession | None = None,
    ) -> None:
        """
        title: Initialize SemanticAnalyzerCore.
        parameters:
          context: Context for the operation.
          session: Compilation session owning the semantic facts.
        """
        from irx.analysis.memory import (  # noqa: PLC0415
            MemoryAnalysisVisitor,
        )

        self.call_visitor = MemoryAnalysisVisitor()
        self.session = session
        self.context = context or SemanticContext()
        if session is not None:
            self.context.diagnostics = session.diagnostics
            self.context.native_feature_names = tuple(session.native_features)
            self.context.native_bindings = dict(session.native_bindings)
            self.context.native_table_io = dict(session.native_table_io)
            self.context.native_compute = dict(session.native_compute)
            self.context.native_memory = dict(session.native_memory)
            self.context.exception_declarations = tuple(
                declaration
                for module in session.modules.values()
                for declaration in module.exception_classes
            )
        self.factory = SemanticEntityFactory(self.context)
        self.registry = SemanticRegistry(self.context, self.factory)
        self.bindings = VisibleBindings(
            context=self.context,
            factory=self.factory,
            bindings=(
                session.visible_bindings if session is not None else None
            ),
        )

    def analyze(self, node: astx.AST) -> astx.AST:
        """
        title: Analyze one AST root.
        parameters:
          node: Syntax node to process.
        returns: 'Result of this operation: analyze one AST root.'
        """
        if invalidate_facts(node) and isinstance(node, astx.Module):
            from irx.analysis.annotations import prepare_annotations  # noqa: PLC0415

            prepared = prepare_annotations(
                (ParsedModule(node.name, node),),
                {node.name},
                self.context,
                self.bindings,
                None,
            )
            node = prepared[node.name].ast
        if isinstance(node, astx.Module):
            node = prepare_module_startup(
                node, self.context.diagnostics, node.name
            )
        if self.session is None:
            from irx.analysis.exception_types import (  # noqa: PLC0415
                bind_direct_exception_names,
                builtin_exception_module,
            )

            if not self.context.exception_declarations:
                builtin = builtin_exception_module()
                self.context.exception_declarations = builtin.exception_classes
                self.analyze_parsed_module(builtin, predeclared=False)
            bind_direct_exception_names(self, node)
        if isinstance(node, astx.Module):
            parsed_module = ParsedModule(node.name, node)
            self.analyze_parsed_module(parsed_module, predeclared=False)
        else:
            with self.context.scope("module"):
                self.visit(node)
        self._semantic(node).runtime_exception_types = dict(
            self.context.runtime_exception_types
        )
        if isinstance(node, astx.Module):
            validate_startup(node, (node,), self.context.diagnostics)
        self.context.diagnostics.raise_if_errors()
        return node

    def publish_annotation_classes(self) -> None:
        """
        title: Register dependencies before checking late class bodies.
        """
        resolver = self.context.annotations
        if resolver is None or not resolver.pending:
            return
        batch = resolver.pending
        resolver.pending = []
        for key in batch:
            declaration = resolver.generated[key]
            with self.context.in_module(key[0]):
                concrete = self.registry.register_class(declaration)
                self.bindings.bind_class(key[1], concrete, node=declaration)
                self._set_class(declaration, concrete)
        for key in batch:
            declaration = resolver.generated[key]
            concrete = self.context.get_class(*key)
            assert concrete is not None
            origin = resolver.origins[key]
            resolver.active[origin] = key
            previous_module = getattr(self, "_current_ast_module", None)
            try:
                if self.session is not None:
                    setattr(
                        self,
                        "_current_ast_module",
                        self.session.module(key[0]).ast,
                    )
                with self.context.specialization_scope(concrete):
                    self.visit(declaration)
                resolver.completed.append(key)
            finally:
                setattr(self, "_current_ast_module", previous_module)
                del resolver.active[origin]

    def analyze_parsed_module(
        self,
        parsed_module: ParsedModule,
        *,
        predeclared: bool,
    ) -> astx.Module:
        """
        title: Analyze one parsed module.
        parameters:
          parsed_module: Parsed module.
          predeclared: Whether to use predeclared.
        returns: 'Result of this operation: analyze one parsed module.'
        """
        if not predeclared:
            reset_templates = getattr(
                self,
                "_reset_template_analysis_state",
                None,
            )
            if callable(reset_templates):
                reset_templates(parsed_module.ast)
        with self.context.in_module(parsed_module.key):
            self.analyze_module_contents(
                parsed_module.ast, predeclared=predeclared
            )
        from irx.analysis.class_lifecycle import (  # noqa: PLC0415
            validate_class_graph,
        )

        resolver = self.context.annotations
        if resolver is not None:
            for key in resolver.completed:
                owner = (
                    parsed_module
                    if self.session is None
                    else self.session.module(key[0])
                )
                owner.ast.nodes.insert(0, resolver.generated[key])
            resolver.completed.clear()
        validate_class_graph(self)
        self._semantic(parsed_module.ast).runtime_exception_types = dict(
            self.context.runtime_exception_types
        )
        return parsed_module.ast

    def _semantic(self, node: astx.AST) -> SemanticInfo:
        """
        title: Return one node's semantic sidecar.
        parameters:
          node: Syntax node to process.
        returns: One node's semantic sidecar.
        """
        info = cast(SemanticInfo | None, getattr(node, "semantic", None))
        if info is None or not isinstance(info, SemanticInfo):
            info = SemanticInfo()
            setattr(node, "semantic", info)
        return info

    def _set_type(
        self, node: astx.AST, type_: astx.DataType | None
    ) -> astx.DataType | None:
        """
        title: Attach one resolved type to a node.
        parameters:
          node: Syntax node to process.
          type_: Type expression to process.
        returns: 'Result of this operation: attach one resolved type to a
          node.'
        """
        info = self._semantic(node)
        info.resolved_type = type_
        if isinstance(type_, astx.ClassType) and type_.module_key is not None:
            class_ = self.context.get_class(
                type_.module_key, type_.resolved_name or type_.name
            )
            if class_ is not None:
                self._set_class(type_, class_)
        if (
            type_ is not None
            and not isinstance(type_, FailedInferenceType)
            and hasattr(node, "type_")
            and not isinstance(
                node,
                (
                    astx.LiteralInteger,
                    astx.LiteralFloat,
                    astx.DataFrameLiteral,
                ),
            )
            and not isinstance(getattr(node, "type_", None), astx.InferredType)
        ):
            try:
                setattr(node, "type_", clone_type(type_))
            except Exception:
                pass
        return type_

    def _set_symbol(
        self, node: astx.AST, symbol: SemanticSymbol | None
    ) -> SemanticSymbol | None:
        """
        title: Attach one resolved symbol to a node.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        returns: 'Result of this operation: attach one resolved symbol to
          a node.'
        """
        info = self._semantic(node)
        info.resolved_symbol = symbol
        if symbol is not None:
            self._set_type(node, symbol.type_)
        return symbol

    def _set_resource_ownership(
        self,
        node: astx.AST,
        ownership: ResourceOwnership | None,
    ) -> ResourceOwnership | None:
        """
        title: Attach resource ownership metadata to one node.
        parameters:
          node: Syntax node to process.
          ownership: Resolved resource ownership contract.
        returns: 'Result of this operation: attach resource ownership metadata
          to one node.'
        """
        info = self._semantic(node)
        info.resource_ownership = ownership
        if info.normalized_collection is not None:
            # Contextual moves must suppress the normalized temporary cleanup,
            # not only the source wrapper's cleanup.
            self._set_resource_ownership(info.normalized_collection, ownership)
        return ownership

    def _set_iteration(
        self,
        node: astx.AST,
        iteration: ResolvedIteration | None,
    ) -> ResolvedIteration | None:
        """
        title: Attach one resolved iterable capability.
        parameters:
          node: Syntax node to process.
          iteration: Iteration.
        returns: 'Result of this operation: attach one resolved iterable
          capability.'
        """
        self._semantic(node).resolved_iteration = iteration
        return iteration

    def _set_collection_method(
        self,
        node: astx.AST,
        collection_method: ResolvedCollectionMethod | None,
    ) -> None:
        """
        title: Attach one resolved collection method.
        parameters:
          node: Syntax node to process.
          collection_method: Collection method.
        """
        self._semantic(node).resolved_collection_method = collection_method

    def _declare_iteration_target(
        self,
        target: astx.AST,
        element_type: astx.DataType,
        *,
        kind: str,
        iteration_kind: IterationKind,
    ) -> SemanticSymbol | None:
        """
        title: Declare one loop or comprehension target.
        summary: Normalize identifier and inline-declaration targets into
          a lexical symbol with the iterable element type.
        parameters:
          target: Destination of the operation.
          element_type: Type of each element.
          kind: Kind of value or operation.
          iteration_kind: Iteration kind.
        returns: 'Result of this operation: declare one loop or comprehension
          target.'
        """
        self._semantic(target).resource_ownership = None
        copy_string = iteration_kind is IterationKind.LIST and is_string_type(
            element_type
        )
        function = self.context.current_function
        if (
            copy_string
            and function is not None
            and isinstance(
                function.signature.metadata.get("generator"),
                ResolvedGeneratorFunction,
            )
        ):
            self.context.diagnostics.add(
                "owned string list iteration in generators requires "
                "lifecycle cleanup",
                node=target,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if isinstance(target, astx.Identifier):
            symbol = self.registry.declare_local(
                target.name,
                element_type,
                is_mutable=False,
                declaration=target,
                kind=kind,
            )
            self._set_symbol(target, symbol)
            if copy_string:
                self._set_resource_ownership(
                    target,
                    string_resource_ownership(
                        OwnershipKind.OWNED,
                        owner_symbol_id=symbol.symbol_id,
                    ),
                )
            return symbol

        if not isinstance(target, astx.InlineVariableDeclaration):
            self.context.diagnostics.add(
                "iteration target must be an identifier or inline "
                "variable declaration",
                node=target,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return None

        declared_type = target.type_
        if isinstance(declared_type, AstxAnyType):
            target.type_ = element_type
        elif not is_assignable(declared_type, element_type):
            self.context.diagnostics.add(
                "iteration target "
                f"'{target.name}' expects {display_type_name(declared_type)} "
                f"but iterable yields {display_type_name(element_type)}",
                node=target,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )

        symbol = self.registry.declare_local(
            target.name,
            target.type_,
            is_mutable=(target.mutability != astx.MutabilityKind.constant),
            declaration=target,
            kind=kind,
        )
        self._set_symbol(target, symbol)
        if copy_string:
            self._set_resource_ownership(
                target,
                string_resource_ownership(
                    OwnershipKind.OWNED,
                    owner_symbol_id=symbol.symbol_id,
                ),
            )
        return symbol

    def _set_function(
        self, node: astx.AST, function: SemanticFunction | None
    ) -> SemanticFunction | None:
        """
        title: Attach one resolved function to a node.
        parameters:
          node: Syntax node to process.
          function: Function to process.
        returns: 'Result of this operation: attach one resolved function
          to a node.'
        """
        info = self._semantic(node)
        info.resolved_function = function
        if function is not None:
            info.resolved_callable = self.factory.make_callable_resolution(
                function
            )
            self._set_type(node, function.return_type)
        else:
            info.resolved_callable = None
        return function

    def _set_call(
        self,
        node: astx.AST,
        call: CallResolution | None,
    ) -> CallResolution | None:
        """
        title: Attach one resolved call site.
        parameters:
          node: Syntax node to process.
          call: Call being processed.
        returns: 'Result of this operation: attach one resolved call site.'
        """
        info = self._semantic(node)
        info.resolved_call = call
        if call is not None:
            info.resolved_callable = call.callee
        return call

    def _set_return(
        self,
        node: astx.AST,
        return_resolution: ReturnResolution | None,
    ) -> ReturnResolution | None:
        """
        title: Attach one resolved return site.
        parameters:
          node: Syntax node to process.
          return_resolution: Return resolution.
        returns: 'Result of this operation: attach one resolved return site.'
        """
        info = self._semantic(node)
        info.resolved_return = return_resolution
        return return_resolution

    def _set_generator_function(
        self,
        node: astx.AST,
        generator: ResolvedGeneratorFunction | None,
    ) -> ResolvedGeneratorFunction | None:
        """
        title: Attach one resolved generator-function sidecar.
        parameters:
          node: Syntax node to process.
          generator: Generator.
        returns: 'Result of this operation: attach one resolved
          generator-function sidecar.'
        """
        info = self._semantic(node)
        info.resolved_generator_function = generator
        return generator

    def _set_yield(
        self,
        node: astx.AST,
        yield_resolution: ResolvedYield | None,
    ) -> ResolvedYield | None:
        """
        title: Attach one resolved yield-site sidecar.
        parameters:
          node: Syntax node to process.
          yield_resolution: Yield resolution.
        returns: 'Result of this operation: attach one resolved yield-site
          sidecar.'
        """
        info = self._semantic(node)
        info.resolved_yield = yield_resolution
        return yield_resolution

    def _set_struct(
        self,
        node: astx.AST,
        struct: SemanticStruct | None,
    ) -> SemanticStruct | None:
        """
        title: Attach one resolved struct to a node.
        parameters:
          node: Syntax node to process.
          struct: Struct.
        returns: 'Result of this operation: attach one resolved struct to
          a node.'
        """
        info = self._semantic(node)
        info.resolved_struct = struct
        return struct

    def _set_class(
        self,
        node: astx.AST,
        class_: SemanticClass | None,
    ) -> SemanticClass | None:
        """
        title: Attach one resolved class to a node.
        parameters:
          node: Syntax node to process.
          class_: Class being processed.
        returns: 'Result of this operation: attach one resolved class to
          a node.'
        """
        info = self._semantic(node)
        info.resolved_class = class_
        return class_

    def _set_module(
        self,
        node: astx.AST,
        module: SemanticModule | None,
    ) -> SemanticModule | None:
        """
        title: Attach one resolved module to a node.
        parameters:
          node: Syntax node to process.
          module: Module to process.
        returns: 'Result of this operation: attach one resolved module to
          a node.'
        """
        info = self._semantic(node)
        info.resolved_module = module
        return module

    def _set_imports(
        self,
        node: astx.AST,
        imports: tuple[ResolvedImportBinding, ...],
    ) -> None:
        """
        title: Attach resolved imports to a node.
        parameters:
          node: Syntax node to process.
          imports: Imports.
        """
        self._semantic(node).resolved_imports = imports

    def _set_flags(self, node: astx.AST, flags: SemanticFlags) -> None:
        """
        title: Attach semantic flags to a node.
        parameters:
          node: Syntax node to process.
          flags: Flags.
        """
        self._semantic(node).semantic_flags = flags

    def _set_operator(
        self,
        node: astx.AST,
        operator: ResolvedOperator | None,
    ) -> None:
        """
        title: Attach one resolved operator to a node.
        parameters:
          node: Syntax node to process.
          operator: Operator to apply.
        """
        self._semantic(node).resolved_operator = operator

    def _set_assignment(
        self, node: astx.AST, symbol: SemanticSymbol | None
    ) -> None:
        """
        title: Attach one resolved assignment target to a node.
        parameters:
          node: Syntax node to process.
          symbol: Resolved symbol for the operation.
        """
        info = self._semantic(node)
        if symbol is None:
            info.resolved_assignment = None
            return
        info.resolved_assignment = ResolvedAssignment(symbol)

    def _set_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        self._semantic(node).resolved_field_access = field_access

    def _set_module_member_access(
        self,
        node: astx.AST,
        field_access: ResolvedModuleMemberAccess | None,
    ) -> None:
        """
        title: Attach resolved module-member access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        self._semantic(node).resolved_module_member_access = field_access

    def _set_class_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedClassFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved class-field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        self._semantic(node).resolved_class_field_access = field_access

    def _set_base_class_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedBaseClassFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved base-class field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        self._semantic(node).resolved_base_class_field_access = field_access

    def _set_static_class_field_access(
        self,
        node: astx.AST,
        field_access: ResolvedStaticClassFieldAccess | None,
    ) -> None:
        """
        title: Attach resolved static class-field access metadata.
        parameters:
          node: Syntax node to process.
          field_access: Field access.
        """
        self._semantic(node).resolved_static_class_field_access = field_access

    def _set_method_call(
        self,
        node: astx.AST,
        method_call: ResolvedMethodCall | None,
    ) -> None:
        """
        title: Attach resolved method-call metadata.
        parameters:
          node: Syntax node to process.
          method_call: Method call.
        """
        self._semantic(node).resolved_method_call = method_call

    def _set_context_manager(
        self,
        node: astx.AST,
        context_manager: ResolvedContextManager | None,
    ) -> None:
        """
        title: Attach resolved context-manager metadata.
        parameters:
          node: Syntax node to process.
          context_manager: Context manager.
        """
        self._semantic(node).resolved_context_manager = context_manager

    def _set_class_construction(
        self,
        node: astx.AST,
        construction: ResolvedClassConstruction | None,
    ) -> None:
        """
        title: Attach resolved class-construction metadata.
        parameters:
          node: Syntax node to process.
          construction: Construction.
        """
        self._semantic(node).resolved_class_construction = construction

    def _resolve_struct_from_type(
        self,
        type_: astx.DataType | None,
        *,
        node: astx.AST,
        unknown_message: str,
    ) -> SemanticStruct | None:
        """
        title: Resolve one struct-valued type reference.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
          unknown_message: Unknown message.
        returns: Resolved one struct-valued type reference.
        """
        if not isinstance(type_, astx.StructType):
            return None

        binding = self.bindings.resolve(type_.name)
        struct = (
            binding.struct
            if binding is not None and binding.kind == "struct"
            else None
        )
        if struct is None and type_.module_key is not None:
            lookup_name = type_.resolved_name or type_.name
            struct = self.context.get_struct(type_.module_key, lookup_name)
        if struct is None:
            self.context.diagnostics.add(
                unknown_message.format(name=type_.name),
                node=node,
            )
            return None

        type_.resolved_name = struct.name
        type_.module_key = struct.module_key
        type_.qualified_name = struct.qualified_name
        self._set_struct(type_, struct)
        self._set_type(type_, type_)
        return struct

    def _resolve_class_from_type(
        self,
        type_: astx.DataType | None,
        *,
        node: astx.AST,
        unknown_message: str,
    ) -> SemanticClass | None:
        """
        title: Resolve one class-valued type reference.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
          unknown_message: Unknown message.
        returns: Resolved one class-valued type reference.
        """
        if not isinstance(type_, astx.ClassType):
            return None

        class_ = None
        if type_.module_key is not None:
            lookup_name = type_.resolved_name or type_.name
            class_ = self.context.get_class(type_.module_key, lookup_name)
        else:
            binding = self.bindings.resolve(type_.name)
            if binding is not None and binding.kind == "class":
                class_ = binding.class_
        if class_ is None:
            self.context.diagnostics.add(
                unknown_message.format(name=type_.name),
                node=node,
            )
            return None

        resolve_structure = getattr(self, "_resolve_class_structure", None)
        active_stack: list[SemanticClass] = cast(
            list[SemanticClass],
            getattr(self, "_class_resolution_stack", lambda: [])(),
        )
        if (
            callable(resolve_structure)
            and not class_.is_structurally_resolved
            and not any(
                item.qualified_name == class_.qualified_name
                for item in active_stack
            )
        ):
            class_ = resolve_structure(class_)

        type_.resolved_name = class_.name
        type_.module_key = class_.module_key
        type_.qualified_name = class_.qualified_name
        type_.ancestor_qualified_names = tuple(
            ancestor.qualified_name for ancestor in class_.mro[1:]
        )
        self._set_class(type_, class_)
        self._set_type(type_, type_)
        return class_

    def _resolve_declared_type(
        self,
        type_: astx.DataType,
        *,
        node: astx.AST,
        unknown_message: str = "Unknown type '{name}'",
        storage_required: bool = True,
    ) -> astx.DataType:
        """
        title: Resolve one declared type in place.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
          unknown_message: Unknown message.
          storage_required: Whether to use storage required.
        returns: Resolved one declared type in place.
        """
        from irx.analysis.arrow_conversion import (  # noqa: PLC0415
            contains_arrow,
        )
        from irx.analysis.class_lifecycle import (  # noqa: PLC0415
            contains_class,
        )
        from irx.analysis.nullable import (  # noqa: PLC0415
            validate_column_declaration,
        )
        from irx.analysis.numeric_policy import integer_bounds  # noqa: PLC0415
        from irx.analysis.types import (  # noqa: PLC0415
            contains_bytes,
            contains_inferred_type,
            contains_sequence,
            contains_template_variables,
            is_sequence_element,
            tuple_element_supported,
        )

        if isinstance(type_, astx.TupleType):
            type_.element_types = [
                self._resolve_declared_type(
                    cast(astx.DataType, member),
                    node=node,
                    unknown_message=unknown_message,
                    storage_required=storage_required,
                )
                for member in type_.element_types
            ]
            for member in type_.element_types:
                member_type = cast(astx.DataType, member)
                if not (
                    contains_template_variables(member_type)
                    or tuple_element_supported(member_type)
                ):
                    self.context.diagnostics.add(
                        "unsupported tuple element type "
                        f"{display_type_name(cast(astx.DataType, member))}",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
            if (
                isinstance(
                    node,
                    (astx.VariableDeclaration, astx.InlineVariableDeclaration),
                )
                and node.type_ is type_
                and isinstance(node.value, (astx.Undefined, type(None)))
            ):
                self.context.diagnostics.add(
                    "tuple bindings require an initializer",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            self._set_type(type_, type_)
            return type_

        if isinstance(type_, astx.CallableType):
            if (
                type_.parameter_packs is not None
                or contains_template_variables(type_)
            ):
                return type_
            parameters = type_.parameter_types or ()
            result = type_.return_type
            if any(
                not supports_function_value_type(item) for item in parameters
            ) or not (
                isinstance(result, astx.NoneType)
                or supports_function_value_type(result)
            ):
                self.context.diagnostics.add(
                    "function values require concrete by-value parameters "
                    "and a supported result type",
                    node=node,
                    source=get_node_source_location(type_),
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return FailedInferenceType()
            for part in (*parameters, result):
                self._resolve_declared_type(
                    part, node=node, unknown_message=unknown_message
                )
            if (
                isinstance(
                    node,
                    astx.VariableDeclaration | astx.InlineVariableDeclaration,
                )
                and not isinstance(node, CallableStartupSlot)
                and node.type_ is type_
                and (
                    node.value is None
                    or isinstance(node.value, astx.Undefined)
                )
            ):
                self.context.diagnostics.add(
                    "function values require an explicit initializer",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            self._set_type(type_, type_)
            return type_

        if (
            storage_required
            and isinstance(type_, astx.NoneType)
            and isinstance(
                node,
                astx.Argument
                | astx.VariableDeclaration
                | astx.InlineVariableDeclaration,
            )
            and node.type_ is type_
        ):
            self.context.diagnostics.add(
                "none cannot be used as a storage type; choose a concrete "
                "type or a nullable type",
                node=node,
                source=get_node_source_location(type_),
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return FailedInferenceType()

        if isinstance(type_, astx.UniversalTypeBound):
            if storage_required:
                self.context.diagnostics.add(
                    "'Type' is only valid as a template bound",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            return type_

        if isinstance(type_, astx.IterationConstraint):
            if storage_required:
                self.context.diagnostics.add(
                    "iteration constraints are supported only as template "
                    "bounds",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            self._resolve_declared_type(
                type_.element_type,
                node=node,
                unknown_message=unknown_message,
            )
            self._set_type(type_, type_)
            return type_

        if isinstance(type_, astx.RuntimeSetType):
            from irx.analysis.sets import supports_set_key  # noqa: PLC0415

            element = cast(astx.DataType, type_.element_type)
            if not supports_set_key(element):
                self.context.diagnostics.add(
                    "set keys must be integers, Booleans or strings",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return FailedInferenceType()
            self._set_type(type_, type_)
            return type_

        if isinstance(type_, astx.RangeType):
            element = type_.element_type
            bound = (
                element.bound
                if isinstance(element, astx.TemplateTypeVar)
                else element
            )
            members = (
                bound.members
                if isinstance(bound, astx.UnionType)
                else (bound,)
            )
            if isinstance(element, astx.UnionType) or any(
                integer_bounds(member) is None for member in members
            ):
                self.context.diagnostics.add(
                    "range elements must use one fixed-width integer type",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return FailedInferenceType()
            self._set_type(type_, type_)
            return type_

        if contains_inferred_type(type_):
            self.context.diagnostics.add(
                "InferredType is only valid on initialized variable "
                "or field declarations",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            return type_
        if storage_required and isinstance(type_, astx.ListType):
            element_type = list_element_type(type_)
            leaf = element_type
            while isinstance(leaf, astx.ListType):
                leaf = list_element_type(leaf)
            if isinstance(leaf, astx.CallableType):
                self._resolve_declared_type(
                    leaf, node=node, unknown_message=unknown_message
                )
            if isinstance(
                element_type,
                astx.NoneType | astx.NullableType | astx.UnionType,
            ):
                self.context.diagnostics.add(
                    "owned list elements require a concrete non-nullable type",
                    node=node,
                    source=get_node_source_location(element_type),
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return FailedInferenceType()
            if (
                isinstance(element_type, astx.ListType)
                and not contains_template_variables(element_type)
                and not list_supports_owned_element(element_type)
            ):
                self.context.diagnostics.add(
                    "nested list leaves must be numeric, Boolean, or string",
                    node=node,
                    source=get_node_source_location(element_type),
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return FailedInferenceType()
        if isinstance(type_, astx.NullableType):
            payload = type_.value_type
            if isinstance(payload, astx.NullableType) or (
                isinstance(payload, astx.UnionType)
                and any(
                    isinstance(member, astx.NoneType)
                    for member in payload.members
                )
            ):
                self.context.diagnostics.add(
                    "nullable[T] requires a non-nullable payload. "
                    "Use nullable[T] with a concrete T or write T | none",
                    node=node,
                    source=get_node_source_location(payload),
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return FailedInferenceType()
        if contains_bytes(type_, include_sets=True) and not isinstance(
            type_, astx.Bytes
        ):
            self.context.diagnostics.add(
                "bytes inside containers/unions require unsupported nested "
                "ownership"
                if contains_bytes(type_)
                else "sets inside containers/unions require unsupported "
                "nested ownership",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if contains_sequence(type_) and not isinstance(
            type_, astx.SequenceType
        ):
            self.context.diagnostics.add(
                "sequence borrows cannot be nested in owned storage",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if isinstance(type_, astx.SequenceType):
            static_shape = (
                isinstance(
                    node,
                    (astx.VariableDeclaration, astx.InlineVariableDeclaration),
                )
                and isinstance(node.value, StaticValueSequence)
                and node.mutability == astx.MutabilityKind.constant
            )
            if not isinstance(node, astx.Argument) and not static_shape:
                self.context.diagnostics.add(
                    "sequence borrows are parameter-only; return or store an "
                    "owned collection instead",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            if not contains_template_variables(
                type_
            ) and not is_sequence_element(type_.element_type):
                self.context.diagnostics.add(
                    "sequence elements must be fixed-width numeric scalars, "
                    "optionally nullable; Boolean is not numeric",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            if isinstance(node, astx.Argument) and not isinstance(
                node.default, astx.Undefined
            ):
                self.context.diagnostics.add(
                    "sequence parameters require an explicit borrowed "
                    "argument",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            self._set_type(type_, type_)
            return type_

        if isinstance(type_, astx.UInt128):
            self.context.diagnostics.add(
                "UInt128 numeric execution is unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
        if isinstance(type_, astx.WeakClassType):
            binding = (
                self.bindings.resolve(type_.constructor)
                if type_.constructor is not None
                else None
            )
            if type_.constructor is not None and (
                binding is None or binding.kind != "weak_class_type"
            ):
                self.context.diagnostics.add(
                    "import weak from stdlib.memory to declare weak handles",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
            if not isinstance(
                type_.target, (astx.ClassType, astx.TemplateTypeVar)
            ):
                self.context.diagnostics.add(
                    "weak requires a class target",
                    node=node,
                    source=get_node_source_location(type_),
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return FailedInferenceType()
            self._resolve_declared_type(type_.target, node=node)
            self._set_type(type_, type_)
            return type_
        nullable_class = nullable_class_type(type_)
        if nullable_class is not None:
            self._resolve_declared_type(nullable_class, node=node)
            self._set_type(type_, type_)
            return type_
        # Static column metadata does not require scalar storage.
        if storage_required or not isinstance(
            type_, (astx.UnionType, astx.ColumnType, astx.NullableType)
        ):
            validate_column_declaration(self, type_, node)
        if (
            storage_required
            and not contains_template_variables(type_)
            and not isinstance(type_, astx.DataFrameType | astx.SeriesType)
            and contains_arrow(type_)
        ):
            self.context.diagnostics.add(
                "Arrow references inside containers/unions are unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if not isinstance(type_, astx.ClassType) and contains_class(type_):
            self.context.diagnostics.add(
                "class references inside containers/unions are unsupported",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if contains_file_type(type_):
            if not (
                isinstance(type_, astx.FileType)
                and isinstance(
                    node,
                    (astx.VariableDeclaration, astx.InlineVariableDeclaration),
                )
                and (
                    self.context.current_function is not None
                    or self.context.current_class is not None
                )
                and node.scope == astx.ScopeKind.local
            ):
                self.context.diagnostics.add(
                    "file types are supported only as locals or class fields; "
                    "parameters, "
                    "returns, struct fields and containers are unsupported",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            self._set_type(type_, type_)
            return type_
        if isinstance(type_, astx.UnionType):
            if not type_.members or any(
                isinstance(member, astx.UniversalTypeBound)
                for member in type_.members
            ):
                self.context.diagnostics.add(
                    "union requires concrete members, use 'Type' alone "
                    "for a universal bound",
                    node=type_,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            for member in type_.members:
                self._resolve_declared_type(
                    member,
                    node=node,
                    unknown_message=unknown_message,
                    storage_required=storage_required,
                )
            storage = union_storage_type(type_)
            self._semantic(type_).numeric_storage = storage
            if storage_required and storage is None:
                self.context.diagnostics.add(
                    "union has no lossless scalar storage; use an explicit "
                    "concrete type",
                    node=node,
                    source=get_node_source_location(type_),
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return FailedInferenceType()
            self._set_type(type_, type_)
            return type_
        if isinstance(type_, astx.TemplateTypeVar):
            self._resolve_declared_type(
                type_.bound,
                node=node,
                storage_required=False,
                unknown_message=unknown_message,
            )
            self._set_type(type_, type_)
            return type_
        if isinstance(type_, astx.GeneratorType):
            self._resolve_declared_type(
                type_.yield_type,
                node=node,
                unknown_message=unknown_message,
            )
            self._set_type(type_, type_)
            return type_
        self._resolve_struct_from_type(
            type_,
            node=node,
            unknown_message=unknown_message,
        )
        self._resolve_class_from_type(
            type_,
            node=node,
            unknown_message=unknown_message,
        )
        self._set_type(type_, type_)
        return type_

    def _root_assignment_symbol(
        self,
        node: astx.AST | None,
    ) -> SemanticSymbol | None:
        """
        title: Resolve the root symbol for an assignment target chain.
        parameters:
          node: Syntax node to process.
        returns: Resolved the root symbol for an assignment target chain.
        """
        if node is None:
            return None
        if isinstance(node, astx.Identifier):
            return cast(
                SemanticInfo,
                getattr(node, "semantic", SemanticInfo()),
            ).resolved_symbol
        if isinstance(node, astx.FieldAccess):
            return self._root_assignment_symbol(node.value)
        return None

    def _predeclare_block_structs(self, block: astx.Block) -> None:
        """
        title: Predeclare composite definitions in one block.
        parameters:
          block: Block of statements.
        """
        for node in block.nodes:
            if isinstance(node, astx.StructDefStmt):
                struct = self.registry.register_struct(node)
                self.bindings.bind_struct(node.name, struct, node=node)
                self._set_struct(node, struct)
                continue
            if not isinstance(node, astx.ClassDefStmt):
                continue
            class_ = self.registry.register_class(node)
            self.bindings.bind_class(node.name, class_, node=node)
            self._set_class(node, class_)

    def _current_module_key(self) -> ModuleKey:
        """
        title: Return the current module key.
        returns: The current module key.
        """
        return self.context.current_module_key or "<root>"

    def _imports_supported_here(self, node: astx.AST) -> bool:
        """
        title: Return True when imports are allowed here.
        parameters:
          node: Syntax node to process.
        returns: True when imports are allowed here.
        """
        if self.session is None:
            self.context.diagnostics.add(
                "Import statements require analyze_modules(...) with a "
                "host-provided resolver.",
                node=node,
            )
            return False
        current_scope = self.context.scopes.current
        if current_scope is None or current_scope.kind != "module":
            self.context.diagnostics.add(
                "Import statements are supported only at module top level "
                "in this MVP.",
                node=node,
            )
            return False
        return True

    def _expr_type(self, node: astx.AST | None) -> astx.DataType | None:
        """
        title: Return one node's resolved expression type.
        parameters:
          node: Syntax node to process.
        returns: One node's resolved expression type.
        """
        if node is None:
            return None
        info = cast(SemanticInfo | None, getattr(node, "semantic", None))
        if info is not None and (
            info.resolved_type is not None
            or (
                info.resolved_function is not None
                and info.resolved_function.signature.operation is not None
            )
        ):
            return info.resolved_type
        declared_type = getattr(node, "type_", None)
        if isinstance(declared_type, astx.DataType):
            return declared_type
        return None

    def _argument_has_default(
        self,
        argument: astx.Argument,
    ) -> bool:
        """
        title: Return whether one parameter declares a default value.
        parameters:
          argument: Argument.
        returns: Whether one parameter declares a default value.
        """
        return not isinstance(argument.default, astx.Undefined)

    def _analyze_parameter_defaults(
        self,
        function: SemanticFunction,
    ) -> None:
        """
        title: Analyze one callable's declared parameter default expressions.
        parameters:
          function: Function to process.
        """
        visible_arguments = tuple(function.prototype.args.nodes)
        hidden_parameter_count = len(function.args) - len(visible_arguments)
        with self.context.scope("parameter_defaults"):
            for hidden_symbol in function.args[:hidden_parameter_count]:
                self.context.scopes.declare(hidden_symbol)
            for index, argument in enumerate(visible_arguments):
                if self._argument_has_default(argument):
                    if isinstance(
                        argument.type_, astx.NullableType
                    ) and isinstance(argument.default, astx.LiteralNone):
                        value = argument.default
                        argument.default = astx.Cast(value, argument.type_)
                        argument.default.loc = value.loc
                    contextualize_literal(argument.default, argument.type_)
                    self.visit(argument.default)
                    default_type = self._expr_type(argument.default)
                    if not is_assignable(argument.type_, default_type):
                        self.context.diagnostics.add(
                            "default value for parameter "
                            f"'{argument.name}' expects "
                            f"{display_type_name(argument.type_)} but got "
                            f"{display_type_name(default_type)}",
                            node=argument.default,
                            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                        )
                    default_ownership = resource_ownership(argument.default)
                    if (
                        isinstance(argument.type_, astx.ListType)
                        and default_ownership is not None
                        and default_ownership.kind is OwnershipKind.STATIC
                    ):
                        self.context.diagnostics.add(
                            "static list storage cannot be used as a list "
                            f"default for parameter '{argument.name}'",
                            node=argument.default,
                            code=(DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP),
                            notes=(
                                "use a dynamic list-producing default or "
                                "remove the default",
                            ),
                        )
                symbol_index = hidden_parameter_count + index
                if symbol_index >= len(function.args):
                    continue
                self.context.scopes.declare(function.args[symbol_index])

    def _require_value_expression(
        self,
        node: astx.AST | None,
        *,
        context: str,
        fallback: astx.AST | None = None,
    ) -> bool:
        """
        title: Require one expression context to receive a non-void value.
        parameters:
          node: Syntax node to process.
          context: Context for the operation.
          fallback: Enclosing source node when the operand has no location.
        returns: 'Result of this operation: require one expression context
          to receive a non-void value.'
        """
        if node is None:
            return True
        resolved_type = self._expr_type(node)
        if isinstance(resolved_type, FailedInferenceType):
            return False
        if not isinstance(resolved_type, astx.NoneType):
            return True
        semantic = cast(SemanticInfo | None, getattr(node, "semantic", None))
        reason = (
            "cannot use the result of void call as a value"
            if semantic is not None and semantic.resolved_call is not None
            else "requires a non-void value"
        )
        self.context.diagnostics.add(
            f"{context} {reason}",
            node=node,
            source=(
                get_node_source_location(node)
                or get_node_source_location(fallback)
            ),
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return False

    def _predeclare_module_members(self, module: astx.Module) -> None:
        """
        title: Predeclare one module's top-level members.
        parameters:
          module: Module to process.
        """
        key = self._current_module_key()
        source = (
            None if self.session is None else self.session.modules.get(key)
        )
        if source is not None and source.weak_class_type:
            self.bindings.bind(
                "weak",
                SemanticBinding("weak_class_type", key, f"{key}.weak"),
                node=module,
            )
        initializer: astx.ModuleInitializer | None = None
        for node in module.nodes:
            if isinstance(node, astx.ModuleInitializer):
                if initializer is not None:
                    self.context.diagnostics.add(
                        "a module can declare only one init block",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                    continue
                initializer = node
            if isinstance(node, astx.FunctionPrototype):
                if node.requires_native_provider and (
                    self.session is None
                    or not self.session.native_bindings.get(id(node))
                ):
                    self.context.diagnostics.add(
                        f"interface function '{node.name}' requires a mapped "
                        "native provider",
                        node=node,
                        code=DiagnosticCodes.FFI_INVALID_SIGNATURE,
                    )
                setattr(node, "irx_owner_module", module)
                function = self.registry.register_function(
                    node,
                    validate_ffi=False,
                )
                self.bindings.bind_function(node.name, function, node=node)
                self._set_function(node, function)
            elif isinstance(node, astx.FunctionDef):
                setattr(node, "irx_owner_module", module)
                setattr(node.prototype, "irx_owner_module", module)
                function = self.registry.register_function(
                    node.prototype,
                    definition=node,
                    validate_ffi=False,
                )
                if not isinstance(node, astx.ModuleInitializer):
                    self.bindings.bind_function(
                        node.prototype.name,
                        function,
                        node=node,
                    )
                self._set_function(node.prototype, function)
                self._set_function(node, function)
            elif isinstance(node, astx.StructDefStmt):
                struct = self.registry.register_struct(node)
                self.bindings.bind_struct(node.name, struct, node=node)
                self._set_struct(node, struct)
            elif isinstance(node, astx.ClassDefStmt):
                class_ = self.registry.register_class(node)
                self.bindings.bind_class(node.name, class_, node=node)
                self._set_class(node, class_)

    def analyze_module_contents(
        self,
        module: astx.Module,
        *,
        predeclared: bool,
    ) -> None:
        """
        title: Visit one module with optional predeclaration.
        parameters:
          module: Module to process.
          predeclared: Whether to use predeclared.
        """
        self._set_type(module, None)
        self._semantic(module).module_initializer = None
        previous_module = getattr(self, "_current_ast_module", None)
        setattr(self, "_current_ast_module", module)
        try:
            with self.context.scope("module"):
                module_scope = self.context.scopes.current
                assert module_scope is not None
                self.context.module_scopes[self._current_module_key()] = (
                    module_scope
                )
                if not predeclared:
                    self._predeclare_module_members(module)
                    prepare_templates = getattr(
                        self,
                        "prepare_template_declarations",
                        None,
                    )
                    if callable(prepare_templates):
                        prepare_templates(module)
                # Static module storage must be resolved before function or
                # template bodies, independent of source declaration order.
                for node in module.nodes:
                    if isinstance(
                        node,
                        (
                            astx.VariableDeclaration,
                            astx.InlineVariableDeclaration,
                        ),
                    ):
                        self.visit(node)
                for node in module.nodes:
                    if not isinstance(
                        node,
                        (
                            astx.VariableDeclaration,
                            astx.InlineVariableDeclaration,
                        ),
                    ):
                        self.visit(node)
        finally:
            setattr(self, "_current_ast_module", previous_module)
        main_function = self.context.get_function(
            self._current_module_key(),
            "main",
        )
        if main_function is not None and main_function.definition is None:
            self.context.diagnostics.add(
                "Function 'main' must have a definition",
                node=module,
            )

    def _guarantees_return(self, node: astx.AST) -> bool:
        """
        title: Return whether a statement subtree has no normal fallthrough.
        parameters:
          node: Syntax node to process.
        returns: Whether a statement subtree has no normal fallthrough.
        """
        from irx.analysis.flow import (  # noqa: PLC0415
            FlowOutcome,
            flow_outcomes,
        )

        outcomes = flow_outcomes(node)
        self._semantic(node).flow_outcomes = outcomes
        return FlowOutcome.NORMAL not in outcomes

    @typed_visit
    @dispatch
    def visit(self, node: astx.AST) -> None:
        """
        title: Reject unregistered nodes, even when they carry a type.
        parameters:
          node: Syntax node to process.
        """
        self.context.diagnostics.add(
            f"unsupported syntax node: {type(node).__name__}",
            node=node,
            code=DiagnosticCodes.SEMANTIC_UNSUPPORTED_NODE,
            hint="use a supported construct or implement a visitor overload",
        )
