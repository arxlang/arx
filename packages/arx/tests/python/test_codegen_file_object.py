"""
title: Test code generation to file object.
"""

import os
import shutil
import subprocess

from pathlib import Path
from textwrap import dedent
from typing import Literal, cast

import astx
import pytest

from arx import codegen as codegen_module
from arx.codegen import ArxBuilder, ArxVisitor
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.main import FileImportResolver, get_module_name_from_file_path
from arx.parser import Parser
from irx.analysis.module_interfaces import ParsedModule
from irx.builder.runtime.exceptions import (
    exception_record_env,
    parse_exception_output,
)
from irx.builder.runtime.registry import RuntimeFeatureState
from llvmlite import binding as llvm

WORKSPACE_PATH = Path(__file__).resolve().parents[4]
TMP_PATH = WORKSPACE_PATH / ".tmp" / "tests" / "arxtmp"
TMP_PATH.mkdir(parents=True, exist_ok=True)
HAS_CLANG = shutil.which("clang") is not None

_MIN_MAIN = "fn main() -> i32:\n  return 0\n"


class DummyTargetMachine:
    """
    title: Test double for LLVM target emission.
    """

    def emit_object(self, module: object) -> bytes:
        """
        title: Return a stable object payload for tests.
        parameters:
          module: Module to process.
        returns: A stable object payload for tests.
        """
        assert module == "parsed-module"
        return b"OBJ"


class DummyRuntimeFeatures:
    """
    title: Test double for runtime feature metadata.
    """

    def native_artifacts(self) -> tuple[str, ...]:
        """
        title: Return sentinel native artifacts.
        returns: Sentinel native artifacts.
        """
        return ("artifact",)

    def linker_flags(self) -> tuple[str, ...]:
        """
        title: Return sentinel linker flags.
        returns: Sentinel linker flags.
        """
        return ("-lm",)


class DummyTranslator(ArxVisitor):
    """
    title: Test double for the IRx translator surface.
    summary: Supplies only the target machine and runtime-feature access
      used by ArxBuilder build-path tests.
    attributes:
      target_machine: Target machine.
      runtime_features: Runtime features.
    """

    def __init__(self) -> None:
        """
        title: Initialize the dummy translator.
        """
        self.target_machine: DummyTargetMachine = DummyTargetMachine()
        self.runtime_features: RuntimeFeatureState = cast(
            RuntimeFeatureState,
            DummyRuntimeFeatures(),
        )


def _parse_min_module(code: str = _MIN_MAIN) -> astx.Module:
    """
    title: Parse a minimal module for codegen tests.
    parameters:
      code: Source code or diagnostic identifier.
    returns: Parsed a minimal module for codegen tests.
    """
    ArxIO.string_to_buffer(code)
    tree = Parser().parse(Lexer().lex())
    assert isinstance(tree, astx.Module)
    return tree


