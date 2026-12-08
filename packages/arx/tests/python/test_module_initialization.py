"""
title: Verify runtime module initialization and function decorators.
"""

import shutil

from pathlib import Path

import astx
import pytest

from arx.codegen import ArxBuilder
from arx.lexer.syntax import load_syntax_manifest
from arxpy import ArtifactKind, CompileError, Compiler, ParseError
from irx.analysis.module_interfaces import ParsedModule
from irx.analysis.module_symbols import mangle_function_name
from irx.typecheck import typechecked
from llvmlite import binding as llvm

DOC = "```\ntitle: Module startup fixture\n```\n"
MAIN = 'fn main() -> i32:\n  print("main")\n  return 0\n'


def test_named_decorator_is_preserved_on_source_function() -> None:
    """
    title: Parse named decorators while retaining source declaration order.
    """
    manifest = load_syntax_manifest()
    assert "function_decorator" in manifest.data["structural_forms"]
    parsed = Compiler().parse_string(
        DOC + "@decorate\nfn sample() -> i32:\n  return 1\n"
    )
    block = parsed.module.nodes[0]
    assert isinstance(block, astx.FunctionDef)
    assert tuple(item.name for item in block.decorators) == ("decorate",)


@pytest.mark.parametrize(
    "body",
    [
        "init:\n  print(1)\n",
        "@decorate()\nfn example() -> none:\n  return\n",
        "@decorate\nclass Example:\n  field: i32 = 0\n",
        "class Example:\n  @decorate\n  fn get(self) -> i32:\n    return 1\n",
    ],
)
def test_invalid_startup_syntax(body: str) -> None:
    """
    title: Reject unsupported decorator forms and a public init block.
    parameters:
      body: Source after the module docstring.
    """
    with pytest.raises(ParseError):
        Compiler().parse_string(DOC + body)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            "fn create() -> i32:\n  return 1\n\ncount: i32 = create()\n",
            "requires a root function named main",
        ),
        (
            "fn create() -> i32:\n  return 1\n\n"
            "count: const :: i32 = create()\n" + MAIN,
            "literal",
        ),
        (
            'fn create() -> str:\n  return "text"\n\n'
            "count: i32 = create()\n" + MAIN,
            "cannot assign",
        ),
        (
            "fn wrong(callback: Callable[[], i32]) -> i32:\n"
            "  return callback()\n\n"
            "@wrong\nfn example() -> i32:\n  return 1\n\n" + MAIN,
            "cannot assign",
        ),
        ("@decorate\n" + MAIN, "other than main"),
    ],
)
def test_invalid_startup_bindings(body: str, message: str) -> None:
    """
    title: Reject unsupported startup bindings during semantic analysis.
    parameters:
      body: Source after the module docstring.
      message: Expected diagnostic text.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(DOC + body)
    with pytest.raises(CompileError) as error:
        compiler.check(parsed)
    assert any(
        message in item.message.lower() for item in error.value.diagnostics
    )


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires Clang")
@pytest.mark.parametrize("fails", [False, True])
def test_module_startup_order(tmp_path: Path, fails: bool) -> None:
    """
    title: Start each imported module once, stopping on an exception.
    parameters:
      tmp_path: Isolated source and binary directory.
      fails: Whether the first direct dependency raises during startup.
    """
    (tmp_path / "common.x").write_text(
        DOC
        + """starts: i32 = create()

fn create() -> i32:
  print("common")
  return 1

fn count() -> i32:
  return starts
""",
        encoding="utf-8",
    )
    for name in ("left", "right"):
        code = (
            "import count from common\n\n"
            "result: i32 = create()\n\n"
            "fn create() -> i32:\n  assert count() == 1\n"
            f'  print("{name}")\n'
        )
        if fails and name == "left":
            code += '  raise ValueError("startup failed")\n'
        else:
            code += "  return 1\n"
        (tmp_path / f"{name}.x").write_text(DOC + code, encoding="utf-8")

    source = tmp_path / "main.x"
    source.write_text(
        DOC
        + "import left\nimport right\n\n"
        + 'root: i32 = create()\n\nfn create() -> i32:\n  print("root")\n'
        + "  return 1\n\n"
        + MAIN,
        encoding="utf-8",
    )
    compiler = Compiler()
    parsed = compiler.parse_file(source)
    artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()
    artifact = compiler.compile(parsed, output=tmp_path / "program")
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    if fails:
        assert result.exit_code == 1
        assert result.stdout.splitlines() == ["common", "left"]
        assert "startup failed" in result.stderr
    else:
        assert result.exit_code == 0, result.stderr
        assert result.stdout.splitlines() == [
            "common",
            "left",
            "right",
            "root",
            "main",
        ]


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires Clang")
def test_decorators_share_startup_with_variables(tmp_path: Path) -> None:
    """
    title: Decorate bottom-up before exposing an imported function.
    parameters:
      tmp_path: Isolated source and binary directory.
    """
    (tmp_path / "routes.x").write_text(
        DOC
        + """type Handler = Callable[[i32], i32]

