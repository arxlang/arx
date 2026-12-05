"""
title: Template-specialization support helpers.
summary: Provide shared type identity, substitution, and binding-formatting
  helpers for template specialization.
"""

from __future__ import annotations

import hashlib
import json

from dataclasses import replace
from typing import Iterable

import astx

from public import private

from irx.analysis.annotations import identity
from irx.analysis.handlers.base import (
    SemanticAnalyzerCore,
    SemanticVisitorMixinBase,
)
from irx.analysis.iterables import satisfies_iteration_constraint
from irx.analysis.resolved_nodes import (
    SemanticFunction,
    TemplateArgumentBinding,
    TemplateSpecializationKey,
)
from irx.analysis.types import (
    clone_type,
    display_type_name,
    same_type,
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


@private
@typechecked
def check_type_bound(
    bound: astx.DataType, actual: astx.DataType, analyzer: SemanticAnalyzerCore
) -> bool:
    """
    title: Check one resolved type against a declaration constraint.
    parameters:
      bound: Universal, finite or structural constraint.
      actual: Resolved argument type.
      analyzer: Semantic environment for protocol checks.
    returns: Whether the argument belongs to the declared domain.
    """
    if isinstance(bound, astx.UniversalTypeBound):
        return True
    if isinstance(bound, astx.UnionType):
        return any(
            check_type_bound(member, actual, analyzer)
            for member in bound.members
        )
    if isinstance(bound, astx.IterationConstraint):
        return satisfies_iteration_constraint(analyzer, actual, bound)
    return same_type(actual, bound)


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
        return substitute_type(type_, bindings)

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