@pytest.mark.parametrize(
    "code",
    [
        "fn main() -> i32:\n  print(1.0 + 1.0)\n  return 0",
        "fn main() -> i32:\n  print(1.0 + 2.0 * (3.0 - 2.0))\n  return 0",
        # "fn main():\n  if (1 < 2):\n    return 3\nelse:\n    return 2\n",
    ],
)
@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_object_generation(code: str) -> None:
    """
    title: Test object generation.
    parameters:
      code: Source code or diagnostic identifier.
    """
    lexer = Lexer()
    parser = Parser()
    ir = ArxBuilder()

    ArxIO.string_to_buffer(code)
    module_ast = parser.parse(lexer.lex())

    bin_path = TMP_PATH / "testtmp"
    ir.build(module_ast, str(bin_path))
    bin_path.unlink()


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_trailing_blank_line_builds_and_runs(tmp_path: Path) -> None:
    """
    title: Exact file bytes with spaces at EOF compile like string input.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    code = (
        "```\ntitle: Trailing blank line\n```\n"
        "fn main() -> i32:\n"
        "  x: i64 = 3\n"
        "  print(x)\n"
        "  return 0\n\n  "
    )
    source = tmp_path / "eof.x"
    source.write_bytes(code.encode("utf-8"))
    ArxIO.file_to_buffer(str(source))
    assert ArxIO.buffer.buffer == code
    file_tokens = Lexer().lex()
    ArxIO.string_to_buffer(code)
    assert file_tokens.tokens == Lexer().lex().tokens
    module_ast = Parser().parse(file_tokens)

    builder = ArxBuilder()
    text = builder.translate(module_ast)
    llvm.parse_assembly(text).verify()
    binary = tmp_path / "eof"
    builder._build_from_ir_result(text, str(binary), True, "auto")
    result = subprocess.run(
        [str(binary)], check=False, capture_output=True, text=True
    )
    assert result.returncode == 0
    assert result.stdout == "3\n"
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_integer_division_by_zero_reports_runtime_diagnostic(
    tmp_path: Path,
) -> None:
    """
    title: Arx integer division failures use the stable runtime record.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module(
        "fn main() -> i32:\n  zero: i32 = 0\n  return 1 / zero\n"
    )
    binary = tmp_path / "division_by_zero"
    ArxBuilder().build(module_ast, str(binary))

    result = subprocess.run(
        [str(binary)],
        env=exception_record_env(),
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    report = parse_exception_output(result.stderr)
    assert report is not None
    assert report.code == "ARX-RUNTIME-ARITHMETIC-001"
    assert report.line == 3
    assert report.col > 0


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_namespace_import_program_builds_and_runs(tmp_path: Path) -> None:
    """
    title: Namespace-imported module calls should survive full build and run.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    project_root = tmp_path / "workspace"
    package_dir = project_root / "src" / "samplepkg"
    package_dir.mkdir(parents=True)

    (project_root / ".arxproject.toml").write_text(
        '[project]\nname = "samplepkg"\nversion = "0.1.0"\n'
        '[environment]\nkind = "conda"\nname = "samplepkg"\n'
        '[build]\nsrc_dir = "src"\n'
        '\nout_dir = "build"\n',
        encoding="utf-8",
    )
    (package_dir / "__init__.x").write_text(
        dedent(
            """
            import samplepkg.stats as stats

            fn main() -> i32:
              return stats.sum2(1, 2)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    (package_dir / "stats.x").write_text(
        dedent(
            """
            fn sum2(a: i32, b: i32) -> i32:
              return a + b
            """
        ).lstrip(),
        encoding="utf-8",
    )

    root_file = package_dir / "__init__.x"
    ArxIO.file_to_buffer(str(root_file))
    module_ast = Parser().parse(
        Lexer().lex(),
        get_module_name_from_file_path(str(root_file)),
    )
    assert isinstance(module_ast, astx.Module)

    root = ParsedModule(
        key=module_ast.name,
        ast=module_ast,
        display_name=module_ast.name,
        origin=str(root_file),
    )
    resolver = FileImportResolver((str(root_file),))

    bin_path = tmp_path / "namespace_import_program"
    ArxBuilder().build_modules(root, resolver, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 3
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_class_program_builds_and_runs(tmp_path: Path) -> None:
    """
    title: Class-heavy programs should survive full build and execution.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module(
        dedent(
            """
            class BaseCounter:
              value: public var :: int32 = 4

            class Counter(BaseCounter):
              version: public static const :: int32 = 3

              internal: private var :: int32 = 5

              fn get(self) -> int32:
                return self.value

              fn read_internal(self) -> int32:
                return self.internal

            class CounterFactory:
              fn make() -> public static :: Counter:
                return Counter()

              fn version_value() -> public static :: int32:
                return Counter.version

            fn main() -> int32:
              built: Counter = CounterFactory.make()
              version: int32 = CounterFactory.version_value()
              extra: int32 = built.read_internal() + version
              return (built.get() + built.value) + extra
            """
        ).lstrip()
    )

    bin_path = tmp_path / "classes_program"
    ArxBuilder().build(module_ast, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 16
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_tensor_program_builds_and_runs(tmp_path: Path) -> None:
    """
    title: Tensor literals and indexing should survive full build and run.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module(
        dedent(
            """
            fn pick(grid: tensor[i32, 2, 2]) -> i32:
              return grid[1, 0] + grid[0, 1]

            fn main() -> i32:
              grid: tensor[i32, 2, 2] = [[1, 2], [3, 4]]
              ids: tensor[i32, 4] = [5, 6, 7, 8]
              return pick(grid) + ids[2]
            """
        ).lstrip()
    )

    bin_path = tmp_path / "tensor_program"
    ArxBuilder().build(module_ast, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 12
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_bundled_stdlib_math_program_builds_and_runs(tmp_path: Path) -> None:
    """
    title: Bundled stdlib math helpers should survive full build and run.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            import math from stdlib

            fn main() -> i32:
              a: i32 = math.abs(0 - 3)
              b: i32 = math.min(10, 5)
              c: i32 = math.max(2, 7)
              d: i32 = math.clamp(12, 0, 9)
              e: i32 = math.square(4)
              return a + b + c + d + e
            """
        ).lstrip(),
        encoding="utf-8",
    )

    ArxIO.file_to_buffer(str(source))
    module_ast = Parser().parse(
        Lexer().lex(),
        get_module_name_from_file_path(str(source)),
    )
    assert isinstance(module_ast, astx.Module)

    root = ParsedModule(
        key=module_ast.name,
        ast=module_ast,
        display_name=module_ast.name,
        origin=str(source),
    )
    resolver = FileImportResolver((str(source),))

    bin_path = tmp_path / "stdlib_math_program"
    ArxBuilder().build_modules(root, resolver, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 40
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_template_program_builds_and_runs(tmp_path: Path) -> None:
    """
    title: Template calls should survive full build and execution.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module(
        dedent(
            """
            @<T: i32 | f64>
            fn add(lhs: @{T}, rhs: @{T}) -> @{T}:
              return lhs + rhs

            class Math:
              @<T: i32 | f64>
              fn identity(value: @{T}) -> public static :: @{T}:
                return value

            fn main() -> int32:
              inferred: int32 = add(1, 2)
              explicit: int32 = add<int32>(3, 4)
              static_value: int32 = Math.identity<int32>(5)
              return inferred + explicit + static_value
            """
        ).lstrip()
    )

    bin_path = tmp_path / "template_program"
    ArxBuilder().build(module_ast, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 15
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_type_alias_union_and_type_builtins_build_and_run(
    tmp_path: Path,
) -> None:
    """
    title: Type aliases, unions, and type-aware builtins should build.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module(
        dedent(
            """
            type Number = i32 | i64
            type A = i32 | i64
            type B = i32 | i64

            fn identity(value: Number) -> Number:
              return value

            fn to_b(value: A) -> B:
              return value

            fn to_explicit(value: B) -> i32 | i64:
              return value

            fn main() -> int32:
              value: i64 = to_explicit(to_b(identity(5)))
              ok: bool = isinstance(value, Number)
              name: str = type(value)
              if ok:
                return cast(value, int32)
              else:
                return 1
            """
        ).lstrip()
    )

    bin_path = tmp_path / "type_alias_program"
    ArxBuilder().build(module_ast, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 5
    assert result.stdout == ""
    assert result.stderr == ""


@pytest.mark.skipif(not HAS_CLANG, reason="clang is required for object build")
def test_isinstance_uses_membership_not_numeric_widening(
    tmp_path: Path,
) -> None:
    """
    title: isinstance should not treat assignable numeric types as identical.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module(
        dedent(
            """
            fn main() -> int32:
              value: i32 = 1
              if isinstance(value, i64):
                return 1
              else:
                return 0
            """
        ).lstrip()
    )

    bin_path = tmp_path / "isinstance_membership_program"
    ArxBuilder().build(module_ast, str(bin_path))

    result = subprocess.run(
        [str(bin_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_build_without_link_writes_object_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """
    title: Build should write raw object bytes when linking is disabled.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      tmp_path: Temporary directory for this test.
    """
    ir = ArxBuilder()
    ir.translator = DummyTranslator()

    monkeypatch.setattr(ir, "translate", lambda node: "llvm-ir")
    monkeypatch.setattr(
        llvm,
        "parse_assembly",
        lambda ir_text: "parsed-module",
    )

    link_calls: list[tuple[object, ...]] = []
    chmod_calls: list[tuple[object, ...]] = []

    def fake_link_executable(*args: object, **kwargs: object) -> None:
        """
        title: Fail if link_executable is called unexpectedly.
        parameters:
          args:
            variadic: positional
            description: Positional arguments.
          kwargs:
            variadic: keyword
            description: Keyword arguments.
        """
        link_calls.append((*args, kwargs))

    monkeypatch.setattr(
        codegen_module, "link_executable", fake_link_executable
    )
    monkeypatch.setattr(
        os,
        "chmod",
        lambda *args: chmod_calls.append(args),
    )

    output_file = tmp_path / "module.o"
    ir.build(astx.Module(), str(output_file), link=False)

    assert output_file.read_bytes() == b"OBJ"
    assert link_calls == []
    assert chmod_calls == []


def test_build_rejects_unknown_link_mode(tmp_path: Path) -> None:
    """
    title: Unknown link_mode raises before invoking the linker.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    module_ast = _parse_min_module()

    with pytest.raises(ValueError, match="Invalid link mode"):
        ArxBuilder().build(
            module_ast,
            str(tmp_path / "never"),
            link=True,
            link_mode=cast(
                Literal["auto", "pie", "no-pie"],
                "not-a-link-mode",
            ),
        )


@pytest.mark.parametrize(
    ("link_mode", "expected_flags"),
    [
        ("auto", ("-lm",)),
        ("pie", ("-lm", "-pie")),
        ("no-pie", ("-lm", "-no-pie")),
    ],
)
def test_linked_build_forwards_runtime_link_inputs(
    link_mode: str,
    expected_flags: tuple[str, ...],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """
    title: Linked builds should forward runtime artifacts and link flags.
    parameters:
      link_mode: Link mode.
      expected_flags: Expected flags.
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      tmp_path: Temporary directory for this test.
    """
    ir = ArxBuilder()
    ir.translator = DummyTranslator()

    monkeypatch.setattr(ir, "translate", lambda node: "llvm-ir")
    monkeypatch.setattr(
        llvm,
        "parse_assembly",
        lambda ir_text: "parsed-module",
    )

    captured: dict[str, object] = {}
    chmod_calls: list[tuple[object, ...]] = []

    def fake_link_executable(
        primary_object: Path,
        output_file: Path,
        artifacts: tuple[str, ...],
        linker_flags: tuple[str, ...],
    ) -> None:
        """
        title: Record the linker inputs forwarded by ArxBuilder.
        parameters:
          primary_object: Primary object.
          output_file: Destination file for generated output.
          artifacts: Artifacts.
          linker_flags: Linker flags.
        """
        captured["primary_object"] = primary_object
        captured["output_file"] = output_file
        captured["artifacts"] = artifacts
        captured["linker_flags"] = linker_flags
        output_file.write_bytes(b"BIN")

    monkeypatch.setattr(
        codegen_module, "link_executable", fake_link_executable
    )
    monkeypatch.setattr(
        os,
        "chmod",
        lambda *args: chmod_calls.append(args),
    )

    output_file = tmp_path / "program"
    ir.build(
        astx.Module(),
        str(output_file),
        link=True,
        link_mode=cast(
            Literal["auto", "pie", "no-pie"],
            link_mode,
        ),
    )

    assert captured["artifacts"] == ("artifact",)
    assert captured["linker_flags"] == expected_flags
    assert isinstance(captured["primary_object"], Path)
    assert captured["primary_object"].name == "arx_module.o"
    assert captured["output_file"] == output_file
    assert output_file.read_bytes() == b"BIN"
    assert chmod_calls == [(str(output_file), 0o755)]
