"""
title: Counted native File allocation, publication, close, and failure
  rollback.
"""

import shutil
import subprocess
import sys

from pathlib import Path

import pytest

from arx.codegen import ArxBuilder
from arx.io import ArxIO
from arx.lexer import Lexer
from arx.parser import Parser
from irx.builder.runtime.exceptions import (
    exception_record_env,
    parse_exception_output,
)
from irx.builder.runtime.features import NativeArtifact
from irx.builder.runtime.file import feature as file_feature
from irx.builder.runtime.linking import link_executable
from llvmlite import binding as llvm

AUDITOR = r"""#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
static int calls, live, opened, released;
void* __real_malloc(size_t size);
void* __real_realloc(void* value, size_t size);
void* __real_calloc(size_t count, size_t size);
void __real_free(void* value);
void* __wrap_malloc(size_t size) {
  void* out = ++calls == FAULT ? NULL : __real_malloc(size);
  if (out) live++;
  return out;
}
void* __wrap_calloc(size_t count, size_t size) {
  void* out = ++calls == FAULT ? NULL : __real_calloc(count, size);
  if (out) live++;
  return out;
}
void* __wrap_realloc(void* value, size_t size) {
  void* out = ++calls == FAULT ? NULL : __real_realloc(value, size);
  if (out && !value) live++;
  return out;
}
void __wrap_free(void* value) {
  if (value) live--;
  __real_free(value);
}
typedef struct irx_file irx_file;
int32_t __real_irx_file_open(const char*, const char*, int32_t,
                             irx_file**, char*);
int32_t __real_irx_file_release(irx_file*, char*);
int32_t __wrap_irx_file_open(const char* path, const char* mode,
                           int32_t options, irx_file** out, char* error) {
  int32_t status = __real_irx_file_open(path, mode, options, out, error);
  if (!status) opened++;
  return status;
}
int32_t __wrap_irx_file_release(irx_file* value, char* error) {
  if (value) released++;
  return __real_irx_file_release(value, error);
}
__attribute__((destructor)) static void audit(void) {
  fprintf(stderr, "AUDIT live=%d opened=%d released=%d\n",
          live, opened, released);
}
"""

CLOSE_FAILURE = r"""#include <errno.h>
#include <stdio.h>
#include "irx_file_runtime.h"
int32_t __real_irx_file_close(irx_file*, char*);
int32_t __wrap_irx_file_close(irx_file* file, char* error) {
  int32_t status = __real_irx_file_close(file, error);
  if (status) return status;
  snprintf(error, IRX_FILE_ERROR_CAPACITY, "injected close failure");
  return IRX_FILE_OS_ERROR | EIO;
}
"""


@pytest.mark.parametrize("factory", ["open", "File"])
@pytest.mark.parametrize(
    "case, fault",
    [
        ("success", 0),
        ("class_token", 1),
        ("class_payload", 2),
        ("native_wrapper", 3),
        ("open_failure", 0),
    ],
)
def test_counted_file_lifetime(
    tmp_path: Path, factory: str, case: str, fault: int
) -> None:
    """
    title: Class and native handle ownership release exactly once, even on
      error.
    parameters:
      tmp_path: Temporary directory for this test.
      factory: Factory.
      case: Case.
      fault: Fault.
    """
    if shutil.which("clang") is None or sys.platform != "linux":
        pytest.skip(
            "counted allocation requires clang and GNU linker wrapping"
        )
    path = "missing/stream" if case == "open_failure" else "stream"
    ArxIO.string_to_buffer(f'''```
title: Counted File lifetime
```
fn share(stream: file) -> File:
  return stream
fn main() -> i32:
  stream: File = {factory}("{path}", "w")
  alias: File = share(stream)
  alias.write("saved")
  stream.close()
  alias.close()
  return 0
''')
    builder = ArxBuilder()
    program = build_audited_file_program(
        builder,
        builder.translate(Parser().parse(Lexer().lex())),
        tmp_path,
        fault,
    )
    result = subprocess.run(
        [str(program)],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )
    if case == "success":
        assert result.returncode == 0, result.stderr
        assert "AUDIT live=0 opened=1 released=1" in result.stderr
        assert (tmp_path / "stream").read_text() == "saved"
    else:
        assert result.returncode != 0
        assert "AUDIT live=0 opened=0 released=0" in result.stderr
        assert not (tmp_path / "stream").exists()


