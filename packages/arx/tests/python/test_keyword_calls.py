"""
title: Keyword argument binding, effects, defaults, and resource lifetimes.
"""

import shutil

from pathlib import Path

import astx
import pytest

from arxpy import ArtifactKind, CompileError, Compiler, ParseError
from irx.analysis.resolved_nodes import SemanticInfo
from irx.diagnostics import DiagnosticCodes
from llvmlite import binding as llvm

DOC = "```\ntitle: Keyword call regression\n```\n"


def execute(tmp_path: Path, source: str) -> str:
    """
    title: Compile and run a documented keyword-call program.
    parameters:
      tmp_path: Temporary directory for this test.
      source: Source input to process.
    returns: 'Result of this operation: compile and run a documented
      keyword-call program.'
    """
    if shutil.which("clang") is None:
        pytest.skip("native keyword-call tests require clang")
    compiler = Compiler()
    program = compiler.parse_string(DOC + source)
    artifact = compiler.compile(program, output=tmp_path / "program")
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize(
    "call",
    [
        "f(a=2, c=9)",
        "f(c=9, a=2)",
        "f(2, c=9)",
        "f(c=9, a=2,)",
    ],
)
def test_keyword_binding_and_middle_defaults(
    tmp_path: Path, call: str
) -> None:
    """
    title: Explicit later parameters leave default holes, not a default suffix.
    parameters:
      tmp_path: Temporary directory for this test.
      call: Call being processed.
    """
    execute(
        tmp_path,
        f"""fn f(a: i32, b: i32 = a + 1, c: i32 = b + 1) -> i32:
  return a * 100 + b * 10 + c
fn main() -> i32:
  assert {call} == 239
  assert f(a=4) == 456
  return 0
""",
    )


def test_keyword_metadata_preserves_source_order() -> None:
    """
    title: The semantic plan maps source evaluations to ABI positions.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(
        DOC
        + """fn f(a: i32, b: i32 = 3, c: i32 = 4) -> i32:
  return a + b + c
fn main() -> i32:
  return f(c=9, a=2)
"""
    )
    compiler.check(parsed)
    main = next(
        node
        for node in parsed.module.nodes
        if isinstance(node, astx.FunctionDef) and node.name == "main"
    )
    call = main.body.nodes[0].value
    assert isinstance(call.semantic, SemanticInfo)
    assert call.semantic.resolved_call is not None
    plan = call.semantic.resolved_call.arguments
    assert plan is not None
    assert plan.indices == (2, 0)
    assert [value.value for value in plan.evaluations] == [9, 2]
    assert [default.index for default in plan.defaults] == [1]
    artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()


def test_keyword_and_default_evaluation_order(tmp_path: Path) -> None:
    """
    title: Explicit source order precedes exactly-once declaration-order
      defaults.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    stdout = execute(
        tmp_path,
        """fn mark(value: i32) -> i32:
  print(value)
  return value
fn f(a: i32, b: i32 = mark(a + 1), c: i32 = mark(b + 1)) -> i32:
  return a * 100 + b * 10 + c
fn main() -> i32:
  assert f(c=mark(9), a=mark(2)) == 239
  assert f(a=mark(4)) == 456
  return 0
""",
    )
    assert stdout == "9\n2\n3\n4\n5\n6\n"


def test_method_keywords_defaults_templates_and_overloads(
    tmp_path: Path,
) -> None:
    """
    title: Ordinary, static, inherited, template and overloaded calls bind
      names.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    execute(
        tmp_path,
        """class Base:
  value: i32 = 4
  fn read(self, a: i32 = self.value, b: i32 = a + 1) -> i32:
    return a * 10 + b
class Derived(Base):
  fn read(self, renamed: i32 = 8, other: i32 = 9) -> i32:
    return renamed * 10 + other
  fn select(self, key: i32) -> i32:
    return key + 1
  @<T: i64>
  fn select(self, key: i32) -> @{T}:
    return cast(key, @{T})
  @<T: f64>
  fn select(self, key: i32) -> @{T}:
    return cast(key, @{T})
class Math:
  fn combine(a: i32, b: i32 = 3) -> static :: i32:
    return a * 10 + b
  fn choose(self, whole: i32) -> i32:
    return whole
  fn choose(self, decimal: f64) -> i32:
    return 9
  @<T: i32 | f64>
  fn echo(self, value: @{T}, copy: @{T} = value, marker: i32 = 0) -> @{T}:
    return copy
@<T: i32 | f64>
fn first(a: @{T}, b: i32, c: @{T} = a) -> @{T}:
  return c
fn main() -> i32:
  base: Base = Derived()
  assert base.read(b=7) == 47
  normal: Base = Base()
  assert normal.read(b=9) == 49
  derived: Derived = Derived()
  assert derived.select(key=7) == 8
  assert derived.select<i64>(key=7) == 7
  assert derived.select<f64>(key=7) == 7.0
  assert Math.combine(b=5, a=2) == 25
  math: Math = Math()
  assert math.choose(whole=7) == 7
  assert math.choose(decimal=cast(1.0, f64)) == 9
  assert math.echo(value=3) == 3
  assert math.echo<f64>(value=2.0) == 2.0
  assert first(b=3, a=7) == 7
  assert first(b=3, a=cast(1.0, f64)) == 1.0
  assert first<f64>(b=3, a=1.0) == 1.0
  return 0