base: i32 = read_base()
calls: i32 = 0

fn read_base() -> i32:
  return 39

fn replacement(value: i32) -> i32:
  return value + base

fn inner(original: Handler) -> Handler:
  assert base == 39
  assert original(1) == 2
  calls = calls * 10 + 1
  return replacement

fn outer(handler: Handler) -> Handler:
  assert handler(1) == 40
  calls = calls * 10 + 2
  return handler

@outer
@inner
fn item(value: i32 = 2) -> i32:
  return value + 1

computed: i32 = item()

fn count() -> i32:
  assert computed == 41
  return calls
""",
        encoding="utf-8",
    )
    source = tmp_path / "main.x"
    source.write_text(
        DOC
        + """import (item, count) from routes

fn main() -> i32:
  handler: Callable[[i32], i32] = item
  assert item() == 41
  assert item(value=3) == 42
  assert handler(4) == 43
  assert count() == 12
  return 0
""",
        encoding="utf-8",
    )
    compiler = Compiler()
    program = compiler.parse_file(source)
    compiler.check(program)
    artifact = compiler.compile(program, output=tmp_path / "decorated")
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    assert result.exit_code == 0, result.stderr


def test_import_without_bound_names_retains_lazy_startup() -> None:
    """
    title: Retain a startup-only reference in a lazily lowered module.
    """
    compiler = Compiler()
    dependency = compiler.parse_string(
        DOC + "value: i32 = create()\n\nfn create() -> i32:\n  return 1\n",
        module_name="dependency",
    ).module
    root = compiler.parse_string(DOC + "import dependency\n\n" + MAIN).module

    @typechecked
    def resolve(
        module_key: str,
        statement: astx.ImportStmt | astx.ImportFromStmt,
        name: str,
    ) -> ParsedModule:
        """
        title: Resolve the imported lazy fixture.
        parameters:
          module_key: Requesting module.
          statement: Import declaration.
          name: Requested module.
        returns: Lazy dependency.
        """
        assert module_key == "main"
        assert isinstance(statement, astx.ImportStmt)
        assert name == "dependency"
        return ParsedModule(name, dependency, lazy_declarations=True)

    session = ArxBuilder().translate_modules(
        ParsedModule("main", root), resolve
    )
    module = llvm.parse_assembly(session)
    module.verify()
    name = mangle_function_name("dependency", "$module_init")
    assert not module.get_function(name).is_declaration
    assert any(
        operand.name == name
        for block in module.get_function("main").blocks
        for instruction in block.instructions
        if instruction.opcode == "call"
        for operand in instruction.operands
    )


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires Clang")
def test_call_before_decorator_binding_fails_cleanly(tmp_path: Path) -> None:
    """
    title: Guard an early call and reanalyze the same parsed source safely.
    parameters:
      tmp_path: Directory for linking and execution.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        DOC
        + """type Operation = Callable[[], i32]

early: i32 = item()

fn keep(operation: Operation) -> Operation:
  return operation

@keep
fn item() -> i32:
  return 1

"""
        + MAIN
    )
    compiler.check(program)
    artifact = compiler.compile(program, output=tmp_path / "early")
    result = compiler.run(artifact, cwd=tmp_path, timeout=10)
    assert result.exit_code != 0
    assert result.stdout == ""
    assert "decorated function 'item' is not initialized" in result.stderr


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires Clang")
@pytest.mark.parametrize("fail", [False, True])
def test_decorator_receiver_cleanup(tmp_path: Path, fail: bool) -> None:
    """
    title: Release a decorated receiver on success and on startup failure.
    parameters:
      tmp_path: Temporary directory for the linked executable.
      fail: Whether startup raises after installing the callback.
    """
    compiler = Compiler()
    source = (
        DOC
        + """type Handler = Callable[[], i32]

class HandlerObject:
  fn __call__(self) -> i32:
    return 42
  fn __del__(self) -> none:
    print("dropped")

fn replace(original: Handler) -> Handler:
  return HandlerObject()

@replace
fn item() -> i32:
  return 0

fn fail_startup() -> i32:
  raise ValueError("startup failed")
"""
    )
    if fail:
        source += "\nvalue: i32 = fail_startup()\n"
    source += "\nfn main() -> i32:\n  assert item() == 42\n  return 0\n"
    program = compiler.parse_string(source)
    binary = compiler.compile(program, output=tmp_path / "decorated")
    result = compiler.run(binary, cwd=tmp_path, timeout=10)
    assert result.stdout.splitlines() == ["dropped"]
    assert bool(result.exit_code) == fail
    if fail:
        assert "startup failed" in result.stderr
