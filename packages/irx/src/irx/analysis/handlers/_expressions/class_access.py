"""
title: Expression class-access visitors.
summary: Handle class construction, method calls, and field access using
  the shared class-resolution helpers.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, cast

import astx

from public import private

from irx.analysis.annotations import (
    AnnotationSite,
    AnnotationTree,
    resolve_annotation,
)
from irx.analysis.borrows import analyze_call_borrow_operand
from irx.analysis.builtin_file import (
    is_native_file_class,
    resolve_public_file_construction,
)
from irx.analysis.call_arguments import (
    analyze_numeric_arguments,
    call_evaluations,
    is_numeric_literal_argument,
)
from irx.analysis.class_lifecycle import (
    CONTEXT_ENTER_HOOK,
    CONTEXT_EXIT_HOOK,
    INITIALIZER_HOOK,
    class_ownership,
    constructor_arguments,
    field_resource,
    lifecycle_error,
    reject_hook_call,
)
from irx.analysis.collection_access import resolve_collection_access
from irx.analysis.collection_base import CollectionBaseAccess
from irx.analysis.file_io import (
    resolve_file_method,
    validate_file_method_arguments,
)
from irx.analysis.handlers._expressions.class_support import (
    ExpressionClassSupportVisitorMixin,
)
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.numeric_literals import default_numeric_literal_type
from irx.analysis.resolved_nodes import (
    ClassMemberKind,
    FailedInferenceType,
    MethodDispatchKind,
    OwnershipKind,
    OwnershipTransferKind,
    ResolvedBaseClassFieldAccess,
    ResolvedClassConstruction,
    ResolvedClassFieldAccess,
    ResolvedFieldAccess,
    ResolvedFileOperation,
    ResolvedMethodCall,
    ResolvedStaticClassFieldAccess,
    ResourceKind,
    ResourceOwnership,
    SemanticBinding,
    SemanticClass,
    SemanticClassMember,
    SemanticFunction,
)
from irx.analysis.sequences import resolve_materialization
from irx.analysis.sets import resolve_set_constructor
from irx.analysis.text import resolve_text_call, text_error
from irx.analysis.types import display_type_name, is_string_type, same_type
from irx.analysis.validation import validate_call
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.analyzer import SemanticAnalyzer


@typechecked
class ExpressionClassAccessVisitorMixin(ExpressionClassSupportVisitorMixin):
    """
    title: Expression class-access visitors.
    """

    @private
    def analyze_method_operands(
        self, node: astx.AST, *, allow_borrow: bool = True
    ) -> list[astx.DataType | None]:
        """
        title: Resolve explicit method operands before overload selection.
        parameters:
          node: Source call.
          allow_borrow: Whether the receiver uses Arx class dispatch.
        returns: Types in source operand order.
        """
        arg_types: list[astx.DataType | None] = []
        for arg in call_evaluations(node):
            if allow_borrow and isinstance(arg, astx.BorrowArgument):
                analyze_call_borrow_operand(
                    cast(SemanticAnalyzerCore, self), arg
                )
            elif not is_numeric_literal_argument(arg):
                self.visit(arg)
            arg_types.append(
                default_numeric_literal_type(arg)
                if isinstance(arg, (astx.LiteralInteger, astx.LiteralFloat))
                else self._expr_type(arg)
            )
        return arg_types

    def _abstract_method_call_is_invalid(
        self,
        node: astx.AST,
        member: SemanticClassMember,
        *,
        allow_indirect_dispatch: bool,
    ) -> bool:
        """
        title: Diagnose one invalid abstract method call.
        parameters:
          node: Syntax node to process.
          member: Member.
          allow_indirect_dispatch: Whether to use allow indirect dispatch.
        returns: 'Result of this operation: diagnose one invalid abstract
          method call.'
        """
        if not member.is_abstract:
            return False
        if (
            allow_indirect_dispatch
            and not member.is_static
            and member.dispatch_slot is not None
        ):
            return False
        self.context.diagnostics.add(
            (
                f"abstract method '{member.owner_name}.{member.name}' "
                "cannot be called directly"
            ),
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return True

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.ClassConstruct) -> None:
        """
        title: Visit ClassConstruct nodes.
        parameters:
          node: Syntax node to process.
        """
        self._semantic(node).resolved_class_construction = None
        if isinstance(node.specialization, astx.RuntimeSetType):
            self._semantic(node).literal_context = node.specialization
            resolve_set_constructor(cast(SemanticAnalyzerCore, self), node)
            return
        if isinstance(node.specialization, astx.ListType):
            resolve_materialization(
                cast(SemanticAnalyzerCore, self), node, binary=False
            )
            if self._expr_type(node) is not None and not same_type(
                self._expr_type(node), node.specialization
            ):
                self.context.diagnostics.add(
                    "list constructor element types must match", node=node
                )
            return
        if isinstance(node.specialization, astx.ClassType):
            resolver = self.context.annotations
            key = (
                node.specialization.module_key or "",
                node.specialization.name,
            )
            if resolver and key in resolver.origins:
                module = self.context.current_module_key
                assert module is not None
                target = resolver.lookup(
                    module, tuple(node.class_name.split("."))
                )
                if (
                    target != resolver.origins[key]
                    or self.context.scopes.resolve(node.class_name) is not None
                ):
                    self.context.diagnostics.add(
                        "specialization does not match constructor",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
                    return
            concrete = self._resolve_class_from_type(
                node.specialization,
                node=node,
                unknown_message="unknown class {name}",
            )
            if concrete is not None:
                self.resolve_class_construction(node, concrete)
            return
        if (
            self.context.annotations is not None
            and self.resolve_annotation_call(
                self.bindings.resolve(node.class_name), node
            )
        ):
            return
        class_ = self._resolve_named_class(node.class_name, node=node)
        if class_ is None:
            self._set_type(node, None)
            return
        self.resolve_class_construction(node, class_)

    def _method_arguments(
        self,
        node: astx.AST,
        function: SemanticFunction,
        visible_function: SemanticFunction,
    ) -> (
        tuple[SemanticFunction, SemanticFunction, list[astx.DataType | None]]
        | None
    ):
        """
        title: Contextualize value arguments against the visible expanded
          signature.
        parameters:
          node: Call whose arguments are being resolved.
          function: Declared callable before expansion.
          visible_function: Method signature without its receiver.
        returns: Lowered function, visible signature and source operand types.
        """
        if function.prototype.template_contract is not None:
            specialized = self._resolve_template_method_call_target(
                function, visible_function, [], node
            )
            if specialized is None:
                return None
            hidden = len(function.signature.parameters) - len(
                visible_function.signature.parameters
            )
            visible_function = replace(
                specialized,
                name=visible_function.name,
                signature=replace(
                    specialized.signature,
                    parameters=specialized.signature.parameters[hidden:],
                ),
            )
            function = specialized
        arg_types = analyze_numeric_arguments(
            node,
            visible_function,
            self.visit,
            self._expr_type,
            typed_visited=True,
        )
        if function.template_params:
            specialized_function = self._resolve_template_method_call_target(
                function,
                visible_function,
                arg_types,
                node,
            )
            if specialized_function is None:
                return None
            visible_function = self._specialize_signature(
                visible_function,
                self._specialization_bindings_map(specialized_function),
            )
            function = specialized_function
        return function, visible_function, arg_types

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
        if binding is not None and binding.builtin_class is not None:
            if binding.builtin_class.family == "set":
                resolve_set_constructor(cast(SemanticAnalyzerCore, self), node)
            else:
                resolve_materialization(
                    cast(SemanticAnalyzerCore, self), node, binary=False
                )
            return True
        if binding is None or binding.kind not in {
            "annotation_class",
            "annotation_contract",
        }:
            return False
        expected = self.context.annotation_constructors.get(id(node))
        args = astx.get_template_group(node)
        resolver = self.context.annotations
        if (
            binding.kind == "annotation_class"
            and args is not None
            and resolver is not None
        ):
            module = self.context.current_module_key
            assert module is not None
            key = binding.annotation_class_key
            assert key is not None
            name = key[1]
            source = astx.AnnotationApply(
                astx.AnnotationName((name,), loc=node.loc),
                args.arguments,
                labels=args.labels,
                label_locs=args.label_locs,
                loc=node.loc,
                end_loc=args.end_loc,
            )
            use = AnnotationTree(resolver, module).application(source)
            selected = (
                resolve_annotation(
                    use, self.context, site=AnnotationSite.LOCAL, target=key
                )
                if use is not None
                else None
            )
            if not isinstance(selected, astx.ClassType):
                self._set_type(node, FailedInferenceType())
                return True
            cast(SemanticAnalyzerCore, self).publish_annotation_classes()
            expected = binding.qualified_name, selected
        if (
            binding.kind == "annotation_class"
            and expected
            and expected[0] == binding.qualified_name
        ):
            concrete = self._resolve_class_from_type(
                expected[1], node=node, unknown_message="unknown class {name}"
            )
            if concrete:
                self.resolve_class_construction(node, concrete)
        else:
            message = (
                "class construction requires a matching annotated destination"
                if binding.kind == "annotation_class"
                else "an annotation contract cannot be used as a value"
            )
            self.context.diagnostics.add(message, node=node)
            self._set_type(node, FailedInferenceType())
        return True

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
        resolver = self.context.annotations
        if astx.get_template_args(node) is not None and (
            resolver is None
            or (class_.module_key, class_.name) not in resolver.origins
        ):
            self.context.diagnostics.add(
                "ordinary class does not accept static arguments", node=node
            )
            return
        resolve_definition = getattr(self, "_resolve_class_definition", None)
        if callable(resolve_definition) and not class_.is_resolved:
            class_ = resolve_definition(class_)
        if class_.is_abstract:
            abstract_method_names = ", ".join(
                f"{member.owner_name}.{member.name}"
                for member in class_.abstract_methods
            )
            suffix = (
                f"; abstract methods: {abstract_method_names}"
                if abstract_method_names
                else ""
            )
            self.context.diagnostics.add(
                f"abstract class '{class_.name}' cannot be constructed"
                f"{suffix}",
                node=node,
                code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            )
            self._set_type(node, None)
            return
        if class_.layout is None or class_.initialization is None:
            raise TypeError(
                "class construction requires resolved layout metadata"
            )
        if is_native_file_class(cast(SemanticAnalyzerCore, self), class_):
            resolve_public_file_construction(
                cast(SemanticAnalyzerCore, self), node, class_
            )
            return
        canonical = self.context.get_class(class_.module_key, class_.name)
        if canonical is not None:
            class_ = canonical
        if class_.exception_type is not None:
            from irx.analysis.exception_types import (  # noqa: PLC0415
                resolve_exception_construction,
            )

            resolve_exception_construction(
                cast(SemanticAnalyzerCore, self), node, class_
            )
            return
        assert class_.initialization is not None
        resolved_type = astx.ClassType(
            class_.name,
            resolved_name=class_.name,
            module_key=class_.module_key,
            qualified_name=class_.qualified_name,
            ancestor_qualified_names=tuple(
                ancestor.qualified_name for ancestor in class_.mro[1:]
            ),
        )
        self._set_class(resolved_type, class_)
        self._set_class(node, class_)
        initializer = class_.declared_member_table.get(INITIALIZER_HOOK.name)
        if (
            initializer is not None
            and initializer.lowered_function is not None
            and not self._member_is_accessible(initializer)
        ):
            self.context.diagnostics.add(
                "constructor is not accessible from this context",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        evaluations, indices, types = constructor_arguments(
            cast(SemanticAnalyzerCore, self), node, class_
        )
        self._set_class_construction(
            node,
            ResolvedClassConstruction(
                class_=class_,
                initialization=class_.initialization,
                evaluations=evaluations,
                argument_indices=indices,
                argument_types=types,
            ),
        )
        self._set_type(node, resolved_type)
        self._set_resource_ownership(
            node, class_ownership(OwnershipKind.OWNED)
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.MethodCall) -> None:
        """
        title: Visit MethodCall nodes.
        parameters:
          node: Syntax node to process.
        """
        self.visit(node.receiver)
        self.resolve_receiver_method(node)

    def resolve_receiver_method(self, node: astx.MethodCall) -> None:
        """
        title: Resolve an access after its receiver has been checked.
        parameters:
          node: Method call with an analyzed receiver.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        info = self._semantic(node)
        info.normalized_collection = None
        if info.resolved_file_operation is not None:
            info.resource_ownership = None
        info.resolved_file_operation = None
        info.resolved_text_operation = None
        info.resolved_class_construction = None
        self._semantic(node).resource_ownership = None
        receiver_type = self._expr_type(node.receiver)
        if isinstance(receiver_type, FailedInferenceType):
            for arg in call_evaluations(node):
                self.visit(arg)
            self._set_type(node, receiver_type)
            return
        module = self._module_namespace(node.receiver)
        if module is not None:
            self._resolve_module_namespace_call(node, module, [])
            return
        if resolve_collection_access(cast(SemanticAnalyzerCore, self), node):
            return
        if self._semantic(node.receiver).lifecycle_self:
            lifecycle_error(
                cast(SemanticAnalyzerCore, self),
                node.receiver,
                "lifecycle self cannot escape or receive method calls",
            )
            self._set_type(node, FailedInferenceType())
            return
        receiver_type = self._expr_type(node.receiver)
        if is_string_type(receiver_type):
            resolve_text_call(cast(SemanticAnalyzerCore, self), node)
            return
        if node.method_name in {
            "split",
            "strip",
            "codepoints",
        } and not isinstance(receiver_type, astx.ClassType):
            text_error(
                cast(SemanticAnalyzerCore, self),
                node,
                f"{node.method_name} requires a text receiver",
            )
            return

        if not self._require_value_expression(
            node.receiver,
            context="Method call receiver",
        ):
            self._set_type(node, None)
            return
        receiver_type = self._expr_type(node.receiver)
        if isinstance(receiver_type, astx.FileType):
            self.analyze_method_operands(node, allow_borrow=False)
            for arg in call_evaluations(node):
                if is_numeric_literal_argument(arg):
                    self.visit(arg)
            resolve_file_method(cast(SemanticAnalyzerCore, self), node)
            return
        class_ = self._resolve_class_from_type(
            receiver_type,
            node=node,
            unknown_message="method call requires a class value",
        )
        if class_ is None:
            if not isinstance(receiver_type, astx.ClassType):
                self.context.diagnostics.add(
                    "method call requires a class value, got "
                    f"{display_type_name(receiver_type)}",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
                )
            self._set_type(node, None)
            return
        if reject_hook_call(
            cast(SemanticAnalyzerCore, self), node, node.method_name
        ):
            return
        member = class_.member_table.get(node.method_name)
        if (
            member is not None
            and member.kind is ClassMemberKind.ATTRIBUTE
            and isinstance(member.type_, (astx.ClassType, astx.CallableType))
        ):
            field = astx.FieldAccess(node.receiver, node.method_name)
            field.loc = node.loc
            self.resolve_receiver_field(field)
            if self._expr_type(field) is None or isinstance(
                self._expr_type(field), FailedInferenceType
            ):
                self._set_type(node, FailedInferenceType())
                return
            call = astx.FunctionCall(
                node.method_name,
                list(node.args),
                keywords=node.keywords,
                loc=node.loc,
            )
            call.callee = field
            if (arguments := astx.get_template_args(node)) is not None:
                astx.set_template_args(call, arguments)
            field_type = self._expr_type(field)
            if isinstance(field_type, astx.CallableType):
                self.resolve_indirect_call(call, field_type)
            else:
                self.resolve_instance_call(call, field)
            info = self._semantic(call)
            self._set_type(node, info.resolved_type)
            self._set_call(node, info.resolved_call)
            self._semantic(node).resource_ownership = info.resource_ownership
            self._semantic(node).field_invocation = call
            return
        self.bind_instance_method(
            node, class_, receiver_type, self.analyze_method_operands(node)
        )

    @private
    def resolve_instance_call(
        self, node: astx.FunctionCall, receiver: astx.DataType
    ) -> None:
        """
        title: Resolve invocation of an analyzed class value.
        parameters:
          node: Call through an instance.
          receiver: Analyzed expression supplying the receiver.
        """
        if self._semantic(receiver).lifecycle_self:
            lifecycle_error(
                cast(SemanticAnalyzerCore, self),
                receiver,
                "lifecycle self cannot escape or receive method calls",
            )
            self._set_type(node, FailedInferenceType())
            return
        receiver_type = self._expr_type(receiver)
        class_ = self._resolve_class_from_type(
            receiver_type,
            node=node,
            unknown_message="call requires a class value",
        )
        if class_ is None:
            self._set_type(node, FailedInferenceType())
            return
        self.bind_instance_method(
            node,
            class_,
            receiver_type,
            self.analyze_method_operands(node),
            receiver=receiver,
        )

    @private
    def bind_instance_method(
        self,
        node: astx.MethodCall | astx.FunctionCall,
        class_: SemanticClass,
        receiver_type: astx.DataType | None,
        arg_types: list[astx.DataType | None],
        *,
        receiver: astx.DataType | None = None,
    ) -> None:
        """
        title: Resolve an instance invocation after its operands are analyzed.
        parameters:
          node: Instance method call.
          class_: Resolved class of the receiver.
          receiver_type: Analyzed receiver type.
          arg_types: Types of the explicit arguments in source order.
          receiver: Analyzed callee for the implicit call protocol.
        """
        method_name = (
            node.method_name
            if isinstance(node, astx.MethodCall)
            else "__call__"
        )
        resolved_overload = self._resolve_method_overload(
            class_,
            method_name,
            arg_types,
            is_static=False,
            node=node,
        )
        if resolved_overload is None:
            self._set_type(node, None)
            return
        member, candidates = resolved_overload
        if self._abstract_method_call_is_invalid(
            node,
            member,
            allow_indirect_dispatch=True,
        ):
            self._set_type(node, None)
            return
        function = member.lowered_function
        if function is None:
            raise TypeError("instance method must have a lowered function")
        visible_function = self._visible_method_function(class_, member)
        prepared = self._method_arguments(node, function, visible_function)
        if prepared is None:
            self._set_type(node, None)
            return
        function, visible_function, arg_types = prepared
        call_resolution = validate_call(
            self.context.diagnostics,
            function=visible_function,
            arg_types=arg_types,
            node=node,
            binding_function=function,
            receiver=receiver,
        )
        native_file_primitive = (
            isinstance(node, astx.MethodCall)
            and is_native_file_class(cast(SemanticAnalyzerCore, self), class_)
            and method_name
            not in {
                CONTEXT_ENTER_HOOK.name,
                CONTEXT_EXIT_HOOK.name,
            }
        )
        if (
            isinstance(node, astx.MethodCall)
            and native_file_primitive
            and not validate_file_method_arguments(
                cast(SemanticAnalyzerCore, self), node, public=True
            )
        ):
            return
        dispatch_kind = MethodDispatchKind.DIRECT
        if member.dispatch_slot is not None:
            dispatch_kind = MethodDispatchKind.INDIRECT
        self._set_call(node, call_resolution)
        self._set_method_call(
            node,
            ResolvedMethodCall(
                class_=class_,
                member=member,
                function=function,
                overload_key=(member.signature_key or member.qualified_name),
                dispatch_kind=dispatch_kind,
                call=call_resolution,
                candidates=candidates,
                receiver_type=receiver_type,
                receiver_class=class_,
                slot_index=member.dispatch_slot,
                receiver=receiver,
            ),
        )
        self._set_type(node, call_resolution.result_type)
        self._resolve_call_resource_ownership(
            node,
            list(call_evaluations(node)),
            call_resolution.result_type,
        )
        if native_file_primitive:
            if class_.layout is None:
                raise TypeError(
                    "native File method requires a resolved layout"
                )
            self._semantic(
                node
            ).resolved_file_operation = ResolvedFileOperation(
                method_name, class_.layout.instance_fields[0]
            )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.BaseMethodCall) -> None:
        """
        title: Visit BaseMethodCall nodes.
        parameters:
          node: Syntax node to process.
        """
        if reject_hook_call(
            cast(SemanticAnalyzerCore, self), node, node.method_name
        ):
            return
        self._semantic(node).resource_ownership = None
        self.visit(node.receiver)
        arg_types = self.analyze_method_operands(node)
        if not self._require_value_expression(
            node.receiver,
            context="Base method call receiver",
        ):
            self._set_type(node, None)
            return
        receiver_type = self._expr_type(node.receiver)
        resolved_classes = self._resolve_base_access_classes(
            receiver_type,
            node.base_class_name,
            node=node,
            context="base method call",
        )
        if resolved_classes is None:
            self._set_type(node, None)
            return
        receiver_class, base_class = resolved_classes
        resolved_overload = self._resolve_method_overload(
            base_class,
            node.method_name,
            arg_types,
            is_static=False,
            node=node,
        )
        if resolved_overload is None:
            self._set_type(node, None)
            return
        member, candidates = resolved_overload
        if self._abstract_method_call_is_invalid(
            node,
            member,
            allow_indirect_dispatch=False,
        ):
            self._set_type(node, None)
            return
        function = member.lowered_function
        if function is None:
            raise TypeError("base method must have a lowered function")
        visible_function = self._visible_method_function(base_class, member)
        prepared = self._method_arguments(node, function, visible_function)
        if prepared is None:
            self._set_type(node, None)
            return
        function, visible_function, arg_types = prepared
        call_resolution = validate_call(
            self.context.diagnostics,
            function=visible_function,
            arg_types=arg_types,
            node=node,
            binding_function=function,
        )
        self._set_call(node, call_resolution)
        self._set_method_call(
            node,
            ResolvedMethodCall(
                class_=base_class,
                member=member,
                function=function,
                overload_key=(member.signature_key or member.qualified_name),
                dispatch_kind=MethodDispatchKind.DIRECT,
                call=call_resolution,
                candidates=candidates,
                receiver_type=receiver_type,
                receiver_class=receiver_class,
            ),
        )
        self._set_type(node, call_resolution.result_type)
        self._resolve_call_resource_ownership(
            node,
            list(call_evaluations(node)),
            call_resolution.result_type,
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.StaticMethodCall) -> None:
        """
        title: Visit StaticMethodCall nodes.
        parameters:
          node: Syntax node to process.
        """
        if reject_hook_call(
            cast(SemanticAnalyzerCore, self), node, node.method_name
        ):
            return
        arg_types = self.analyze_method_operands(node)
        class_ = self._resolve_named_class(node.class_name, node=node)
        if class_ is None:
            self._set_type(node, None)
            return
        resolved_overload = self._resolve_method_overload(
            class_,
            node.method_name,
            arg_types,
            is_static=True,
            node=node,
        )
        if resolved_overload is None:
            self._set_type(node, None)
            return
        member, candidates = resolved_overload
        if self._abstract_method_call_is_invalid(
            node,
            member,
            allow_indirect_dispatch=False,
        ):
            self._set_type(node, None)
            return
        function = member.lowered_function
        if function is None:
            raise TypeError("static method must have a lowered function")
        visible_function = self._visible_method_function(class_, member)
        prepared = self._method_arguments(node, function, visible_function)
        if prepared is None:
            self._set_type(node, None)
            return
        function, visible_function, arg_types = prepared
        call_resolution = validate_call(
            self.context.diagnostics,
            function=visible_function,
            arg_types=arg_types,
            node=node,
            binding_function=function,
        )
        self._set_call(node, call_resolution)
        self._set_method_call(
            node,
            ResolvedMethodCall(
                class_=class_,
                member=member,
                function=function,
                overload_key=(member.signature_key or member.qualified_name),
                dispatch_kind=MethodDispatchKind.DIRECT,
                call=call_resolution,
                candidates=candidates,
            ),
        )
        self._set_type(node, call_resolution.result_type)
        self._resolve_call_resource_ownership(
            node,
            list(call_evaluations(node)),
            call_resolution.result_type,
        )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.BaseFieldAccess) -> None:
        """
        title: Visit BaseFieldAccess nodes.
        parameters:
          node: Syntax node to process.
        """
        self._semantic(node).resource_ownership = None
        self.visit(node.receiver)
        receiver_type = self._expr_type(node.receiver)
        if isinstance(receiver_type, FailedInferenceType):
            self._set_type(node, receiver_type)
            return
        if not self._require_value_expression(
            node.receiver,
            context="Base field access",
        ):
            self._set_type(node, None)
            return
        resolved_classes = self._resolve_base_access_classes(
            receiver_type,
            node.base_class_name,
            node=node,
            context="base field access",
        )
        if resolved_classes is None:
            self._set_type(node, None)
            return
        receiver_class, base_class = resolved_classes
        member = self._resolve_class_attribute_member(
            base_class,
            node.field_name,
            node=node,
        )
        if member is None:
            self._set_type(node, None)
            return
        if member.is_static:
            self.context.diagnostics.add(
                (
                    f"static attribute '{base_class.name}.{node.field_name}' "
                    "must be accessed through the class"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        if not self._member_is_accessible(member):
            self.context.diagnostics.add(
                (
                    "class attribute "
                    f"'{self._member_display_name(member)}' "
                    "is not accessible from this context"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        if isinstance(member.type_, FailedInferenceType):
            self._set_type(node, member.type_)
            return
        field = self._resolve_class_field_slot(
            receiver_class,
            member,
        )
        self._set_class(node, base_class)
        self._set_base_class_field_access(
            node,
            ResolvedBaseClassFieldAccess(
                receiver_class=receiver_class,
                base_class=base_class,
                member=member,
                field=field,
            ),
        )
        self._set_type(node, member.type_)
        self.resolve_field_ownership(node, member.type_)

    def resolve_field_ownership(
        self,
        node: astx.FieldAccess | astx.BaseFieldAccess,
        type_: astx.DataType | None,
    ) -> None:
        """
        title: Select an owned scalar or a receiver-scoped field projection.
        parameters:
          node: Resolved field read.
          type_: Declared field type.
        """
        kind = field_resource(type_)
        if (
            kind is ResourceKind.LIST
            and self.context.list_field_operand is not node
        ):
            self.context.diagnostics.add(
                "list field storage cannot escape its receiver; "
                "use an index, len, or copy",
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        if kind is not None:
            self._set_resource_ownership(
                node,
                ResourceOwnership(
                    kind,
                    (
                        OwnershipKind.OWNED
                        if kind is ResourceKind.STRING
                        else OwnershipKind.BORROWED
                    ),
                    transfer_kind=(
                        OwnershipTransferKind.NONE
                        if kind is ResourceKind.STRING
                        else OwnershipTransferKind.BORROW
                    ),
                ),
            )

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.StaticFieldAccess) -> None:
        """
        title: Visit StaticFieldAccess nodes.
        parameters:
          node: Syntax node to process.
        """
        class_ = self._resolve_named_class(node.class_name, node=node)
        if class_ is None:
            self._set_type(node, None)
            return
        member = self._resolve_class_attribute_member(
            class_,
            node.field_name,
            node=node,
        )
        if member is None:
            self._set_type(node, None)
            return
        if not member.is_static:
            self.context.diagnostics.add(
                (
                    f"instance attribute '{class_.name}.{node.field_name}' "
                    "requires a receiver"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        if not self._member_is_accessible(member):
            self.context.diagnostics.add(
                (
                    "class attribute "
                    f"'{self._member_display_name(member)}' "
                    "is not accessible from this context"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        if isinstance(member.type_, FailedInferenceType):
            self._set_type(node, member.type_)
            return
        storage = self._resolve_static_class_storage(
            class_,
            member,
            node.field_name,
        )
        self._set_class(node, class_)
        self._set_static_class_field_access(
            node,
            ResolvedStaticClassFieldAccess(class_, member, storage),
        )
        self._set_type(node, member.type_)

    @SemanticAnalyzerCore.visit.dispatch
    def visit(self, node: astx.FieldAccess) -> None:
        """
        title: Visit FieldAccess nodes.
        parameters:
          node: Syntax node to process.
        """
        if isinstance(node, CollectionBaseAccess):
            return
        self.visit(node.value)
        self.resolve_receiver_field(node)

    def resolve_receiver_field(self, node: astx.FieldAccess) -> None:
        """
        title: Resolve an access after its receiver has been checked.
        parameters:
          node: Field access with an analyzed receiver.
        """
        if TYPE_CHECKING:
            assert isinstance(self, SemanticAnalyzer)
        self._semantic(node).normalized_collection = None
        self._semantic(node).resource_ownership = None
        base_type = self._expr_type(node.value)
        self._semantic(node).metadata_query = None
        if (
            isinstance(base_type, astx.TypeDescriptorType)
            and node.field_name == "nullable"
        ):
            self._semantic(node).metadata_query = "nullable"
            self._set_type(node, astx.Boolean())
            return
        if isinstance(base_type, FailedInferenceType):
            self._set_type(node, base_type)
            return
        if not self._require_value_expression(
            node.value,
            context="Field access",
        ):
            self._set_type(node, None)
            return
        module = self._module_namespace(node.value)
        if module is not None:
            namespace_name = self._module_namespace_name(node.value, module)
            binding = self._resolve_module_member_binding(
                module,
                node.field_name,
                node=node,
                namespace_name=namespace_name,
            )
            if binding is None:
                self._set_type(node, None)
                return
            if binding.kind in {"annotation_contract", "annotation_class"}:
                self.context.diagnostics.add(
                    "an annotation declaration cannot be used as a value",
                    node=node,
                )
                self._set_type(node, FailedInferenceType())
                return
            self._set_module_member_resolution(
                node,
                module=module,
                member_name=node.field_name,
                binding=binding,
            )
            return
        if resolve_collection_access(cast(SemanticAnalyzerCore, self), node):
            return
        struct = self._resolve_struct_from_type(
            base_type,
            node=node,
            unknown_message="field access requires a struct or class value",
        )
        if struct is not None:
            field_index = struct.field_indices.get(node.field_name)
            if field_index is None or field_index >= len(struct.fields):
                self.context.diagnostics.add(
                    f"struct '{struct.name}' has no field '{node.field_name}'",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
                )
                self._set_type(node, None)
                return
            field = struct.fields[field_index]
            self._set_struct(node, struct)
            self._set_field_access(node, ResolvedFieldAccess(struct, field))
            self._set_type(node, field.type_)
            return

        class_ = self._resolve_class_from_type(
            base_type,
            node=node,
            unknown_message="field access requires a struct or class value",
        )
        if class_ is None:
            if not isinstance(base_type, astx.StructType | astx.ClassType):
                self.context.diagnostics.add(
                    "field access requires a struct or class value, got "
                    f"{display_type_name(base_type)}",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
                )
            self._set_type(node, None)
            return

        member = self._resolve_class_attribute_member(
            class_,
            node.field_name,
            node=node,
        )
        if member is None:
            self._set_type(node, None)
            return
        if member.is_static:
            self.context.diagnostics.add(
                (
                    f"static attribute '{class_.name}.{node.field_name}' "
                    "must be accessed through the class"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        if not self._member_is_accessible(member):
            self.context.diagnostics.add(
                (
                    "class attribute "
                    f"'{self._member_display_name(member)}' "
                    "is not accessible from this context"
                ),
                node=node,
                code=DiagnosticCodes.SEMANTIC_INVALID_FIELD_ACCESS,
            )
            self._set_type(node, None)
            return
        if isinstance(member.type_, FailedInferenceType):
            self._set_type(node, member.type_)
            return
        layout_field = self._resolve_class_field_slot(
            class_,
            member,
            visible_name=node.field_name,
        )
        self._set_class(node, class_)
        self._set_class_field_access(
            node,
            ResolvedClassFieldAccess(class_, member, layout_field),
        )
        self._set_type(node, member.type_)
        self.resolve_field_ownership(node, member.type_)
