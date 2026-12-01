"""
title: Compile Arx module startup blocks and verify their executable order.
"""

import shutil

from pathlib import Path

import astx
import pytest

from arx.codegen import ArxBuilder
from arx.lexer.syntax import load_syntax_manifest
from arxpy import ArtifactKind, CompileError, Compiler
from irx.analysis.module_initialization import module_initializer
from irx.analysis.module_interfaces import ParsedModule
from irx.analysis.module_symbols import mangle_function_name
from irx.typecheck import typechecked
from llvmlite import binding as llvm

DOC = "```\ntitle: Module startup fixture\n```\n"
MAIN = 'fn main() -> i32:\n  print("main")\n  return 0\n'


def test_init_keyword_is_contextual() -> None:
    """
    title: Parse a startup block without reserving the name init.
    """
    assert "init" in load_syntax_manifest().contextual_keywords
    parsed = Compiler().parse_string(
        DOC
        + """init: i32 = 1

init:
  init += 1

fn main() -> i32:
  return init - 2
"""
    )
    block = parsed.module.nodes[1]
    assert isinstance(block, astx.ModuleInitializer)
    assert len(block.body.nodes) == 1
    Compiler().check(parsed)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("init:\n  print(1)\n", "requires a root function named main"),
        (
            "init:\n  print(1)\n\ninit:\n  print(2)\n\n" + MAIN,
            "only one init block",
        ),
        ("init:\n  return 1\n\n" + MAIN, "return"),
    ],
)
def test_invalid_initializers(body: str, message: str) -> None:
    """
    title: Reject invalid startup declarations during semantic analysis.
    parameters:
      body: Source after the module docstring.
      message: Expected diagnostic text.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(DOC + body)
    with pytest.raises(CompileError) as error:
        compiler.check(parsed)
    assert any(message in item.message for item in error.value.diagnostics)


@pytest.mark.skipif(shutil.which("clang") is None, reason="requires Clang")
@pytest.mark.parametrize("fails", [False, True])
def test_module_startup_order(tmp_path: Path, fails: bool) -> None:
    """
    title: Start each imported module once, stopping on an exception.
    parameters:
      tmp_path: Isolated source and binary directory.
      fails: Whether the first direct dependency raises after its own startup.
    """
    (tmp_path / "common.x").write_text(
        DOC
        + """starts: i32 = 0

init:
  starts += 1
  print("common")

fn count() -> i32:
  return starts
""",
        encoding="utf-8",
    )
    for name in ("left", "right"):
        code = (
            f"import count from common\n\ninit:\n  assert count() == 1\n"
            f'  print("{name}")\n'
        )
        if fails and name == "left":
            code += '  raise ValueError("startup failed")\n'
        (tmp_path / f"{name}.x").write_text(DOC + code, encoding="utf-8")

    source = tmp_path / "main.x"
    source.write_text(
        DOC + 'import left\nimport right\n\ninit:\n  print("root")\n\n' + MAIN,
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


def test_import_without_bound_names_retains_lazy_startup() -> None:
    """
    title: Retain a startup-only reference in a lazily lowered module.
    """
    compiler = Compiler()
    dependency = compiler.parse_string(
        DOC + 'init:\n  print("dependency")\n', module_name="dependency"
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

    builder = ArxBuilder()
    result = builder.translate_modules(ParsedModule("main", root), resolve)
    module = llvm.parse_assembly(result)
    module.verify()
    initializer = module_initializer(dependency)
    assert initializer is not None
    name = mangle_function_name(
        initializer.module_key, initializer.signature.symbol_name
    )
    emitted = module.get_function(name)
    assert not emitted.is_declaration
    assert any(
        operand.name == emitted.name
        for block in module.get_function("main").blocks
        for instruction in block.instructions
        if instruction.opcode == "call"
        for operand in instruction.operands
    )
