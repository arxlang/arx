"""
title: Bundled builtin-module loading and resolution tests.
"""

from __future__ import annotations

import shutil
import tomllib
import zipfile

from dataclasses import replace
from pathlib import Path
from textwrap import dedent

import astx as irx_astx
import pytest

from arx import builtins
from arx import main as main_module
from arx.exceptions import ParserException
from arx.testing import ArxTestRunner
from irx.analysis import analyze_modules
from irx.diagnostics import SemanticError

HAS_CLANG = shutil.which("clang") is not None


def test_bundled_builtin_package_data_is_present() -> None:
    """
    title: Bundled builtin sources are present in package resources.
    """
    assert builtins.list_builtin_modules() == (
        "collections",
        "exceptions",
        "files",
    )
    assert builtins.resolve_builtin_resource("files").name == "files.x"
    assert "class File:" in builtins.get_builtin_source("files")

    root_asset = builtins.load_builtin_module("builtins")
    child_asset = builtins.load_builtin_module("builtins.files")
    assert root_asset.origin == "arx:builtins/__init__.x"
    assert root_asset.is_package is True
    assert child_asset.origin == "arx:builtins/files.x"
    assert child_asset.is_package is False

    pyproject = tomllib.loads(
        Path("packages/arx/pyproject.toml").read_text("utf-8")
    )
    includes = pyproject["tool"]["poetry"]["include"]
    assert "src/arx/builtins/**/*.x" in includes
    assert "src/arx/builtins/**/*.xi" in includes


def test_file_import_resolver_loads_builtins_from_packaged_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    title: Internal builtin resolution loads packaged compiler resources.
    parameters:
      tmp_path: Temporary directory for this test.
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
    """
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "main.x"
    source.write_text(
        "fn main() -> i32:\n  return 0\n",
        encoding="utf-8",
    )

    resolver = main_module.FileImportResolver((str(source),))
    root_import = irx_astx.ImportFromStmt(
        [irx_astx.AliasExpr("files")],
        module="builtins",
        level=0,
    )
    child_import = irx_astx.ImportFromStmt(
        [irx_astx.AliasExpr("File")],
        module="builtins.files",
        level=0,
    )

    parent = resolver("main", root_import, "builtins")
    child = resolver("main", child_import, "builtins.files")

    assert parent.key == "builtins"
    assert parent.origin == "arx:builtins/__init__.x"

    assert child.key == "builtins.files"
    assert child.origin == "arx:builtins/files.x"


def test_file_import_resolver_keeps_intrinsic_range_for_user_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    title: Imported project modules need no source range implementation.
    parameters:
      tmp_path: Temporary directory for this test.
      monkeypatch: Fixture for temporarily replacing dependencies and settings.
    """
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            import value from helper

            fn main() -> i32:
              return value()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    helper = tmp_path / "helper.x"
    helper.write_text(
        dedent(
            """
            fn value() -> i32:
              values: list[i32] = list(range(0, 4))
              return 2
            """
        ).lstrip(),
        encoding="utf-8",
    )

    resolver = main_module.FileImportResolver((str(source),))
    import_node = irx_astx.ImportFromStmt(
        [irx_astx.AliasExpr("value")],
        module="helper",
        level=0,
    )

    parsed = resolver("main", import_node, "helper")

    assert parsed.key == "helper"
    assert isinstance(parsed.ast.nodes[0], irx_astx.ImportFromStmt)
    assert parsed.ast.nodes[0].module == "builtins.exceptions"
    assert all(
        not isinstance(node, irx_astx.ImportFromStmt)
        or node.module != "builtins.generators"
        for node in parsed.ast.nodes
    )


def test_ambient_imports_do_not_require_a_range_module() -> None:
    """
    title: Range is intrinsic; source classes retain their ambient imports.
    """
    implicit_imports = builtins.get_ambient_builtin_imports("main")
    assert [item.module for item in implicit_imports] == [
        "builtins.files",
        "builtins.exceptions",
        "builtins.collections",
    ]


