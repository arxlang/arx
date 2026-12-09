"""
title: Expression module-namespace helpers.
summary: Resolve module namespaces, namespace member access, and
  direct function calls in expression analysis.
"""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import cast

import astx

from public import private

from irx.analysis.annotations import describe_type
from irx.analysis.arrow_conversion import arrow_ownership
from irx.analysis.borrows import (
    analyze_call_borrow_operand,
    check_borrow_access,
)
from irx.analysis.call_arguments import (
    analyze_numeric_arguments,
    argument_slots,
    bind_parameter_slots,
    call_evaluations,
    contextualize_null_arguments,
)
from irx.analysis.class_lifecycle import LIFECYCLE_HOOKS, class_ownership
from irx.analysis.extensions.calls import (
    AnalysisCall,
    AnalysisServices,
    CallAnalysisVisitor,
)
from irx.analysis.ffi import ffi_returns_owned_string
from irx.analysis.file_io import resolve_file_open
from irx.analysis.handlers._expressions.class_access import (
    ExpressionClassAccessVisitorMixin,
)
from irx.analysis.handlers._templates.resolution import (
    TemplateResolutionVisitorMixin,
)
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.iterables import resolve_iteration_builtin
from irx.analysis.memory import CopyOperation
from irx.analysis.native_handles import (
    NATIVE_HANDLE,
    SCALARS,
    NativeHandleCall,
)
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.ownership import (
    list_resource_ownership,
    resource_ownership,
    string_resource_ownership,
    symbol_resource_ownership,
    transfer_resource_ownership,
)
from irx.analysis.ranges import resolve_range_call
from irx.analysis.resolved_nodes import (
    CallingConvention,
    FailedInferenceType,
    OwnershipEscapeKind,
    OwnershipKind,
    OwnershipTransferKind,
    ParameterPassingKind,
    ResolvedModuleMemberAccess,
    ResourceKind,
    ResourceOwnership,
    SemanticBinding,
    SemanticClass,
    SemanticFunction,
    SemanticModule,
    StaticMetadata,
)
from irx.analysis.sequences import resolve_materialization
from irx.analysis.sets import resolve_set_constructor
from irx.analysis.text import resolve_text_call
from irx.analysis.types import (
    class_resource_kind,
    is_string_type,
    supports_function_value_type,
)
from irx.analysis.validation import validate_call, validate_indirect_call
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@typechecked
class ExpressionModuleVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Expression helpers for module namespaces and function calls
    attributes:
      call_visitor: Call visitor.
    """

    call_visitor: CallAnalysisVisitor

    @private
    def analyze_function_arguments(
        self, node: astx.AST, function: SemanticFunction | None
    ) -> list[astx.DataType | None]:
        """
        title: Analyze explicit loans at direct and namespace calls.
        parameters:
          node: Call being analyzed.
          function: Resolved function declaration, if available.
        returns: Types in source operand order.
        """
        evaluations = call_evaluations(node)
        if not any(
            isinstance(arg, astx.BorrowArgument) for arg in evaluations
        ):
            return analyze_numeric_arguments(
                node, function, self.visit, self._expr_type
            )

        return analyze_numeric_arguments(
            node,
            function,
            partial(self.analyze_function_operand, function=function),
            self._expr_type,
        )

    @private
    def analyze_function_operand(
        self, value: astx.AST, *, function: SemanticFunction | None
    ) -> None:
        """
        title: Resolve a borrow only at an ordinary function call.
        parameters:
          value: Explicit call operand.
          function: Resolved declaration, if available.
        """
        if (
            not isinstance(value, astx.BorrowArgument)
            or function is None
            or function.definition is None
        ):
            self.visit(value)
            return
        analyze_call_borrow_operand(cast(SemanticAnalyzerCore, self), value)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.BorrowArgument) -> None:
        """
        title: Reject a borrow operand outside a resolved Arx function call.
        parameters:
          node: Unsupported borrow operand.
        """
        info = self._semantic(node)
        info.call_borrow_place = None
        info.resolved_symbol = None
        self._set_type(node, FailedInferenceType())
        self.context.diagnostics.add(
            "borrow operands require an Arx function with a borrow parameter",
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
        )

    def _resolve_call_resource_ownership(
        self,
        node: astx.AST,
        args: list[astx.AST],
        result_type: astx.DataType | None,
    ) -> None:
        """
        title: Resolve list borrowing and result ownership for one call.
        parameters:
          node: Syntax node to process.
          args: Arguments supplied to the operation.
          result_type: Resolved result type.
        """
        self._semantic(node).resource_ownership = None
        call = self._semantic(node).resolved_call
        for index, arg in enumerate(args):
            ownership = resource_ownership(arg)
            if ownership is None:
                continue
            if ownership.resource_kind is ResourceKind.FILE:
                self.context.diagnostics.add(
                    "file arguments cannot cross function-call boundaries",
                    node=arg,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            if (
                ownership.resource_kind is ResourceKind.LIST
                and ownership.kind is OwnershipKind.STATIC
                and not (
                    call is not None
                    and index < len(call.sequence_arguments)
                    and call.sequence_arguments[index] is not None
                )
            ):
                self.context.diagnostics.add(
                    "static list storage cannot cross a function-call "
                    "boundary",
                    node=arg,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                    notes=(
                        "pass a dynamic list owner or an existing borrowed "
                        "dynamic list",
                    ),
                )
            self._set_resource_ownership(
                arg,
                transfer_resource_ownership(
                    ownership,
                    transfer_kind=OwnershipTransferKind.BORROW,
                    escape_kind=OwnershipEscapeKind.CALL,
                ),
            )
        class_kind = class_resource_kind(result_type)
        if class_kind is not None:
            call = self._semantic(node).resolved_call
            if (
                call is not None
                and call.callee is not None
                and call.callee.function.definition is None
            ):
                self.context.diagnostics.add(
                    "external class results require an ownership ABI",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
            self._set_resource_ownership(
                node, class_ownership(OwnershipKind.OWNED, resource=class_kind)
            )
        elif isinstance(result_type, astx.DataFrameType | astx.SeriesType):
            self._set_resource_ownership(
                node, arrow_ownership(result_type, OwnershipKind.OWNED)
            )
        elif isinstance(result_type, astx.GeneratorType):
            self._set_resource_ownership(
                node,
                ResourceOwnership(ResourceKind.GENERATOR, OwnershipKind.OWNED),
            )
        elif isinstance(
            result_type, (astx.ListType, astx.Bytes, astx.RuntimeSetType)
        ):
            self._set_resource_ownership(
                node,
                list_resource_ownership(OwnershipKind.OWNED),
            )
        elif is_string_type(result_type):
            call = getattr(self._semantic(node), "resolved_call", None)
            callee = getattr(getattr(call, "callee", None), "function", None)
            if (
                callee is not None
                and callee.definition is None
                and not ffi_returns_owned_string(callee.signature)
            ):
                self.context.diagnostics.add(
                    "external string-returning calls require an explicit "
                    "ownership ABI; declare ffi_return_ownership='owned' "
                    "only for malloc-owned UTF-8 results",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                )
                return
            self._set_resource_ownership(
                node,
                string_resource_ownership(OwnershipKind.OWNED),
            )

    def _module_namespace_type(
        self,
        module: SemanticModule,
    ) -> astx.NamespaceType:
        """
        title: Build one semantic-only namespace type for a module.
        parameters:
          module: Module to process.
        returns: Constructed one semantic-only namespace type for a module.
        """
        return astx.NamespaceType(
            module.module_key,
            namespace_kind=astx.NamespaceKind.MODULE,
            display_name=module.display_name,
        )

    def _module_namespace_from_type(
        self,
        type_: astx.DataType | None,
    ) -> SemanticModule | None:
        """
        title: Reconstruct module identity from a namespace type.
        parameters:
          type_: Type expression to process.
        returns: 'Result of this operation: reconstruct module identity
          from a namespace type.'
        """
        if not isinstance(type_, astx.NamespaceType):
            return None
        if type_.namespace_kind is not astx.NamespaceKind.MODULE:
            return None
        return self.factory.make_module(
            type_.namespace_key,
            display_name=type_.display_name,
        )

    def _module_namespace(
        self,
        node: astx.AST,
    ) -> SemanticModule | None:
        """
        title: Return the resolved module namespace for one expression.
        parameters:
          node: Syntax node to process.
        returns: The resolved module namespace for one expression.
        """
        semantic = getattr(node, "semantic", None)
        module = getattr(semantic, "resolved_module", None)
        if isinstance(module, SemanticModule):
            return module
        return self._module_namespace_from_type(self._expr_type(node))

    def _module_namespace_name(
        self,
        node: astx.AST,
        module: SemanticModule | None = None,
    ) -> str:
        """
        title: Return one stable display name for a namespace expression.
        parameters:
          node: Syntax node to process.
          module: Module to process.
        returns: One stable display name for a namespace expression.
        """
        if isinstance(node, astx.Identifier):
            return node.name
        if isinstance(node, astx.FieldAccess):
            base_name = self._module_namespace_name(node.value, module)
            return f"{base_name}.{node.field_name}"
        resolved_module = self._module_namespace(node)
        if resolved_module is not None:
            return resolved_module.display_name or str(
                resolved_module.module_key
            )
        if module is not None:
            return module.display_name or str(module.module_key)
        return "<module>"

    def _resolve_module_member_binding(
        self,
        module: SemanticModule,
        member_name: str,
        *,
        node: astx.AST,
        namespace_name: str,
    ) -> SemanticBinding | None:
        """
        title: Resolve one visible member through a module namespace.
        parameters:
          module: Module to process.
          member_name: Name of member.
          node: Syntax node to process.
          namespace_name: Name of namespace.
        returns: Resolved one visible member through a module namespace.
        """
        binding = self.bindings.resolve(
            member_name,
            module_key=module.module_key,
        )
        if binding is not None and not self.bindings.allows_function_access(
            binding, self._current_module_key()
        ):
            self.context.diagnostics.add(
                f"Function '{member_name}' is private to its module",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            return None
        if binding is not None:
            return binding
        self.context.diagnostics.add(
            (
                f"module namespace '{namespace_name}' has no member "
                f"'{member_name}'"
            ),
            node=node,
            code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
        )
        return None

    def _set_module_member_resolution(
        self,
        node: astx.AST,
        *,
        module: SemanticModule,
        member_name: str,
        binding: SemanticBinding,
    ) -> None:
        """
        title: Attach resolved module-member semantics to one node.
        parameters:
          node: Syntax node to process.
          module: Module to process.
          member_name: Name of member.
          binding: Resolved binding for the operation.
        """
        self._set_module_member_access(
            node,
            ResolvedModuleMemberAccess(
                module=module,
                member_name=member_name,
                binding=binding,
            ),
        )
        if binding.function is not None:
            if isinstance(node, astx.FieldAccess):
                self.resolve_function_reference(node, binding.function)
            else:
                self._set_function(node, binding.function)
            return
        if binding.module is not None:
            self._set_module(node, binding.module)
            self._set_type(
                node,
                self._module_namespace_type(binding.module),
            )
            return
        if binding.struct is not None:
            self._set_struct(node, binding.struct)
        if binding.class_ is not None:
            self._set_class(node, binding.class_)

    def _resolve_module_namespace_call(
        self,
        node: astx.MethodCall,
        module: SemanticModule,
        arg_types: list[astx.DataType | None],
    ) -> None:
        """
        title: Resolve one callable lookup through a module namespace.
        parameters:
          node: Syntax node to process.
          module: Module to process.
          arg_types: Types of arg.
        """
        namespace_name = self._module_namespace_name(node.receiver, module)
        binding = self._resolve_module_member_binding(
            module,
            node.method_name,
            node=node,
            namespace_name=namespace_name,
        )
        if binding is None:
            self._set_type(node, None)
            return
        self._set_module_member_resolution(
            node,
            module=module,
            member_name=node.method_name,
            binding=binding,
        )
        if self.resolve_annotation_call(binding, node):
            return
        if binding.class_ is not None:
            self.resolve_class_construction(node, binding.class_)
            return
        if binding.function is not None and self.analyze_operation(
            node, binding.function
        ):
            return
        function = binding.function
        concrete = None
        if (
            function is not None
            and function.prototype.template_contract is not None
        ):
            concrete = self._resolve_template_call_target(function, [], node)
            if concrete is None:
                return
        arg_types.extend(
            self.analyze_function_arguments(node, concrete or function)
        )
        if function is None:
            self.context.diagnostics.add(
                (
                    f"module namespace '{namespace_name}' member "
                    f"'{node.method_name}' is not callable"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        target_function = function
        validation_function = function
        if (
            function.template_params
            or astx.get_template_args(node) is not None
        ):
            resolved_specialization = (
                concrete
                or self._resolve_template_call_target(
                    function,
                    arg_types,
                    node,
                )
            )
            if resolved_specialization is None:
                self._set_type(node, None)
                return
            target_function = resolved_specialization
            validation_function = replace(
                resolved_specialization,
                name=function.name,
            )
        call_resolution = validate_call(
            self.context.diagnostics,
            function=validation_function,
            arg_types=arg_types,
            node=node,
        )
        if validation_function is not target_function:
            call_resolution = replace(
                call_resolution,
                callee=self.factory.make_callable_resolution(target_function),
                signature=target_function.signature,
                result_type=target_function.signature.return_type,
            )
        self._set_function(node, target_function)
        self._set_call(node, call_resolution)
        self._set_type(node, call_resolution.result_type)
        self._resolve_call_resource_ownership(
            node,
            list(call_evaluations(node)),
            call_resolution.result_type,
        )

    def analyze_call_operand(self, node: astx.AST) -> astx.DataType | None:
        """
        title: Supply one analyzed expression through the narrow call boundary.
        parameters:
          node: Syntax node to process.
        returns: 'Result of this operation: supply one analyzed expression
          through the narrow call boundary.'
        """
        self.visit(node)
        return self._expr_type(node)

    def resolve_call_class(
        self, type_: astx.ClassType, node: astx.AST
    ) -> SemanticClass | None:
        """
        title: Supply nominal class resolution without exporting analyzer
          state.
        parameters:
          type_: Type expression to process.
          node: Syntax node to process.
        returns: 'Result of this operation: supply nominal class resolution
          without exporting analyzer state.'
        """
        return self._resolve_class_from_type(
            type_, node=node, unknown_message="unknown class {name}"
        )

    def analyze_operation(
        self,
        node: astx.FunctionCall | astx.MethodCall,
        function: SemanticFunction,
    ) -> bool:
        """
        title: Delegate resolved operation meaning after ordinary symbol
          lookup.
        parameters:
          node: Syntax node to process.
          function: Function to process.
        returns: 'Result of this operation: delegate resolved operation meaning
          after ordinary symbol lookup.'
        """
        operation = function.signature.operation
        if operation is None:
            return False
        if isinstance(node, astx.FunctionCall) and (
            self.context.scopes.resolve(node.fn) is not None
        ):
            self.context.diagnostics.add(
                f"name '{node.fn}' does not resolve to a function",
                node=node,
                code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
            )
            self._set_type(node, None)
            return True
        self._set_function(node, function)
        current = self.context.current_function
        services = AnalysisServices(
            analyze_operand=self.analyze_call_operand,
            find_class=self.resolve_call_class,
            analyze_construction=self.resolve_class_construction,
            analyze_method=cast(
                ExpressionClassAccessVisitorMixin, self
            ).bind_instance_method,
            registered_classes=tuple(
                declaration
                for module in (
                    ()
                    if self.session is None
                    else self.session.modules.values()
                )
                for declaration in module.native_arrow_classes
            ),
            allowed=current is not None
            and current.signature.metadata.get("generator") is None,
        )
        call = AnalysisCall(
            node,
            function,
            self._semantic(node),
            self.context.diagnostics,
            services,
        )
        if isinstance(operation, CopyOperation) and (
            operands := tuple(node.args)
        ):
            with self.context.list_field_use(operands[0]):
                self.call_visitor.visit(operation, call)
        else:
            self.call_visitor.visit(operation, call)
        return True

    @private
    def resolve_function_reference(
        self, node: astx.AST, function: SemanticFunction
    ) -> None:
        """
        title: Resolve a named definition used as a function value.
        parameters:
          node: Source reference.
          function: Function declaration selected by name lookup.
        """
        signature = function.signature
        parameters = tuple(param.type_ for param in signature.parameters)
        result = signature.return_type
        if (
            function.definition is None
            or function.template_params
            or not signature.exception_abi
            or signature.is_extern
            or signature.is_variadic
            or signature.operation is not None
            or signature.calling_convention
            is not CallingConvention.IRX_DEFAULT
            or any(
                param.passing_kind is not ParameterPassingKind.BY_VALUE
                for param in signature.parameters
            )
            or any(not supports_function_value_type(p) for p in parameters)
            or not (
                isinstance(result, astx.NoneType)
                or supports_function_value_type(result)
            )
        ):
            self.context.diagnostics.add(
                f"'{function.name}' cannot be used as a function value; "
                "use an ordinary Arx definition with by-value parameters",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_function(node, None)
            self._set_type(node, FailedInferenceType())
            return
        type_ = astx.CallableType(
            parameters,
            result,
            loc=node.loc,
            keyword_labels=tuple(
                (p.keyword_label or p.name) if p.keyword_only else None
                for p in function.prototype.args.nodes
            ),
        )
        if any(
            not isinstance(p.default, astx.Undefined)
            for p in function.prototype.args
        ):
            cast(TemplateResolutionVisitorMixin, self).prepare_default_adapter(
                function
            )
        self._resolve_declared_type(type_, node=node)
        self._set_function(type_, function)
        self._set_function(node, function)
        self._set_type(node, type_)

    @private
    def resolve_indirect_call(
        self, node: astx.FunctionCall, type_: astx.CallableType
    ) -> None:
        """
        title: Analyze a call through a local binding before its arguments.
        parameters:
          node: Source call through a function value.
          type_: Resolved type of the binding.
        """
        callee = node.callee or astx.Identifier(node.fn, loc=node.loc)
        if node.callee is None:
            self.visit(callee)
        evaluations = call_evaluations(node)
        slots = tuple(range(len(evaluations)))
        if type_.parameter_types is not None and (
            any(type_.keyword_labels) or type_.captured_slots is not None
        ):
            bound = bind_parameter_slots(
                type_.binding_parameters(),
                node.fn,
                False,
                node,
                self.context.diagnostics,
            )
            if bound is None:
                self._set_type(node, FailedInferenceType())
                return
            slots = bound
            if type_.captured_slots is not None:
                values = list(evaluations)
                for index, slot in enumerate(slots):
                    expected = type_.parameter_types[slot]
                    if isinstance(expected, astx.NullableType) and isinstance(
                        values[index], astx.LiteralNone
                    ):
                        original = values[index]
                        boxed = astx.Cast(original, expected)
                        boxed.loc = original.loc
                        values[index] = boxed
                count = len(tuple(node.args))
                node.args = values[:count]
                for keyword, value in zip(node.keywords, values[count:]):
                    keyword.value = value
                evaluations = tuple(values)
        for argument, slot in zip(evaluations, slots):
            if type_.parameter_types is not None and slot < len(
                type_.parameter_types
            ):
                contextualize_literal(argument, type_.parameter_types[slot])
        for argument in evaluations:
            self.visit(argument)
        arg_types = [self._expr_type(argument) for argument in evaluations]
        call = validate_indirect_call(
            self.context.diagnostics, node, callee, type_, arg_types, slots
        )
        self._set_call(node, call)
        if call is None or any(
            isinstance(type_, FailedInferenceType) for type_ in arg_types
        ):
            self._set_type(node, FailedInferenceType())
            return
        self._set_type(node, call.result_type)
        self._resolve_call_resource_ownership(
            node, list(evaluations), call.result_type
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.PackExpansion) -> None:
        """
        title: Diagnose a forwarding operand without a specialized pack.
        parameters:
          node: Unbound pack expansion in a call.
        """
        self.context.diagnostics.add(
            "forwarding requires a specialized method parameter pack",
            node=node,
        )
        self._set_type(node, FailedInferenceType())

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.TemplateValueRef) -> None:
        """
        title: Resolve the compile-time binding in its declaring scope.
        parameters:
          node: Marked value reference.
        """
        function = self.context.current_function
        concrete = (
            next(
                (
                    p.type_
                    for p in function.template_bindings
                    if p.name == node.name
                ),
                None,
            )
            if function is not None
            else None
        )
        owner = self.context.current_class
        resolver = self.context.annotations
        if concrete is None and owner is not None and resolver is not None:
            bound = resolver.applications.get((owner.module_key, owner.name))
            if bound is not None:
                concrete = next(
                    (t for name, t in bound.arguments if name == node.name),
                    None,
                )
        if concrete is not None and not isinstance(
            concrete, (astx.AnnotationGroup, astx.Literal)
        ):
            self._semantic(node).static_metadata = StaticMetadata(
                describe_type(concrete, node, self.context), node.loc
            )
            self._set_type(node, astx.TypeDescriptorType())
            return
        self.context.diagnostics.add(
            f"no template parameter named '{node.name}'",
            node=node,
        )
        self._set_type(node, FailedInferenceType())

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.Identifier) -> None:
        """
        title: Visit Identifier nodes.
        parameters:
          node: Syntax node to process.
        """
        info = self._semantic(node)
        info.resource_ownership = None
        info.lifecycle_self = False
        info.static_metadata = None
        info.resolved_function = None
        info.resolved_callable = None
        symbol = self.context.scopes.resolve(node.name)
        if symbol is not None:
            if node is not self.context.list_index_base:
                check_borrow_access(self.context, symbol, node)
            self._set_symbol(node, symbol)
            self._set_type(node, symbol.type_)
            class_kind = class_resource_kind(symbol.type_)
            if class_kind is not None:
                function = self.context.current_function
                if (
                    function is not None
                    and function.signature.metadata.get("generator")
                    is not None
                    and symbol.kind != "exception"
                ):
                    self.context.diagnostics.add(
                        "class references in generators are unsupported",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                    )
                self._set_resource_ownership(
                    node,
                    class_ownership(
                        OwnershipKind.BORROWED,
                        symbol=symbol.symbol_id,
                        transfer=OwnershipTransferKind.BORROW,
                        resource=class_kind,
                    ),
                )
                function = self.context.current_function
                self._semantic(node).lifecycle_self = (
                    node.name == "self"
                    and function is not None
                    and function.signature.metadata.get("method_name")
                    in LIFECYCLE_HOOKS
                )
            elif isinstance(
                symbol.type_, astx.DataFrameType | astx.SeriesType
            ):
                function = self.context.current_function
                if (
                    function is not None
                    and function.signature.metadata.get("generator")
                    is not None
                ):
                    self.context.diagnostics.add(
                        "Arrow references in generators are unsupported",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
                    )
                self._set_resource_ownership(
                    node,
                    arrow_ownership(
                        symbol.type_,
                        OwnershipKind.BORROWED,
                        symbol.symbol_id,
                        OwnershipTransferKind.BORROW,
                    ),
                )
            elif isinstance(symbol.type_, astx.GeneratorType):
                self._set_resource_ownership(
                    node,
                    ResourceOwnership(
                        ResourceKind.GENERATOR,
                        OwnershipKind.BORROWED,
                        source_symbol_id=symbol.symbol_id,
                        transfer_kind=OwnershipTransferKind.BORROW,
                    ),
                )
            elif isinstance(symbol.type_, astx.FileType):
                self._set_resource_ownership(
                    node,
                    ResourceOwnership(
                        ResourceKind.FILE,
                        OwnershipKind.BORROWED,
                        source_symbol_id=symbol.symbol_id,
                        transfer_kind=OwnershipTransferKind.BORROW,
                    ),
                )
            elif isinstance(
                symbol.type_, (astx.ListType, astx.Bytes, astx.RuntimeSetType)
            ):
                declaration_ownership = symbol_resource_ownership(symbol)
                self._set_resource_ownership(
                    node,
                    list_resource_ownership(
                        OwnershipKind.BORROWED,
                        owner_symbol_id=(
                            declaration_ownership.owner_symbol_id
                            if declaration_ownership is not None
                            else None
                        ),
                        source_symbol_id=symbol.symbol_id,
                        transfer_kind=OwnershipTransferKind.BORROW,
                    ),
                )
            elif is_string_type(symbol.type_):
                declaration_ownership = symbol_resource_ownership(symbol)
                self._set_resource_ownership(
                    node,
                    string_resource_ownership(
                        OwnershipKind.BORROWED,
                        owner_symbol_id=(
                            declaration_ownership.owner_symbol_id
                            if declaration_ownership is not None
                            else None
                        ),
                        source_symbol_id=symbol.symbol_id,
                        transfer_kind=OwnershipTransferKind.BORROW,
                    ),
                )
            module = self._module_namespace_from_type(symbol.type_)
            if module is not None:
                self._set_module(node, module)
            return

        binding = self.bindings.resolve(node.name)
        if binding and binding.kind in {
            "annotation_class",
            "annotation_contract",
        }:
            self.context.diagnostics.add(
                "an annotation declaration cannot be used as a value",
                node=node,
            )
            self._set_type(node, FailedInferenceType())
            return
        if (
            binding is not None
            and binding.function is not None
            and self.bindings.allows_function_access(
                binding, self._current_module_key()
            )
        ):
            self.resolve_function_reference(node, binding.function)
            return
        if binding is not None and binding.module is not None:
            self._set_module(node, binding.module)
            self._set_type(
                node,
                self._module_namespace_type(binding.module),
            )
            return

        self.context.diagnostics.add(
            f"cannot resolve name '{node.name}'",
            node=node,
            code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
        )
        self._set_type(
            node, cast(astx.DataType | None, getattr(node, "type_", None))
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: NativeHandleCall) -> None:
        """
        title: Check wrapper operands and attach their adapter plan.
        parameters:
          node: Generated call inside a native class method.
        """
        resolver = self.context.annotations
        plan = resolver.native_operations.get(id(node)) if resolver else None
        if plan is None:
            self.context.diagnostics.add(
                "native class call requires its package binding", node=node
            )
            self._set_type(node, FailedInferenceType())
            return
        for argument, expected in zip(node.args, plan.parameters, strict=True):
            self.visit(argument)
            if not isinstance(self._expr_type(argument), SCALARS[expected]):
                self.context.diagnostics.add(
                    "native class operand type mismatch", node=argument
                )
        self._set_type(node, node.type_)
        info = self._semantic(node)
        info.facts = info.facts.with_fact(NATIVE_HANDLE, plan)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.FunctionCall) -> None:
        """
        title: Visit FunctionCall nodes.
        parameters:
          node: Syntax node to process.
        """
        info = self._semantic(node)
        info.range_construction = None
        if info.resolved_file_open is not None:
            info.resource_ownership = None
        info.resolved_file_open = None
        info.resolved_class_construction = None
        info.collection_length = None
        info.resolved_set_operation = None
        if info.materialization is not None:
            info.resource_ownership = None
        info.materialization = None
        info.resolved_method_call = None
        if node.callee is not None:
            self.visit(node.callee)
            callee_type = self._expr_type(node.callee)
            if isinstance(callee_type, astx.CallableType):
                self.resolve_indirect_call(node, callee_type)
            elif isinstance(callee_type, astx.ClassType):
                cast(
                    ExpressionClassAccessVisitorMixin, self
                ).resolve_instance_call(node, node.callee)
            else:
                self.context.diagnostics.add(
                    "expression does not produce a callable", node=node.callee
                )
                self._set_type(node, FailedInferenceType())
            return
        local_callee = self.context.scopes.resolve(node.fn)
        if local_callee is not None and isinstance(
            local_callee.type_, astx.CallableType
        ):
            info.resolved_function = None
            self.resolve_indirect_call(node, local_callee.type_)
            return
        if local_callee is not None and isinstance(
            local_callee.type_, astx.ClassType
        ):
            info.resolved_function = None
            receiver = astx.Identifier(node.fn, loc=node.loc)
            self.visit(receiver)
            cast(
                ExpressionClassAccessVisitorMixin, self
            ).resolve_instance_call(node, receiver)
            return
        if (
            node.fn in {"iter", "next"}
            and self.bindings.resolve(node.fn) is None
        ):
            if self.context.scopes.resolve(node.fn) is not None:
                self.context.diagnostics.add(
                    f"name '{node.fn}' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
                return
            info.resource_ownership = None
            info.resolved_type = None
            resolve_iteration_builtin(cast(SemanticAnalyzerCore, self), node)
            return
        binding = self.bindings.resolve(node.fn)
        builtin = binding.builtin_class if binding is not None else None
        if builtin is not None or (node.fn == "bytes" and binding is None):
            info.resolved_call = None
            info.resolved_callable = None
            info.resolved_function = None
            if self.context.scopes.resolve(node.fn) is not None:
                self.context.diagnostics.add(
                    f"name '{node.fn}' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
                return
            if builtin is not None and builtin.family == "set":
                resolve_set_constructor(cast(SemanticAnalyzerCore, self), node)
            else:
                resolve_materialization(
                    cast(SemanticAnalyzerCore, self),
                    node,
                    binary=builtin is None,
                )
            return
        if info.resolved_text_operation is not None:
            info.resource_ownership = None
        info.resolved_text_operation = None
        if node.fn == "range" and self.bindings.resolve(node.fn) is None:
            info.resource_ownership = None
            info.resolved_call = None
            info.resolved_callable = None
            info.resolved_function = None
            if self.context.scopes.resolve(node.fn) is not None:
                self.context.diagnostics.add(
                    "name 'range' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
            else:
                resolve_range_call(cast(SemanticAnalyzerCore, self), node)
            if info.range_construction is None:
                self._set_type(node, FailedInferenceType())
            return
        if (
            node.fn in {"int", "float", "ord", "chr"}
            and self.bindings.resolve(node.fn) is None
        ):
            info.resolved_call = None
            info.resolved_callable = None
            info.resolved_function = None
            if self.context.scopes.resolve(node.fn) is not None:
                self.context.diagnostics.add(
                    f"name '{node.fn}' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
                return
            resolve_text_call(cast(SemanticAnalyzerCore, self), node)
            return
        if node.fn == "len" and self.bindings.resolve(node.fn) is None:
            info.resource_ownership = None
            info.resolved_call = None
            info.resolved_callable = None
            info.resolved_function = None
            if self.context.scopes.resolve(node.fn) is not None:
                self.context.diagnostics.add(
                    "name 'len' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
                return
            length_args = tuple(node.args)
            if (
                len(length_args) != 1
                or node.keywords
                or astx.get_template_args(node)
            ):
                self.context.diagnostics.add(
                    "len expects one positional value and no templates",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return
            query = astx.CollectionLength(length_args[0])
            query.loc = node.loc
            self.visit(query)
            info.collection_length = query
            self._set_type(node, self._expr_type(query))
            return
        if node.fn == "open":
            local = self.context.scopes.resolve(node.fn)
            if local is not None:
                self.context.diagnostics.add(
                    "name 'open' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
                return
            if self.bindings.resolve(node.fn) is None:
                resolve_file_open(cast(SemanticAnalyzerCore, self), node)
                return
        binding = self.bindings.resolve(node.fn)
        if (
            binding is not None
            and binding.kind in {"annotation_class", "annotation_contract"}
            and self.context.scopes.resolve(node.fn) is None
            and self.resolve_annotation_call(binding, node)
        ):
            return
        if binding is not None and binding.class_ is not None:
            if self.context.scopes.resolve(node.fn) is not None:
                self.context.diagnostics.add(
                    f"name '{node.fn}' does not resolve to a function",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
                )
                return
            self.resolve_class_construction(node, binding.class_)
            return
        concrete = None
        if binding is not None and binding.function is not None:
            if self.analyze_operation(node, binding.function):
                return
            if binding.function.prototype.template_contract is not None:
                concrete = self._resolve_template_call_target(
                    binding.function, [], node
                )
                if concrete is None:
                    return
            contextualize_null_arguments(node, concrete or binding.function)
        arg_types = self.analyze_function_arguments(
            node,
            concrete or (binding.function if binding is not None else None),
        )
        binding = self.bindings.resolve(node.fn)
        if binding is None:
            self.context.diagnostics.add(
                f"cannot resolve function '{node.fn}'",
                node=node,
                code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
            )
            return
        if binding.kind != "function" or binding.function is None:
            self.context.diagnostics.add(
                f"name '{node.fn}' does not resolve to a function",
                node=node,
                code=DiagnosticCodes.SEMANTIC_UNRESOLVED_NAME,
            )
            return
        function = binding.function
        failed_argument = any(
            isinstance(arg_type, FailedInferenceType) for arg_type in arg_types
        )
        if failed_argument and function.template_params:
            argument_slots(function, node, self.context.diagnostics)
            self._set_type(node, FailedInferenceType())
            return
        target_function = function
        validation_function = function
        if (
            function.template_params
            or astx.get_template_args(node) is not None
        ):
            resolved_specialization = (
                concrete
                or self._resolve_template_call_target(
                    function,
                    arg_types,
                    node,
                )
            )
            if resolved_specialization is None:
                self._set_type(node, None)
                return
            target_function = resolved_specialization
            validation_function = replace(
                resolved_specialization,
                name=function.name,
            )
        call_resolution = validate_call(
            self.context.diagnostics,
            function=validation_function,
            arg_types=arg_types,
            node=node,
        )
        if failed_argument:
            self._set_type(node, FailedInferenceType())
            return
        self._set_function(node, target_function)
        if validation_function is not target_function:
            call_resolution = replace(
                call_resolution,
                callee=self.factory.make_callable_resolution(target_function),
                signature=target_function.signature,
                result_type=target_function.signature.return_type,
            )
        self._set_call(node, call_resolution)
        self._set_type(node, call_resolution.result_type)
        self._resolve_call_resource_ownership(
            node,
            list(call_evaluations(node)),
            call_resolution.result_type,
        )
