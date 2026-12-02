"""
title: Test analyzed temporal literal values and their LLVM representation.
"""

import astx
import pytest

from irx.analysis import SemanticError
from irx.builder import Builder
from llvmlite import binding as llvm

from .conftest import make_main_module

TemporalLiteral = (
    astx.LiteralDate
    | astx.LiteralTime
    | astx.LiteralDateTime
    | astx.LiteralTimestamp
)


@pytest.mark.parametrize(
    ("literal", "bits", "physical"),
    [
        (astx.LiteralDate("1969-12-31"), 32, -1),
        (astx.LiteralTime("00:00:00"), 64, 0),
        (astx.LiteralTime("08:15"), 64, 29_700_000_000),
        (astx.LiteralTime("12:34:56.789"), 64, 45_296_789_000),
        (astx.LiteralDateTime("1970-01-01 00:01"), 64, 60_000_000),
        (astx.LiteralDateTime("1969-12-31T23:59:59.9"), 64, -100_000),
        (astx.LiteralTimestamp("1970-01-01T00:00:00"), 64, 0),
        (astx.LiteralTimestamp("1970-01-01T00:59:59.999999+01:00"), 64, -1),
        (astx.LiteralTimestamp("1970-01-01T00:00:00.5Z"), 64, 500_000),
    ],
)
def test_temporal_literal_value(
    literal: TemporalLiteral, bits: int, physical: int
) -> None:
    """
    title: Lower an analyzed literal to the expected signed integer.
    parameters:
      literal: Temporal value to return.
      bits: Width of the LLVM return type.
      physical: Expected integer representation.
    """
    module = astx.Module()
    prototype = astx.FunctionPrototype(
        "sample", args=astx.Arguments(), return_type=literal.type_
    )
    body = astx.Block()
    body.append(astx.FunctionReturn(literal))
    module.block.append(astx.FunctionDef(prototype=prototype, body=body))

    ir_text = Builder().translate(module)
    llvm.parse_assembly(ir_text).verify()
    assert f'store i{bits} {physical}, i{bits}* %"result_out"' in ir_text


@pytest.mark.parametrize(
    "literal",
    [
        astx.LiteralDate("1900-02-29"),
        astx.LiteralTime("25:00:00"),
        astx.LiteralTime("00:00:00.1234567"),
        astx.LiteralDateTime("2025-10-30T12:34:56Z"),
        astx.LiteralDateTime("2025-13-01T00:00:00"),
        astx.LiteralDateTime("2025-12-32T00:00:00"),
        astx.LiteralDateTime("2025-10-30T24:00:00"),
        astx.LiteralDateTime("2025-10-30T12:60:00"),
        astx.LiteralDateTime("2025-10-30T12:34:60"),
        astx.LiteralTimestamp("2025-02-30T00:00:00"),
        astx.LiteralTimestamp("2025-01-02T24:00:00"),
        astx.LiteralTimestamp("2025-01-02T03:04:05.123456789Z"),
        astx.LiteralTimestamp("2025-01-02T03:04:05+00:60"),
        astx.LiteralTimestamp("2025-01-02T03:04:05-00:00"),
        astx.LiteralTimestamp("0001-01-01T00:00:00+00:01"),
    ],
)
def test_invalid_temporal_literal(literal: TemporalLiteral) -> None:
    """
    title: Reject invalid values in semantic analysis.
    parameters:
      literal: Invalid calendar or clock value.
    """
    with pytest.raises(SemanticError):
        Builder().translate(
            make_main_module(
                literal, astx.FunctionReturn(astx.LiteralInt32(0))
            )
        )


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        (
            astx.BinaryOp(
                "<", astx.LiteralTime("00:00"), astx.LiteralInt64(1)
            ),
            "does not support operands",
        ),
        (
            astx.BinaryOp(
                "==",
                astx.LiteralDateTime("1970-01-01T00:00:00"),
                astx.LiteralTimestamp("1970-01-01T00:00:00"),
            ),
            "does not support operands",
        ),
        (
            astx.Cast(astx.LiteralInt64(0), astx.Timestamp()),
            "unsupported cast",
        ),
    ],
)
def test_temporal_values_retain_nominal_types(
    expression: astx.Expr, message: str
) -> None:
    """
    title: Reject mixed comparisons and untrusted storage casts.
    parameters:
      expression: Source expression with an invalid conversion.
      message: Expected diagnostic.
    """
    module = make_main_module(
        expression, astx.FunctionReturn(astx.LiteralInt32(0))
    )
    with pytest.raises(SemanticError, match=message):
        Builder().translate(module)
