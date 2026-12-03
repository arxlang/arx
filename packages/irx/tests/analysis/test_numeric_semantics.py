"""
title: Tests for scalar numeric semantics.
"""

from __future__ import annotations

import astx
import pytest

from irx.analysis import SemanticError, analyze
from irx.analysis.numeric_literals import numeric_constant
from irx.diagnostics import DiagnosticCodes


@pytest.mark.parametrize(
    "left,right,expected", [(-19, 5, -4), (19, -5, 4), (-19, -5, -4)]
)
def test_constant_remainder_truncates(
    left: int, right: int, expected: int
) -> None:
    """
    title: Constant remainder uses the dividend sign, not Python floor modulo.
    parameters:
      left: Left operand.
      right: Right operand.
      expected: Expected result for this case.
    """
    expression = astx.BinaryOp(
        "%", astx.LiteralInt32(left), astx.LiteralInt32(right)
    )
    analyze(expression)
    assert numeric_constant(expression) == expected


@pytest.mark.parametrize(
    "operand",
    [
        astx.LiteralBoolean(True),
        astx.LiteralList([astx.LiteralInt32(1), astx.LiteralInt32(2)]),
        astx.TensorLiteral(
            [astx.LiteralInt32(1)], element_type=astx.Int32(), shape=(1,)
        ),
        astx.Cast(astx.LiteralInt32(1), astx.NullableType(astx.Int32())),
    ],
)
def test_remainder_requires_numeric_scalars(operand: astx.DataType) -> None:
    """
    title: Unsupported remainder domains fail before scalar LLVM lowering.
    parameters:
      operand: Operand.
    """
    with pytest.raises(SemanticError, match="non-nullable numeric scalars"):
        analyze(astx.BinaryOp("%", operand, astx.LiteralInt32(2)))


@pytest.mark.parametrize(
    "operator,expected", [("&", 255), ("|", -1), ("^", -256)]
)
def test_integer_bitwise_promotes_and_folds(
    operator: str, expected: int
) -> None:
    """
    title: Promote mixed signedness before folding a bitwise operation.
    parameters:
      operator: Bitwise operator.
      expected: Expected value after promotion and folding.
    """
    expression = astx.BinaryOp(
        operator, astx.LiteralInt8(-1), astx.LiteralUInt8(255)
    )
    analyze(expression)
    plan = getattr(expression, "semantic").resolved_operator
    assert type(plan.computation_type) is astx.Int16
    assert type(plan.result_type) is astx.Int16
    assert numeric_constant(expression) == expected


@pytest.mark.parametrize(
    "operand",
    [
        astx.LiteralBoolean(True),
        astx.LiteralFloat32(2.0),
        astx.LiteralUTF8String("mask"),
        astx.LiteralList([astx.LiteralInt32(1)]),
        astx.Cast(astx.LiteralInt32(1), astx.NullableType(astx.Int32())),
    ],
)
@pytest.mark.parametrize("operator", ["&", "|", "^", "~"])
def test_integer_bitwise_rejects_other_scalar_domains(
    operand: astx.DataType, operator: str
) -> None:
    """
    title: Reject unsupported bitwise scalar domains during analysis.
    parameters:
      operand: Operand to reject.
      operator: Bitwise operator.
    """
    expression = (
        astx.UnaryOp(operator, operand)
        if operator == "~"
        else astx.BinaryOp(operator, operand, astx.LiteralInt32(2))
    )
    with pytest.raises(SemanticError, match=r"requires .*fixed-width integer"):
        analyze(expression)


def test_unsupported_unary_operator_fails_analysis() -> None:
    """
    title: Reject a malformed unary node before lowering.
    """
    expression = astx.UnaryOp("=", astx.LiteralInt32(1))
    with pytest.raises(SemanticError, match="unsupported unary operator"):
        analyze(expression)


def test_integer_xor_rejects_incompatible_integer_domains() -> None:
    """
    title: Require a lossless common integer type for XOR.
    """
    with pytest.raises(SemanticError, match="no lossless common type"):
        analyze(
            astx.BinaryOp("^", astx.LiteralInt64(1), astx.LiteralUInt64(2))
        )


