"""
title: Test callable ASTx objects.
"""

import pytest

from typeguard import TypeCheckError

import astx

from astx.blocks import Block
from astx.callables import (
    Argument,
    Arguments,
    AwaitExpr,
    FunctionAsyncDef,
    FunctionCall,
    FunctionDef,
    FunctionPrototype,
    FunctionReturn,
    LambdaExpr,
    YieldExpr,
    YieldFromExpr,
    YieldStmt,
)
from astx.data import Identifier, InlineVariableDeclaration, Variable
from astx.flows import WhileStmt
from astx.literals.numeric import LiteralInt32
from astx.modifiers import ScopeKind, VisibilityKind
from astx.subscript import SubscriptExpr
from astx.types.numeric import Int32
from astx.types.operators import BinaryOp, UnaryOp
from astx.viz import visualize_image


def test_functiondef_creation_with_no_modifiers() -> None:
    """
    title: Test function creation with no modifiers.
    """
    var_a = Argument("a", type_=Int32(), default=LiteralInt32(1))
    var_b = Argument("b", type_=Int32(), default=LiteralInt32(1))

    proto = FunctionPrototype(
        name="add",
        args=Arguments(var_a, var_b),
        return_type=Int32(),
    )

    with pytest.raises(Exception):
        proto.get_struct()

    fn_block = Block()
    fn = FunctionDef(prototype=proto, body=fn_block)

    assert str(fn)
    assert fn.get_struct()
    assert fn.get_struct(simplified=True)

    visualize_image(fn.get_struct())


def test_argument_binding_policy_is_language_independent() -> None:
    """
    title: Argument defaults stay constant while frontends may choose a policy.
    """
    default = Argument("value", Int32())
    assert default.mutability is astx.MutabilityKind.constant
    for policy in astx.MutabilityKind:
        argument = Argument("value", Int32(), mutability=policy)
        assert argument.mutability is policy


def test_callable_parameter_modes() -> None:
    """
    title: Preserve positional construction and validate keyword-only slots.
    """
    positional = astx.CallableType((Int32(),), Int32())
    assert positional.binding_parameters()[0].positional_only
    mixed = astx.CallableType(
        (Int32(), Int32()), Int32(), keyword_labels=(None, "limit")
    )
    first, second = mixed.binding_parameters()
    assert first.positional_only and second.keyword_only
    assert second.name == "limit"
    assert isinstance(second.default, astx.Undefined)
    for labels in [("limit", None), ("limit", "limit"), ("", None), ()]:
        with pytest.raises(ValueError):
            astx.CallableType(
                (Int32(), Int32()), Int32(), keyword_labels=labels
            )

    captured = astx.CallableType(
        (Int32(), Int32()),
        Int32(),
        captured_slots=(("x", "either", True), ("limit", "keyword", False)),
    )
    x, limit = captured.binding_parameters()
    assert not x.positional_only and not x.keyword_only
    assert limit.keyword_only and not isinstance(limit.default, astx.Undefined)
    for slot in [("", "either", True), ("x", "unknown", True)]:
        with pytest.raises(ValueError, match="name or mode"):
            astx.CallableType((Int32(),), Int32(), captured_slots=(slot,))


def test_functiondef_creation_with_modifiers() -> None:
    """
    title: Test function creation with modifiers.
    """
    var_a = Argument("a", type_=Int32(), default=LiteralInt32(1))
    var_b = Argument("b", type_=Int32(), default=LiteralInt32(1))
    proto = FunctionPrototype(
        name="add",
        args=Arguments(var_a, var_b),
        return_type=Int32(),
        visibility=VisibilityKind.public,
        scope=ScopeKind.global_,
    )
    fn_block = Block()
    fn = FunctionDef(prototype=proto, body=fn_block)

    assert str(fn)
    assert fn.get_struct()
    assert fn.get_struct(simplified=True)

    visualize_image(fn.get_struct())