""",
    )


@pytest.mark.parametrize(
    "call, error_message",
    [
        ("reader.read<bool>(1)", "has no exact overload"),
        ("reader.read<i32>(1)", "is ambiguous"),
        ("reader.raw<i64>(1)", "has no exact overload"),
    ],
)
def test_explicit_method_template_overload_errors(
    call: str, error_message: str
) -> None:
    """
    title: Reject unsupported or ambiguous explicit method specializations.
    parameters:
      call: Invocation to check.
      error_message: Expected semantic diagnostic.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + f"""class Reader:
  fn raw(self, key: i32) -> i32:
    return key
  @<T: i32 | i64>
  fn read(self, key: i32) -> @{{T}}:
    return cast(key, @{{T}})
  @<T: i32 | f64>
  fn read(self, key: i32) -> @{{T}}:
    return cast(key, @{{T}})
fn main() -> i32:
  reader: Reader = Reader()
  {call}
  return 0
"""
    )
    with pytest.raises(CompileError) as error:
        compiler.check(program)
    assert any(
        error_message in diagnostic.message
        for diagnostic in error.value.diagnostics
    )


@pytest.mark.parametrize(
    "arguments",
    [
        "a=1, a=2",
        "1, a=2",
        "unknown=1",
        "c=2",
        "a=true",
        "1, 2, 3, 4",
    ],
)
def test_invalid_keywords_fail_semantically(arguments: str) -> None:
    """
    title: Binding errors never reach native execution.
    parameters:
      arguments: Arguments supplied to the call.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + f"""fn f(a: i32, b: i32 = 2, c: i32 = 3) -> i32:
  return a
fn main() -> i32:
  return f({arguments})
