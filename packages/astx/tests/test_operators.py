"""
title: Tests for operators.
"""

from typing import cast

import pytest

from typeguard import TypeCheckError

import astx

from astx.base import ASTKind
from astx.data import Identifier, Variable
from astx.literals.numeric import LiteralInt32
from astx.operators import (
    AssignmentExpr,
    AugAssign,
    OpCodeAugAssign,
    VariableAssignment,
)
from astx.viz import visualize_image


def test_assignment_expr() -> None:
    """
    title: Test `AssignmentExpr` class.
    """
    var_a = Variable(name="a")
    var_b = Variable(name="b")

    assign_expr = AssignmentExpr(targets=[var_a, var_b], value=LiteralInt32(1))

    assert str(assign_expr)
    assert assign_expr.get_struct()
    assert assign_expr.get_struct(simplified=True)
    visualize_image(assign_expr.get_struct())


def test_variable_assign() -> None:
    """
    title: Test function creation with modifiers.
    """
    assign_a = VariableAssignment("a", value=LiteralInt32(1))

    assert str(assign_a)
    assert assign_a.get_struct()
    assert assign_a.get_struct(simplified=True)

    visualize_image(assign_a.get_struct())


def test_and_op() -> None:
    """
    title: Test AndOp.
    """
    lhs = astx.LiteralBoolean(True)
    rhs = astx.LiteralBoolean(False)
    op = astx.AndOp(lhs=lhs, rhs=rhs)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    assert op.get_struct() == (lhs & rhs).get_struct()
    visualize_image(op.get_struct())


def test_or_op() -> None:
    """
    title: Test OrOp.
    """
    lhs = astx.LiteralBoolean(True)
    rhs = astx.LiteralBoolean(False)
    op = astx.OrOp(lhs=lhs, rhs=rhs)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    assert op.get_struct() == (lhs | rhs).get_struct()
    visualize_image(op.get_struct())


def test_xor_op() -> None:
    """
    title: Test XorOp.
    """
    lhs = astx.LiteralBoolean(True)
    rhs = astx.LiteralBoolean(False)
    op = astx.XorOp(lhs=lhs, rhs=rhs)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    assert op.get_struct() == (lhs ^ rhs).get_struct()
    visualize_image(op.get_struct())


def test_nand_op() -> None:
    """
    title: Test NandOp.
    """
    lhs = astx.LiteralBoolean(True)
    rhs = astx.LiteralBoolean(False)
    op = astx.NandOp(lhs=lhs, rhs=rhs)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    visualize_image(op.get_struct())


def test_nor_op() -> None:
    """
    title: Test NorOp.
    """
    lhs = astx.LiteralBoolean(True)
    rhs = astx.LiteralBoolean(False)
    op = astx.NorOp(lhs=lhs, rhs=rhs)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    visualize_image(op.get_struct())


def test_xnor_op() -> None:
    """
    title: Test XnorOp.
    """
    lhs = astx.LiteralBoolean(True)
    rhs = astx.LiteralBoolean(False)
    op = astx.XnorOp(lhs=lhs, rhs=rhs)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    visualize_image(op.get_struct())


def test_not_op() -> None:
    """
    title: Test NotOp.
    """
    operand = astx.LiteralBoolean(True)
    op = astx.NotOp(operand=operand)

    assert str(op)
    assert op.get_struct()
    assert op.get_struct(simplified=True)
    visualize_image(op.get_struct())


@pytest.mark.parametrize(
    "operator, value",
    [
        ("+=", 10),
        ("-=", 5),
        ("*=", 3),
        ("/=", 2),
        ("//=", 2),
        ("%=", 4),
        ("**=", 2),
        ("&=", 6),
        ("|=", 3),
        ("^=", 1),
        ("<<=", 1),
        (">>=", 2),
    ],
)
def test_aug_assign_operations(operator: OpCodeAugAssign, value: int) -> None:
    """
    title: Test all augmented assignment operators using parametrize.
    parameters:
      operator: Operator to apply.
      value: Value to process.
    """
    var_x = astx.Identifier(name="x")
    literal_value = LiteralInt32(value)
    aug_assign = AugAssign(var_x, operator, literal_value)

    assert str(aug_assign) == f"AugAssign[{operator}]"
    assert aug_assign.get_struct()
    assert aug_assign.get_struct(simplified=True)


@pytest.mark.parametrize(
    "target, operator, value",
    [
        (LiteralInt32(1), "+=", LiteralInt32(2)),
        (
            astx.SubscriptExpr(Identifier("obj"), index=LiteralInt32(0)),
            "+=",
            LiteralInt32(2),
        ),
        (Identifier("x"), "=", LiteralInt32(2)),
        (Identifier("x"), "+=", astx.Block()),
    ],
)
def test_aug_assign_rejects_invalid_runtime_inputs(
    target: object, operator: str, value: object
) -> None:
    """
    title: Compound nodes enforce target, opcode, and value contracts.
    parameters:
      target: Destination of the operation.
      operator: Operator to apply.
      value: Value to process.
    """
    with pytest.raises(TypeCheckError):
        AugAssign(
            cast(Identifier, target),
            cast(OpCodeAugAssign, operator),
            cast(astx.DataType, value),
        )


def test_starred_creation() -> None:
    """
    title: Test creating a Starred operator.
    """
    var = astx.Variable(name="args")
    starred = astx.Starred(value=var)
    assert starred.value == var
    assert starred.kind == ASTKind.StarredKind
    assert str(starred) == "Starred[*](Variable[args])"

    # Test structure
    struct = starred.get_struct()
    assert struct is not None
    simplified_struct = starred.get_struct(simplified=True)
    assert simplified_struct is not None


def test_starred_with_different_expressions() -> None:
    """
    title: Test Starred with different types of expressions.
    """
    # Test with Identifier
    ident = Identifier("a")
    starred_ident = astx.Starred(value=ident)
    assert starred_ident.kind == ASTKind.StarredKind
    assert starred_ident.get_struct() is not None

    # Test with Literal
    lit = LiteralInt32(42)
    starred_lit = astx.Starred(value=lit)
    assert str(starred_lit) == "Starred[*](LiteralInt32(42))"
    assert starred_lit.get_struct() is not None

    # Test with Variable
    var = Variable(name="x")
    starred_var = astx.Starred(value=var)
    assert str(starred_var) == "Starred[*](Variable[x])"
    assert starred_var.get_struct() is not None
