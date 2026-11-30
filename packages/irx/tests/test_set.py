"""
title: Test constant set lowering and runtime set semantics.
"""

from __future__ import annotations

import re
import shutil

from typing import cast

import astx
import pytest

from irx.analysis import SemanticError, analyze
from irx.builder import Builder as LLVMBuilder
from irx.builder import Visitor as LLVMVisitor
from irx.builder.base import Builder
from irx.diagnostics import LoweringError
from llvmlite import ir

from .conftest import assert_build_succeeds, make_main_module

EXPECTED_SET_LENGTH = 2
EXPECTED_PROMOTED_WIDTH = 32
EXPECTED_WIDEST_SET_OP_WIDTH = 64
HAS_LITERAL_LIST = hasattr(astx, "LiteralList")


def _array_i32_values(const: ir.Constant) -> list[int]:
    """
    title: Extract i32-like values from array constant via regex (suite style).
    parameters:
      const: Const.
    returns: Extracted i32-like values from array constant via regex (suite
      style).
    """
    return [int(v) for v in re.findall(r"i\d+\s+(-?\d+)", str(const))]


def _make_visitor_in_function(
    builder_class: type[Builder],
) -> LLVMVisitor:
    """
    title: Return a visitor whose ir_builder is inside a live basic block.
    parameters:
      builder_class: Builder implementation under test.
    returns: A visitor whose ir_builder is inside a live basic block.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    fn_ty = ir.FunctionType(visitor._llvm.VOID_TYPE, [])
    fn = ir.Function(visitor._llvm.module, fn_ty, name="_test_dummy")
    bb = fn.append_basic_block("entry")
    visitor._llvm.ir_builder = ir.IRBuilder(bb)
    return visitor


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_literal_set_empty(builder_class: type[Builder]) -> None:
    """
    title: Empty set lowers to constant [0 x i32].
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    visitor.visit(astx.LiteralSet(elements=set()))
    const = visitor.result_stack.pop()

    assert isinstance(const, ir.Constant)
    assert isinstance(const.type, ir.ArrayType)
    assert const.type.count == 0
    assert const.type.element == ir.IntType(32)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_literal_set_homogeneous_ints(builder_class: type[Builder]) -> None:
    """
    title: Homogeneous integer constants lower to constant array [N x i32].
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    visitor.visit(
        astx.LiteralSet(
            elements={
                astx.LiteralInt32(1),
                astx.LiteralInt32(2),
                astx.LiteralInt32(3),
            }
        )
    )
    const = visitor.result_stack.pop()

    assert isinstance(const, ir.Constant)
    assert isinstance(const.type, ir.ArrayType)
    assert const.type.count == 3  # noqa: PLR2004
    assert const.type.element == ir.IntType(32)
    # Values should be deterministically sorted
    vals = _array_i32_values(const)
    assert vals == [1, 2, 3]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_literal_set_mixed_int_widths(builder_class: type[Builder]) -> None:
    """
    title: Mixed-width integer constants lower correctly.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    visitor.visit(
        astx.LiteralSet(elements={astx.LiteralInt16(1), astx.LiteralInt32(2)})
    )

    const = visitor.result_stack.pop()

    assert isinstance(const, ir.Constant)
    assert isinstance(const.type, ir.ArrayType)
    assert const.type.count == EXPECTED_SET_LENGTH

    # Check promoted type is i32 (widest type)
    assert isinstance(const.type.element, ir.IntType)
    assert const.type.element.width == EXPECTED_PROMOTED_WIDTH

    # Check values are correct after promotion
    vals = _array_i32_values(const)
    assert vals == [1, 2]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_literal_set_non_integer_unsupported(
    builder_class: type[Builder],
) -> None:
    """
    title: Non-integer homogeneous sets are not yet supported.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    with pytest.raises(TypeError, match="integer constants"):
        visitor.visit(
            astx.LiteralSet(
                elements={astx.LiteralFloat32(1.0), astx.LiteralFloat32(2.0)}
            )
        )


def _make_set(*vals: int) -> astx.LiteralSet:
    """
    title: Make set.
    parameters:
      vals:
        variadic: positional
        description: Vals.
    returns: 'Result of this operation: make set.'
    """
    return astx.LiteralSet(elements={astx.LiteralInt32(v) for v in vals})


def _set_values(const: ir.Value) -> list[int]:
    """
    title: Set values.
    parameters:
      const: Const.
    returns: 'Result of this operation: set values.'
    """
    return _array_i32_values(const)


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_set_union(builder_class: type[Builder]) -> None:
    """
    title: BinaryOp | on two LiteralSets produces their union.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(op_code="|", lhs=_make_set(1, 2), rhs=_make_set(2, 3))
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert isinstance(result.type, ir.ArrayType)
    assert _set_values(result) == [1, 2, 3]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_set_intersection(builder_class: type[Builder]) -> None:
    """
    title: BinaryOp & on two LiteralSets produces their intersection.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(
        op_code="&", lhs=_make_set(1, 2, 3), rhs=_make_set(2, 3, 4)
    )
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert _set_values(result) == [2, 3]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_set_difference(builder_class: type[Builder]) -> None:
    """
    title: BinaryOp - on two LiteralSets produces their difference.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(
        op_code="-", lhs=_make_set(1, 2, 3), rhs=_make_set(2, 3)
    )
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert _set_values(result) == [1]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_set_symmetric_difference(builder_class: type[Builder]) -> None:
    """
    title: BinaryOp ^ on two LiteralSets produces their symmetric difference.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(op_code="^", lhs=_make_set(1, 2), rhs=_make_set(2, 3))
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert _set_values(result) == [1, 3]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_set_disjoint_intersection_is_empty(
    builder_class: type[Builder],
) -> None:
    """
    title: Intersection of disjoint sets is an empty constant array.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(op_code="&", lhs=_make_set(1, 2), rhs=_make_set(3, 4))
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert isinstance(result.type, ir.ArrayType)
    assert result.type.count == 0


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_set_union_mixed_widths_in_function(
    builder_class: type[Builder],
) -> None:
    """
    title: Mixed-width set union stays constant in function context.
    parameters:
      builder_class: Builder implementation under test.
    """
    visitor = _make_visitor_in_function(builder_class)

    expr = astx.BinaryOp(
        op_code="|",
        lhs=astx.LiteralSet(
            elements={astx.LiteralInt16(1), astx.LiteralInt32(2)}
        ),
        rhs=astx.LiteralSet(
            elements={astx.LiteralInt32(2), astx.LiteralInt64(4)}
        ),
    )
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert isinstance(result.type, ir.ArrayType)
    assert isinstance(result.type.element, ir.IntType)
    assert result.type.element.width == EXPECTED_WIDEST_SET_OP_WIDTH
    assert _set_values(result) == [1, 2, 4]