"""
    )
    with pytest.raises(CompileError):
        compiler.check(program)


@pytest.mark.parametrize(
    "arguments,literal",
    [("0.0, 5", "0.0"), ("step=1.0, stop=5, start=0", "1.0")],
)
def test_range_diagnostic_source_location(
    arguments: str, literal: str
) -> None:
    """
    title: Range errors identify source operands after Unicode loop names.
    parameters:
      arguments: Source arguments supplied to range.
      literal: Invalid source operand.
    """
    line = f"  for café in range({arguments}):"
    source = (
        DOC + "fn main() -> i32:\n" + line + "\n    print(café)\n  return 0\n"
    )
    compiler = Compiler()
    with pytest.raises(CompileError) as error:
        compiler.check(compiler.parse_string(source))
    diagnostic = error.value.diagnostics[0]
    assert diagnostic.code == DiagnosticCodes.SEMANTIC_TYPE_MISMATCH
    assert diagnostic.message == (
        "argument 1 of call to 'range' requires a fixed-width integer, "
        "got Float32"
    )
    assert (diagnostic.line, diagnostic.column) == (
        5,
        line.index(literal) + 1,
    )


def test_shadowed_range_keeps_user_signature() -> None:
    """
    title: A user-defined range accepts its own floating-point parameter type.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC + "fn range(value: f64) -> f64:\n  return value\n"
        "fn main() -> i32:\n  return cast(range(0.5), i32)\n"
    )
    artifact = compiler.compile(program, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()


@pytest.mark.parametrize(
    "body",
    [
        "f(a=1, 2)",
        "f(*args)",
        "f(**args)",
        "print(message=1)",
        "values: list[i32]\nvalues.append(1, ignored=2)",
    ],
)
def test_invalid_keyword_syntax_and_intrinsics(body: str) -> None:
    """
    title: Unsupported intrinsic keywords are rejected, never silently dropped.
    parameters:
      body: Statements forming the body.
    """
    compiler = Compiler()
    source = (
        DOC
        + "fn main() -> i32:\n"
        + "\n".join("  " + line for line in body.splitlines())
        + "\n  return 0\n"
    )
    with pytest.raises((ParseError, CompileError)):
        compiler.check(compiler.parse_string(source))


def test_imported_keywords_and_declaration_default_scope(
    tmp_path: Path,
) -> None:
    """
    title: Imported defaults resolve in their declaration, not the caller.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    (tmp_path / "helper.x").write_text(
        DOC
        + """fn seed() -> i32:
  return 4
fn combine(a: i32, b: i32 = seed(), c: i32 = b + 1) -> i32:
  return a * 100 + b * 10 + c
"""
    )
    source = tmp_path / "main.x"
    source.write_text(
        DOC
        + """import combine as f from helper
import helper as helpers
fn seed() -> i32:
  return 9
fn main() -> i32:
  assert f(c=8, a=2) == 248
  assert helpers.combine(c=9, a=3) == 349
  values: list[i32] = list(range(stop=3, start=0))
  assert values[2] == 2
  return 0
"""
    )
    if shutil.which("clang") is None:
        pytest.skip("native keyword-call tests require clang")
    compiler = Compiler()
    artifact = compiler.compile(
        compiler.parse_file(source), output=tmp_path / "program"
    )
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr


def test_file_keywords_pin_receiver_and_snapshot_strings(
    tmp_path: Path,
) -> None:
    """
    title: Native File keywords and class arguments retain borrowed owners.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    execute(
        tmp_path,
        """class Owner:
  stream: File = File("first", "w")
  text: str = "original"
  fn replace(self) -> str:
    self.stream = open("second", "w")
    self.text = "changed"
    return "saved"
fn prepare(owner: Owner) -> File:
  owner.text = "after"
  return owner.stream
fn write(stream: File, text: str) -> none:
  stream.write(text=text)
  return none
fn main() -> i32:
  owner: Owner = Owner()
  owner.stream.write(text=owner.replace())
  write(text=owner.text, stream=prepare(owner=owner))
  assert owner.text == "after"
  owner.stream.close()
  assert File("first").read() == "saved"
  assert open("second").read() == "changed"
  return 0
""",
    )


def test_extern_fixed_keyword(tmp_path: Path) -> None:
    """
    title: Extern keywords bind only the declared fixed ABI parameters.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    execute(
        tmp_path,
        """extern abs(value: i32) -> i32
fn main() -> i32:
  assert abs(value=5) == 5
  return 0
""",
    )


def test_keyword_function_lookup_keeps_visible_namespace(
    tmp_path: Path,
) -> None:
    """
    title: Named calls preserve separate callable and lexical-value lookup.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    execute(
        tmp_path,
        """fn f(value: i32) -> i32:
  return value
fn main() -> i32:
  f: i32 = 1
  assert f(value=2) == 2
  assert f == 1
  return 0
""",
    )


def test_nested_default_bindings_restore_caller_parameters(
    tmp_path: Path,
) -> None:
    """
    title: Recursive calls restore the lexical parameter slots used
      by defaults.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    execute(
        tmp_path,
        """fn f(a: i32, b: i32 = a + 1, c: i32 = b + 1) -> i32:
  if a == 2:
    assert f(c=9, a=4) == 459
    return a * 100 + b * 10 + c
  else:
    return a * 100 + b * 10 + c
fn main() -> i32:
  assert f(c=9, a=2) == 239
  return 0
""",
    )


def test_default_class_argument_survives_later_default_effects(
    tmp_path: Path,
) -> None:
    """
    title: A default class reference stays pinned when a later default replaces
      it.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    execute(
        tmp_path,
        """class Owner:
  stream: File = File("first", "w")
  fn swap(self) -> i32:
    self.stream = File("second", "w")
    return 7
  fn write(self, s: File = self.stream, i: i32 = self.swap()) -> none:
    s.write(text="default")
    return none
fn main() -> i32:
  owner: Owner = Owner()
  owner.write()
  assert File("first").read() == "default"
  return 0
""",
    )


def test_file_method_keywords_use_declared_binding_errors() -> None:
    """
    title: The native method bridge retains ordinary named-argument
      diagnostics.
    """
    compiler = Compiler()
    with pytest.raises(CompileError) as error:
        compiler.check(
            compiler.parse_string(
                DOC
                + """fn main() -> i32:
  stream: File = File("unused")
  stream.write("first", text="duplicate")
  return 0
"""
            )
        )
    assert any(
        "duplicate argument 'text'" in item.message
        for item in error.value.diagnostics
    )


@pytest.mark.parametrize("annotation", ["dataframe", "auto"])
def test_dataframe_metadata_keywords_fail_in_check(annotation: str) -> None:
    """
    title: ArxPy exposes metadata signature errors only at semantic checking.
    parameters:
      annotation: Annotation.
    """
    source = (
        DOC + f"fn frame() -> dataframe:\n"
        f'  return dataframe({{value:[1]}}, schema={{"value": i32}})\n'
        f"fn main() -> i32:\n"
        f"  rows: {annotation} = frame()\n"
        f"  rows.nrows(ignored=1)\n"
        f"  return 0\n"
    )
    compiler = Compiler()
    program = compiler.parse_string(source)
    with pytest.raises(CompileError) as error:
        compiler.check(program)
    assert len(error.value.diagnostics) == 1
    diagnostic = error.value.diagnostics[0]
    assert diagnostic.code == "S010"
    assert (
        diagnostic.message
        == "DataFrame nrows expects no arguments or templates"
    )
    lines = source.splitlines()
    call_line = next(i for i, line in enumerate(lines) if "rows.nrows" in line)
    assert diagnostic.line == call_line + 1
    assert diagnostic.column == lines[call_line].index("nrows") + 1


def test_metadata_names_keep_user_class_method_semantics() -> None:
    """
    title: Method spelling alone cannot trigger DataFrame signature validation.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC + "class Counter:\n"
        "  fn nrows(self, ignored: i32) -> i32:\n    return ignored\n"
        "  fn ncols(value: i32) -> public static :: i32:\n    return value\n"
        "fn main() -> i32:\n"
        "  counter: Counter = Counter()\n"
        "  return counter.nrows(ignored=1) + Counter.ncols(2)\n"
    )
    compiler.check(program)
