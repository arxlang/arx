"""
title: End-to-end tests for the public ArxPy compiler facade.
"""

from __future__ import annotations

import subprocess
import sys

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from arxpy import (
    ArtifactKind,
    CompilationArtifact,
    CompileError,
    Compiler,
    ExecutionError,
    ParseError,
)

MODULE_DOCSTRING = """```
title: ArxPy test module
```
"""
FUNCTION_SOURCE = (
    MODULE_DOCSTRING
    + """fn identity(value: i32) -> i32:
  ```
  title: identity
  ```
  return value
"""
)
MAIN_SOURCE = (
    MODULE_DOCSTRING
    + """fn main() -> i32:
  ```
  title: main
  ```
  return 7
"""
)


def test_import_does_not_initialize_llvm() -> None:
    """
    title: Importing the public facade remains independent of LLVM startup.
    """
    command = (
        "import sys; import arxpy; "
        "assert 'llvmlite.binding' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", command], check=True)


def test_parse_string_returns_attributed_program() -> None:
    """
    title: parse_string returns a reusable parsed program.
    """
    program = Compiler().parse_string(
        FUNCTION_SOURCE,
        filename="memory.x",
        module_name="demo",
    )
    assert program.filename == "memory.x"
    assert program.module_name == "demo"
    assert program.module.name == "demo"
    assert program.origin is None


def test_parse_error_has_frontend_code_and_location() -> None:
    """
    title: Parser failures cross the facade as located structured diagnostics.
    """
    with pytest.raises(ParseError) as captured:
        Compiler().parse_string(MODULE_DOCSTRING + "fn broken(")

    [diagnostic] = captured.value.diagnostics
    assert diagnostic.code == "ARX-PARSE-001"
    assert diagnostic.line is not None
    assert diagnostic.column is not None
    assert diagnostic.filename == "<string>"


def test_parse_file_reports_missing_source(tmp_path: Path) -> None:
    """
    title: Source I/O errors become ParseError rather than leaking OSError.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    missing = tmp_path / "missing.x"
    with pytest.raises(ParseError) as captured:
        Compiler().parse_file(missing)
    assert captured.value.diagnostics[0].code == "ARXPY-SOURCE-001"


def test_check_returns_checked_program() -> None:
    """
    title: check performs semantic analysis without materializing an artifact.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(FUNCTION_SOURCE)
    checked = compiler.check(parsed)
    assert checked.parsed is parsed


def test_lazy_range_is_available_without_an_origin() -> None:
    """
    title: In-memory hosts share lazy range values without a source module.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(
        MODULE_DOCSTRING
        + "fn make(stop: i32) -> range:\n  return range(stop)\n"
        "fn main() -> i32:\n  return make(4)[3]\n"
    )
    artifact = compiler.compile(
        compiler.check(parsed), kind=ArtifactKind.LLVM_IR
    )
    assert artifact.llvm_ir is not None
    assert "{i64, i64, i64}" in artifact.llvm_ir
    assert "builtins__generators__range" not in artifact.llvm_ir


def test_check_translates_semantic_diagnostics() -> None:
    """
    title: Semantic failures become CompileError diagnostics.
    """
    source = (
        MODULE_DOCSTRING
        + """fn broken() -> i32:
  ```
  title: broken
  ```
  return missing
"""
    )
    compiler = Compiler()
    parsed = compiler.parse_string(source, filename="broken.x")
    with pytest.raises(CompileError) as captured:
        compiler.check(parsed)
    assert captured.value.diagnostics
    assert captured.value.diagnostics[0].filename == "broken.x"


def test_in_memory_import_requires_an_origin() -> None:
    """
    title: Imports from unattributed in-memory input fail at the API boundary.
    """
    source = MODULE_DOCSTRING + "import support.arithmetic\n"
    compiler = Compiler()
    parsed = compiler.parse_string(source)
    with pytest.raises(CompileError) as captured:
        compiler.check(parsed)
    assert captured.value.diagnostics[0].code == "ARXPY-IMPORT-001"


def test_missing_file_import_is_a_located_semantic_diagnostic(
    tmp_path: Path,
) -> None:
    """
    title: Host module lookup failures cross ArxPy with a stable IRx code.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        MODULE_DOCSTRING + "import missing.module\n",
        encoding="utf-8",
    )
    compiler = Compiler()
    with pytest.raises(CompileError) as captured:
        compiler.check(compiler.parse_file(source))
    [diagnostic] = captured.value.diagnostics
    assert diagnostic.code == "S011"
    assert diagnostic.filename == str(source.resolve())
    assert diagnostic.line == 4
    assert diagnostic.column == 1