def test_function_call() -> None:
    """
    title: Test the FunctionCall class.
    """
    var_a = Argument("a", type_=Int32(), default=LiteralInt32(1))
    var_b = Argument("b", type_=Int32(), default=LiteralInt32(1))
    proto = FunctionPrototype(
        name="add",
        args=Arguments(var_a, var_b),
        return_type=Int32(),
        visibility=VisibilityKind.public,
        scope=ScopeKind.global_,
    )
    fn_block = Block()
    fn = FunctionDef(prototype=proto, body=fn_block)

    lit_int32_1 = LiteralInt32(1)

    fn_call = FunctionCall(fn=fn, args=(lit_int32_1,))

    assert hash(fn_call) == hash(fn(args=(lit_int32_1,)))
    assert fn_call.get_struct()
    assert fn_call.get_struct(simplified=True)


def test_function_return() -> None:
    """
    title: Test the FunctionReturn class.
    """
    fn_return = FunctionReturn(LiteralInt32(0))

    assert str(fn_return)
    assert fn_return.get_struct()
    assert fn_return.get_struct(simplified=True)


def test_function_return_accepts_subscript_expression() -> None:
    """
    title: Subscript expressions are value expressions valid in returns.
    """
    subscript = SubscriptExpr(Identifier("values"), LiteralInt32(0))
    fn_return = FunctionReturn(subscript)
    assert fn_return.value is subscript


def test_lambdaexpr() -> None:
    """
    title: Test the LambdaExpr class.
    """
    params = Arguments(Argument(name="x", type_=Int32()))
    body = BinaryOp(op_code="+", lhs=Variable(name="x"), rhs=LiteralInt32(1))
    lambda_expr = LambdaExpr(params=params, body=body)

    assert str(lambda_expr)
    assert lambda_expr.get_struct()
    assert lambda_expr.get_struct(simplified=True)


def test_lambdaexpr_noparams() -> None:
    """
    title: Test the LambdaExpr class without params.
    """
    body = LiteralInt32(1)
    lambda_expr = LambdaExpr(body=body)

    assert str(lambda_expr)
    assert lambda_expr.get_struct()
    assert lambda_expr.get_struct(simplified=True)


def test_functionasync_creation_with_no_modifiers() -> None:
    """
    title: Test async function creation with no modifiers.
    """
    var_a = Argument("a", type_=Int32(), default=LiteralInt32(1))
    var_b = Argument("b", type_=Int32(), default=LiteralInt32(1))

    proto = FunctionPrototype(
        name="add",
        args=Arguments(var_a, var_b),
        return_type=Int32(),
    )

    with pytest.raises(Exception):
        proto.get_struct()

    fn_block = Block()
    fn = FunctionAsyncDef(prototype=proto, body=fn_block)

    assert str(fn)
    assert fn.get_struct()
    assert fn.get_struct(simplified=True)

    visualize_image(fn.get_struct())


def test_await_expr() -> None:
    """
    title: Test `AwaitExpr` class.
    """
    await_expr = AwaitExpr(value=LiteralInt32(1))

    assert str(await_expr)
    assert await_expr.get_struct()
    assert await_expr.get_struct(simplified=True)
    visualize_image(await_expr.get_struct())


def test_yield_expr() -> None:
    """
    title: Test `YieldExpr` class.
    """
    yield_expr = YieldExpr(value=LiteralInt32(1))

    assert str(yield_expr)
    assert yield_expr.get_struct()
    assert yield_expr.get_struct(simplified=True)
    visualize_image(yield_expr.get_struct())


def test_yieldfrom_expr() -> None:
    """
    title: Test `YieldFromExpr` class.
    """
    yieldfrom_expr = YieldFromExpr(value=LiteralInt32(1))

    assert str(yieldfrom_expr)
    assert yieldfrom_expr.get_struct()
    assert yieldfrom_expr.get_struct(simplified=True)
    visualize_image(yieldfrom_expr.get_struct())