def test_arxmain_compiles_program_using_ambient_range_and_stdlib(
    tmp_path: Path,
) -> None:
    """
    title: Ambient builtins and stdlib remain distinct during compilation.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            import math from stdlib

            fn main() -> i32:
              return math.square(range(0, 4)[2])
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    emits_executable = app.compile()

    assert emits_executable is False
    assert output_file.is_file()
    assert output_file.stat().st_size > 0


@pytest.mark.parametrize(
    "source_text",
    [
        "import generators from builtins\n\nfn main() -> i32:\n  return 0\n",
        (
            "import range as rg from builtins.generators\n\n"
            "fn main() -> i32:\n  return 0\n"
        ),
        (
            "import (range as rg) from builtins.generators\n\n"
            "fn main() -> i32:\n  return 0\n"
        ),
    ],
)
def test_arxmain_rejects_public_builtin_imports(
    tmp_path: Path,
    source_text: str,
) -> None:
    """
    title: User modules cannot import internal compiler builtins directly.
    parameters:
      tmp_path: Temporary directory for this test.
      source_text: Source text.
    """
    source = tmp_path / "main.x"
    source.write_text(source_text, encoding="utf-8")

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    with pytest.raises(ParserException, match="cannot be imported directly"):
        app.compile()


def test_arxmain_compiles_imported_module_using_ambient_range(
    tmp_path: Path,
) -> None:
    """
    title: Imported project modules can call ambient range without imports.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    helper = tmp_path / "helper.x"
    helper.write_text(
        dedent(
            """
            fn value() -> i32:
              values: list[i32] = list(range(0, 4))
              return 2
            """
        ).lstrip(),
        encoding="utf-8",
    )
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            import value from helper

            fn main() -> i32:
              return value()
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    emits_executable = app.compile()

    assert emits_executable is False
    assert output_file.is_file()
    assert output_file.stat().st_size > 0


def test_arxmain_compiles_range_list_creation_with_variable_stop(
    tmp_path: Path,
) -> None:
    """
    title: Range list creation supports a non-literal stop expression.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            fn build(n: i32) -> none:
              xs: list[i32] = list(range(0, n))
              return none

            fn main() -> i32:
              build(4)
              return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    emits_executable = app.compile()

    assert emits_executable is False
    assert output_file.is_file()
    assert output_file.stat().st_size > 0


def test_arxmain_compiles_for_in_over_list_variable(
    tmp_path: Path,
) -> None:
    """
    title: For-in loops compile over list variables produced by range.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            fn main() -> i32:
              xs: list[i32] = list(range(0, 4))
              total: i32 = 0
              for value in xs:
                total = total + value
              return total
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    emits_executable = app.compile()

    assert emits_executable is False
    assert output_file.is_file()
    assert output_file.stat().st_size > 0


def test_arxmain_compiles_for_in_over_list_literal(
    tmp_path: Path,
) -> None:
    """
    title: For-in loops compile over literal lists.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            fn main() -> i32:
              total: i32 = 0
              for value in [1, 2, 3]:
                total = total + value
              return total
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    emits_executable = app.compile()

    assert emits_executable is False
    assert output_file.is_file()
    assert output_file.stat().st_size > 0


def test_arxmain_rejects_namespaced_range_reference_in_for_loop(
    tmp_path: Path,
) -> None:
    """
    title: Builtin range is still not available through a user namespace path.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            fn main() -> i32:
              for value in generators.range(0, 4):
                return value
              return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    with pytest.raises(
        SemanticError,
        match="cannot resolve name 'generators'",
    ):
        app.compile()


def test_ambient_builtin_injection_allows_local_range_definition(
    tmp_path: Path,
) -> None:
    """
    title: Local top-level definitions can override ambient builtin names.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            fn range(start: i32, stop: i32) -> i32:
              return stop

            fn main() -> i32:
              return range(0, 4)
            """
        ).lstrip(),
        encoding="utf-8",
    )

    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(tmp_path / "main.o"),
        is_lib=True,
    )

    module = app._get_codegen_astx()

    assert isinstance(module, irx_astx.Module)
    assert not any(
        isinstance(node, irx_astx.ImportFromStmt)
        and node.module == "builtins.generators"
        for node in module.nodes
    )
    declarations = [
        node
        for node in module.nodes
        if not isinstance(node, irx_astx.ImportFromStmt)
    ]
    assert isinstance(declarations[0], irx_astx.FunctionDef)
    assert declarations[0].prototype.name == "range"
    assert any(
        isinstance(node, irx_astx.ImportFromStmt)
        and node.module == "builtins.exceptions"
        for node in module.nodes
    )


