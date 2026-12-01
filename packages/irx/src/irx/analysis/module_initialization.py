"""
title: Validate module startup against the linked program entry point.
"""

import copy

from typing import cast

import astx

from public import private

from irx.analysis.numeric_policy import FLOAT_PRECISIONS, integer_bounds
from irx.analysis.resolved_nodes import SemanticFunction, SemanticInfo
from irx.analysis.types import clone_type
from irx.diagnostics import DiagnosticBag, DiagnosticCodes
from irx.typecheck import typechecked


@private
@typechecked
def module_initializer(module: astx.Module) -> SemanticFunction | None:
    """
    title: Read the startup function from an analyzed module.
    parameters:
      module: Module to inspect.
    returns: Resolved startup function, if the module has one.
    """
    info = getattr(module, "semantic", None)
    return info.module_initializer if isinstance(info, SemanticInfo) else None


@private
@typechecked
def validate_startup(
    root: astx.Module,
    modules: tuple[astx.Module, ...],
    diagnostics: DiagnosticBag,
) -> None:
    """
    title: Require an executable entry point for reachable startup blocks.
    parameters:
      root: Root module that provides main.
      modules: Reachable modules in dependency order.
      diagnostics: Bag receiving the diagnostic.
    """
    for module in modules:
        initializer = module_initializer(module)
        if initializer is None:
            continue
        if not any(
            isinstance(node, astx.FunctionDef) and node.name == "main"
            for node in root.nodes
        ):
            diagnostics.add(
                "module initialization requires a root function named main",
                node=initializer.definition,
                module_key=initializer.module_key,
                code=DiagnosticCodes.SEMANTIC_UNSUPPORTED_NODE,
            )
        return


@private
@typechecked
class CallableStartupSlot(astx.VariableDeclaration):
    """
    title: Private callable storage reserved for a decorated function.
    """


@private
@typechecked
def can_start_scalar(node: astx.VariableDeclaration) -> bool:
    """
    title: Select mutable scalar expressions that need runtime initialization.
    parameters:
      node: Top-level storage declaration.
    returns: Whether to move the expression into module startup.
    """
    if (
        node.mutability is astx.MutabilityKind.constant
        or not isinstance(node.value, astx.DataType)
        or isinstance(node.value, astx.Literal | astx.Undefined)
    ):
        return False
    if isinstance(node.value, astx.Cast) and isinstance(
        node.value.value, astx.LiteralNone
    ):
        return False
    type_ = node.type_
    scalar = (
        type_.value_type if isinstance(type_, astx.NullableType) else type_
    )
    return (
        isinstance(scalar, astx.Boolean)
        or integer_bounds(scalar) is not None
        or type(scalar) in FLOAT_PRECISIONS
    )


@private
@typechecked
def startup_assignment(
    name: str, value: astx.DataType, location: astx.SourceLocation
) -> astx.BinaryOp:
    """
    title: Form a checked assignment to prepared module storage.
    parameters:
      name: Module storage binding.
      value: Expression to evaluate once.
      location: Source location of the expression.
    returns: The assignment used by the startup body.
    """
    return astx.BinaryOp(
        "=", astx.Identifier(name, loc=location), value, loc=location
    )


