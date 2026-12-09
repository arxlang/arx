"""
title: Checked numeric source contracts at semantic, LLVM, and native
  boundaries.
"""

from __future__ import annotations

import math
import shutil
import subprocess

from pathlib import Path

import astx
import pytest

from arx.codegen import ArxBuilder
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.main import FileImportResolver, inject_ambient_builtin_imports
from arx.parser import Parser
from irx.analysis import SemanticError, analyze
from irx.analysis.module_interfaces import ParsedModule
from irx.builder.runtime.exceptions import (
    exception_record_env,
    parse_exception_output,
)
from irx.diagnostics import DiagnosticCodes
from llvmlite import binding as llvm
from public import private


@private
def numeric_program(body: str, definitions: str = "") -> str:
    """
    title: Build a documented source program with a dynamic main body.
    parameters:
      body: Statements forming the body.
      definitions: Definitions.
    returns: Constructed a documented source program with a dynamic main body.
    """
    return (
        "```\ntitle: Checked numeric acceptance\n```\n"
        + definitions
        + "fn main() -> i32:\n"
        + "\n".join("  " + line for line in body.splitlines())
        + "\n  return 0\n"
    )


@private
def translate_numeric(source: str) -> tuple[ArxBuilder, str]:
    """
    title: Translate through the normal frontend, module resolver,
      and analyzer.
    parameters:
      source: Source input to process.
    returns: 'Result of this operation: translate through the normal
      frontend, module resolver, and analyzer.'
    """
    ArxIO.string_to_buffer(source)
    module = Parser().parse(Lexer().lex(), "numeric_é")
    root = ParsedModule("numeric_é", inject_ambient_builtin_imports(module))
    builder = ArxBuilder()
    text = builder.translate_modules(root, FileImportResolver(()))
    llvm.parse_assembly(text).verify()
    return builder, text


@private
def compile_numeric(tmp_path: Path, source: str, optimization: int) -> Path:
    """
    title: Compile verified numeric LLVM once for isolated native executions.
    parameters:
      tmp_path: Temporary directory for this test.
      source: Source input to process.
      optimization: Optimization level.
    returns: 'Result of this operation: compile verified numeric LLVM once
      for isolated native executions.'
    """
    if shutil.which("clang") is None:
        pytest.skip("native numeric checks require clang")
    builder, text = translate_numeric(source)
    module = llvm.parse_assembly(text)
    tuning = llvm.create_pipeline_tuning_options(speed_level=optimization)
    with llvm.create_pass_builder(
        builder.translator.target_machine, tuning
    ) as passes:
        with passes.getModulePassManager() as manager:
            manager.run(module, passes)
    module.verify()
    executable = tmp_path / "numeric"
    builder._build_from_ir_result(str(module), str(executable), True, "auto")
    return executable


@private
def run_numeric(
    tmp_path: Path, body: str, optimization: int = 0, definitions: str = ""
) -> subprocess.CompletedProcess[str]:
    """
    title: Execute verified numeric source at the requested optimization.
    parameters:
      tmp_path: Temporary directory for this test.
      body: Statements forming the body.
      optimization: Optimization level.
      definitions: Definitions.
    returns: 'Result of this operation: execute verified numeric source
      at the requested optimization.'
    """
    executable = compile_numeric(
        tmp_path, numeric_program(body, definitions), optimization
    )
    return subprocess.run(
        [str(executable)],
        env=exception_record_env(),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )


