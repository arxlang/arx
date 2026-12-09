"""
title: Template-specialization resolution helpers.
summary: Resolve template arguments and map function or method calls onto
  concrete specializations.
"""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import astx

from irx.analysis.annotations import (
    AnnotationTree,
    match_slots,
    parameter_leaves,
)
from irx.analysis.call_arguments import (
    argument_slots,
    call_evaluations,
    literal_bound_contexts,
)
from irx.analysis.handlers._templates.build import (
    TemplateBuildVisitorMixin,
)
from irx.analysis.handlers._templates.state import (
    _SPECIALIZATION_ANALYZED_ATTR,
)
from irx.analysis.handlers._templates.support import type_argument_name
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.parameter_capture import (
    CapturedPack,
    bind_capture,
    default_adapter_definitions,
)
from irx.analysis.resolved_nodes import SemanticFunction, SemanticInfo
from irx.analysis.type_bounds import check_type_bound
from irx.analysis.types import (
    clone_type,
    contains_template_variables,
    display_type_name,
    same_type,
    sequence_element_type,
)
from irx.diagnostics import (
    DiagnosticCodes,
    DiagnosticRelatedInformation,
    source_location_from_loc,
)
from irx.typecheck import typechecked


@typechecked
class TemplateResolutionVisitorMixin(TemplateBuildVisitorMixin):
    """
    title: Template-specialization argument and call-target resolution helpers
    """

    def _collect_inferred_template_bindings(
        self,
        expected_type: astx.DataType,
        actual_type: astx.DataType | None,
        inferred: dict[str, astx.DataType],
        *,
        function: SemanticFunction,
        node: astx.AST,
        diagnose: bool = True,
    ) -> bool:
        """
        title: Collect inferred template arguments from one parameter pair.
        parameters:
          expected_type: Expected semantic or storage type.
          actual_type: Type of actual.
          inferred: Inferred.
          function: Function to process.
          node: Syntax node to process.
          diagnose: Whether to use diagnose.
        returns: Collected inferred template arguments from one parameter pair.
        """
        resolver = self.context.annotations
        if (
            isinstance(expected_type, astx.AnnotationApply)
            and isinstance(actual_type, astx.ClassType)
            and resolver is not None
        ):
            target = resolver.lookup(
                function.module_key, expected_type.target.parts
            )
            key = (
                actual_type.module_key or function.module_key,
                actual_type.name,
            )
            if resolver.origins.get(key) != target:
                cls = self.context.get_class(*key)
                for ancestor in cls.mro if cls else ():
                    candidate = ancestor.module_key, ancestor.name
                    if resolver.origins.get(candidate) == target:
                        key = candidate
                        break
            actual = resolver.applications.get(key)
            if (
                actual is not None
                and resolver.origins[key] == target
                and len(expected_type.arguments) == len(actual.arguments)
            ):
                return all(
                    self._collect_inferred_template_bindings(
                        expected,
                        value,
                        inferred,
                        function=function,
                        node=node,
                        diagnose=diagnose,
                    )
                    for expected, (_, value) in zip(
                        expected_type.arguments, actual.arguments, strict=True
                    )
                )
        if isinstance(expected_type, astx.TemplateTypeVar):
            if actual_type is None:
                if diagnose:
                    self.context.diagnostics.add(
                        "Cannot infer template argument "
                        f"'{expected_type.name}' "
                        f"for call to '{function.name}'",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
                return False
            previous = inferred.get(expected_type.name)
            if previous is None:
                inferred[expected_type.name] = actual_type
                return True
            if same_type(previous, actual_type):
                return True
            if diagnose:
                self.context.diagnostics.add(
                    "Conflicting inferences for template argument "
                    f"'{expected_type.name}' in call to '{function.name}'",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            return False
        if isinstance(expected_type, astx.CallableType) and isinstance(
            actual_type, astx.CallableType
        ):
            expected = expected_type.parameter_types or ()
            actual = actual_type.parameter_types or ()
            if expected_type.parameter_types is not None and len(
                expected
            ) != len(actual):
                return False
            return all(
                self._collect_inferred_template_bindings(
                    e,
                    a,
                    inferred,
                    function=function,
                    node=node,
                    diagnose=diagnose,
                )
                for e, a in [
                    *zip(expected, actual),
                    (expected_type.return_type, actual_type.return_type),
                ]
            )
        if (
            isinstance(expected_type, (astx.ListType, astx.TupleType))
            and isinstance(actual_type, (astx.ListType, astx.TupleType))
            and type(expected_type) is type(actual_type)
        ):
            if len(expected_type.element_types) != len(
                actual_type.element_types
            ):
                return False
            return all(
                self._collect_inferred_template_bindings(
                    cast(astx.DataType, expected),
                    cast(astx.DataType, actual),
                    inferred,
                    function=function,
                    node=node,
                    diagnose=diagnose,
                )
                for expected, actual in zip(
                    expected_type.element_types, actual_type.element_types
                )
            )
        if isinstance(expected_type, astx.SequenceType):
            return self._collect_inferred_template_bindings(
                expected_type.element_type,
                sequence_element_type(actual_type),
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        if isinstance(expected_type, astx.RangeType) and isinstance(
            actual_type, astx.RangeType
        ):
            return self._collect_inferred_template_bindings(
                expected_type.element_type,
                actual_type.element_type,
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        if isinstance(expected_type, astx.NullableType) and isinstance(
            actual_type, astx.NullableType
        ):
            return self._collect_inferred_template_bindings(
                expected_type.value_type,
                actual_type.value_type,
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        if isinstance(expected_type, astx.SeriesType) and isinstance(
            actual_type, astx.SeriesType
        ):
            if (
                expected_type.element_type is None
                or actual_type.element_type is None
            ):
                return True
            return self._collect_inferred_template_bindings(
                expected_type.element_type,
                actual_type.element_type,
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        if isinstance(expected_type, astx.PointerType) and isinstance(
            actual_type,
            astx.PointerType,
        ):
            if (
                expected_type.pointee_type is None
                or actual_type.pointee_type is None
            ):
                return True
            return self._collect_inferred_template_bindings(
                expected_type.pointee_type,
                actual_type.pointee_type,
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        if isinstance(expected_type, astx.BufferViewType) and isinstance(
            actual_type,
            astx.BufferViewType,
        ):
            if (
                expected_type.element_type is None
                or actual_type.element_type is None
            ):
                return True
            return self._collect_inferred_template_bindings(
                expected_type.element_type,
                actual_type.element_type,
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        if isinstance(expected_type, astx.TensorType) and isinstance(
            actual_type,
            astx.TensorType,
        ):
            if (
                expected_type.element_type is None
                or actual_type.element_type is None
            ):
                return True
            return self._collect_inferred_template_bindings(
                expected_type.element_type,
                actual_type.element_type,
                inferred,
                function=function,
                node=node,
                diagnose=diagnose,
            )
        return True

    def _resolve_template_arguments(
        self,
        function: SemanticFunction,
        arg_types: list[astx.DataType | None],
        node: astx.AST,
        *,
        diagnose: bool = True,
    ) -> tuple[astx.DataType, ...] | None:
        """
        title: Resolve explicit or inferred template arguments for one call.
        parameters:
          function: Function to process.
          arg_types: Types of arg.
          node: Syntax node to process.
          diagnose: Whether to use diagnose.
        returns: Resolved explicit or inferred template arguments for one call.
        """
        group = astx.get_template_group(node)
        contract = function.prototype.template_contract
        if contract is not None:
            if group is None and any(
                isinstance(p.type_, astx.CallableType)
                and p.type_.parameter_packs
                for p in function.prototype.args.nodes
            ):
                return self.infer_callable_parameters(
                    function, node, diagnose=diagnose
                )
            if group is None:
                if diagnose:
                    self.context.diagnostics.add(
                        f"'{function.name}' requires explicit "
                        "template pack arguments",
                        node=node,
                    )
                return None
            resolver = self.context.annotations
            assert resolver is not None
            tree = AnnotationTree(
                resolver,
                self.context.current_module_key or function.module_key,
            )
            use = tree.expand_static(group)
            bindings: list[tuple[str | None, astx.DataType]] = []
            bag = self.context.diagnostics
            checkpoint = bag.checkpoint()
            matched = match_slots(
                contract,
                contract.alternatives[0].slots,
                use,
                bindings,
                self.context,
            )
            if not diagnose:
                del bag.diagnostics[checkpoint:]
            if not matched:
                return None
            return tuple(value for _, value in bindings)
        if group is not None and any(
            label is not None for label in group.labels
        ):
            if diagnose:
                self.context.diagnostics.add(
                    "unexpected named template argument", node=group
                )
            return None
        if (
            group is not None
            and not group.arguments
            and not function.template_params
        ):
            if diagnose:
                self.context.diagnostics.add(
                    f"'{function.name}' is not a template", node=group
                )
            return None
        explicit_args = astx.get_template_args(node)
        params = function.template_params
        if explicit_args is not None:
            if len(explicit_args) != len(params):
                if diagnose:
                    self.context.diagnostics.add(
                        f"Call to '{function.name}' supplies "
                        f"{len(explicit_args)} template arguments but expects "
                        f"{len(params)}",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_CALL_ARITY,
                    )
                return None
            concrete_args = tuple(clone_type(arg) for arg in explicit_args)
        else:
            inferred: dict[str, astx.DataType] = {}
            slots = argument_slots(
                function, node, self.context.diagnostics if diagnose else None
            )
            if slots is None:
                return None
            for slot, arg_type in zip(slots, arg_types):
                if slot >= len(function.signature.parameters):
                    continue
                parameter = function.signature.parameters[slot]
                if not self._collect_inferred_template_bindings(
                    parameter.type_,
                    arg_type,
                    inferred,
                    function=function,
                    node=node,
                    diagnose=diagnose,
                ):
                    return None
            missing = [
                param.name for param in params if param.name not in inferred
            ]
            if missing:
                if diagnose:
                    missing_text = ", ".join(missing)
                    self.context.diagnostics.add(
                        f"Cannot infer template argument(s) {missing_text} "
                        f"for call to '{function.name}'",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
                return None
            concrete_args = tuple(
                clone_type(inferred[param.name]) for param in params
            )

        analyzer = cast(SemanticAnalyzerCore, self)
        for index, (param, argument) in enumerate(zip(params, concrete_args)):
            site = explicit_args[index] if explicit_args is not None else node
            if isinstance(
                argument,
                (
                    astx.Literal,
                    astx.AnnotationGroup,
                    astx.AnnotationEllipsis,
                    astx.UniversalTypeBound,
                    astx.IterationConstraint,
                    astx.InferredType,
                ),
            ) or contains_template_variables(argument):
                if diagnose:
                    self.context.diagnostics.add(
                        f"parameter '{param.name}' requires a concrete "
                        "type argument",
                        node=site,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
                return None
            if explicit_args is not None:
                analyzer._resolve_declared_type(
                    argument, node=site, storage_required=False
                )
            if check_type_bound(param.bound, argument, analyzer):
                continue
            if diagnose:
                slots = argument_slots(function, node)
                ambiguous = explicit_args is None and any(
                    isinstance(
                        expected := function.signature.parameters[slot].type_,
                        astx.TemplateTypeVar,
                    )
                    and expected.name == param.name
                    and len(literal_bound_contexts(value, param.bound)) > 1
                    for slot, value in zip(slots or (), call_evaluations(node))
                    if slot < len(function.signature.parameters)
                )
                if ambiguous:
                    self.context.diagnostics.add(
                        "Ambiguous numeric literal inference for template "
                        f"parameter '{param.name}' in call to "
                        f"'{function.name}'; "
                        "use an explicit specialization",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                    )
                    return None
                self.context.diagnostics.add(
                    f"Template argument '{display_type_name(argument)}' does "
                    f"not satisfy bound '{display_type_name(param.bound)}' "
                    f"for parameter '{param.name}' in '{function.name}'",
                    node=site,
                    related=(
                        DiagnosticRelatedInformation(
                            message=f"bound for '{param.name}' declared here",
                            module_key=function.module_key,
                            source=source_location_from_loc(
                                param.bound_loc or param.loc
                            ),
                        ),
                    ),
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
            return None
        return concrete_args

    def infer_callable_parameters(
        self, function: SemanticFunction, node: astx.AST, *, diagnose: bool
    ) -> tuple[astx.DataType, ...] | None:
        """
        title: Infer complete signatures before binding forwarding operands.
        parameters:
          function: Template accepting a grouped callable signature.
          node: Call site supplying its concrete callable.
          diagnose: Report failures for a selected overload.
        returns: Concrete bindings in declaration order.
        """
        diagnostics = self.context.diagnostics if diagnose else None
        operands = tuple(getattr(node, "args", ()))
        keywords = {k.name: k.value for k in getattr(node, "keywords", ())}
        analyzer = cast(SemanticAnalyzerCore, self)
        inferred: dict[str, astx.DataType] = {}
        for index, parameter in enumerate(function.prototype.args.nodes):
            if parameter.pack:
                break
            operand = (
                operands[index]
                if index < len(operands)
                else keywords.get(parameter.name)
            )
            if operand is None:
                continue
            analyzer.visit(operand)
            actual = analyzer._expr_type(operand)
            expected = parameter.type_
            if (
                isinstance(expected, astx.CallableType)
                and expected.parameter_packs
            ):
                if not isinstance(actual, astx.CallableType):
                    if diagnostics is not None:
                        diagnostics.add(
                            "capture requires a function or callable "
                            "with a known signature",
                            node=operand,
                        )
                    return None
                info = getattr(actual, "semantic", None)
                origin = (
                    info.resolved_function
                    if isinstance(info, SemanticInfo)
                    else None
                )
                pair = expected.parameter_packs
                bound = bind_capture(
                    function, node, pair, actual, origin, diagnostics
                )
                if bound is None:
                    return None
                for name, named in zip(pair, (False, True), strict=True):
                    projection = bound.projection(named)
                    previous = inferred.get(name)
                    if previous is not None and type_argument_name(
                        previous
                    ) != type_argument_name(projection):
                        if diagnostics is not None:
                            diagnostics.add(
                                f"conflicting parameter lists for '{name}'",
                                node=operand,
                            )
                        return None
                    inferred[name] = projection
                expected, actual = expected.return_type, actual.return_type
            if not self._collect_inferred_template_bindings(
                expected,
                actual,
                inferred,
                function=function,
                node=operand,
                diagnose=diagnose,
            ):
                return None
        contract = function.prototype.template_contract
        assert contract is not None
        result = []
        for slot in parameter_leaves(contract.alternatives[0].slots):
            value = inferred.get(slot.name or "")
            if value is None:
                if diagnostics is not None:
                    diagnostics.add(
                        f"cannot infer template parameter '{slot.name}'",
                        node=node,
                    )
                return None
            entries = (value,)
            if isinstance(value, CapturedPack):
                excluded = "positional" if slot.kind == "Field" else "keyword"
                entries = tuple(
                    item
                    for item, (_, mode, _) in zip(
                        value.capture.arguments,
                        value.capture.slots,
                        strict=True,
                    )
                    if mode != excluded
                )
            if slot.bound is not None and any(
                not check_type_bound(slot.bound, entry, analyzer)
                for entry in entries
            ):
                if diagnostics is not None:
                    diagnostics.add(
                        "inferred type does not satisfy bound "
                        f"for '{slot.name}'",
                        node=node,
                    )
                return None
            result.append(value)
        return tuple(result)

    def prepare_default_adapter(self, origin: SemanticFunction) -> None:
        """
        title: Publish the checked presence entry in the default owner's
          module.
        parameters:
          origin: Named function being captured.
        """
        owner = self._function_owner_module(origin)
        assert owner is not None
        analyzer = cast(SemanticAnalyzerCore, self)
        with self.context.specialization_scope(origin):
            entry = self.context.get_function(
                origin.module_key, f"{origin.name}$defaults"
            )
            if entry is None:
                definitions = default_adapter_definitions(origin)
                for definition in definitions:
                    registered = self.registry.register_function(
                        definition.prototype, definition=definition
                    )
                    self.bindings.bind_function(
                        definition.name, registered, node=definition
                    )
                    astx.add_generated_template_node(owner, definition)
                entry = self.context.get_function(
                    origin.module_key, definitions[0].name
                )
                assert entry is not None
                analyzer._semantic(origin.prototype).default_adapter = entry
                for definition in reversed(definitions):
                    analyzer.visit(definition)
            analyzer._semantic(origin.prototype).default_adapter = entry

    def _resolve_template_call_target(
        self,
        function: SemanticFunction,
        arg_types: list[astx.DataType | None],
        node: astx.AST,
    ) -> SemanticFunction | None:
        """
        title: Resolve one template function call to a concrete specialization.
        parameters:
          function: Function to process.
          arg_types: Types of arg.
          node: Syntax node to process.
        returns: Resolved one template function call to a concrete
          specialization.
        """
        concrete_args = self._resolve_template_arguments(
            function,
            arg_types,
            node,
        )
        if concrete_args is None:
            return None
        return self.instantiate_template(function, concrete_args, node)

    def _resolve_template_method_call_target(
        self,
        function: SemanticFunction,
        visible_function: SemanticFunction,
        arg_types: list[astx.DataType | None],
        node: astx.AST,
    ) -> SemanticFunction | None:
        """
        title: Resolve one template method call to a concrete specialization.
        parameters:
          function: Function to process.
          visible_function: Visible function.
          arg_types: Types of arg.
          node: Syntax node to process.
        returns: Resolved one template method call to a concrete
          specialization.
        """
        visible_template = replace(
            visible_function,
            template_params=function.template_params,
        )
        concrete_args = self._resolve_template_arguments(
            visible_template,
            arg_types,
            node,
        )
        if concrete_args is None:
            return None
        return self.instantiate_template(function, concrete_args, node)

    def instantiate_template(
        self,
        function: SemanticFunction,
        concrete_args: tuple[astx.DataType, ...],
        node: astx.AST,
    ) -> SemanticFunction | None:
        """
        title: Reuse or check the requested function or method body.
        parameters:
          function: Template declaration.
          concrete_args: Resolved type arguments in declaration order.
          node: Call requesting the specialization.
        returns: Concrete callable, or None after a diagnostic.
        """
        active = self.context.active_universal_templates
        if (current := active.get(function.qualified_name)) is not None:
            key = self._template_specialization_key(function, concrete_args)
            if current != key.arg_type_names:
                self.context.diagnostics.add(
                    "recursive universal template call requires the "
                    "same type arguments",
                    node=node,
                    code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
                )
                return None
        with self.context.in_module(function.module_key):
            specialization = self._build_template_specialization(
                function, concrete_args
            )
        if specialization is None:
            return None
        definition = specialization.definition
        if definition is not None and not getattr(
            definition,
            _SPECIALIZATION_ANALYZED_ATTR,
            False,
        ):
            analyze_prepared = getattr(
                self,
                "_analyze_prepared_template_specialization",
                None,
            )
            universal = any(
                isinstance(param.bound, astx.UniversalTypeBound)
                for param in function.template_params
            )
            if universal:
                assert specialization.specialization_key is not None
                active[function.qualified_name] = (
                    specialization.specialization_key.arg_type_names
                )
            try:
                if callable(analyze_prepared):
                    analyze_prepared(specialization, node)
            finally:
                if universal:
                    del active[function.qualified_name]
        return specialization