def build_audited_file_program(
    builder: ArxBuilder,
    text: str,
    root: Path,
    fault: int = 0,
    *,
    close_failure: bool = False,
) -> Path:
    """
    title: Link one verified module with allocator and File lifetime
      accounting.
    parameters:
      builder: Builder generating the intermediate representation.
      text: Text to process.
      root: Root module or resource.
      fault: Fault.
      close_failure: Whether to use close failure.
    returns: 'Result of this operation: link one verified module
      with allocator and File lifetime accounting.'
    """
    module = llvm.parse_assembly(text)
    module.verify()
    primary = root / "module.o"
    primary.write_bytes(builder.translator.target_machine.emit_object(module))
    wrapper = root / "audit.c"
    wrapper.write_text(AUDITOR, encoding="utf-8")
    program = root / "program"
    extra: tuple[NativeArtifact, ...] = ()
    if close_failure:
        close_source = root / "close.c"
        close_source.write_text(CLOSE_FAILURE, encoding="utf-8")
        extra = (
            NativeArtifact(
                "c_source",
                close_source,
                include_dirs=(Path(file_feature.__file__).parent / "native",),
            ),
        )
    link_executable(
        primary_object=primary,
        output_file=program,
        artifacts=(
            *builder.translator.runtime_features.native_artifacts(),
            NativeArtifact(
                "c_source", wrapper, compile_flags=(f"-DFAULT={fault}",)
            ),
            *extra,
        ),
        linker_flags=tuple(
            f"-Wl,--wrap={name}"
            for name in (
                "malloc",
                "calloc",
                "realloc",
                "free",
                "irx_file_open",
                "irx_file_release",
            )
        )
        + (("-Wl,--wrap=irx_file_close",) if close_failure else ()),
    )
    return program


@pytest.mark.parametrize("body_failure", [False, True])
def test_file_scope_close_failure(tmp_path: Path, body_failure: bool) -> None:
    """
    title: Checked exit promotes close errors or preserves a body failure.
    parameters:
      tmp_path: Temporary directory for this test.
      body_failure: Whether to use body failure.
    """
    if shutil.which("clang") is None or sys.platform != "linux":
        pytest.skip("counted close faults require GNU linker wrapping")
    body = '    raise ValueError("primary body")\n' if body_failure else ""
    ArxIO.string_to_buffer(
        "```\ntitle: Checked close failure\n```\n"
        "fn main() -> i32:\n"
        '  with open("close-fault.txt", "w") as output:\n'
        '    output.write("saved")\n' + body + "  return 0\n"
    )
    builder = ArxBuilder()
    executable = build_audited_file_program(
        builder,
        builder.translate(Parser().parse(Lexer().lex())),
        tmp_path,
        close_failure=True,
    )
    result = subprocess.run(
        [str(executable)],
        env=exception_record_env(),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode != 0
    assert "AUDIT live=0 opened=1 released=1" in result.stderr
    report = parse_exception_output(result.stderr)
    assert report is not None, result.stderr
    if body_failure:
        assert report.type_name.endswith("::class::ValueError")
        assert report.message == "primary body"
        assert any(
            item.role == "cleanup"
            and item.type_name.endswith("::class::OSError")
            and item.message == "injected close failure"
            for item in report.related
        )
    else:
        assert report.type_name.endswith("::class::OSError")
        assert report.message == "injected close failure"
    assert (tmp_path / "close-fault.txt").read_text() == "saved"