@pytest.fixture(scope="module", params=[0, 3])
def compound_binary(
    tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest
) -> Path:
    """
    title: Compile compound success and recovery cases once per optimization.
    parameters:
      tmp_path_factory: Factory for shared temporary test directories.
      request: Fixture request providing the current test context.
    returns: 'Result of this operation: compile compound success and recovery
      cases once per optimization.'
    """
    definitions = """
fn rhs_once() -> i32:
  print("rhs once")
  return 2

fn recover(before: i32, rhs: i32, op: i32, expected: i32) -> none:
  value: i32 = before
  caught: i32 = 0
  try:
    if op == 0:
      value += rhs
    elif op == 1:
      value -= rhs
    elif op == 2:
      value *= rhs
    elif op == 3:
      value /= rhs
    elif op == 4:
      value %= rhs
    else:
      value += ++value
  except OverflowError:
    caught = 1
  except ZeroDivisionError:
    caught = 2
  if rhs == 0 and op >= 3 and op <= 4:
    assert caught == 2
  else:
    assert caught == 1
  assert value == expected
"""
    body = """start: i32 = 207
amount: i32 = 5
start -= amount
start %= 100
assert start == 2
x: i32 = 3
x += rhs_once()
assert x == 5
x = 3
x += ++x
assert x == 7
x -= 1 + 2
x *= 2
x /= 3
assert x == 2
x %= 2
assert x == 0
negative: i32 = -5
negative %= 3
assert negative == -2
negative /= 2
assert negative == -1
unsigned: u32 = 2147483648
unsigned /= cast(2, u8)
unsigned %= cast(3, u8)
unsigned += cast(3, u8)
unsigned -= cast(2, u8)
unsigned *= cast(2, u8)
assert unsigned == cast(4, u32)
floating: f64 = -5.5
floating %= 2.0
assert floating == -1.5
floating *= 2.0
floating += 5.0
floating /= 2.0
floating -= 0.5
assert floating == 0.5
floating %= 0.0
print(floating)
recover(2147483647, 1, 0, 2147483647)
recover(-2147483648, 1, 1, -2147483648)
recover(2147483647, 2, 2, 2147483647)
recover(9, 0, 3, 9)
recover(9, 0, 4, 9)
recover(-2147483648, -1, 3, -2147483648)
recover(-2147483648, -1, 4, -2147483648)
recover(1073741824, 0, 5, 1073741825)
small: u8 = 255
caught: i32 = 0
try:
  small += 1
except OverflowError:
  caught += 1
assert small == cast(255, u8)
wide: i32 = 300
target: i32 = 5
try:
  target += cast(wide, i8)
except OverflowError:
  caught += 1
assert target == 5
assert caught == 2
print("compound ok")"""
    return compile_numeric(
        tmp_path_factory.mktemp("compound"),
        numeric_program(body, definitions),
        request.param,
    )


