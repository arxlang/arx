"""
title: Resolve runtime set construction, operators, and methods.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

import astx

from public import private

from irx.analysis.borrows import check_borrow_access
from irx.analysis.collection_base import (
    CollectionBaseAccess,
    collection_base_access,
    collection_operand,
)
from irx.analysis.numeric_literals import contextualize_literal
from irx.analysis.numeric_policy import integer_bounds
from irx.analysis.ownership import (
    list_resource_ownership,
    resource_ownership,
    string_resource_ownership,
    symbol_resource_ownership,
)
from irx.analysis.resolved_nodes import (
    FailedInferenceType,
    OwnershipKind,
    ResolvedSetOperation,
    SetAction,
)
from irx.analysis.types import is_boolean_type, is_string_type, same_type
from irx.analysis.validation import validate_assignment
from irx.builtins.collections.list import list_element_type
from irx.builtins.collections.sets import SetCode, set_element_type
from irx.diagnostics import DiagnosticCodes
from irx.typecheck import typechecked

if TYPE_CHECKING:
    from irx.analysis.handlers.base import SemanticAnalyzerCore

ALGEBRA = {
    "union": SetCode.UNION,
    "intersection": SetCode.INTERSECTION,
    "difference": SetCode.DIFFERENCE,
    "symmetric_difference": SetCode.SYMMETRIC_DIFFERENCE,
}
SET_OPERATORS = {
    "|": SetCode.UNION,
    "&": SetCode.INTERSECTION,
    "-": SetCode.DIFFERENCE,
    "^": SetCode.SYMMETRIC_DIFFERENCE,
}
COMPARISONS = {
    "==": (SetCode.EQUAL, False, False),
    "!=": (SetCode.EQUAL, False, True),
    "<=": (SetCode.SUBSET, False, False),
    ">=": (SetCode.SUBSET, True, False),
    "<": (SetCode.STRICT_SUBSET, False, False),
    ">": (SetCode.STRICT_SUBSET, True, False),
    "issubset": (SetCode.SUBSET, False, False),
    "issuperset": (SetCode.SUBSET, True, False),
    "isdisjoint": (SetCode.DISJOINT, False, False),
}


NULLARY = {
    "clear": SetAction.CLEAR,
    "pop": SetAction.POP,
    "copy": SetAction.COMBINE,
    "is_empty": SetAction.IS_EMPTY,
}
KEYED = {
    "add": SetAction.ADD,
    "remove": SetAction.REMOVE,
    "discard": SetAction.DISCARD,
    "contains": SetAction.CONTAINS,
}
UPDATES = {
    "update": SetCode.UNION,
    "intersection_update": SetCode.INTERSECTION,
    "difference_update": SetCode.DIFFERENCE,
    "symmetric_difference_update": SetCode.SYMMETRIC_DIFFERENCE,
}


MUTATING_COLLECTION_METHODS = frozenset(
    (*UPDATES, "append", "add", "remove", "discard", "clear", "pop")
)


@private
@typechecked
def supports_set_key(type_: astx.DataType | None) -> bool:
    """
    title: Identify the scalar key types with native hashing and equality.
    parameters:
      type_: Candidate type for a set key.
    returns: Whether a key of this type can be stored.
    """
    return (
        (type_ is not None and integer_bounds(type_) is not None)
        or is_boolean_type(type_)
        or is_string_type(type_)
    )


@private
@typechecked
def set_error(
    analyzer: SemanticAnalyzerCore,
    node: astx.AST,
    message: str,
    *,
    code: str = DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
) -> None:
    """
    title: Emit a structured set diagnostic.
    parameters:
      analyzer: Active semantic analysis.
      node: Syntax for the invalid operation.
      message: Diagnostic text.
      code: Structured diagnostic category.
    """
    analyzer.context.diagnostics.add(message, node=node, code=code)


@private
@typechecked
def attach_set_plan(
    analyzer: SemanticAnalyzerCore, node: astx.AST, plan: ResolvedSetOperation
) -> None:
    """
    title: Publish the checked operation and its result ownership.
    parameters:
      analyzer: Active semantic analysis.
      node: Operation being resolved.
      plan: Concrete set operation.
    """
    analyzer._semantic(node).resolved_set_operation = plan
    analyzer._set_type(node, plan.result_type)
    if isinstance(plan.result_type, astx.RuntimeSetType):
        function = analyzer.context.current_function
        if (
            function is not None
            and function.signature.metadata.get("generator") is not None
        ):
            set_error(
                analyzer,
                node,
                "owned set expressions require generator lifecycle cleanup",
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
        analyzer._set_resource_ownership(
            node, list_resource_ownership(OwnershipKind.OWNED)
        )
    elif plan.action is SetAction.POP and is_string_type(plan.result_type):
        analyzer._set_resource_ownership(
            node, string_resource_ownership(OwnershipKind.OWNED)
        )


@private
@typechecked
def resolve_set_expr(
    analyzer: SemanticAnalyzerCore, node: astx.SetExpr
) -> None:
    """
    title: Analyze a runtime set's keys in their source order.
    parameters:
      analyzer: Active semantic analysis.
      node: Ordered set expression.
    """
    from irx.analysis.handlers._expressions.lists import (  # noqa: PLC0415
        infer_list_element,
    )

    info = analyzer._semantic(node)
    target = set_element_type(info.literal_context)
    info.literal_context = None
    info.resolved_set_operation = None
    info.resource_ownership = None
    analyzer._set_type(node, None)

    types: list[astx.DataType] = []
    for item in node.elements:
        contextualize_literal(item, target)
        analyzer.visit(item)
        analyzer._require_value_expression(item, context="set key")
        if (type_ := analyzer._expr_type(item)) is not None:
            types.append(type_)

    key = target if target is not None else infer_list_element(types)
    if key is None:
        set_error(analyzer, node, "set expression needs a concrete key type")
        return
    if not supports_set_key(key):
        set_error(
            analyzer, node, "set keys must be integers, Booleans or strings"
        )
        return
    for item in node.elements:
        validate_assignment(
            analyzer.context.diagnostics,
            target_name="set key",
            target_type=key,
            value_type=analyzer._expr_type(item),
            node=item,
        )
    attach_set_plan(
        analyzer,
        node,
        ResolvedSetOperation(
            SetAction.BUILD,
            astx.RuntimeSetType(key),
            key,
            tuple(node.elements),
        ),
    )


@private
@typechecked
def resolve_set_constructor(
    analyzer: SemanticAnalyzerCore,
    node: astx.FunctionCall | astx.MethodCall | astx.ClassConstruct,
) -> None:
    """
    title: Bind the builtin set constructor with an optional list or set input.
    parameters:
      analyzer: Active semantic analysis.
      node: Unshadowed builtin constructor call.
    """
    info = analyzer._semantic(node)
    target = set_element_type(info.literal_context)
    info.literal_context = None
    args = tuple(node.args)
    templates = astx.get_template_args(node)
    if node.keywords or len(args) > 1 or len(templates or ()) > 1:
        set_error(
            analyzer, node, "set expects zero or one positional list or set"
        )
        return
    if templates:
        target = templates[0]
    key = target
    if args:
        source = args[0]
        if target is not None:
            contextualize_literal(
                source,
                astx.RuntimeSetType(target)
                if isinstance(source, astx.SetExpr)
                else astx.ListType([target]),
            )
        analyzer.visit(source)
        source = collection_operand(analyzer, source)
        args = (source,)
        source_type = analyzer._expr_type(source)
        key = set_element_type(source_type) or list_element_type(source_type)
        if key is None:
            set_error(analyzer, node, "set expects a typed list or set")
            return
        if target is not None and not same_type(target, key):
            set_error(analyzer, node, "set constructor key types must match")
            return
    if key is None or not supports_set_key(key):
        set_error(
            analyzer,
            node,
            "set needs an integer, Boolean or string key type; annotate "
            "empty sets or specialize set<T>()",
        )
        return
    attach_set_plan(
        analyzer,
        node,
        ResolvedSetOperation(
            SetAction.FROM_COLLECTION if args else SetAction.BUILD,
            astx.RuntimeSetType(key),
            key,
            args,
        ),
    )


@private
@typechecked
def validate_set_mutation(
    analyzer: SemanticAnalyzerCore, node: astx.AST, receiver: astx.AST
) -> bool:
    """
    title: Require writable set storage outside of an active iteration.
    parameters:
      analyzer: Active semantic analysis.
      node: Operation mutating the set.
      receiver: Analyzed storage expression.
    returns: Whether the receiver may be mutated.
    """
    if isinstance(receiver, CollectionBaseAccess):
        return receiver.access is astx.BorrowAccess.exclusive
    symbol = analyzer._semantic(receiver).resolved_symbol
    if isinstance(receiver, astx.Identifier) and symbol is not None:
        ownership = symbol_resource_ownership(symbol)
        exclusive = (
            isinstance(symbol.declaration, astx.Argument)
            and symbol.declaration.borrow_access is astx.BorrowAccess.exclusive
        )
        if symbol.symbol_id in analyzer.context.active_list_iteration_owners:
            set_error(
                analyzer,
                node,
                f"cannot mutate set '{symbol.name}' while iterating over it",
                code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
            )
            return False
        if exclusive or (
            symbol.is_mutable
            and ownership is not None
            and ownership.kind is OwnershipKind.OWNED
        ):
            return check_borrow_access(
                analyzer.context,
                symbol,
                receiver,
                write=True,
                read_checked=True,
            )
    set_error(
        analyzer,
        node,
        "set mutation requires a mutable local or exclusive set borrow",
        code=DiagnosticCodes.SEMANTIC_INVALID_OWNERSHIP,
    )
    return False


@private
@typechecked
def analyze_set_operand(
    analyzer: SemanticAnalyzerCore, receiver: astx.AST, operand: astx.AST
) -> None:
    """
    title: Preserve a borrowed set while evaluating a later operand.
    parameters:
      analyzer: Active semantic analysis.
      receiver: Previously evaluated set operand.
      operand: Expression evaluated after the receiver.
    """
    ownership = resource_ownership(receiver)
    owner = ownership.source_symbol_id if ownership is not None else None
    with (
        analyzer.context.pin_list_store_root(owner, evaluation="a set operand")
        if owner is not None
        else nullcontext()
    ):
        analyzer.visit(operand)


@private
@typechecked
def set_comparison(
    spelling: str,
    key: astx.DataType,
    left: astx.AST,
    right: astx.AST,
) -> ResolvedSetOperation:
    """
    title: Normalize a set predicate and its operand order.
    parameters:
      spelling: Validated method or operator name.
      key: Shared set key type.
      left: Left operand in source order.
      right: Right operand in source order.
    returns: Semantic comparison plan.
    """
    opcode, reverse, negate = COMPARISONS[spelling]
    return ResolvedSetOperation(
        SetAction.COMPARE,
        astx.Boolean(),
        key,
        (left, right),
        code=opcode,
        reverse=reverse,
        negate=negate,
    )


@private
@typechecked
def resolve_set_method(
    analyzer: SemanticAnalyzerCore, node: astx.MethodCall, key: astx.DataType
) -> None:
    """
    title: Resolve one set method against its fixed positional signature.
    parameters:
      analyzer: Active semantic analysis.
      node: Call on a set receiver.
      key: Runtime key type of the receiver.
    """
    name = node.method_name
    expected_count = 0 if name in NULLARY else 1
    if name not in NULLARY | KEYED | ALGEBRA | UPDATES | COMPARISONS:
        set_error(analyzer, node, f"unknown set method '{name}'")
        return
    if (
        node.keywords
        or astx.get_template_args(node)
        or len(node.args) != expected_count
    ):
        set_error(
            analyzer,
            node,
            f"set.{name} expects {expected_count} positional arguments",
        )
        return
    if name in UPDATES or name in {"add", "remove", "discard", "clear", "pop"}:
        if not validate_set_mutation(analyzer, node, node.receiver):
            return

    result: astx.DataType = astx.NoneType()
    operands = (node.receiver, *node.args)
    opcode = SetCode.COPY
    if name in NULLARY:
        action = NULLARY[name]
        if action is SetAction.POP:
            result = key
        elif action is SetAction.COMBINE:
            result = astx.RuntimeSetType(key)
        elif action is SetAction.IS_EMPTY:
            result = astx.Boolean()
    else:
        operand = node.args[0]
        expected = key if name in KEYED else astx.RuntimeSetType(key)
        contextualize_literal(operand, expected)
        analyze_set_operand(analyzer, node.receiver, operand)
        if name not in KEYED:
            projected = collection_base_access(
                analyzer, operand, astx.BorrowAccess.read_only
            )
            if projected is not None:
                operand = projected
                operands = (node.receiver, operand)
        validate_assignment(
            analyzer.context.diagnostics,
            target_name=f"set.{name} argument",
            target_type=expected,
            value_type=analyzer._expr_type(operand),
            node=operand,
        )
        if name in COMPARISONS:
            attach_set_plan(
                analyzer,
                node,
                set_comparison(name, key, node.receiver, operand),
            )
            return
        if name in KEYED:
            action = KEYED[name]
            if action is SetAction.CONTAINS:
                result = astx.Boolean()
        elif name in UPDATES:
            action, opcode = SetAction.UPDATE, UPDATES[name]
        else:
            action, opcode = SetAction.COMBINE, ALGEBRA[name]
            result = astx.RuntimeSetType(key)
    attach_set_plan(
        analyzer,
        node,
        ResolvedSetOperation(action, result, key, operands, code=opcode),
    )


@private
@typechecked
def resolve_set_binary(
    analyzer: SemanticAnalyzerCore, node: astx.BinaryOp
) -> bool:
    """
    title: Resolve set algebra or comparison after the operands are checked.
    parameters:
      analyzer: Active semantic analysis.
      node: Ordinary binary operator expression.
    returns: Whether a set-specific operation was handled.
    """
    op = node.op_code
    if op == "=":
        return False
    left = collection_operand(analyzer, node.lhs, sets_only=True)
    right = collection_operand(analyzer, node.rhs, sets_only=True)
    left_key = set_element_type(analyzer._expr_type(left))
    right_key = set_element_type(analyzer._expr_type(right))
    if left_key is None and right_key is None and op not in {"in", "not in"}:
        return False
    if op in {"in", "not in"}:
        plan = resolve_set_membership(analyzer, node, op, left, right)
    elif (
        left_key is None
        or right_key is None
        or not same_type(left_key, right_key)
    ):
        set_error(
            analyzer, node, "set operators require matching set key types"
        )
        plan = None
    elif op in SET_OPERATORS:
        plan = ResolvedSetOperation(
            SetAction.COMBINE,
            astx.RuntimeSetType(left_key),
            left_key,
            (left, right),
            code=SET_OPERATORS[op],
        )
    elif op in COMPARISONS:
        plan = set_comparison(op, left_key, left, right)
    else:
        set_error(analyzer, node, f"'{op}' is not a set operator")
        plan = None
    if plan is None:
        analyzer._set_type(node, FailedInferenceType())
    else:
        attach_set_plan(analyzer, node, plan)
    return True


@private
@typechecked
def resolve_set_membership(
    analyzer: SemanticAnalyzerCore,
    node: astx.AST,
    spelling: str,
    left: astx.AST,
    right: astx.AST,
) -> ResolvedSetOperation | None:
    """
    title: Bind a membership test to the right operand's key type.
    parameters:
      analyzer: Active semantic analysis.
      node: Source operation for diagnostics.
      spelling: Membership operator spelling.
      left: Probe expression.
      right: Analyzed set expression.
    returns: Checked membership plan for valid operands.
    """
    key = set_element_type(analyzer._expr_type(right))
    if key is None:
        set_error(analyzer, node, "membership requires a set on the right")
        return None
    diagnostics = analyzer.context.diagnostics
    checkpoint = diagnostics.checkpoint()
    validate_assignment(
        diagnostics,
        target_name="set membership key",
        target_type=key,
        value_type=analyzer._expr_type(left),
        node=left,
    )
    if diagnostics.has_errors_since(checkpoint):
        return None
    return ResolvedSetOperation(
        SetAction.CONTAINS,
        astx.Boolean(),
        key,
        (left, right),
        reverse=True,
        negate=spelling == "not in",
    )


@private
@typechecked
def resolve_set_aug_assignment(
    analyzer: SemanticAnalyzerCore, node: astx.AugAssign
) -> bool:
    """
    title: Bind an in-place set operator to a checked local receiver.
    parameters:
      analyzer: Active semantic analysis.
      node: Augmented assignment statement.
    returns: Whether the target was a runtime set.
    """
    if not isinstance(node.target, astx.Identifier):
        return False
    target = analyzer.context.scopes.resolve(node.target.name)
    receiver: astx.DataType = node.target
    target_type = target.type_ if target is not None else None
    if isinstance(target_type, astx.ClassType):
        analyzer.visit(node.target)
        base = collection_base_access(
            analyzer, node.target, astx.BorrowAccess.exclusive
        )
        if base is not None:
            receiver = base
            target_type = analyzer._expr_type(base)
    key = set_element_type(target_type)
    if key is None:
        return False
    opcode = SET_OPERATORS.get(node.op_code[:-1])
    if opcode is None:
        set_error(analyzer, node, f"'{node.op_code}' is not a set update")
        return True
    if receiver is node.target:
        analyzer.visit(node.target)
    if validate_set_mutation(analyzer, node, receiver):
        expected = astx.RuntimeSetType(key)
        contextualize_literal(node.value, expected)
        analyze_set_operand(analyzer, node.target, node.value)
        value = collection_operand(analyzer, node.value, sets_only=True)
        validate_assignment(
            analyzer.context.diagnostics,
            target_name="set update",
            target_type=expected,
            value_type=analyzer._expr_type(value),
            node=node.value,
        )
        attach_set_plan(
            analyzer,
            node,
            ResolvedSetOperation(
                SetAction.UPDATE,
                astx.NoneType(),
                key,
                (receiver, value),
                code=opcode,
            ),
        )
    return True