@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_nested_set_binary_ops_preserve_set_semantics(
    builder_class: type[Builder],
) -> None:
    """
    title: Chained set binary ops keep using set semantics.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(
        op_code="-",
        lhs=astx.BinaryOp(
            op_code="|",
            lhs=_make_set(1, 2),
            rhs=_make_set(2, 3),
        ),
        rhs=_make_set(1),
    )
    visitor.visit(expr)
    result = visitor.result_stack.pop()

    assert isinstance(result, ir.Constant)
    assert _set_values(result) == [2, 3]


@pytest.mark.skipif(
    not HAS_LITERAL_LIST, reason="astx.LiteralList not available"
)
@pytest.mark.parametrize("builder_class", [LLVMBuilder])
def test_literal_list_binary_or_does_not_use_set_semantics(
    builder_class: type[Builder],
) -> None:
    """
    title: LiteralList operands do not opt into set binary operators.
    parameters:
      builder_class: Builder implementation under test.
    """
    builder = builder_class()
    visitor = cast(LLVMVisitor, builder.translator)
    visitor.result_stack.clear()

    expr = astx.BinaryOp(
        op_code="|",
        lhs=astx.LiteralList(
            elements=[astx.LiteralInt32(1), astx.LiteralInt32(2)]
        ),
        rhs=astx.LiteralList(
            elements=[astx.LiteralInt32(2), astx.LiteralInt32(3)]
        ),
    )

    with pytest.raises(LoweringError, match="or a set pair"):
        visitor.visit(expr)


def _integer_keys(*values: int) -> astx.SetExpr:
    """
    title: Build an ordered runtime set expression from integer keys.
    parameters:
      values:
        variadic: positional
        description: Keys supplied in evaluation order.
    returns: A runtime set expression.
    """
    return astx.SetExpr([astx.LiteralInt32(value) for value in values])


def _set_local(
    name: str,
    value: astx.Expr,
    key_type: astx.DataType | None = None,
) -> astx.VariableDeclaration:
    """
    title: Bind owned set storage in the generated entrypoint.
    parameters:
      name: Name of the set local.
      value: Runtime initializer.
      key_type: Explicit key type or Int32 by default.
    returns: The local declaration.
    """
    return astx.VariableDeclaration(
        name=name,
        type_=astx.RuntimeSetType(key_type or astx.Int32()),
        value=value,
        mutability=astx.MutabilityKind.mutable,
    )


def _set_call(
    receiver: str, method: str, *operands: astx.DataType
) -> astx.MethodCall:
    """
    title: Call an operation on a named runtime set.
    parameters:
      receiver: Local binding to operate on.
      method: Set method name.
      operands:
        variadic: positional
        description: Supplied arguments.
    returns: The method call node.
    """
    return astx.MethodCall(astx.Identifier(receiver), method, operands)


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires clang")
def test_runtime_set_algebra_from_ast() -> None:
    """
    title: Link set algebra, predicates and mutations directly from ASTx.
    """
    statements: list[astx.AST] = [
        _set_local("left", _integer_keys(1, 2, 1)),
        _set_local(
            "right",
            astx.FunctionCall(
                "set",
                [astx.ListExpr([astx.LiteralInt32(2), astx.LiteralInt32(3)])],
            ),
        ),
        _set_local("original", _set_call("left", "copy")),
    ]
    for method, operator, expected in (
        ("union", "|", (1, 2, 3)),
        ("intersection", "&", (2,)),
        ("difference", "-", (1,)),
        ("symmetric_difference", "^", (1, 3)),
    ):
        calls = (
            _set_call("left", method, astx.Identifier("right")),
            astx.BinaryOp(
                operator, astx.Identifier("left"), astx.Identifier("right")
            ),
        )
        statements.extend(
            astx.AssertStmt(
                astx.BinaryOp("==", result, _integer_keys(*expected))
            )
            for result in calls
        )

    for method, keys in (
        ("issuperset", (1,)),
        ("issubset", (1, 2, 3)),
        ("isdisjoint", (3, 4)),
    ):
        statements.append(
            astx.AssertStmt(_set_call("left", method, _integer_keys(*keys)))
        )
    statements.extend(
        [
            astx.AssertStmt(
                astx.CompareOp(
                    astx.LiteralInt32(2),
                    ["in", "<"],
                    [astx.Identifier("left"), _integer_keys(1, 2, 3)],
                )
            ),
            astx.AssertStmt(
                astx.BinaryOp(
                    "not in", astx.LiteralInt32(3), astx.Identifier("left")
                )
            ),
            astx.AssertStmt(
                _set_call("left", "contains", astx.LiteralInt32(1))
            ),
            astx.AugAssign(astx.Identifier("left"), "|=", _integer_keys(3)),
            _set_call("left", "intersection_update", _integer_keys(2, 3, 4)),
            _set_call("left", "difference_update", _integer_keys(3)),
            _set_call(
                "left", "symmetric_difference_update", _integer_keys(2, 4)
            ),
            _set_call("left", "update", _integer_keys(5)),
            _set_call("left", "remove", astx.LiteralInt32(4)),
            _set_call("left", "discard", astx.LiteralInt32(100)),
            astx.AssertStmt(
                astx.BinaryOp(
                    "==", _set_call("left", "pop"), astx.LiteralInt32(5)
                )
            ),
            astx.AssertStmt(_set_call("left", "is_empty")),
            astx.AssertStmt(
                astx.BinaryOp(
                    "!=", astx.Identifier("left"), astx.Identifier("original")
                )
            ),
            astx.AssertStmt(
                astx.BinaryOp(
                    "==", astx.Identifier("original"), _integer_keys(1, 2)
                )
            ),
            astx.FunctionReturn(astx.LiteralInt32(0)),
        ]
    )
    assert_build_succeeds(LLVMBuilder(), make_main_module(*statements))


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires clang")
def test_runtime_set_typed_keys_from_ast() -> None:
    """
    title: Verify Boolean key storage and preserve strings returned by pop.
    """
    empty = astx.FunctionCall("set", [])
    astx.set_template_args(empty, (astx.String(),))
    module = make_main_module(
        _set_local("words", empty, astx.String()),
        _set_call("words", "add", astx.LiteralString("word")),
        _set_local(
            "saved",
            astx.FunctionCall("set", [astx.Identifier("words")]),
            astx.String(),
        ),
        astx.VariableDeclaration(
            name="word", type_=astx.String(), value=_set_call("words", "pop")
        ),
        _set_call("words", "clear"),
        astx.AssertStmt(
            astx.BinaryOp(
                "==", astx.Identifier("word"), astx.LiteralString("word")
            )
        ),
        astx.AssertStmt(
            _set_call("saved", "contains", astx.Identifier("word"))
        ),
        _set_local(
            "flags",
            astx.FunctionCall(
                "set",
                [
                    astx.ListExpr(
                        [
                            astx.LiteralBoolean(True),
                            astx.LiteralBoolean(False),
                            astx.LiteralBoolean(True),
                        ]
                    )
                ],
            ),
            astx.Boolean(),
        ),
        astx.AssertStmt(
            astx.CompareOp(
                astx.LiteralBoolean(True),
                ["in", "!="],
                [
                    astx.Identifier("flags"),
                    astx.SetExpr([astx.LiteralBoolean(False)]),
                ],
            )
        ),
        _set_call("flags", "remove", astx.LiteralBoolean(True)),
        astx.AssertStmt(
            astx.BinaryOp(
                "==", _set_call("flags", "pop"), astx.LiteralBoolean(False)
            )
        ),
        astx.FunctionReturn(astx.LiteralInt32(0)),
    )
    assert_build_succeeds(LLVMBuilder(), module)


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        (astx.SetExpr([]), "set expression needs a concrete key type"),
        (
            astx.SetExpr([astx.LiteralFloat64(0.5)]),
            "set keys must be integers",
        ),
        (astx.FunctionCall("set", []), "annotate empty sets"),
        (
            astx.FunctionCall("set", [astx.LiteralInt32(1)]),
            "typed list or set",
        ),
        (
            astx.FunctionCall(
                "set", [astx.LiteralInt32(1), astx.LiteralInt32(2)]
            ),
            "zero or one positional",
        ),
        (_set_call("keys", "index"), "unknown set method"),
        (_set_call("keys", "add"), "set.add expects 1 positional arguments"),
        (
            astx.MethodCall(_integer_keys(1), "clear", []),
            "mutable local or exclusive set borrow",
        ),
        (
            astx.BinaryOp("+", astx.Identifier("keys"), _integer_keys(1)),
            "is not a set operator",
        ),
        (
            astx.BinaryOp("|", astx.Identifier("keys"), astx.LiteralInt32(1)),
            "matching set key types",
        ),
        (
            astx.BinaryOp(
                "in",
                astx.LiteralInt32(1),
                astx.ListExpr([astx.LiteralInt32(1)]),
            ),
            "membership requires a set on the right",
        ),
        (
            astx.AugAssign(astx.Identifier("keys"), "+=", _integer_keys(1)),
            "is not a set update",
        ),
    ],
)
def test_runtime_set_rejects_invalid_ast(
    expression: astx.AST, message: str
) -> None:
    """
    title: Reject unsupported runtime set operations at the semantic boundary.
    parameters:
      expression: Invalid AST operation to analyze.
      message: The expected diagnostic text.
    """
    module = make_main_module(
        _set_local("keys", _integer_keys(1)),
        expression,
        astx.FunctionReturn(astx.LiteralInt32(0)),
    )
    with pytest.raises(SemanticError, match=message):
        analyze(module)
