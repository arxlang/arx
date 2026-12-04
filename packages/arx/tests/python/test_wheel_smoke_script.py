"""
title: Artifact contract and safety tests for installed-wheel smoke tooling.
"""

from __future__ import annotations

import importlib.util
import io
import runpy
import sys
import tarfile

from pathlib import Path
from types import ModuleType
from unittest.mock import Mock
from zipfile import ZipFile

import pyarrow as pa
import pyarrow.compute as pc
import pytest

from arxpy import (
    ArtifactKind,
    CompileError,
    Compiler,
    Diagnostic,
    DiagnosticSeverity,
)
from irx.native import COMPUTE_CATALOG
from llvmlite import binding as llvm

SCRIPT_PATH = (
    Path(__file__).resolve().parents[4] / "scripts" / "test_wheels.py"
)


def load_test_module(name: str, path: Path) -> ModuleType:
    """
    title: Load shared scripts and oracles without test-package collisions.
    parameters:
      name: Name identifying the declaration or operation.
      path: Path to the input or output resource.
    returns: Loaded shared scripts and oracles without test-package collisions.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


wheel_smoke = load_test_module("arx_test_wheels_script", SCRIPT_PATH)
math_contract = load_test_module(
    "arx_test_math_oracle",
    SCRIPT_PATH.parents[1] / "packages/irx/tests/test_arrow_math_contract.py",
)


def test_list_smoke_compiles_lazy_range_and_materialization(
    tmp_path: Path,
) -> None:
    """
    title: Compile the actual wheel fixture against the current range contract.
    parameters:
      tmp_path: Directory for the file-backed wheel consumer.
    """
    source = tmp_path / "list_smoke.x"
    source.write_text(wheel_smoke.LIST_MODULE, encoding="utf-8")
    compiler = Compiler()
    artifact = compiler.compile(
        compiler.parse_file(source),
        kind=ArtifactKind.LLVM_IR,
    )
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()


@pytest.mark.parametrize("invalid", [None, "type", "options"])
def test_installed_pure_arx_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, invalid: str | None
) -> None:
    """
    title: Execute installed source-only math against the shared f64 oracle.
    parameters:
      tmp_path: Temporary directory for this test.
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      invalid: Invalid.
    """
    wheel = wheel_smoke.build_pure_arx_fixture_wheel(
        SCRIPT_PATH.parents[1], tmp_path
    )
    site = tmp_path / "installed"
    with ZipFile(wheel) as archive:
        assert all(
            name.endswith((".x", ".toml")) or ".dist-info/" in name
            for name in archive.namelist()
        )
        archive.extractall(site)
    monkeypatch.syspath_prepend(str(site))
    app = tmp_path / "app"
    app.mkdir()
    (app / ".arxproject.toml").write_text(
        '[project]\nname="consumer"\nversion="0"\n'
        'dependencies=["demo-arx-math"]\n'
    )
    source = app / "main.x"
    text = wheel_smoke.PURE_ARX_MODULE
    if invalid is not None:
        text = text.replace(
            "package_sqrt(value=value)",
            "package_sqrt(value=cast(value, f32))"
            if invalid == "type"
            else "package_sqrt(value=value, options=1)",
        )
    source.write_text(text)
    compiler = Compiler()
    if invalid is not None:
        with pytest.raises(CompileError) as captured:
            compiler.compile_file(source, kind=ArtifactKind.LLVM_IR)
        assert any(
            diagnostic.code and diagnostic.code.startswith("S")
            for diagnostic in captured.value.diagnostics
        )
        return
    artifact = compiler.compile_file(source, kind=ArtifactKind.LLVM_IR)
    assert artifact.llvm_ir is not None
    llvm.parse_assembly(artifact.llvm_ir).verify()
    module = llvm.parse_assembly(artifact.llvm_ir)
    operations = {
        tuple(instruction.operands)[1].get_constant_value()
        for function in module.functions
        for block in function.blocks
        for instruction in block.instructions
        if instruction.opcode == "call"
        and tuple(instruction.operands)[-1].name == "irx_arrow_compute"
    }
    assert operations == {
        COMPUTE_CATALOG[name].operation_id
        for name in ("sqrt", "exp", "add_checked", "is_null", "coalesce")
    }
    assert "llvm.sqrt" not in artifact.llvm_ir
    assert 'call double @"sqrt"' not in artifact.llvm_ir

    # One authoritative vector/ULP policy covers PyArrow, the raw native ABI,
    # and this compiled installed-package path; do not copy the matrix here.
    vectors = {
        kernel: [
            (arguments[0], math_contract.decimal_reference(kernel, arguments))
            for arguments in math_contract.FINITE[kernel]
        ]
        + [
            (arguments[0], expected)
            for arguments, expected in math_contract.SPECIAL[kernel]
        ]
        for kernel in ("sqrt", "exp")
    }
    rows = max(len(values) for values in vectors.values())
    inputs = pa.record_batch(
        [
            pa.array(
                [value for value, _ in values] + [None] * (rows - len(values)),
                type=pa.float64(),
            )
            for values in vectors.values()
        ],
        names=["root", "exponent"],
    )
    empty = inputs.slice(0, 0)
    nulls = pa.record_batch(
        [pa.array([None], type=pa.float64())] * 2, schema=inputs.schema
    )
    with pa.OSFile(str(app / "math-input.arrow"), "wb") as sink:
        with pa.ipc.new_stream(sink, inputs.schema) as writer:
            for batch in (inputs, empty, nulls):
                writer.write_batch(batch)
    executable = compiler.compile_file(source, output=app / "program")
    result = compiler.run(executable, cwd=app, timeout=30)
    assert result.exit_code == 0, result.stderr
    with pa.ipc.open_stream(app / "math-output.arrow") as reader:
        batches = list(reader)
    assert [batch.num_rows for batch in batches] == [rows, 0, 1]
    table = pa.Table.from_batches(batches)
    for index, (kernel, values) in enumerate(vectors.items()):
        expected_values = (
            [expected for _, expected in values]
            + [None] * (rows - len(values))
            + [None]
        )
        arrow = pc.call_function(kernel, [inputs.column(index)])
        for shape in ("scalar", "series"):
            output = table.column(f"{kernel}_{shape}")
            assert output.type == pa.float64()
            assert output.null_count == expected_values.count(None)
            for row, expected in enumerate(expected_values):
                math_contract.assert_result(kernel, output[row], expected)
                if row < rows:
                    math_contract.assert_result(
                        kernel, output[row], arrow[row].as_py()
                    )


@pytest.mark.parametrize("content", ["adapter.cpp", "build.py", "native"])
def test_pure_arx_fixture_rejects_author_glue(
    tmp_path: Path, content: str
) -> None:
    """
    title: Do not let the source-only acceptance fixture acquire native glue.
    parameters:
      tmp_path: Temporary directory for this test.
      content: Content to process.
    """
    fixture = tmp_path / "packages/arx/tests/fixtures/pure-arx-package"
    fixture.mkdir(parents=True)
    manifest = fixture / ".arxproject.toml"
    manifest.write_text('[project]\nname="demo-arx-math"\nversion="0"\n')
    if content == "native":
        manifest.write_text(manifest.read_text() + "\n[native]\nversion=1\n")
    else:
        (fixture / content).write_text("not a pure-Arx source")
    with pytest.raises(ValueError, match="pure-Arx fixture"):
        wheel_smoke.build_pure_arx_fixture_wheel(tmp_path, tmp_path)


def test_smoke_driver_reports_structured_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """
    title: Print every diagnostic without inventing absent source locations.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      tmp_path: Temporary directory for this test.
      capsys: Fixture capturing standard output and error streams.
    """
    error = CompileError(
        "compilation failed",
        diagnostics=[
            Diagnostic(
                DiagnosticSeverity.ERROR,
                "cannot assign RangeType to list",
                "list_smoke.x",
                8,
                3,
                "S010",
            ),
            Diagnostic(
                DiagnosticSeverity.ERROR,
                "unsupported operation",
                "support.x",
                4,
                None,
            ),
            Diagnostic(
                DiagnosticSeverity.ERROR,
                "native compiler unavailable",
                "<unknown>",
                None,
                None,
                "N001",
            ),
        ],
    )
    compiler = Mock()
    compiler.compile_file.side_effect = error
    monkeypatch.setattr("arxpy.Compiler", Mock(return_value=compiler))
    monkeypatch.chdir(tmp_path)
    # This unit test mocks the installed interpreter and compilation boundary.
    for name in ("arx", "arxjit", "astx", "irx", "arxpy"):
        monkeypatch.setattr(
            importlib.import_module(name),
            "__file__",
            str(tmp_path / name / "__init__.py"),
        )
    driver = tmp_path / "smoke.py"
    driver.write_text(wheel_smoke.SMOKE_DRIVER, encoding="utf-8")

    with pytest.raises(CompileError) as captured:
        runpy.run_path(str(driver), run_name="__main__")

    assert captured.value is error
    compiler.run.assert_not_called()
    assert capsys.readouterr().err.splitlines() == [
        "list_smoke.x:8:3: error [S010]: cannot assign RangeType to list",
        "support.x:4: error: unsupported operation",
        "<unknown>: error [N001]: native compiler unavailable",
    ]


@pytest.fixture
def artifact_workspace(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Path:
    """
    title: Create minimal artifacts with an arbitrary Python requirement.
    summary: A synthetic future requirement proves the audit reads
      configuration rather than copying the repository's current
      support range.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies
        and settings.
      tmp_path: Temporary directory for this test.
    returns: Created minimal artifacts with an arbitrary Python requirement.
    """
    package = wheel_smoke.PackageArtifact("sample", "sample", "sample")
    monkeypatch.setattr(wheel_smoke, "PACKAGES", (package,))
    package_dir = tmp_path / "packages" / "sample"
    dist = package_dir / "dist"
    dist.mkdir(parents=True)
    manifest = '[project]\nrequires-python = ">=3.99,<4"\n'
    (tmp_path / "pyproject.toml").write_text(manifest, encoding="utf-8")
    (package_dir / "pyproject.toml").write_text(manifest, encoding="utf-8")
    license_text = b"test license\n"
    (tmp_path / "LICENSE").write_bytes(license_text)
    with ZipFile(dist / "sample-1.0-py3-none-any.whl", "w") as archive:
        archive.writestr(
            "sample-1.0.dist-info/METADATA",
            "Name: sample\nVersion: 1.0\nRequires-Python: >=3.99,<4\n",
        )
        archive.writestr("sample-1.0.dist-info/licenses/LICENSE", license_text)
        archive.writestr("sample/py.typed", "")
    with tarfile.open(dist / "sample-1.0.tar.gz", "w:gz") as archive:
        member = tarfile.TarInfo("sample-1.0/LICENSE")
        member.size = len(license_text)
        archive.addfile(member, io.BytesIO(license_text))
    return tmp_path


def test_audit_reads_python_requirement_from_manifests(
    artifact_workspace: Path,
) -> None:
    """
    title: Artifact checks follow the declared requirement without a code edit.
    parameters:
      artifact_workspace: Artifact workspace.
    """
    (wheel,) = wheel_smoke.audit_artifacts(artifact_workspace)
    assert wheel.name == "sample-1.0-py3-none-any.whl"


def test_python_requirement_rejects_non_string_metadata(
    tmp_path: Path,
) -> None:
    """
    title: Reject malformed Python requirements rather than auditing them.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = [">=3.99"]\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="requires-python must be a string"):
        wheel_smoke.python_requirement(tmp_path)


