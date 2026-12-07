#!/usr/bin/env python3
"""
title: Exercise native runtime code and generated resource cleanup under
  ASan and UBSan.
summary: Compile the runtime feature artifacts, not a separately maintained
  source list. Third-party Arrow libraries are not rebuilt or instrumented.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

from dataclasses import replace
from pathlib import Path

from llvmlite import binding as llvm

from arx.codegen import ArxBuilder
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.main import FileImportResolver, inject_ambient_builtin_imports
from arx.parser import Parser
from arxpy import Compiler
from arxpy.compiler import program_context
from irx.builder.runtime.linking import link_executable
from irx.builder.runtime.registry import get_default_runtime_feature_registry
from irx.typecheck import typechecked


@typechecked
def check_generated_ownership(
    fixture: Path,
    tests: tuple[str, ...],
    work: Path,
    flags: list[str],
    env: dict[str, str],
    cc: str,
    cxx: str,
) -> None:
    """
    title: Run compiled Arx ownership cases with instrumented runtimes.
    parameters:
      fixture: Source module containing the ownership tests.
      tests: Functions to invoke from the generated entry point.
      work: Directory for the generated program.
      flags: Clang sanitizer flags.
      env: Sanitizer execution environment.
      cc: Clang executable.
      cxx: Clang C++ executable.
    """
    calls = "".join(f"  {name}()\n" for name in tests)
    main = f"\nfn main() -> i32:\n{calls}  return 0\n"
    builder = ArxBuilder()
    if tests:
        ArxIO.string_to_buffer(fixture.read_text(encoding="utf-8") + main)
        parsed = inject_ambient_builtin_imports(Parser().parse(Lexer().lex()))
        resolver = FileImportResolver((str(fixture),))
        root = resolver.prepare_module(parsed, parsed.name, str(fixture))
        generated = builder.translate_modules(root, resolver)
    else:
        program = Compiler().parse_file(fixture)
        inject_ambient_builtin_imports(program.module)
        context = program_context(program)
        assert context is not None
        generated = builder.translate_modules(*context)
    module = llvm.parse_assembly(generated)
    module.verify()
    primary = work / f"{fixture.stem}.o"
    primary.write_bytes(builder.translator.target_machine.emit_object(module))
    features = builder.translator.runtime_features
    executable = work / fixture.stem
    link_executable(
        primary,
        executable,
        tuple(
            replace(artifact, compile_flags=(*artifact.compile_flags, *flags))
            for artifact in features.native_artifacts()
        ),
        (*features.linker_flags(), *flags),
        clang_binary=cc,
        cxx_binary=cxx,
    )
    subprocess.run([str(executable)], cwd=work, env=env, check=True)


def main() -> None:
    """
    title: Build a standalone instrumented executable and fail on diagnostics.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--leaks",
        action=argparse.BooleanOptionalAction,
        default=sys.platform != "darwin",
        help="enable LeakSanitizer (enabled by default outside macOS)",
    )
    args = parser.parse_args()
    cxx = shutil.which(os.environ.get("SANITIZER_CXX", "clang++"))
    cc = shutil.which(os.environ.get("SANITIZER_CC", "clang"))
    if not cxx or not cc:
        raise RuntimeError(
            "ASan/UBSan tests require Clang C and C++ compilers"
        )
    root = Path(__file__).resolve().parents[1]
    temp = root / ".tmp"
    temp.mkdir(exist_ok=True)
    registry = get_default_runtime_feature_registry()
    features = [
        registry.get(name)
        for name in ("buffer", "array", "record_batch", "parquet")
    ]
    artifacts = {
        artifact.path: artifact
        for feature in features
        for artifact in feature.artifacts
    }
    link_flags = list(
        dict.fromkeys(
            flag for feature in features for flag in feature.linker_flags
        )
    )
    includes = sorted(
        {
            str(path)
            for artifact in artifacts.values()
            for path in artifact.include_dirs
        }
    )
    flags = [
        "-fsanitize=address,undefined",
        "-fno-omit-frame-pointer",
        "-g1",
        "-O0",
    ]
    with tempfile.TemporaryDirectory(
        dir=temp, prefix="sanitizers-"
    ) as directory:
        work = Path(directory)
        objects: list[str] = []
        for index, artifact in enumerate(artifacts.values()):
            output = work / f"runtime-{index}.o"
            compiler = cc if artifact.kind == "c_source" else cxx
            command = [compiler, *flags, *artifact.compile_flags]
            command.extend(f"-I{path}" for path in includes)
            command.extend(["-c", str(artifact.path), "-o", str(output)])
            subprocess.run(command, check=True)
            objects.append(str(output))
        executable = work / "native-sanitizers"
        source = root / "packages/irx/tests/native/nullable_sanitizers.cc"
        subprocess.run(
            [
                cxx,
                *flags,
                "-std=c++20",
                *(f"-I{p}" for p in includes),
                str(source),
                *objects,
                *link_flags,
                "-o",
                str(executable),
            ],
            check=True,
        )
        env = dict(
            os.environ,
            ASAN_OPTIONS=f"detect_leaks={int(args.leaks)}:halt_on_error=1",
            UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1",
        )
        subprocess.run([str(executable)], cwd=work, env=env, check=True)
        check_generated_ownership(
            root / "packages/arx/tests/fixtures/native-package/consumer.x",
            (),
            work,
            flags,
            env,
            cc,
            cxx,
        )
        fixtures = root / "packages/arx/tests/arx"
        check_generated_ownership(
            fixtures / "test_text.x",
            ("test_resource_reassignment", "test_text_failures"),
            work,
            flags,
            env,
            cc,
            cxx,
        )
        check_generated_ownership(
            fixtures / "test_lists.x",
            (
                "test_call_scoped_list_borrows",
                "test_method_list_borrows",
                "test_list_element_borrows",
                "test_call_scoped_list_element_borrows",
                "test_list_copy",
                "test_list_copy_cleanup",
                "test_nested_list_values",
                "test_nested_list_cleanup",
                "test_indexed_list_stores",
                "test_indexed_list_store_failures",
            ),
            work,
            flags,
            env,
            cc,
            cxx,
        )
        check_generated_ownership(
            fixtures / "test_collection_inheritance.x",
            ("test_native_collection_subclasses",),
            work,
            flags,
            env,
            cc,
            cxx,
        )
        check_generated_ownership(
            fixtures / "test_sets.x",
            ("test_set_errors_and_growth",),
            work,
            flags,
            env,
            cc,
            cxx,
        )
        check_generated_ownership(
            fixtures / "test_class_lifecycle.x",
            (
                "test_owned_shapes",
                "test_owned_shape_boundaries",
                "test_const_field_borrows",
                "test_weak_class_handles",
                "test_weak_downgrade_cleanup",
                "test_callable_unwind",
            ),
            work,
            flags,
            env,
            cc,
            cxx,
        )
    suffix = "" if args.leaks else " (leak detection disabled)"
    print(f"Native ASan/UBSan smoke passed{suffix}")


if __name__ == "__main__":
    main()
