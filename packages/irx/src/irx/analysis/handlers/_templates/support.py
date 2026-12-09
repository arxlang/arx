"""
title: Template-specialization support helpers.
summary: Provide shared type identity, substitution, and binding-formatting
  helpers for template specialization.
"""

from __future__ import annotations

import hashlib
import json

from dataclasses import replace
from typing import Iterable, cast

import astx

from public import private

from irx.analysis.annotations import AnnotationTree, identity
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.resolved_nodes import (
    SemanticFunction,
    TemplateArgumentBinding,
    TemplateSpecializationKey,
)
from irx.analysis.types import (
    clone_type,
    contains_template_variables,
    display_type_name,
    substitute_type,
)
from irx.typecheck import typechecked


@private
@typechecked
def type_argument_name(actual: astx.DataType) -> str:
    """
    title: Derive a symbol component from the canonical type argument.
    parameters:
      actual: Resolved type to identify.
    returns: Scalar class name or digest of the full compound type.
    """
    key = identity(actual)
    name = type(actual).__name__
    if key == [name, {}]:
        return name
    encoded = json.dumps(key, sort_keys=True).encode()
    return name + "_" + hashlib.sha256(encoded).hexdigest()


@typechecked
class TemplateSupportVisitorMixin(SemanticVisitorMixinBase):
    """
    title: Template-specialization support helpers
    """

    def _template_specialization_key(
        self,
        function: SemanticFunction,
        concrete_args: tuple[astx.DataType, ...],
    ) -> TemplateSpecializationKey:
        """
        title: Return one stable specialization key for a template function.
        parameters:
          function: Function to process.
          concrete_args: Concrete args.
        returns: One stable specialization key for a template function.
        """
        return TemplateSpecializationKey(
            qualified_name=function.qualified_name,
            arg_type_names=tuple(
                type_argument_name(type_) for type_ in concrete_args
            ),
        )

    def _substitute_type(
        self,
        type_: astx.DataType,
        bindings: dict[str, astx.DataType],
    ) -> astx.DataType:
        """
        title: Substitute template variables inside one type.
        parameters:
          type_: Type expression to process.
          bindings: Bindings.
        returns: 'Result of this operation: substitute template variables
          inside one type.'
        """
        resolved = substitute_type(type_, bindings)
        resolver = self.context.annotations
        module = self.context.current_module_key
        if (
            resolver is not None
            and module is not None
            and not isinstance(type_, astx.TemplateTypeVar)
            and contains_template_variables(type_)
        ):
            resolved = AnnotationTree(resolver, module).argument(resolved)
            cast(SemanticAnalyzerCore, self).publish_annotation_classes()
        return resolved

    def _template_bindings_map(
        self,
        function: SemanticFunction,
        concrete_args: tuple[astx.DataType, ...],
    ) -> dict[str, astx.DataType]:
        """
        title: Return the concrete binding map for one specialization.
        parameters:
          function: Function to process.
          concrete_args: Concrete args.
        returns: The concrete binding map for one specialization.
        """
        return {
            param.name: clone_type(argument)
            for param, argument in zip(function.template_params, concrete_args)
        }

    def _specialization_bindings_map(
        self,
        function: SemanticFunction,
    ) -> dict[str, astx.DataType]:
        """
        title: Return the concrete binding map stored on one specialization.
        parameters:
          function: Function to process.
        returns: The concrete binding map stored on one specialization.
        """
        return {
            binding.name: clone_type(binding.type_)
            for binding in function.template_bindings
        }

    def _pack_tree(
        self, function: SemanticFunction, bindings: dict[str, astx.DataType]
    ) -> AnnotationTree:
        """
        title: Combine the enclosing class bindings with the callable's own
          arguments.
        parameters:
          function: Declared callable before expansion.
          bindings: Matched static arguments by binder name.
        returns: Environment for rewriting the cloned callable.
        """
        resolver = self.context.annotations
        assert resolver is not None
        outer = resolver.callable_scopes.get(
            id(function.prototype.template_contract), {}
        )
        return AnnotationTree(
            resolver,
            function.module_key,
            outer | bindings,
            receiver=resolver.callable_receivers.get(
                id(function.prototype.template_contract)
            ),
        )

    def _expanded_function(
        self, function: SemanticFunction, prototype: astx.FunctionPrototype
    ) -> SemanticFunction:
        """
        title: Keep the hidden receiver when rebuilding an expanded signature.
        parameters:
          function: Declared callable before expansion.
          prototype: Signature with expanded parameters.
        returns: Function with concrete visible parameters.
        """
        hidden = len(function.signature.parameters) - len(
            function.prototype.args.nodes
        )
        args = prototype.args.nodes
        signature = replace(
            function.signature,
            parameters=(
                *function.signature.parameters[:hidden],
                *(self.factory.make_parameter_spec(a) for a in args),
            ),
            return_type=prototype.return_type,
        )
        return replace(
            function,
            prototype=prototype,
            signature=signature,
            return_type=prototype.return_type,
            args=(
                *function.args[:hidden],
                *(
                    self.factory.make_parameter_symbol(function.module_key, a)
                    for a in args
                ),
            ),
        )

    def _specialize_signature(
        self,
        function: SemanticFunction,
        bindings: dict[str, astx.DataType],
    ) -> SemanticFunction:
        """
        title: Return one visible callable wrapper with substituted types.
        parameters:
          function: Function to process.
          bindings: Bindings.
        returns: One visible callable wrapper with substituted types.
        """
        with self.context.in_module(function.module_key):
            if function.prototype.template_contract is not None:
                tree = self._pack_tree(function, bindings)
                return self._expanded_function(
                    function, tree.expand_prototype(function.prototype)
                )
            signature = replace(
                function.signature,
                parameters=tuple(
                    replace(
                        parameter,
                        type_=self._substitute_type(parameter.type_, bindings),
                    )
                    for parameter in function.signature.parameters
                ),
                return_type=self._substitute_type(
                    function.signature.return_type,
                    bindings,
                ),
            )
        return replace(
            function,
            return_type=clone_type(signature.return_type),
            signature=signature,
        )

    def _format_template_bindings(
        self,
        bindings: Iterable[TemplateArgumentBinding],
    ) -> str:
        """
        title: Render one template-binding set for diagnostics.
        parameters:
          bindings: Bindings.
        returns: 'Result of this operation: render one template-binding
          set for diagnostics.'
        """
        return ", ".join(
            f"{binding.name} = {display_type_name(binding.type_)}"
            for binding in bindings
        )