@private
@typechecked
def prepare_decorated_function(
    source: astx.FunctionDef, startup: astx.Block
) -> tuple[astx.FunctionDef | astx.VariableDeclaration, ...]:
    """
    title: Expand a decorated definition into a body, slot, and public wrapper.
    summary: Use ordinary function values and assignments so type and ownership
      checks apply to every decorator call and returned value.
    parameters:
      source: Source function and decorator names.
      startup: Ordered startup body receiving decorator evaluations.
    returns: Prepared module declarations for this definition.
    """
    location = source.prototype.loc
    arguments = astx.Arguments()
    for parameter in source.prototype.args.nodes:
        arguments.nodes.append(
            astx.Argument(
                parameter.name,
                clone_type(parameter.type_),
                mutability=parameter.mutability,
                loc=parameter.loc,
                borrow_access=parameter.borrow_access,
            )
        )
    result_type = cast(astx.DataType, source.prototype.return_type)
    prototype = astx.FunctionPrototype(
        f"$original.{source.name}",
        arguments,
        cast(astx.types.AnyType, clone_type(result_type)),
        scope=source.prototype.scope,
        visibility=astx.VisibilityKind.private,
        loc=location,
    )
    original = astx.FunctionDef(prototype, source.body, loc=location)
    slot_name = f"$decorated.{source.name}"
    ready_name = f"$ready.{source.name}"
    type_ = astx.CallableType(
        tuple(clone_type(parameter.type_) for parameter in arguments.nodes),
        clone_type(result_type),
    )
    slot = CallableStartupSlot(
        slot_name,
        type_,
        mutability=astx.MutabilityKind.mutable,
        visibility=astx.VisibilityKind.private,
        loc=location,
    )
    ready = astx.VariableDeclaration(
        ready_name,
        astx.Boolean(),
        mutability=astx.MutabilityKind.mutable,
        visibility=astx.VisibilityKind.private,
        value=astx.LiteralBoolean(False),
        loc=location,
    )
    value: astx.DataType = astx.Identifier(original.name, loc=location)
    for index, decorator in enumerate(reversed(source.decorators)):
        name = f"$decorator.{source.name}.{index}"
        startup.nodes.append(
            astx.VariableDeclaration(
                name,
                clone_type(type_),
                value=astx.FunctionCall(
                    decorator.name, (value,), loc=decorator.loc
                ),
                loc=decorator.loc,
            )
        )
        value = astx.Identifier(name, loc=decorator.loc)
    startup.nodes.append(startup_assignment(slot_name, value, location))
    startup.nodes.append(
        startup_assignment(ready_name, astx.LiteralBoolean(True), location)
    )

    body = astx.Block()
    body.nodes.append(
        astx.AssertStmt(
            astx.Identifier(ready_name, loc=location),
            astx.LiteralString(
                f"decorated function '{source.name}' is not initialized"
            ),
            loc=location,
        )
    )
    call = astx.FunctionCall(
        slot_name,
        tuple(
            astx.Identifier(parameter.name, loc=parameter.loc)
            for parameter in source.prototype.args.nodes
        ),
        loc=location,
    )
    if isinstance(source.prototype.return_type, astx.NoneType):
        body.nodes.append(call)
    else:
        body.nodes.append(astx.FunctionReturn(call, loc=location))
    wrapper = astx.FunctionDef(source.prototype, body, loc=location)
    return original, slot, ready, wrapper


@private
@typechecked
def prepare_module_startup(
    source: astx.Module, diagnostics: DiagnosticBag, module_key: str
) -> astx.Module:
    """
    title: Build a per-compilation module view with an internal startup body.
    summary: Leave the source tree's declaration order and decorators intact
      so clients can check or compile the same parsed module more than once.
    parameters:
      source: Module emitted by the frontend.
      diagnostics: Bag receiving rule violations.
      module_key: Module identity for source diagnostics.
    returns: A prepared module or the original when no startup is needed.
    """
    startup: astx.Block | None = None
    declarations: list[astx.AST] = []
    for node in source.nodes:
        if isinstance(node, astx.VariableDeclaration) and can_start_scalar(
            node
        ):
            if startup is None:
                startup = astx.Block()
            storage = copy.copy(node)
            storage.value = astx.Undefined()
            declarations.append(storage)
            startup.nodes.append(
                startup_assignment(
                    node.name, cast(astx.DataType, node.value), node.loc
                )
            )
        elif isinstance(node, astx.FunctionDef) and node.decorators:
            if node.name == "main" or astx.is_template_node(node.prototype):
                diagnostics.add(
                    "decorators require a non-template function "
                    "other than main",
                    node=node.decorators[0],
                    module_key=module_key,
                    code=DiagnosticCodes.SEMANTIC_UNSUPPORTED_NODE,
                )
                declarations.append(node)
                continue
            if startup is None:
                startup = astx.Block()
            declarations.extend(prepare_decorated_function(node, startup))
        else:
            declarations.append(node)
    if startup is None:
        return source
    prepared = copy.copy(source)
    prepared.nodes = [*declarations, astx.ModuleInitializer(startup)]
    return prepared
