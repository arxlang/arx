"""
title: Template-specialization analysis helpers.
summary: Prepare generated specializations and analyze their concrete function
  bodies during template processing.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import cast

import astx

from irx.analysis.handlers._templates.resolution import (
    TemplateResolutionVisitorMixin,
)
from irx.analysis.handlers._templates.state import (
    _SPECIALIZATION_ANALYZED_ATTR,
)
from irx.analysis.handlers.base import SemanticAnalyzerCore
from irx.analysis.parameters import resolve_parameter_ownership
from irx.analysis.resolved_nodes import SemanticFunction
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked


@typechecked
class TemplateAnalysisVisitorMixin(TemplateResolutionVisitorMixin):
    """
    title: Template-specialization preparation and semantic-analysis helpers
    """

    def prepare_template_declarations(
        self,
        module: astx.Module,
    ) -> None:
        """
        title: Resolve constraints in their module before the first call.
        parameters:
          module: Module to process.
        """
        for node in module.nodes:
            if isinstance(node, astx.FunctionPrototype):
                function = self.context.get_function(
                    self._current_module_key(),
                    node.name,
                )
                if (
                    function is not None
                    and function.template_params
                    and function.definition is None
                    and function.signature.operation is None
                ):
                    self.context.diagnostics.add(
                        f"Template function '{function.name}' must have a "
                        "definition",
                        node=node,
                        code=DiagnosticCodes.SEMANTIC_DUPLICATE_DECLARATION,
                    )
                continue
            if isinstance(node, astx.FunctionDef) and astx.is_template_node(
                node.prototype
            ):
                function = self.context.get_function(
                    self._current_module_key(), node.name
                )
                if function is not None:
                    for parameter in function.template_params:
                        self._resolve_declared_type(
                            parameter.bound, node=node, storage_required=False
                        )

    def _analyze_specialized_function_body(
        self,
        function: SemanticFunction,
    ) -> None:
        """
        title: Analyze one generated concrete specialization body.
        parameters:
          function: Function to process.
        """
        definition = function.definition
        if definition is None:
            raise TypeError("template specialization requires a definition")
        for argument in definition.prototype.args.nodes:
            self._resolve_declared_type(argument.type_, node=argument)
            if argument.borrow_access is not None:
                self.registry.validate_parameter_borrow(argument)
        self._resolve_declared_type(
            definition.prototype.return_type,
            node=definition,
        )
        self._set_function(definition.prototype, function)
        self._set_function(definition, function)
        self._set_type(definition.prototype, None)
        self._set_type(definition, None)
        hidden_parameter_count = len(function.args) - len(
            definition.prototype.args.nodes
        )
        with self.context.in_function(function):
            self._analyze_parameter_defaults(function)
            with self.context.scope("function"):
                for index, arg_symbol in enumerate(function.args):
                    self.context.scopes.declare(arg_symbol)
                    if index < hidden_parameter_count:
                        continue
                    arg_node = definition.prototype.args.nodes[
                        index - hidden_parameter_count
                    ]
                    self._set_symbol(arg_node, arg_symbol)
                    self._set_type(arg_node, arg_symbol.type_)
                    resolve_parameter_ownership(
                        cast(SemanticAnalyzerCore, self), arg_node, arg_symbol
                    )
                self.visit(definition.body)
        if not isinstance(
            function.return_type, astx.NoneType
        ) and not self._guarantees_return(definition.body):
            self.context.diagnostics.add(
                f"Function '{function.name}' with return type "
                f"'{function.return_type}' is missing a return statement",
                node=definition,
            )

    def _analyze_prepared_template_specialization(
        self,
        function: SemanticFunction,
        site: astx.AST | None = None,
    ) -> None:
        """
        title: Analyze one prepared concrete specialization once.
        parameters:
          function: Function to process.
          site: Call requesting the concrete specialization.
        """
        definition = function.definition
        if definition is None:
            raise TypeError(
                "prepared template specialization lacks definition"
            )
        if getattr(definition, _SPECIALIZATION_ANALYZED_ATTR, False):
            return
        diagnostic_count_before = len(self.context.diagnostics.diagnostics)
        # Recursive calls reuse this specialization while its body is active.
        setattr(definition, _SPECIALIZATION_ANALYZED_ATTR, True)
        scope = (
            self.context.specialization_scope(function)
            if self.context.current_function is not None
            or self.context.current_module_key != function.module_key
            else nullcontext()
        )
        with scope:
            self._analyze_specialized_function_body(function)
        if (
            len(self.context.diagnostics.diagnostics)
            == diagnostic_count_before
        ):
            return
        template_definition = function.template_definition
        if template_definition is None:
            return
        bindings_text = self._format_template_bindings(
            function.template_bindings
        )
        self.context.diagnostics.add(
            f"Template function '{template_definition.name}' is invalid for "
            f"{bindings_text}",
            node=site if site is not None else template_definition.prototype,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