def test_compile_llvm_ir_without_temporary_artifact() -> None:
    """
    title: LLVM IR can be returned entirely in memory.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(FUNCTION_SOURCE)
    artifact = compiler.compile(parsed, kind=ArtifactKind.LLVM_IR)
    assert artifact.kind is ArtifactKind.LLVM_IR
    assert artifact.path is None
    assert artifact.llvm_ir is not None
    assert "define" in artifact.llvm_ir


def test_compile_llvm_ir_can_write_caller_path(tmp_path: Path) -> None:
    """
    title: An explicit LLVM IR output is materialized at the requested path.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    output = tmp_path / "module.ll"
    artifact = Compiler().compile(
        Compiler().parse_string(FUNCTION_SOURCE),
        kind=ArtifactKind.LLVM_IR,
        output=output,
    )
    assert artifact.path == output.resolve()
    assert output.read_text(encoding="utf-8") == artifact.llvm_ir


def test_in_memory_object_requires_output_path() -> None:
    """
    title: The facade never creates an implicit temporary native artifact.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(FUNCTION_SOURCE)
    with pytest.raises(CompileError) as captured:
        compiler.compile(parsed, kind=ArtifactKind.OBJECT)
    assert captured.value.diagnostics[0].code == "ARXPY-OUTPUT-001"


def test_compile_object_materializes_requested_path(tmp_path: Path) -> None:
    """
    title: Object compilation returns a typed persistent artifact.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    output = tmp_path / "module.o"
    compiler = Compiler()
    artifact = compiler.compile(
        compiler.parse_string(FUNCTION_SOURCE),
        kind=ArtifactKind.OBJECT,
        output=output,
    )
    assert artifact == CompilationArtifact(
        kind=ArtifactKind.OBJECT,
        path=output.resolve(),
    )
    assert output.stat().st_size > 0


def test_executable_requires_main(tmp_path: Path) -> None:
    """
    title: Explicit executable requests reject programs without an entrypoint.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(FUNCTION_SOURCE)
    with pytest.raises(CompileError) as captured:
        compiler.compile(
            parsed,
            kind=ArtifactKind.EXECUTABLE,
            output=tmp_path / "program",
        )
    assert captured.value.diagnostics[0].code == "ARXPY-ENTRY-001"


def test_compile_and_run_executable(tmp_path: Path) -> None:
    """
    title: Executable results capture a program's non-zero exit as data.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    compiler = Compiler()
    artifact = compiler.compile(
        compiler.parse_string(MAIN_SOURCE),
        output=tmp_path / "program",
    )
    assert artifact.kind is ArtifactKind.EXECUTABLE
    result = compiler.run(artifact)
    assert result.exit_code == 7
    assert result.stdout == ""
    assert result.stderr == ""


def test_run_rejects_non_executable_artifact(tmp_path: Path) -> None:
    """
    title: run rejects object and IR artifacts before starting a subprocess.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    artifact = CompilationArtifact(
        kind=ArtifactKind.OBJECT,
        path=tmp_path / "module.o",
    )
    with pytest.raises(ExecutionError) as captured:
        Compiler().run(artifact)
    assert captured.value.diagnostics[0].code == "ARXPY-EXECUTABLE-001"


def test_repeated_and_concurrent_parse_calls_are_isolated() -> None:
    """
    title: The global frontend buffer is serialized across Compiler instances.
    """
    module_names = [f"module_{index}" for index in range(16)]

    def parse(module_name: str) -> str:
        """
        title: Parse one module through an independent compiler instance.
        parameters:
          module_name: Module name to resolve.
        returns: Parsed one module through an independent compiler instance.
        """
        program = Compiler().parse_string(
            FUNCTION_SOURCE,
            module_name=module_name,
        )
        return program.module.name

    with ThreadPoolExecutor(max_workers=4) as executor:
        actual = list(executor.map(parse, module_names))
    assert actual == module_names


def test_file_builtin_through_check_and_build(tmp_path: Path) -> None:
    """
    title: ArxPy shares the file builtin's semantic and native paths.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = (
        MODULE_DOCSTRING
        + """fn main() -> i32:
  f: file = open("arxpy-file.txt", mode="w")
  assert f.write("ok") == 2
  return 0
"""
    )
    compiler = Compiler()
    parsed = compiler.parse_string(source)
    compiler.check(parsed)
    artifact = compiler.compile(parsed, output=tmp_path / "file-program")
    assert artifact.path is not None
    result = subprocess.run(
        [str(artifact.path)],
        cwd=tmp_path,
        capture_output=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "arxpy-file.txt").read_bytes() == b"ok"