def test_ambient_builtin_injection_allows_imported_range_binding(
    tmp_path: Path,
) -> None:
    """
    title: Imported top-level names can override ambient builtin names.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    helper = tmp_path / "helper.x"
    helper.write_text(
        dedent(
            """
            fn range(start: i32, stop: i32) -> i32:
              return stop
            """
        ).lstrip(),
        encoding="utf-8",
    )
    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            import range from helper

            fn main() -> i32:
              return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )

    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(tmp_path / "main.o"),
        is_lib=True,
    )

    module = app._get_codegen_astx()

    assert isinstance(module, irx_astx.Module)
    imports = [
        node
        for node in module.nodes
        if isinstance(node, irx_astx.ImportFromStmt)
    ]
    imported = next(node for node in imports if node.module == "helper")
    assert [alias.name for alias in imported.names] == ["range"]
    assert any(node.module == "builtins.exceptions" for node in imports)
    assert not any(
        isinstance(node, irx_astx.ImportFromStmt)
        and node.module == "builtins.generators"
        for node in module.nodes[1:]
    )


def test_arxmain_rejects_local_builtin_shadowing(tmp_path: Path) -> None:
    """
    title: Local user modules cannot shadow the reserved builtin namespace.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    local_builtins = tmp_path / "builtins"
    local_builtins.mkdir()
    (local_builtins / "__init__.x").write_text(
        dedent(
            """
            ```
            title: Local shadow package
            summary: Should never override compiler bundled builtins.
            ```
            """
        ).lstrip(),
        encoding="utf-8",
    )

    source = tmp_path / "main.x"
    source.write_text(
        dedent(
            """
            fn main() -> i32:
              print(range(0, 4)[0])
              return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )

    output_file = tmp_path / "main.o"
    app = main_module.ArxMain(
        input_files=[str(source)],
        output_file=str(output_file),
        is_lib=True,
    )

    with pytest.raises(
        (SemanticError, ValueError),
        match="reserved builtin namespace 'builtins' cannot be shadowed",
    ):
        app.compile()


@pytest.mark.skipif(
    not HAS_CLANG,
    reason="clang is required for end-to-end range assertion checks",
)
def test_range_builtin_rejects_zero_step_at_runtime(
    tmp_path: Path,
) -> None:
    """
    title: Zero step is rejected when executing the builtin range helper.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    entry = tmp_path / "test_range_zero_step.x"
    entry.write_text(
        dedent(
            """
            fn test_zero_step() -> none:
              values: list[i32] = list(range(0, 4, 0))
              return none
            """
        ).lstrip(),
        encoding="utf-8",
    )

    summary = ArxTestRunner(paths=(str(entry),)).run()

    assert summary.exit_code == 1
    assert summary.failed == 1
    failure = summary.results[0].assertion_failure
    assert failure is not None
    assert failure.message == "range() step must not be 0"


def test_zipped_builtin_module_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    title: Discover bundled interfaces directly from zipped resources.
    parameters:
      tmp_path: Temporary project directory.
      monkeypatch: Fixture for replacing package search paths.
    """
    archive = tmp_path / "builtins.zip"
    doc = "```\ntitle: Resource\n```\n"
    with zipfile.ZipFile(archive, "w") as output:
        output.writestr("pkg/__init__.xi", doc + "type Scalar = i32\n")
        output.writestr(
            "pkg/__init__.x", doc + "fn size() -> Scalar:\n  return 7\n"
        )
        output.writestr("other.xi", doc)
    with zipfile.ZipFile(archive) as bundle:
        monkeypatch.setattr(
            builtins, "_builtin_root", lambda: zipfile.Path(bundle)
        )
        assert builtins.list_builtin_modules() == ("other", "pkg")
        asset = builtins.load_builtin_module("builtins.pkg")
        assert asset.is_package and asset.companion
        resolver = main_module.FileImportResolver(())
        module = resolver._load_builtin_module("builtins.pkg")
        assert module.ast.type_aliases[0].name == "Scalar"
        assert builtins.load_builtin_module("builtins.other").origin.endswith(
            "other.xi"
        )


def test_collection_binding_requires_trusted_declaration() -> None:
    """
    title: Validate declaration membership, provider uniqueness and origin.
    """
    resolver = main_module.FileImportResolver(())
    module = resolver._load_builtin_module("builtins.collections")
    other = resolver._load_builtin_module("builtins.collections")
    assert {binding.declaration.name for binding in module.class_bindings} == {
        "list",
        "set",
        "tensor",
        "dataframe",
    }
    with pytest.raises(ValueError, match="belong to its module"):
        replace(module, class_bindings=other.class_bindings)
    with pytest.raises(ValueError, match="duplicate class implementation"):
        replace(module, class_bindings=module.class_bindings * 2)
    with pytest.raises(ValueError, match="reserved resource"):
        replace(module, origin="user/collections.xi")


def test_collection_methods_must_match_provider_signature() -> None:
    """
    title: Reject an invalid intrinsic before lowering its callers.
    """
    resolver = main_module.FileImportResolver(())
    module = resolver._load_builtin_module("builtins.collections")
    declaration = next(
        binding.declaration
        for binding in module.class_bindings
        if binding.declaration.name == "list"
    )
    (append,) = declaration.methods
    append.return_type = irx_astx.String()
    with pytest.raises(
        SemanticError, match=r"invalid intrinsic signature for list\.append"
    ):
        analyze_modules(module, resolver)