def test_compound_execution_and_recovery(compound_binary: Path) -> None:
    """
    title: Compound operations preserve evaluation order and failure atomicity.
    parameters:
      compound_binary: Compound binary.
    """
    result = subprocess.run(
        [str(compound_binary)],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 3
    assert lines[0] == "rhs once"
    assert math.isnan(float(lines[1]))
    assert lines[2] == "compound ok"
    assert result.stderr == ""


@pytest.mark.parametrize("optimization", [0, 3])
def test_native_integer_bitwise_operators(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: Run fixed-width bitwise operators through LLVM and native code.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    body = """signed: i8 = -25
wide_count: u64 = 3
small: i8 = signed >> wide_count
assert small == -4
high: u64 = 9223372036854775808
narrow_count: i8 = 63
unsigned: u64 = high >> narrow_count
assert unsigned == 1
assert high >> 0 == high
sign_bit: i8 = cast(1, i8) << 7
assert sign_bit == -128
upper: u8 = 128
truncated: u8 = upper << wide_count
assert truncated == 0
mask: u8 = 255
negative: i8 = -1
intersection: i16 = negative & mask
union: i16 = negative | mask
difference: i16 = negative ^ mask
assert intersection == 255
assert union == -1
assert difference == -256
complement: u8 = ~upper
assert complement == 127
assert ~signed == 24
calls: i32 = 0
assert (++calls + 31) >> ++calls == 8
assert calls == 2
assert false and (1 >> -1 == 0) or true"""
    result = run_numeric(tmp_path, body, optimization)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("optimization", [0, 3])
def test_native_shifts_reject_invalid_counts(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: Reject negative, width-sized and wide counts before LLVM narrowing.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    source = numeric_program(
        """direction: i32 = getchar()
mode: i32 = getchar()
value: u8 = 128
if mode == 0:
  count: i64 = cast(mode, i64) - 1
  if direction == 0:
    print(value << count)
  else:
    print(value >> count)
else:
  wide: u64 = cast(mode, u64) * 8
  if direction == 0:
    print(value << wide)
  else:
    print(value >> wide)""",
        "extern getchar() -> i32\n",
    )
    executable = compile_numeric(tmp_path, source, optimization)
    for direction, operator, mode in (
        (direction, operator, mode)
        for direction, operator in enumerate(("<<", ">>"))
        for mode in (0, 1, 32)
    ):
        result = subprocess.run(
            [str(executable)],
            env=exception_record_env(),
            input=chr(direction) + chr(mode),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert result.returncode != 0
        assert result.stdout == ""
        report = parse_exception_output(result.stderr)
        assert report is not None
        assert report.type_name == "builtins.exceptions::class::OverflowError"
        assert report.code == "ARX-RUNTIME-ARITHMETIC-001"
        assert f"shift count for '{operator}' is out of range" in result.stderr


@pytest.fixture(scope="module", params=[0, 3])
def remainder_binary(
    tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest
) -> Path:
    """
    title: Reuse one native artifact per optimization for divisor
      failures.
    parameters:
      tmp_path_factory: Factory for shared temporary test directories.
      request: Fixture request providing the current test context.
    returns: 'Result of this operation: reuse one native artifact
      per optimization for divisor failures.'
    """
    source = numeric_program(
        """mode: i32 = getchar()
divisor: i64 = cast(mode, i64) - 1
if mode == 2:
  unsigned: u64 = 9
  zero: u64 = cast(mode - 2, u64)
  print(unsigned % zero)
else:
  minimum: i64 = -9223372036854775808
  print(minimum % divisor)
print(777)""",
        "extern getchar() -> i32\n",
    )
    return compile_numeric(
        tmp_path_factory.mktemp("remainder"), source, request.param
    )


@pytest.mark.parametrize(
    "mode,exception",
    [(0, "OverflowError"), (1, "ZeroDivisionError"), (2, "ZeroDivisionError")],
)
def test_remainder_failures(
    remainder_binary: Path, mode: int, exception: str
) -> None:
    """
    title: Remainder guards precede LLVM poison and output publication.
    parameters:
      remainder_binary: Remainder binary.
      mode: Selected processing mode.
      exception: Exception being handled.
    """
    result = subprocess.run(
        [str(remainder_binary)],
        env=exception_record_env(),
        input=chr(mode),
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    report = parse_exception_output(result.stderr)
    assert report is not None
    assert report.type_name == "builtins.exceptions::class::" + exception
    assert report.code == "ARX-RUNTIME-ARITHMETIC-001"


@pytest.mark.parametrize("optimization", [0, 3])
@pytest.mark.parametrize(
    "operator,unsigned,width",
    [
        ("+", False, 8),
        ("+", True, 32),
        ("-", False, 64),
        ("-", True, 8),
        ("*", False, 16),
        ("*", True, 64),
    ],
)
def test_native_integer_overflow(
    tmp_path: Path,
    optimization: int,
    width: int,
    unsigned: bool,
    operator: str,
) -> None:
    """
    title: Each signed/unsigned guard reports failure at
      O0 and O3.
    summary: IRx's checked-integer oracle covers the complete
      width/operator matrix. Here every width participates
      in representative frontend-to-runtime checks, including
      diagnostics and failure before output publication.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
      width: Bit width or display width.
      unsigned: Whether to use unsigned semantics.
      operator: Operator to apply.
    """
    name = f"{'u' if unsigned else 'i'}{width}"
    maximum = (1 << (width if unsigned else width - 1)) - 1
    minimum = 0 if unsigned else -(1 << (width - 1))
    left = minimum if operator == "-" else maximum
    right = 2 if operator == "*" else 1
    result = run_numeric(
        tmp_path,
        f"left: {name} = {left}\nright: {name} = {right}\n"
        f"left {operator} right\nprint(777)",
        optimization,
    )
    assert result.returncode != 0
    report = parse_exception_output(result.stderr)
    assert report is not None
    assert report.code == "ARX-RUNTIME-ARITHMETIC-001"
    assert report.type_name == "builtins.exceptions::class::OverflowError"
    assert report.source == "numeric_é"
    assert "777" not in result.stdout


@pytest.mark.parametrize("optimization", [0, 3])
@pytest.mark.parametrize(
    "body",
    [
        "value: i8 = -128\n-value",
        "value: u8 = 1\n-value",
        "value: u64 = 18446744073709551615\n++value",
        "value: i8 = 127\n++value",
        "value: u8 = 0\n--value",
        "value: i64 = -9223372036854775808\nvalue / -1",
        "value: i32 = 1\nvalue / 0",
        "value: i8 = -12\nmath.square(value)",
        "value: i8 = -12\ncast(math.square(value), i64)",
        "value: i32 = 46341\nmath.square(value)",
        "value: i64 = -9223372036854775808\nmath.abs(value)",
    ],
)
def test_native_arithmetic_failures(
    tmp_path: Path, optimization: int, body: str
) -> None:
    """
    title: Negation, mutation, division, and generic calls preserve checked
      intent.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
      body: Statements forming the body.
    """
    result = run_numeric(
        tmp_path, body, optimization, "import math from stdlib\n"
    )
    assert result.returncode != 0
    assert "ARX-RUNTIME-ARITHMETIC-001" in result.stderr


@pytest.mark.parametrize("optimization", [0, 3])
@pytest.mark.parametrize(
    "body",
    [
        "value: i32 = 128\ncast(value, i8)",
        "value: i8 = -1\ncast(value, u8)",
        "value: u64 = 18446744073709551615\ncast(value, i64)",
        "value: f64 = 9223372036854775808.0\ncast(value, i64)",
        "value: f64 = 18446744073709551616.0\ncast(value, u64)",
        "value: f64 = -1.0\ncast(value, u64)",
        "value: f64 = 0.0 / 0.0\ncast(value, i32)",
        "value: f64 = 1.0 / 0.0\ncast(value, i64)",
        "value: f64 = 10000000000000000000000000000000000000000.0\n"
        "cast(value, f32)",
        "value: u16 = 65535\ncast(value, f16)",
    ],
)
def test_native_conversion_failures(
    tmp_path: Path, optimization: int, body: str
) -> None:
    """
    title: Narrowing and floating conversions fail before unsafe
      LLVM instructions.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
      body: Statements forming the body.
    """
    result = run_numeric(tmp_path, body, optimization)
    assert result.returncode != 0
    assert "ARX-RUNTIME-CONVERSION-001" in result.stderr


@pytest.mark.parametrize("optimization", [0, 3])
def test_numeric_common_and_advanced_workflows(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: Widen before math, opt into wrapping, and use contextual generic
      literals.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    body = """narrow: i8 = -12
assert math.square<i16>(narrow) == 144
assert math.square<int64>(narrow) == 144
assert math.square(cast(narrow, i64)) == 144
assert wrapping_mul(narrow, narrow) == -112
assert wrapping_cast(300, u8) == 44
assert wrapping_cast(-1, u64) == 18446744073709551615
assert wrapping_add<i8>(127, 1) == -128
assert wrapping_sub<u8>(0, 1) == 255
assert math.min(1, narrow) == -12
assert math.min(narrow, 1) == -12
assert math.min(rhs=1, lhs=narrow) == -12
negative: i32 = -1
positive: u32 = 1
assert negative < positive
precise: f64 = 1.0000000000000002
assert precise > 1.0
fraction: f64 = -0.5
assert cast(fraction, u64) == 0
near: f64 = 9223372036854774784.0
assert cast(near, i64) == 9223372036854774784
half: f16 = cast(32767, f16)
assert half == 32768.0
small: i8 = 3
assert choose(small) == 3
assert choose(value=small, other=2) == 2
dividend: i32 = -5
divisor: i32 = 100
assert dividend / divisor == 0
assert dividend % divisor == -5
assert dividend % -divisor == -5
assert -dividend % -divisor == 5
assert 17 % 5 * 2 == 4
assert 17 % (5 * 2) == 7
unsigned: u64 = 18446744073709551615
assert unsigned % 10 == 5
fraction32: f32 = -5.5
fraction64: f64 = 5.5
assert fraction32 % 2.0 == -1.5
assert fraction64 % -2.0 == 1.5
nan_remainder: f64 = fraction64 % 0.0
assert not nan_remainder == nan_remainder
assert nan_remainder != nan_remainder
assert fraction64 != nan_remainder != fraction64
assert not cast(nan_remainder, bool)
nan_remainder32: f32 = fraction32 % 0.0
assert not nan_remainder32 == nan_remainder32
assert nan_remainder32 != nan_remainder32
assert fraction32 != nan_remainder32 != fraction32
negzero_remainder: f64 = -4.0 % 2.0
assert (1.0 / negzero_remainder) < 0.0
assert not dividend == divisor and true
assert not not (dividend < divisor)
assert 3 - -2 == 5
seven: i32 = 7
assert -seven == -7
assert - -seven == 7
minimum8: i8 = -128
minimum16: i16 = -32768
minimum32: i32 = -2147483648
minimum64: i64 = -9223372036854775808
assert cast(minimum8, i64) == -128
assert cast(minimum16, i64) == -32768
assert cast(minimum32, i64) == -2147483648
assert minimum64 == -9223372036854775808
"""
    definitions = """import math from stdlib
@<T: i8 | i16 | i32 | i64>
fn choose(value: @{T}, other: @{T} = 3) -> @{T}:
  return math.min(value, other)
"""
    result = run_numeric(tmp_path, body, optimization, definitions)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "body",
    [
        "x: i8 = 128",
        "x: u8 = -1",
        "x: i64 = 9223372036854775808",
        "x: f32 = 16777217",
        "x: f64 = 1.0 + true",
        'x: f64 = 1.0 + "invalid"',
        "x: f64 = 2147483647 + 1",
        "x: f64 = (2147483647 + 1) + 0.0",
        "x: f64 = 0.0 + (1 / 0)",
        "x: i64 = 1\ny: f64 = 2.0\nx + y",
        "x: i64 = -1\ny: u64 = 1\nx < y",
        "x: i8 = 1\nx + 200",
        "2147483647 + 1",
        "cast(2147483647 + 1, i64)",
        "cast(300, i8)",
        "1 % 0",
        "-9223372036854775808 % -1",
        "-9223372036854775808 / -1",
        "not 1",
        "wrapping_cast(1.0, i8)",
        "wrapping_add(true, false)",
        "a: i8 = 1\nb: i16 = 2\nmath.min(a,b)",
    ],
)
def test_invalid_numeric_source_is_rejected(body: str) -> None:
    """
    title: Invalid domains and evaluated constant overflow fail during
      analysis.
    parameters:
      body: Statements forming the body.
    """
    with pytest.raises(SemanticError):
        translate_numeric(numeric_program(body, "import math from stdlib\n"))


@pytest.mark.parametrize(
    "target,literal,resolved",
    [
        ("f32", "1e100", "Float32"),
        ("f64", "1e400", "Float64"),
        ("f64", "-1e400", "Float64"),
        ("auto", "1e100", "Float32"),
        ("f32", "1e100 + 2.0", "Float32"),
        ("f64", "1e400 + 2.0", "Float64"),
    ],
)
def test_unrepresentable_scientific_literal(
    target: str, literal: str, resolved: str
) -> None:
    """
    title: Scientific overflow is a structured semantic error in the chosen
      type.
    parameters:
      target: Declared source type or inference marker.
      literal: Scientific source spelling.
      resolved: Expected semantic type name.
    """
    prefix = f"value: {target} = "
    with pytest.raises(SemanticError) as error:
        translate_numeric(numeric_program(prefix + literal))
    diagnostics = error.value.diagnostics.diagnostics
    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert diagnostic.code == DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    assert diagnostic.message == (
        f"numeric literal is not representable in {resolved}"
    )
    location = diagnostic.resolved_source()
    assert location is not None
    assert (location.line, location.col) == (5, len(prefix) + 3)


@pytest.mark.parametrize("value", [-129, 128])
def test_typed_ast_literals_do_not_become_contextual(value: int) -> None:
    """
    title: Direct ASTx clients cannot smuggle invalid concrete typed constants.
    parameters:
      value: Value to process.
    """
    with pytest.raises(SemanticError, match="not representable"):
        analyze(astx.LiteralInt8(value))


@pytest.mark.parametrize("optimization", [0, 3])
def test_unevaluated_operations_do_not_fail(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: Optimizers neither speculate failures nor discard failing
      evaluations.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    result = run_numeric(
        tmp_path,
        """flag: bool = false
unused: bool = flag and ((2147483647 + 1) == 0)
skip: bool = not flag or (1 % 0 == 0)
double_skip: bool = flag and not (1 % 0 == 0)
if flag:
  2147483647 + 1
  -9223372036854775808 % -1
  1 % 0
else:
  print(42)
""",
        optimization,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "42"


@pytest.mark.parametrize("optimization", [0, 3])
def test_nullable_and_floating_conversion_contracts(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: Nullable conversions skip null payloads and floating casts preserve
      IEEE values.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    result = run_numeric(
        tmp_path,
        """
missing: nullable[i64] = cast(none, nullable[i64])
narrowed: nullable[i8] = cast(missing, nullable[i8])
assert is_null(narrowed)
present: nullable[i64] = 127
assert fill_null(cast(present, nullable[i8]), 0) == 127
infinity: f64 = 1.0 / 0.0
small_infinity: f32 = cast(infinity, f32)
assert small_infinity > 0.0
nan: f64 = 0.0 / 0.0
small_nan: f32 = cast(nan, f32)
assert !(small_nan == small_nan)
zero: f64 = -0.0
negative_zero: f32 = cast(zero, f32)
assert (1.0 / negative_zero) < 0.0
""".strip(),
        optimization,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("optimization", [0, 3])
def test_nullable_conversion_rejects_present_overflow(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: A present nullable payload receives the scalar conversion guard.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    result = run_numeric(
        tmp_path,
        "present: nullable[i64] = 128\n"
        "narrow: nullable[i8] = cast(present, nullable[i8])\n"
        "print(123)",
        optimization,
    )
    assert result.returncode != 0
    assert "ARX-RUNTIME-CONVERSION-001" in result.stderr
    assert result.stdout == ""


def test_overload_literal_arithmetic_uses_default_numeric_semantics(
    tmp_path: Path,
) -> None:
    """
    title: Deferred literal arithmetic selects the exact executed overload.
    parameters:
      tmp_path: Temporary directory for the compiled numeric program.
    """
    result = run_numeric(
        tmp_path,
        "assert Chooser.pick(1.0 + 2.0) == 1\n"
        "assert Chooser.pick(1 + 2.0) == 2",
        definitions=(
            "class Chooser:\n"
            "  fn pick(value: f32) -> public static :: i32:\n"
            "    return 1\n"
            "  fn pick(value: f64) -> public static :: i32:\n"
            "    return 2\n"
        ),
    )
    assert result.returncode == 0, result.stderr


def test_contextual_mutation_and_container_literals(tmp_path: Path) -> None:
    """
    title: Literal contexts apply to assignments and list append.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    result = run_numeric(
        tmp_path,
        "value: i8 = 1\n"
        "value = 127\n"
        "items: list[i8]\n"
        "items.append(127)\n"
        "assert items[0] == value",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("annotation", "initializer", "message"),
    [
        (
            "i64 | f64",
            "1",
            "union has no lossless scalar storage; "
            "use an explicit concrete type",
        ),
        (
            "(i64 | f64)",
            "1",
            "union has no lossless scalar storage; "
            "use an explicit concrete type",
        ),
        (
            "i64 | f64",
            "none",
            "union has no lossless scalar storage; "
            "use an explicit concrete type",
        ),
        (
            "none | none",
            "none",
            "none cannot be used as a storage type; choose a concrete "
            "type or a nullable type",
        ),
        (
            "(none | none)",
            "none",
            "none cannot be used as a storage type; choose a concrete "
            "type or a nullable type",
        ),
    ],
)
def test_unsupported_union_storage_reports_annotation(
    annotation: str, initializer: str, message: str
) -> None:
    """
    title: Report unusable union storage at the type annotation.
    parameters:
      annotation: Grouped or ungrouped union type.
      initializer: Source expression initializing the variable.
      message: Expected semantic diagnostic.
    """
    with pytest.raises(SemanticError) as error:
        translate_numeric(
            numeric_program(f"value: {annotation} = {initializer}")
        )
    (diagnostic,) = error.value.diagnostics.diagnostics
    assert diagnostic.code == DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    assert diagnostic.message == message
    location = diagnostic.resolved_source()
    assert location is not None
    assert (location.line, location.col) == (
        5,
        10 + int(annotation.startswith("(")),
    )


def test_unsupported_collection_cast_is_a_semantic_error() -> None:
    """
    title: Reject an unsupported collection cast before LLVM.
    """
    with pytest.raises(SemanticError) as error:
        translate_numeric(
            numeric_program(
                'frame: dataframe = dataframe({x:[1]}, schema={"x": i8})\n'
                "target: series[i64] = cast(frame.x, series[i64])"
            )
        )
    diagnostics = error.value.diagnostics.diagnostics
    assert [(item.code, item.message) for item in diagnostics] == [
        (
            DiagnosticCodes.SEMANTIC_TYPE_MISMATCH,
            "unsupported cast from SeriesType[Int8] to SeriesType[Int64]",
        )
    ]


@pytest.mark.parametrize(
    "body",
    [
        'frame: dataframe = dataframe({x:[128]}, schema={"x": i8})',
        'frame: dataframe = dataframe({x:[16777217]}, schema={"x": f32})',
        "if true:\n  2147483647 + 1",
        "true and (2147483647 + 1 == 0)",
    ],
)
def test_evaluated_constant_and_column_range_errors(body: str) -> None:
    """
    title: Statically evaluated constants and column literals use scalar
      range rules.
    parameters:
      body: Statements forming the body.
    """
    with pytest.raises(SemanticError):
        translate_numeric(numeric_program(body))


def test_redundant_nullable_union_preserves_payload(tmp_path: Path) -> None:
    """
    title: Preserve null and the exact payload through a redundant union.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    result = run_numeric(
        tmp_path,
        "skip()\n"
        "exact: i64 | none | none = 9007199254740993\n"
        "missing: i64 | none | none = none\n"
        "assert fill_null(keep(exact), 0) == 9007199254740993\n"
        "assert is_null(keep(missing))\n"
        "wide: i32 | i64 = 9007199254740993\n"
        "assert wide == 9007199254740993",
        definitions=(
            "fn keep(value: i64 | none | none) -> (i64 | none) | none:\n"
            "  return value\n"
            "fn skip() -> none | none:\n"
            "  return\n"
        ),
    )
    assert result.returncode == 0, result.stderr


def test_generic_union_bound_needs_no_runtime_storage(tmp_path: Path) -> None:
    """
    title: Generic membership accepts domains that cannot share a runtime
      union.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    result = run_numeric(
        tmp_path,
        "assert identity<i64>(9223372036854775807) == 9223372036854775807\n"
        "assert identity<f64>(1.0000000000000002) > 1.0",
        definitions="type Number = i64 | f64\n@<T: Number>\n"
        "fn identity(value: @{T}) -> @{T}:\n  return value\n",
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("optimization", [0, 3])
def test_exact_decimal_literals_across_contexts(
    tmp_path: Path, optimization: int
) -> None:
    """
    title: Exact decimals round once through scalar, container and generic
      paths.
    parameters:
      tmp_path: Temporary directory for this test.
      optimization: Optimization level.
    """
    exact = "1.000000059604644830901776231257827021181583404541015625e0"
    definitions = (
        "type Floating = f32 | f64\n"
        "@<T: Floating>\n"
        "fn precise() -> @{T}:\n"
        f"  return {exact}\n"
        "fn default_value(value: f32 = " + exact + ") -> f32:\n"
        "  return value\n"
        "class Constants:\n"
        f"  value: public static const :: f32 = {exact}\n"
        "class Values:\n"
        "  tiny: i8 = 7\n"
        f"  wide: f64 = {exact}\n"
        f"  fn __init__(self, tiny: i8 = 9, wide: f64 = {exact}) -> none:\n"
        "    assert self.tiny == 7\n"
        "    assert self.wide == wide\n"
        "    self.tiny = tiny\n"
        "    return none\n"
    )
    body = f"""value: f32 = {exact}
assert value > 1.0
negative: f32 = -{exact}
assert negative < -1.0
half: f16 = 1.00048828125000000000000000000001
assert half > 1.0
present: nullable[f32] = {exact}
assert fill_null(present, 0.0) == value
items: list[f32]
items.append({exact})
assert items[0] == value
vector: tensor[f32, 1] = [{exact}]
assert vector[0] == value
assert Constants.value == value
assert default_value() == value
assert precise<f32>() == value
wide: f64 = precise<f64>()
assert wide < cast(value, f64)
instance: Values = Values()
assert instance.tiny == 9
assert instance.wide == wide
negzero: f32 = -0.0
assert (1.0 / negzero) < 0.0"""
    result = run_numeric(tmp_path, body, optimization, definitions)
    assert result.returncode == 0, result.stderr


def test_template_union_result_checks_operand_overflow(tmp_path: Path) -> None:
    """
    title: Overflow in a specialized addition precedes union result widening.
    parameters:
      tmp_path: Temporary directory for the executable.
    """
    result = run_numeric(
        tmp_path,
        "add<i8, i8>(127, 1)\nprint(123)",
        definitions="type Signed = i8 | i64\n@<A: Signed, B: Signed>\n"
        "fn add(x: @{A}, y: @{B}) -> Signed:\n  return x + y\n",
    )
    assert result.returncode != 0
    report = parse_exception_output(result.stderr)
    assert report is not None
    assert report.type_name == "builtins.exceptions::class::OverflowError"
    assert result.stdout == ""
