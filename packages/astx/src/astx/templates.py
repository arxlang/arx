"""
title: ASTx template AST helpers.
summary: Provide semantic-facing template metadata for compile-time
  specialization without requiring parser-level syntax support.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import astx

from astx.tools.typing import typechecked
from astx.types import TemplateTypeVar, UnionType, UniversalTypeBound

_TEMPLATE_PARAMS_ATTR = "astx_template_params"
_TEMPLATE_ARGS_ATTR = "astx_template_args"
_TEMPLATE_SPECIALIZATION_ATTR = "astx_template_specialization_name"
_GENERATED_TEMPLATE_NODES_ATTR = "astx_generated_template_nodes"


@typechecked
@dataclass(frozen=True)
class TemplateParam:
    """
    title: One compile-time template parameter.
    summary: Describe one bounded template variable attached to a function
      or method declaration.
    attributes:
      name: Name identifying this declaration.
      bound: Constraint on the concrete type argument.
      loc: Source location of the parameter name.
      header_loc: Span from the declaration prefix through its delimiter.
      bound_loc: Start of the written constraint, if present.
    """

    name: str
    bound: astx.DataType = field(default_factory=UniversalTypeBound)
    loc: astx.SourceLocation = astx.base.NO_SOURCE_LOCATION
    header_loc: astx.SourceLocation | None = None
    bound_loc: astx.SourceLocation | None = None

    @typechecked
    def __post_init__(self) -> None:
        """
        title: Require a named parameter with a type constraint.
        """
        if not isinstance(self.bound, astx.DataType):
            raise TypeError("template bound must be a type")
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("template parameter requires a name")


@typechecked
def pattern_parameters(
    pattern: astx.AnnotationPattern,
) -> tuple[TemplateParam, ...]:
    """
    title: Enumerate local names in binding order for callable specialization.
    parameters:
      pattern: Declared shape whose matcher checks the entry constraints.
    returns: Names for substitution after matching the complete shape.
    """
    params = []
    pending = list(reversed(pattern.slots))
    while pending:
        slot = pending.pop()
        if slot.name is not None:
            params.append(
                TemplateParam(
                    slot.name, astx.UniversalTypeBound(), loc=slot.loc
                )
            )
        pending.extend(reversed(slot.children))
    return tuple(params)


@typechecked
def set_template_params(
    node: astx.AST,
    params: Iterable[TemplateParam],
) -> None:
    """
    title: Attach template parameters to one AST node.
    parameters:
      node: Syntax node to process.
      params: Params.
    """
    setattr(node, _TEMPLATE_PARAMS_ATTR, tuple(params))


@typechecked
def get_template_params(node: astx.AST) -> tuple[TemplateParam, ...]:
    """
    title: Return the template parameters attached to one AST node.
    parameters:
      node: Syntax node to process.
    returns: The template parameters attached to one AST node.
    """
    value = getattr(node, _TEMPLATE_PARAMS_ATTR, ())
    return tuple(value)


@typechecked
def is_template_node(node: astx.AST) -> bool:
    """
    title: Return whether one AST node carries template parameters.
    parameters:
      node: Syntax node to process.
    returns: Whether one AST node carries template parameters.
    """
    return bool(get_template_params(node))


@typechecked
def set_template_args(
    node: astx.AST,
    args: Iterable[astx.DataType] | astx.AnnotationGroup | None,
) -> None:
    """
    title: Attach explicit template arguments to one call-like AST node.
    parameters:
      node: Syntax node to process.
      args: Arguments supplied to the operation.
    """
    if args is not None and not isinstance(args, astx.AnnotationGroup):
        entries = tuple(args)
        args = astx.AnnotationGroup(
            entries, (None,) * len(entries), loc=node.loc
        )
    setattr(node, _TEMPLATE_ARGS_ATTR, args)


@typechecked
def get_template_group(node: astx.AST) -> astx.AnnotationGroup | None:
    """
    title: Read explicit static arguments with their labels and locations.
    parameters:
      node: Call whose arguments are being resolved.
    returns: The written arguments or None for an inferred call.
    """
    return getattr(node, _TEMPLATE_ARGS_ATTR, None)


@typechecked
def get_template_args(node: astx.AST) -> tuple[astx.DataType, ...] | None:
    """
    title: Return the explicit template arguments attached to one AST node.
    parameters:
      node: Syntax node to process.
    returns: The explicit template arguments attached to one AST node.
    """
    group = get_template_group(node)
    return None if group is None else group.arguments


@typechecked
def mark_template_specialization(
    node: astx.AST,
    specialization_name: str,
) -> None:
    """
    title: Mark one AST node as a generated template specialization.
    parameters:
      node: Syntax node to process.
      specialization_name: Name of specialization.
    """
    setattr(node, _TEMPLATE_SPECIALIZATION_ATTR, specialization_name)


@typechecked
def template_specialization_name(node: astx.AST) -> str | None:
    """
    title: Return the generated specialization name for one AST node.
    parameters:
      node: Syntax node to process.
    returns: The generated specialization name for one AST node.
    """
    value = getattr(node, _TEMPLATE_SPECIALIZATION_ATTR, None)
    return value if isinstance(value, str) else None


@typechecked
def is_template_specialization(node: astx.AST) -> bool:
    """
    title: Return whether one AST node is a generated specialization.
    parameters:
      node: Syntax node to process.
    returns: Whether one AST node is a generated specialization.
    """
    return template_specialization_name(node) is not None


@typechecked
def add_generated_template_node(
    module: astx.Module,
    node: astx.AST,
) -> None:
    """
    title: Attach one generated template node to a module.
    parameters:
      module: Module to process.
      node: Syntax node to process.
    """
    nodes: list[astx.AST] = list(
        getattr(module, _GENERATED_TEMPLATE_NODES_ATTR, ())
    )
    nodes.append(node)
    setattr(module, _GENERATED_TEMPLATE_NODES_ATTR, tuple(nodes))


@typechecked
def clear_generated_template_nodes(module: astx.Module) -> None:
    """
    title: Remove generated template nodes attached to one module.
    parameters:
      module: Module to process.
    """
    setattr(module, _GENERATED_TEMPLATE_NODES_ATTR, ())


@typechecked
def generated_template_nodes(module: astx.Module) -> tuple[astx.AST, ...]:
    """
    title: Return the generated template nodes attached to a module.
    parameters:
      module: Module to process.
    returns: The generated template nodes attached to a module.
    """
    value = getattr(module, _GENERATED_TEMPLATE_NODES_ATTR, ())
    return tuple(value)


__all__ = [
    "TemplateParam",
    "TemplateTypeVar",
    "UnionType",
    "add_generated_template_node",
    "clear_generated_template_nodes",
    "generated_template_nodes",
    "get_template_args",
    "get_template_group",
    "get_template_params",
    "is_template_node",
    "is_template_specialization",
    "mark_template_specialization",
    "pattern_parameters",
    "set_template_args",
    "set_template_params",
    "template_specialization_name",
]