def test_yield_stmt_basic() -> None:
    """
    title: Test basic YieldStmt without a value.
    """
    yield_stmt = YieldStmt()

    assert str(yield_stmt) == "YieldStmt"
    assert yield_stmt.get_struct()
    assert yield_stmt.get_struct(simplified=True)
    visualize_image(yield_stmt.get_struct())


def test_yield_stmt_with_value() -> None:
    """
    title: Test YieldStmt with a literal value.
    """
    yield_stmt = YieldStmt(value=LiteralInt32(42))

    assert str(yield_stmt)
    assert yield_stmt.get_struct()
    assert yield_stmt.get_struct(simplified=True)
    visualize_image(yield_stmt.get_struct())


def test_yield_stmt_with_expression() -> None:
    """
    title: Test YieldStmt with a complex expression.
    """
    var_x = Variable("x")
    expr = BinaryOp(op_code="+", lhs=var_x, rhs=LiteralInt32(1))
    yield_stmt = YieldStmt(value=expr)

    assert str(yield_stmt)
    assert yield_stmt.get_struct()
    assert yield_stmt.get_struct(simplified=True)
    visualize_image(yield_stmt.get_struct())


def test_yield_stmt_in_generator_block() -> None:
    """
    title: Test YieldStmt as part of a generator function block.
    """
    EXPECTED_BLOCK_LENGTH = 2

    gen_block = Block(name="generator_body")

    counter_decl = InlineVariableDeclaration(
        "i", type_=Int32(), value=LiteralInt32(0)
    )
    gen_block.append(counter_decl)

    i_var = Variable("i")
    condition = BinaryOp(
        op_code="<",
        lhs=i_var,
        rhs=LiteralInt32(5),
    )

    while_block = Block()
    while_block.append(YieldStmt(i_var))
    while_block.append(UnaryOp("++", i_var))

    while_stmt = WhileStmt(condition=condition, body=while_block)
    gen_block.append(while_stmt)

    assert len(gen_block) == EXPECTED_BLOCK_LENGTH
    assert isinstance(gen_block[1], WhileStmt)
    assert str(gen_block[1].body[0])
    visualize_image(gen_block.get_struct())


def test_keyword_call_model_preserves_order_and_validates_items() -> None:
    """
    title: Named arguments preserve order and validate every collection item.
    """
    keywords = (
        astx.KeywordArgument("mode", astx.LiteralString("r")),
        astx.KeywordArgument("file", astx.LiteralString("input.txt")),
    )
    call = FunctionCall("open", [], keywords=keywords)
    assert call.keywords == keywords
    assert "Keywords" in str(call.get_struct())
    assert str(call).index("mode=") < str(call).index("file=")
    assert keywords[0].get_struct(simplified=True)
    with pytest.raises(TypeCheckError):
        astx.KeywordArgument("file", "not an expression")  # type: ignore[arg-type]
    with pytest.raises(TypeCheckError):
        FunctionCall("open", [], keywords=(keywords[0], 123))  # type: ignore[arg-type]


def test_template_parameter_default() -> None:
    """
    title: Direct AST construction retains the same universal constraint.
    """
    param = astx.TemplateParam("T")
    explicit = astx.TemplateParam("T", astx.UniversalTypeBound())
    assert param.bound is not explicit.bound
    assert param.bound.get_struct(True) == explicit.bound.get_struct(True)
    prototype = FunctionPrototype("f", Arguments(), astx.Int32())
    astx.set_template_params(prototype, (param,))
    rendered = FunctionDef(prototype, Block()).to_yaml(simplified=True)
    assert "UNIVERSAL-TYPE-BOUND" in rendered
    with pytest.raises(ValueError, match="requires a name"):
        astx.TemplateParam("")
    with pytest.raises(TypeError, match="bound must be a type"):
        astx.TemplateParam("T", "Type")  # type: ignore[arg-type]