@pytest.mark.parametrize("changed", ["root", "package", "wheel"])
def test_audit_rejects_inconsistent_python_requirements(
    artifact_workspace: Path,
    changed: str,
) -> None:
    """
    title: Root, package, and wheel Python requirements must agree.
    parameters:
      artifact_workspace: Artifact workspace.
      changed: Changed.
    """
    package_dir = artifact_workspace / "packages" / "sample"
    if changed == "wheel":
        wheel = next((package_dir / "dist").glob("*.whl"))
        with ZipFile(wheel, "w") as archive:
            archive.writestr(
                "sample-1.0.dist-info/METADATA",
                "Name: sample\nVersion: 1.0\nRequires-Python: >=3.98,<4\n",
            )
    else:
        directory = artifact_workspace if changed == "root" else package_dir
        (directory / "pyproject.toml").write_text(
            '[project]\nrequires-python = ">=3.98,<4"\n',
            encoding="utf-8",
        )

    with pytest.raises(RuntimeError, match="Requires-Python"):
        wheel_smoke.audit_artifacts(artifact_workspace)


def test_run_smoke_uses_and_removes_only_a_tool_owned_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """
    title: Wheel smoke execution preserves every pre-existing directory.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      tmp_path: Temporary directory for this test.
    """
    caller_directory = tmp_path / "caller-data"
    caller_directory.mkdir()
    caller_sentinel = caller_directory / "keep.txt"
    caller_sentinel.write_text("keep", encoding="utf-8")

    smoke_root = tmp_path / ".tmp" / "wheel-smoke"
    existing_directory = smoke_root / "existing"
    existing_directory.mkdir(parents=True)
    existing_sentinel = existing_directory / "keep.txt"
    existing_sentinel.write_text("keep", encoding="utf-8")

    install = Mock(return_value=(Path(sys.executable), {}))
    execute = Mock()
    monkeypatch.setattr(wheel_smoke, "_install_wheels", install)
    monkeypatch.setattr(
        wheel_smoke,
        "build_native_fixture_wheel",
        Mock(return_value=tmp_path / "fixture.whl"),
    )
    monkeypatch.setattr(
        wheel_smoke,
        "build_pure_arx_fixture_wheel",
        Mock(return_value=tmp_path / "pure-arx.whl"),
    )
    monkeypatch.setattr(wheel_smoke.subprocess, "run", execute)

    wheel_smoke.run_smoke(tmp_path, (), False)

    work_dir = install.call_args.args[1]
    assert isinstance(work_dir, Path)
    assert work_dir.parent == smoke_root
    assert work_dir.name.startswith("run-")
    assert not work_dir.exists()
    assert execute.call_args.kwargs["cwd"] == work_dir
    assert caller_sentinel.read_text(encoding="utf-8") == "keep"
    assert existing_sentinel.read_text(encoding="utf-8") == "keep"


@pytest.mark.parametrize("unsafe_path", [".", "..", "/tmp"])
def test_cli_rejects_caller_controlled_work_directories(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    unsafe_path: str,
) -> None:
    """
    title: The CLI has no option that accepts a deletion destination.
    parameters:
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
      tmp_path: Temporary directory for this test.
      unsafe_path: Path to unsafe.
    """
    sentinel = tmp_path / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["test_wheels.py", "--work-dir", unsafe_path],
    )

    with pytest.raises(SystemExit) as captured:
        wheel_smoke.main()

    assert captured.value.code == 2
    assert sentinel.read_text(encoding="utf-8") == "keep"