def test_lifecycle_through_facade(tmp_path: Path) -> None:
    """
    title: ArxPy check and compile share constructor and lifetime semantics.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = (
        MODULE_DOCSTRING
        + """class Counter:
  value: i32 = 0
  fn __init__(self, value: i32) -> none:
    self.value = value
    return none
  fn __del__(self) -> none:
    print(self.value)
    return none
fn make() -> Counter:
  return Counter(value=7)
fn main() -> i32:
  counter: Counter = make()
  alias: Counter = counter
  return alias.value - 7
"""
    )
    compiler = Compiler()
    parsed = compiler.parse_string(source)
    compiler.check(parsed)
    artifact = compiler.compile(parsed, output=tmp_path / "lifecycle")
    result = compiler.run(artifact, timeout=15)
    assert result.exit_code == 0, result.stderr
    assert result.stdout == "7\n"


@pytest.mark.parametrize("factory", ["File", "open"])
def test_file_builtin_is_available_in_memory(factory: str) -> None:
    """
    title: ArxPy supplies canonical File registration without project files.
    parameters:
      factory: Factory.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        MODULE_DOCSTRING + "import File as F from builtins.files\n"
        "fn make(path: str) -> F:\n"
        f"  return {factory}(file=path)\n"
    )
    checked = compiler.check(program)
    artifact = compiler.compile(checked, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    assert "irx_file_open" in artifact.llvm_ir


def test_keyword_calls_compile_without_filesystem_origin() -> None:
    """
    title: The public facade retains named arguments through check and compile.
    """
    compiler = Compiler()
    parsed = compiler.parse_string(
        MODULE_DOCSTRING
        + """fn f(a: i32, b: i32 = a + 1, c: i32 = 4) -> i32:
  return a + b + c
fn main() -> i32:
  return f(c=9, a=2)
"""
    )
    artifact = compiler.compile(
        compiler.check(parsed), kind=ArtifactKind.LLVM_IR
    )
    assert artifact.llvm_ir is not None


@pytest.mark.parametrize(
    ("declaration", "line"),
    [
        ("fn native() -> i32:\n  return 0", 4),
        ("extern native() -> i32", 4),
        ("var value: i32 = 1", 4),
        ("class Example:", 4),
        ("assert true", 4),
        ("@decorate\nfn native(value: i32) -> i32", 4),
        ("@<T: i32>\nextern native(value: @{T}) -> @{T}", 5),
        ("@<T: i32>\nfn native(value: @{T}) -> @{T}:\n  return value", 5),
    ],
)
def test_interface_string_grammar(declaration: str, line: int) -> None:
    """
    title: Locate rejected interface declarations.
    parameters:
      declaration: Invalid declaration under test.
      line: Physical line containing the invalid syntax.
    """
    with pytest.raises(ParseError) as caught:
        Compiler().parse_string(
            MODULE_DOCSTRING + declaration + "\n", filename="sample.xi"
        )
    error = caught.value.diagnostics[0]
    assert error.filename == "sample.xi"
    assert error.line == line


@pytest.mark.parametrize(
    ("signature", "line"),
    [
        ("fn native() -> i32", 4),
        ("@<T: i32>\nfn native(value: @{T}) -> @{T}", 5),
    ],
)
def test_interface_string_has_no_native_provider(
    signature: str, line: int
) -> None:
    """
    title: Giving a string an interface filename cannot grant a native binding.
    parameters:
      signature: Ordinary or templated interface declaration.
      line: Physical line of the bodyless function.
    """
    compiler = Compiler()
    program = compiler.parse_string(
        MODULE_DOCSTRING + signature + "\n", filename="module.xi"
    )
    with pytest.raises(CompileError) as caught:
        compiler.check(program)
    error = caught.value.diagnostics[0]
    assert (error.filename, error.line) == ("module.xi", line)
    assert "native provider" in error.message


def test_paired_module_aliases_and_imports(tmp_path: Path) -> None:
    """
    title: Share imports and nested forward aliases across sources.
    parameters:
      tmp_path: Temporary project directory.
    """
    implementation = tmp_path / "pair.x"
    interface = implementation.with_suffix(".xi")
    shared = "import stdlib.math as math\n"
    interface.write_text(MODULE_DOCSTRING + shared + "type Rows = list[Row]\n")
    implementation.write_text(
        MODULE_DOCSTRING + shared + "type Row = i32\n"
        "fn main() -> Row:\n  rows: Rows = [0]\n  return rows[0]\n"
    )
    compiler = Compiler()
    entry = compiler.parse_file(implementation)
    assert {
        alias.name: alias.loc.source_name
        for alias in entry.module.type_aliases
    } == {"Row": str(implementation), "Rows": str(interface)}
    compiler.check(entry)
    root = compiler.parse_file(interface)
    assert root.source == interface.read_text()
    compiler.check(root)
    with pytest.raises(CompileError) as caught:
        compiler.compile(root, kind=ArtifactKind.EXECUTABLE)
    assert "cannot be run" in caught.value.diagnostics[0].message


@pytest.mark.parametrize(
    ("interface_text", "implementation_text", "message"),
    [
        ("fn item() -> i32", "fn item() -> i32:\n  return 1", "duplicate"),
        ("type Item = i32", "type Item = i64", "duplicate"),
        ("type Shape[Any]", "type Shape = i32", "duplicate"),
        ("type Shape = i32", "type Shape[Any]", "duplicate"),
        ("type Shape[Any]", "class Shape:\n  value: i32", "duplicate"),
        ("import stdlib.math as m", "import stdlib.memory as m", "duplicate"),
        ("type Item = Row", "type Row = Item", "cyclic"),
    ],
)
def test_paired_header_errors(
    tmp_path: Path, interface_text: str, implementation_text: str, message: str
) -> None:
    """
    title: Locate conflicting declarations and alias cycles in a pair.
    parameters:
      tmp_path: Temporary project directory.
      interface_text: Interface source under test.
      implementation_text: Implementation source under test.
      message: Expected diagnostic fragment.
    """
    interface = tmp_path / "pair.xi"
    implementation = interface.with_suffix(".x")
    interface.write_text(MODULE_DOCSTRING + interface_text + "\n")
    implementation.write_text(MODULE_DOCSTRING + implementation_text + "\n")
    with pytest.raises(ParseError) as caught:
        Compiler().parse_file(implementation)
    error = caught.value.diagnostics[0]
    assert message in error.message
    assert error.line == 4
    if message == "duplicate":
        assert str(interface) in error.message and error.filename == str(
            implementation
        )


def test_imported_universal_function(tmp_path: Path) -> None:
    """
    title: Compile a union argument through a private template in its module.
    parameters:
      tmp_path: Directory for the two modules and linked executable.
    """
    (tmp_path / "library.x").write_text(
        "```\ntitle: Universal functions\n```\n"
        "@<T: Type>\nfn hidden(v: @{T}) -> private :: @{T}:\n  return v\n"
        "@<T>\nfn forward(v: @{T}) -> public :: @{T}:\n"
        "  return hidden<@{T}>(v)\n"
        "@<T>\nfn count(v: @{T}) -> public :: i64:\n  return len(v)\n",
        encoding="utf-8",
    )
    entry = tmp_path / "main.x"
    entry.write_text(
        "```\ntitle: Import universal functions\n```\n"
        "import (forward, count) from library\ntype Width = i8 | i32\n"
        "fn main() -> i32:\n  value: Width = 777\n"
        "  assert forward<Width>(value) == 777\n"
        "  assert forward<i32 | i8>(value) == 777\n"
        '  assert count<str>("abc") == 3\n  return 0\n',
        encoding="utf-8",
    )
    compiler = Compiler()
    program = compiler.check(compiler.parse_file(entry))
    artifact = compiler.compile(program, output=tmp_path / "app")
    assert compiler.run(artifact).exit_code == 0


def test_compile_class_specialization(tmp_path: Path) -> None:
    """
    title: Compile and execute inherited initialization through the facade.
    parameters:
      tmp_path: Destination of the executable.
    """
    compiler = Compiler()
    source = (
        MODULE_DOCSTRING
        + """@<T: i32 | i64>
class Box:
  value: @{T}

  fn __init__(self, value: @{T} = 7) -> none:
    self.value = value

  fn get(self) -> @{T}:
    return self.value

@<U: i32>
class Child(Box<@{U}>):
  marker: i32

fn main() -> i32:
  obj: auto = Child<i32>()
  return obj.get()
"""
    )
    artifact = compiler.compile(
        compiler.parse_string(source), output=tmp_path / "program"
    )
    assert compiler.run(artifact).exit_code == 7