def test_right_shift_preserves_left_type_and_folds() -> None:
    """
    title: Use the left integer domain with an independently typed count.
    """
    expression = astx.BinaryOp(
        ">>", astx.LiteralInt8(-24), astx.LiteralUInt64(3)
    )
    analyze(expression)
    plan = getattr(expression, "semantic").resolved_operator
    assert type(plan.result_type) is astx.Int8
    assert type(plan.rhs_type) is astx.UInt64
    assert not plan.flags.unsigned
    expected = -3
    assert numeric_constant(expression) == expected


@pytest.mark.parametrize("operator", ["<<", ">>"])
@pytest.mark.parametrize("count", [-1, 8, 256])
def test_shift_rejects_invalid_constant_counts(
    operator: str, count: int
) -> None:
    """
    title: Check the full constant count against the left operand width.
    parameters:
      operator: Shift operator.
      count: Invalid shift count.
    """
    expression = astx.BinaryOp(
        operator, astx.LiteralUInt8(128), astx.LiteralInt64(count)
    )
    with pytest.raises(SemanticError, match="constant shift count"):
        analyze(expression)


@pytest.mark.parametrize(
    "expression,expected",
    [
        (astx.UnaryOp("~", astx.LiteralUInt8(0)), 255),
        (astx.UnaryOp("~", astx.LiteralInt8(0)), -1),
        (
            astx.BinaryOp("<<", astx.LiteralInt8(127), astx.LiteralUInt64(1)),
            -2,
        ),
        (astx.BinaryOp("<<", astx.LiteralUInt8(128), astx.LiteralInt8(1)), 0),
    ],
)
def test_bitwise_folding_preserves_width(
    expression: astx.UnaryOp | astx.BinaryOp, expected: int
) -> None:
    """
    title: Match fixed-width LLVM semantics when folding integer operations.
    parameters:
      expression: Bitwise complement or left shift.
      expected: Result interpreted in the operand's type.
    """
    analyze(expression)
    assert numeric_constant(expression) == expected


@pytest.mark.parametrize(
    "operand",
    [
        astx.LiteralBoolean(True),
        astx.LiteralFloat32(2.0),
        astx.LiteralList([astx.LiteralInt32(1)]),
        astx.Cast(astx.LiteralInt32(1), astx.NullableType(astx.Int32())),
    ],
)
def test_right_shift_rejects_other_domains(operand: astx.DataType) -> None:
    """
    title: Reject unsupported values and counts before lowering.
    parameters:
      operand: Operand outside the integer scalar domain.
    """
    integer = astx.LiteralInt32(2)
    for lhs, rhs in ((operand, integer), (integer, operand)):
        with pytest.raises(
            SemanticError, match="requires fixed-width integer"
        ):
            analyze(astx.BinaryOp(">>", lhs, rhs))


def _semantic_type(node: astx.AST) -> astx.DataType | None:
    """
    title: Return the resolved semantic type attached to one node.
    parameters:
      node: Syntax node to process.
    returns: The resolved semantic type attached to one node.
    """
    return getattr(getattr(node, "semantic", None), "resolved_type", None)


def test_analyze_promotes_int32_and_float32_to_float64() -> None:
    """
    title: Mixed int32 and float32 arithmetic should promote to float64.
    """
    expr = astx.BinaryOp(
        "+",
        astx.LiteralInt32(1),
        astx.LiteralFloat32(2.0),
    )

    analyze(expr)

    resolved_type = _semantic_type(expr)
    assert resolved_type is not None
    assert resolved_type.__class__ is astx.Float64


def test_analyze_marks_signed_result_when_signed_operand_is_wider() -> None:
    """
    title: Wider signed integers should keep signed semantics against unsigned.
    """
    expr = astx.BinaryOp(
        "/",
        astx.LiteralInt32(9),
        astx.LiteralUInt16(2),
    )

    analyze(expr)

    semantic = getattr(expr, "semantic")
    assert semantic.resolved_type.__class__ is astx.Int32
    assert semantic.semantic_flags.unsigned is False


