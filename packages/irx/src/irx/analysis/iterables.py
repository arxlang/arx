# mypy: disable-error-code=no-redef

"""
title: Iterable capability helpers for semantic analysis.
summary: Resolve known IRx collection types into backend-neutral iteration
  sidecars so loop and comprehension analysis share one semantic authority.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, cast

import astx

from plum import dispatch
from public import private, public

from irx.analysis.class_lifecycle import ITER_HOOK, NEXT_HOOK
from irx.analysis.ownership import list_resource_ownership, resource_ownership
from irx.analysis.resolved_nodes import (
    CursorProtocol,
    IterationKind,
    IterationOrder,
    OwnershipKind,
    ResolvedClassIteration,
    ResolvedGeneratorFunction,
    ResolvedIteration,
    ResourceKind,
    SemanticClass,
    SemanticSymbol,
)
from irx.analysis.sequences import resolve_sequence_access
from irx.analysis.types import is_assignable, is_string_type, same_type
from irx.builtins.collections.list import list_element_type
from irx.builtins.collections.sets import set_element_type
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.analyzer import SemanticAnalyzer
    from irx.analysis.handlers.base import SemanticAnalyzerCore


@private
@dispatch
@typechecked
def list_iteration_owner(node: astx.AST) -> str | None:
    """
    title: Resolve the named storage owner of a list-valued iterable.
    summary: Named lists and bytes expose their storage. Assignment expressions
      expose the destination, and a borrowed parameter uses its binding
      as the storage identity within the callee.
    parameters:
      node: Syntax node to process.
    returns: Resolved the named storage owner of a list-valued iterable.
    """
    ownership = resource_ownership(node)
    if ownership is None or ownership.resource_kind is not ResourceKind.LIST:
        return None
    return ownership.owner_symbol_id or ownership.source_symbol_id


@private
@dispatch
@typechecked
def list_iteration_owner(node: astx.Cast) -> str | None:
    """
    title: Identity list casts do not retain or copy the source storage.
    parameters:
      node: Syntax node to process.
    returns: 'Result of this operation: identity list casts do not retain
      or copy the source storage.'
    """
    return cast(str | None, list_iteration_owner(node.value))


@public
@typechecked
def resolve_iteration_capability(
    iterable_node: astx.AST,
    iterable_type: astx.DataType | None,
    *,
    analyzer: SemanticAnalyzerCore | None = None,
) -> ResolvedIteration | None:
    """
    title: Resolve one iterable semantic capability.
    summary: Return the canonical iteration sidecar for known concrete iterable
      types, or None when the expression is not iterable in the current IRx
      contract.
    parameters:
      iterable_node: Iterable node.
      iterable_type: Type of iterable.
      analyzer: Active analyzer when binding class methods.
    returns: Resolved one iterable semantic capability.
    """
    if iterable_type is None:
        return None

    if isinstance(iterable_type, astx.RangeType):
        return ResolvedIteration(
            iterable_node=iterable_node,
            iterable_type=iterable_type,
            element_type=iterable_type.element_type,
            kind=IterationKind.RANGE,
            order=IterationOrder.INDEX,
            cursor_protocol=CursorProtocol.RANGE,
        )

    if isinstance(
        iterable_type,
        (astx.SequenceType, astx.SeriesType, astx.TensorType, astx.Bytes),
    ):
        adapter = resolve_sequence_access(iterable_type)
        if adapter is None:
            return None
        return ResolvedIteration(
            iterable_node=iterable_node,
            iterable_type=iterable_type,
            element_type=adapter.element_type,
            kind=IterationKind.SEQUENCE,
            order=IterationOrder.INDEX,
            sequence_access=adapter,
            borrowed_owner_symbol_id=(
                list_iteration_owner(iterable_node)
                if isinstance(iterable_type, astx.Bytes)
                else None
            ),
            cursor_protocol=CursorProtocol.INDEXED,
        )

    list_type = list_element_type(iterable_type) or set_element_type(
        iterable_type
    )
    if list_type is not None:
        return ResolvedIteration(
            iterable_node=iterable_node,
            iterable_type=iterable_type,
            element_type=list_type,
            kind=IterationKind.LIST,
            order=(
                IterationOrder.UNSPECIFIED
                if isinstance(iterable_type, astx.RuntimeSetType)
                else IterationOrder.INDEX
            ),
            borrowed_owner_symbol_id=list_iteration_owner(iterable_node),
            cursor_protocol=CursorProtocol.INDEXED,
            element_ownership="borrowed"
            if is_string_type(list_type)
            else "value",
        )

    if isinstance(iterable_type, astx.DictType) and isinstance(
        iterable_type.key_type,
        astx.DataType,
    ):
        return ResolvedIteration(
            iterable_node=iterable_node,
            iterable_type=iterable_type,
            element_type=iterable_type.key_type,
            kind=IterationKind.DICT_KEYS,
            order=IterationOrder.INSERTION,
        )

    if isinstance(iterable_type, astx.SetType) and isinstance(
        iterable_type.element_type,
        astx.DataType,
    ):
        return ResolvedIteration(
            iterable_node=iterable_node,
            iterable_type=iterable_type,
            element_type=iterable_type.element_type,
            kind=IterationKind.SET,
            order=IterationOrder.UNSPECIFIED,
        )

    if isinstance(iterable_type, astx.GeneratorType):
        return ResolvedIteration(
            iterable_node=iterable_node,
            iterable_type=iterable_type,
            element_type=iterable_type.yield_type,
            kind=IterationKind.GENERATOR,
            is_reiterable=False,
            order=IterationOrder.STABLE,
            cursor_protocol=CursorProtocol.GENERATOR,
        )

    if isinstance(iterable_type, astx.ClassType) and analyzer is not None:
        return resolve_class_iteration(
            cast("SemanticAnalyzer", analyzer), iterable_node, iterable_type
        )

    return None


@private
@typechecked
def bind_iteration_hook(
    analyzer: SemanticAnalyzer,
    operand: astx.AST,
    operand_type: astx.ClassType,
    hook: str,
    *,
    loc: astx.SourceLocation,
) -> astx.MethodCall | None:
    """
    title: Bind a public iteration hook through normal instance dispatch.
    parameters:
      analyzer: Analyzer with the active lexical scope.
      operand: Already analyzed receiver.
      operand_type: Static receiver type.
      hook: Protocol method name.
      loc: Source location of the iteration operation.
    returns: Resolved invocation when the receiver implements the hook.
    """
    class_ = analyzer._resolve_class_from_type(
        operand_type, node=operand, unknown_message="unknown class '{name}'"
    )
    if class_ is None:
        return None
    call = astx.MethodCall(operand, hook, [])
    call.loc = loc
    analyzer.bind_instance_method(call, class_, operand_type, [])
    return call if analyzer._semantic(call).resolved_method_call else None


@private
@typechecked
def iterator_class(
    analyzer: SemanticAnalyzer, call: astx.MethodCall
) -> SemanticClass | None:
    """
    title: Require that acquisition returns a concrete iterator capability.
    parameters:
      analyzer: Active analyzer.
      call: Bound acquisition hook.
    returns: Class describing the cursor's advancement method.
    """
    result = analyzer._expr_type(call)
    class_ = analyzer._resolve_class_from_type(
        result, node=call, unknown_message="unknown iterator class '{name}'"
    )
    if class_ is not None and class_.method_groups.get(NEXT_HOOK.name):
        return class_
    analyzer.context.diagnostics.add(
        "'__iter__' must return an iterator with '__next__'",
        node=call,
        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
    )
    return None


@private
@typechecked
def resolve_class_iteration(
    analyzer: SemanticAnalyzer,
    operand: astx.AST,
    operand_type: astx.ClassType,
) -> ResolvedIteration | None:
    """
    title: Resolve a class loop's owning cursor and checked advancement.
    parameters:
      analyzer: Analyzer with the active lexical scope.
      operand: Analyzed iterable expression.
      operand_type: Static iterable class type.
    returns: Iteration plan selected entirely during semantic analysis.
    """
    if not analyzer._require_value_expression(operand, context="iteration"):
        return None
    acquire = bind_iteration_hook(
        analyzer, operand, operand_type, ITER_HOOK.name, loc=operand.loc
    )
    if acquire is None or iterator_class(analyzer, acquire) is None:
        return None
    cursor_type = analyzer._expr_type(acquire)
    assert isinstance(cursor_type, astx.ClassType)
    with analyzer.context.scope("iteration-cursor"):
        cursor = astx.VariableDeclaration(
            "$iteration.cursor",
            cursor_type,
            mutability=astx.MutabilityKind.constant,
            value=acquire,
            loc=operand.loc,
        )
        symbol = analyzer.registry.declare_local(
            cursor.name, cursor_type, is_mutable=False, declaration=cursor
        )
        analyzer._set_symbol(cursor, symbol)
        analyzer._resolve_local_resource_ownership(cursor, symbol)
        cursor_ref = astx.Identifier(cursor.name, loc=operand.loc)
        analyzer.visit(cursor_ref)
        advance = bind_iteration_hook(
            analyzer, cursor_ref, cursor_type, NEXT_HOOK.name, loc=operand.loc
        )
    if advance is None:
        return None
    item_type = analyzer._expr_type(advance)
    if item_type is None:
        return None
    exhaustion = analyzer.context.runtime_exception_types.get("StopIteration")
    if exhaustion is None:
        analyzer.context.diagnostics.add(
            "class iteration requires the builtin StopIteration exception",
            node=operand,
            code=DiagnosticCodes.SEMANTIC_INVALID_EXCEPTION,
        )
        return None
    return ResolvedIteration(
        iterable_node=operand,
        iterable_type=operand_type,
        element_type=item_type,
        kind=IterationKind.CUSTOM,
        is_reiterable=False,
        order=IterationOrder.STABLE,
        cursor_protocol=CursorProtocol.CLASS,
        class_iteration=ResolvedClassIteration(cursor, advance, exhaustion),
    )


@private
@typechecked
def bind_iteration_target(
    analyzer: SemanticAnalyzerCore,
    plan: ResolvedIteration,
    target: astx.AST,
    symbol: SemanticSymbol | None,
) -> ResolvedIteration:
    """
    title: Resolve the local ownership of each iterator item.
    parameters:
      analyzer: Active analyzer.
      plan: Resolved iterable capabilities.
      target: Source iteration target.
      symbol: Validated target binding.
    returns: Iteration plan with its resolved target and ownership metadata.
    """
    if symbol is None:
        return replace(plan, target_symbol=symbol)
    visitor = cast("SemanticAnalyzer", analyzer)
    if plan.kind is IterationKind.LIST and isinstance(
        plan.element_type, astx.ListType
    ):
        function = visitor.context.current_function
        if function is not None and isinstance(
            function.signature.metadata.get("generator"),
            ResolvedGeneratorFunction,
        ):
            visitor.context.diagnostics.add(
                "owned list items in generators require lifecycle cleanup",
                node=target,
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        visitor._set_type(target, symbol.type_)
        visitor._set_resource_ownership(
            target,
            list_resource_ownership(
                OwnershipKind.OWNED, owner_symbol_id=symbol.symbol_id
            ),
        )
    if plan.class_iteration is None:
        return replace(plan, target_symbol=symbol)
    item = astx.VariableDeclaration(
        symbol.name,
        symbol.type_,
        mutability=(
            astx.MutabilityKind.mutable
            if symbol.is_mutable
            else astx.MutabilityKind.constant
        ),
        value=plan.class_iteration.next_call,
        loc=target.loc,
    )
    visitor._set_symbol(item, symbol)
    visitor._resolve_local_resource_ownership(item, symbol)
    visitor._set_resource_ownership(target, resource_ownership(item))
    return replace(plan, target_symbol=symbol, item_binding=item)


@private
@typechecked
def resolve_iteration_builtin(
    analyzer: SemanticAnalyzerCore, node: astx.FunctionCall
) -> None:
    """
    title: Resolve explicit iter and next calls with ordinary hook dispatch.
    parameters:
      analyzer: Analyzer with the active lexical scope.
      node: Unshadowed iteration builtin call.
    """
    visitor = cast("SemanticAnalyzer", analyzer)
    args = list(node.args)
    if len(args) != 1 or node.keywords or astx.get_template_args(node):
        visitor.context.diagnostics.add(
            f"{node.fn} expects one positional argument",
            node=node,
            code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
        )
        return
    operand = args[0]
    visitor.visit(operand)
    operand_type = visitor._expr_type(operand)
    if isinstance(operand_type, astx.ClassType):
        acquire = node.fn == "iter"
        call = bind_iteration_hook(
            visitor,
            operand,
            operand_type,
            ITER_HOOK.name if acquire else NEXT_HOOK.name,
            loc=node.loc,
        )
        if call is None or (acquire and iterator_class(visitor, call) is None):
            return
        info = visitor._semantic(call)
        visitor._set_method_call(node, info.resolved_method_call)
        visitor._set_type(node, info.resolved_type)
        visitor._set_resource_ownership(node, info.resource_ownership)
        return

    visitor.context.diagnostics.add(
        f"{node.fn} requires a class implementing the iteration protocol",
        node=operand,
        code=DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
    )


@private
@typechecked
def iteration_hook_result(
    class_: SemanticClass, hook: str
) -> astx.DataType | None:
    """
    title: Read the result of a validated, non-overloadable protocol method.
    parameters:
      class_: Class with resolved effective methods.
      hook: Iteration hook name.
    returns: Static result type of the effective method.
    """
    members = class_.method_groups.get(hook, ())
    if len(members) != 1 or members[0].signature is None:
        return None
    return members[0].signature.return_type


@private
@typechecked
def satisfies_iteration_constraint(
    analyzer: SemanticAnalyzerCore,
    type_: astx.DataType,
    constraint: astx.IterationConstraint,
) -> bool:
    """
    title: Check a structural iteration bound without building a cursor.
    parameters:
      analyzer: Active analyzer providing resolved class identities.
      type_: Concrete template argument.
      constraint: Structural bound on the iteration kind and item type.
    returns: Whether the concrete type has the required exact item type.
    """
    if not isinstance(type_, astx.ClassType):
        plan = resolve_iteration_capability(type_, type_)
        return (
            not constraint.requires_iterator
            and plan is not None
            and plan.cursor_protocol is not None
            and same_type(plan.element_type, constraint.element_type)
        )
    class_ = analyzer._resolve_class_from_type(
        type_, node=type_, unknown_message="unknown class '{name}'"
    )
    if class_ is None:
        return False
    iterator_type = iteration_hook_result(class_, ITER_HOOK.name)
    if not isinstance(iterator_type, astx.ClassType):
        return False
    iterator = analyzer._resolve_class_from_type(
        iterator_type, node=type_, unknown_message="unknown class '{name}'"
    )
    if iterator is None or not same_type(
        iteration_hook_result(iterator, NEXT_HOOK.name),
        constraint.element_type,
    ):
        return False
    return not constraint.requires_iterator or (
        is_assignable(iterator_type, type_)
        and same_type(
            iteration_hook_result(class_, NEXT_HOOK.name),
            constraint.element_type,
        )
    )


__all__ = ["resolve_iteration_capability"]