def test_mixed_comparison_uses_lossless_signed_domain() -> None:
    """
    title: Mixed integer comparisons use a signed domain containing both
      operands.
    """
    expr = astx.BinaryOp(
        ">",
        astx.LiteralInt16(-1),
        astx.LiteralUInt32(1),
    )

    analyze(expr)

    semantic = getattr(expr, "semantic")
    assert semantic.resolved_type.__class__ is astx.Boolean
    assert semantic.semantic_flags.unsigned is False


@pytest.mark.parametrize(
    "operator,left,right,message",
    [
        ("<", astx.LiteralBoolean(False), astx.LiteralString("a"), "Boolean"),
        ("<=", astx.LiteralString("a"), astx.LiteralString("b"), "String"),
        (">=", astx.LiteralBoolean(False), astx.LiteralInt32(1), "Int32"),
        ("!=", astx.LiteralString("a"), astx.LiteralInt32(1), "Int32"),
        (
            ">",
            astx.LiteralInt64(-1),
            astx.LiteralUInt64(1),
            "no lossless common type",
        ),
    ],
)
def test_invalid_comparison_operands(
    operator: str, left: astx.Literal, right: astx.Literal, message: str
) -> None:
    """
    title: Unsupported comparison domains fail during semantic analysis.
    parameters:
      operator: Comparison operator.
      left: Left operand.
      right: Right operand.
      message: Expected diagnostic text.
    """
    with pytest.raises(SemanticError) as error:
        analyze(astx.BinaryOp(operator, left, right))
    (diagnostic,) = error.value.diagnostics.diagnostics
    assert diagnostic.code == DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    assert message in diagnostic.message


def test_analyze_widens_at_equal_width_boundary() -> None:
    """
    title: Equal-width signed and unsigned integers require a wider signed
      type.
    """
    expr = astx.BinaryOp(
        "+",
        astx.LiteralInt32(-1),
        astx.LiteralUInt32(1),
    )

    analyze(expr)

    semantic = getattr(expr, "semantic")
    assert semantic.resolved_type.__class__ is astx.Int64
    assert semantic.semantic_flags.unsigned is False


def test_analyze_rejects_implicit_signed_to_unsigned_assignment() -> None:
    """
    title: Implicit signed-to-unsigned assignment should require an explicit
      cast.
    """
    module = astx.Module()
    proto = astx.FunctionPrototype(
        "main",
        args=astx.Arguments(),
        return_type=astx.Int32(),
    )
    body = astx.Block()
    body.append(
        astx.VariableDeclaration(
            name="value",
            type_=astx.UInt32(),
            value=astx.LiteralInt32(1),
        )
    )
    body.append(astx.FunctionReturn(astx.LiteralInt32(0)))
    module.block.append(astx.FunctionDef(prototype=proto, body=body))

    with pytest.raises(
        SemanticError,
        match="cannot assign Int32 to 'value' of type UInt32",
    ):
        analyze(module)


def test_rejects_implicit_unsigned_to_same_width_signed_assignment() -> None:
    """
    title: Unsigned integers need a strictly wider signed target implicitly.
    """
    module = astx.Module()
    proto = astx.FunctionPrototype(
        "main",
        args=astx.Arguments(),
        return_type=astx.Int32(),
    )
    body = astx.Block()
    body.append(
        astx.VariableDeclaration(
            name="value",
            type_=astx.Int32(),
            value=astx.LiteralUInt32(1),
        )
    )
    body.append(astx.FunctionReturn(astx.LiteralInt32(0)))
    module.block.append(astx.FunctionDef(prototype=proto, body=body))

    with pytest.raises(
        SemanticError,
        match="cannot assign UInt32 to 'value' of type Int32",
    ):
        analyze(module)


def test_analyze_rejects_explicit_string_to_int_cast() -> None:
    """
    title: Non-numeric explicit casts should still be rejected semantically.
    """
    expr = astx.Cast(
        value=astx.LiteralString("7"),
        target_type=astx.Int32(),
    )

    with pytest.raises(
        SemanticError,
        match="unsupported cast from String to Int32",
    ):
        analyze(expr)
