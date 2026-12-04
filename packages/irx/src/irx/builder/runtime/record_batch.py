"""
title: Record batch streaming API.
attributes:
  _SIGNATURES: Signatures.
  PARQUET_SYMBOLS: Parquet symbols.
  RECORD_BATCH_SYMBOLS: Record batch symbols.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Callable

from filelock import FileLock
from filelock import Timeout as FileLockTimeout
from llvmlite import ir

from irx.builder.runtime.arrowcpp import (
    arrowcpp_compile_flags,
    arrowcpp_include_dirs,
    arrowcpp_linker_flags,
    arrowcpp_runtime_metadata,
    parquet_linker_flags,
)
from irx.builder.runtime.features import (
    ExternalSymbolSpec,
    NativeArtifact,
    RuntimeFeature,
    declare_external_function,
)
from irx.builder.runtime.linking import compile_native_artifacts
from irx.builder.runtime.record_batch_api import (
    ARROW_API_SIGNATURES,
    CHECKED_FACADE_ABI_VERSION,
    PARQUET_API_SYMBOLS,
)
from irx.record_batch_abi import record_batch_library_path
from irx.typecheck import typechecked

# Native source location


@typechecked
def _native_source_dir() -> Path:
    """
    title: _native_source_dir.
    returns: 'Result of this operation: _native_source_dir.'
    """
    return (Path(__file__).resolve().parent / "arrow" / "native").resolve()


@typechecked
def _native_source() -> Path:
    """
    title: _native_source.
    returns: 'Result of this operation: _native_source.'
    """
    return _native_source_dir() / "irx_record_batch.cpp"


# LLVM symbol signature table
# Each entry maps a C symbol to (return type code, [argument type codes]).
# Type codes are resolved against ``visitor._llvm`` at declaration time:
#   p   -> opaque pointer (handle, handle**, char*, void**, uint8_t* ...)
#   i8/i16/i32/i64 -> integer of that width (enums and `int` use i32)
#   f32/f64        -> float / double
#   v              -> void
# The opaque-pointer type covers every pointer (handles, out-params, byte
# buffers); IRx never inspects the C structs, so this is sufficient and matches
# how the ``array`` feature declares its symbols.

_SIGNATURES: dict[str, tuple[str, tuple[str, ...]]] = {
    "irx_rb_parquet_reader_open_options": ("i32", ("p", "p", "p", "p")),
    "irx_rb_parquet_writer_open_options": ("i32", ("p", "p", "p", "p")),
    "irx_parquet_options_new": ("p", ()),
    "irx_parquet_options_release": ("v", ("p",)),
    "irx_parquet_options_int": ("i32", ("p", "p", "i64")),
    "irx_parquet_options_text": ("i32", ("p", "p", "p")),
    "irx_parquet_options_key": ("i32", ("p", "p", "i64")),
    "irx_parquet_options_filter": ("i32", ("p", "p", "p", "p", "p")),
    "irx_rb_parquet_reader_open": ("i32", ("p", "p", "i64", "p")),
    "irx_rb_parquet_writer_open": ("i32", ("p", "p", "p", "i64", "p")),
    "irx_rb_csv_reader_open": ("i32", ("p", "p", "p", "i32", "i32", "p")),
    "irx_rb_csv_writer_open": ("i32", ("p", "p", "p", "i32", "p")),
    "irx_rb_batch_to_table": ("i32", ("p", "p", "p")),
    "irx_rb_batch_to_dynamic_table": ("i32", ("p", "p")),
    "irx_rb_table_to_dynamic_batch": ("i32", ("p", "p")),
    "irx_rb_table_to_batch": ("i32", ("p", "p")),
    "irx_rb_file_writer_open": ("i32", ("p", "p", "p")),
    "irx_rb_file_reader_open": ("i32", ("p", "p")),
    "irx_rb_tcp_writer_open": ("i32", ("p", "p", "i32", "i32", "p")),
    "irx_rb_tcp_reader_open": ("i32", ("p", "i32", "i32", "p")),
    "irx_rb_fd_writer_open": ("i32", ("p", "i32", "p")),
    "irx_rb_fd_reader_open": ("i32", ("i32", "p")),
    "irx_rb_batch_schema": ("i32", ("p", "p")),
    "irx_rb_schema_field": ("i32", ("p", "i32", "p", "p", "p")),
    "irx_rb_schema_equal": ("i32", ("p", "p")),
    "irx_rb_schema_export": ("i32", ("p", "p")),
    "irx_rb_schema_from_ipc": ("i32", ("p", "i64", "p")),
    "irx_rb_schema_import": ("i32", ("p", "p")),
    "irx_rb_batch_export": ("i32", ("p", "p", "p")),
    "irx_rb_batch_import": ("i32", ("p", "p", "p")),
    "irx_rb_batch_export_stream": ("i32", ("p", "p")),
    "irx_rb_stream_reader_import": ("i32", ("p", "p")),
    "irx_rb_stream_reader_export": ("i32", ("p", "p")),
    "irx_rb_c_stream_release": ("v", ("p",)),
    "irx_rb_c_array_release": ("v", ("p",)),
    "irx_rb_c_schema_release": ("v", ("p",)),
    "irx_csv_options_new": ("p", ()),
    "irx_csv_options_release": ("v", ("p",)),
    "irx_csv_options_int": ("i32", ("p", "p", "i64")),
    "irx_csv_options_text": ("i32", ("p", "p", "p")),
    "irx_csv_options_clear": ("i32", ("p", "p")),
    "irx_rb_csv_reader_open_options": ("i32", ("p", "p", "p", "p")),
    "irx_rb_csv_writer_open_options": ("i32", ("p", "p", "p", "p")),
    "irx_rb_csv_read_table": ("i32", ("p", "p", "p", "p")),
    "irx_rb_csv_write_table": ("i32", ("p", "p", "p")),
    "irx_rb_parquet_read_table": ("i32", ("p", "p", "p", "i32", "p")),
    "irx_rb_parquet_write_table": ("i32", ("p", "p", "p", "i32")),
    "irx_rb_reader_read_table": ("i32", ("p", "p")),
    "irx_rb_writer_write_table": ("i32", ("p", "p")),
    "irx_rb_table_schema": ("i32", ("p", "p")),
    "irx_rb_table_cast": ("i32", ("p", "p", "p")),
    "irx_rb_table_project": ("i32", ("p", "p", "i32", "p")),
    "irx_rb_schema_add_named_field": ("i32", ("p", "p", "p", "i32")),
    **ARROW_API_SIGNATURES,
    "irx_rb_schema_clone": ("i32", ("p", "p")),
    "irx_rb_batch_clone": ("i32", ("p", "p")),
    "irx_rb_schema_type_name": ("i32", ("p", "i32", "p")),
    # Error reporting
    "irx_record_batch_errmsg": ("p", ()),
    "irx_record_batch_abi_version": ("i32", ()),
    # Type descriptors (nested types)
    "irx_type_primitive": ("p", ("i32",)),
    "irx_type_list": ("p", ("p",)),
    "irx_type_struct": ("p", ("p", "p", "i32")),
    "irx_type_release": ("v", ("p",)),
    # Schema
    "irx_rb_schema_create": ("i32", ("p",)),
    "irx_rb_schema_add_field": ("i32", ("p", "p", "i32", "i32")),
    "irx_rb_schema_add_field2": ("i32", ("p", "p", "p", "i32")),
    "irx_rb_schema_num_fields": ("i32", ("p",)),
    "irx_rb_schema_release": ("v", ("p",)),
    # Builder
    "irx_rb_builder_create": ("i32", ("p", "p")),
    "irx_rb_builder_append_int8": ("i32", ("p", "i32", "i8")),
    "irx_rb_builder_append_int16": ("i32", ("p", "i32", "i16")),
    "irx_rb_builder_append_int32": ("i32", ("p", "i32", "i32")),
    "irx_rb_builder_append_int64": ("i32", ("p", "i32", "i64")),
    "irx_rb_builder_append_uint8": ("i32", ("p", "i32", "i8")),
    "irx_rb_builder_append_uint16": ("i32", ("p", "i32", "i16")),
    "irx_rb_builder_append_uint32": ("i32", ("p", "i32", "i32")),
    "irx_rb_builder_append_uint64": ("i32", ("p", "i32", "i64")),
    "irx_rb_builder_append_float32": ("i32", ("p", "i32", "f32")),
    "irx_rb_builder_append_float64": ("i32", ("p", "i32", "f64")),
    "irx_rb_builder_append_bool": ("i32", ("p", "i32", "i32")),
    "irx_rb_builder_append_utf8": ("i32", ("p", "i32", "p", "i64")),
    "irx_rb_builder_append_date": ("i32", ("p", "i32", "i64")),
    "irx_rb_builder_append_timestamp": ("i32", ("p", "i32", "i64")),
    "irx_rb_builder_append_time": ("i32", ("p", "i32", "i64")),
    "irx_rb_builder_append_null": ("i32", ("p", "i32")),
    "irx_rb_builder_append_list": ("i32", ("p", "i32", "p", "i64")),
    "irx_rb_builder_struct_append": ("i32", ("p", "i32")),
    "irx_rb_builder_struct_field_int": ("i32", ("p", "i32", "i32", "i64")),
    "irx_rb_builder_struct_field_float": ("i32", ("p", "i32", "i32", "f64")),
    "irx_rb_builder_finish": ("i32", ("p", "p")),
    "irx_rb_builder_release": ("v", ("p",)),
    # RecordBatch inspection
    "irx_rb_batch_num_rows": ("i64", ("p",)),
    "irx_rb_batch_num_columns": ("i32", ("p",)),
    "irx_rb_batch_get_int8": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_int16": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_int32": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_int64": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_uint8": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_uint16": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_uint32": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_uint64": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_float32": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_float64": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_bool": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_utf8": ("i32", ("p", "i32", "i64", "p", "p")),
    "irx_rb_batch_get_date": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_timestamp": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_get_time": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_is_null": ("i32", ("p", "i32", "i64", "p")),
    "irx_rb_batch_value_buffer": ("i32", ("p", "i32", "p", "p")),
    "irx_rb_batch_list_elem_type": ("i32", ("p", "i32", "p")),
    "irx_rb_batch_list_offsets": ("i32", ("p", "i32", "p", "p")),
    "irx_rb_batch_list_child_buffer": ("i32", ("p", "i32", "p", "p")),
    "irx_rb_batch_struct_num_fields": ("i32", ("p", "i32", "p")),
    "irx_rb_batch_struct_field_name": ("i32", ("p", "i32", "i32", "p")),
    "irx_rb_batch_struct_field_type": ("i32", ("p", "i32", "i32", "p")),
    "irx_rb_batch_struct_field_buffer": ("i32", ("p", "i32", "i32", "p", "p")),
    "irx_rb_batch_release": ("v", ("p",)),
    # Stream writer
    "irx_rb_stream_writer_open_file": ("i32", ("p", "p", "p")),
    "irx_rb_stream_writer_open_buffer": ("i32", ("p", "p")),
    "irx_rb_stream_writer_write_batch": ("i32", ("p", "p")),
    "irx_rb_stream_writer_close": ("i32", ("p",)),
    "irx_rb_stream_writer_buffer_data": ("i32", ("p", "p", "p")),
    "irx_rb_stream_writer_release": ("v", ("p",)),
    # Stream reader
    "irx_rb_stream_reader_open_file": ("i32", ("p", "p")),
    "irx_rb_stream_reader_open_buffer": ("i32", ("p", "i64", "p")),
    "irx_rb_stream_reader_next_batch": ("i32", ("p", "p")),
    "irx_rb_stream_reader_schema": ("p", ("p",)),
    "irx_rb_stream_reader_close": ("v", ("p",)),
}

PARQUET_SYMBOLS: frozenset[str] = frozenset(
    name
    for name in _SIGNATURES
    if name.startswith("irx_rb_parquet_")
    or name.startswith("irx_parquet_options_")
    or name in PARQUET_API_SYMBOLS
)
RECORD_BATCH_SYMBOLS: frozenset[str] = frozenset(_SIGNATURES) - PARQUET_SYMBOLS


@typechecked
def _resolve_type(visitor: object, code: str) -> ir.Type:
    """
    title: _resolve_type.
    parameters:
      visitor: Visitor performing the traversal or lowering.
      code: Source code or diagnostic identifier.
    returns: 'Result of this operation: _resolve_type.'
    """
    llvm = visitor._llvm  # ty: ignore[missing-attribute]
    if code == "p":
        return llvm.OPAQUE_POINTER_TYPE
    if code == "v":
        return llvm.VOID_TYPE
    return {
        "i8": llvm.INT8_TYPE,
        "i16": llvm.INT16_TYPE,
        "i32": llvm.INT32_TYPE,
        "i64": llvm.INT64_TYPE,
        "f32": llvm.FLOAT_TYPE,
        "f64": llvm.DOUBLE_TYPE,
    }[code]


@typechecked
def _make_declarer(
    name: str, ret_code: str, arg_codes: tuple[str, ...]
) -> Callable[[object], ir.Function]:
    """
    title: _make_declarer.
    parameters:
      name: Name identifying the declaration or operation.
      ret_code: Ret code.
      arg_codes: Arg codes.
    returns: 'Result of this operation: _make_declarer.'
    """

    def declare(visitor: object) -> ir.Function:
        """
        title: Declare a native record-batch symbol for the current visitor.
        parameters:
          visitor: Visitor performing the traversal or lowering.
        returns: 'Result of this operation: declare a native record-batch
          symbol for the current visitor.'
        """
        result = _resolve_type(visitor, ret_code)
        arguments = [_resolve_type(visitor, code) for code in arg_codes]
        if name in ARROW_API_SIGNATURES:
            if ret_code != "v":
                arguments.append(result.as_pointer())
            arguments.append(_resolve_type(visitor, "p"))
            result = _resolve_type(visitor, "i32")
        fn_type = ir.FunctionType(result, arguments)
        return declare_external_function(
            visitor._llvm.module,  # ty: ignore[missing-attribute]
            name,
            fn_type,
        )

    return declare


# Runtime feature builder


@typechecked
def build_record_batch_runtime_feature() -> RuntimeFeature:
    """
    title: Build the RecordBatch streaming runtime feature specification.
    returns: Constructed the RecordBatch streaming runtime feature
      specification.
    """
    native_dir = _native_source_dir()
    compile_flags = arrowcpp_compile_flags()
    include_dirs = (
        native_dir,
        native_dir.parent.parent / "buffer" / "native",
        *arrowcpp_include_dirs(),
    )

    artifacts = tuple(
        NativeArtifact(
            kind="cxx_source",
            path=source,
            include_dirs=include_dirs,
            compile_flags=compile_flags,
        )
        for source in (
            _native_source(),
            native_dir / "irx_arrow_runtime.cc",
            native_dir / "irx_arrow_compute.cc",
            native_dir / "irx_arrow_transport.cc",
            native_dir / "irx_record_batch_api.cc",
        )
    )

    symbols = {
        name: ExternalSymbolSpec(name, _make_declarer(name, ret, args))
        for name, (ret, args) in _SIGNATURES.items()
        if name in RECORD_BATCH_SYMBOLS
    }

    return RuntimeFeature(
        name="record_batch",
        symbols=symbols,
        artifacts=artifacts,
        linker_flags=arrowcpp_linker_flags(),
        metadata={
            "canonical_name": "record_batch",
            "checked_facade_abi": CHECKED_FACADE_ABI_VERSION,
            "checked_facade_error_capacity": 1024,
            "depends_on": ("array",),
            "opaque_handles": {
                "schema": "IrxRbSchema",
                "builder": "IrxRbBuilder",
                "batch": "IrxRbBatch",
                "stream_writer": "IrxRbStreamWriter",
                "stream_reader": "IrxRbStreamReader",
            },
            **arrowcpp_runtime_metadata(),
        },
    )


@typechecked
def build_parquet_runtime_feature() -> RuntimeFeature:
    """
    title: Register optional Parquet, Dataset and compute dependencies.
    returns: 'Result of this operation: register optional Parquet, Dataset
      and compute dependencies.'
    """
    native_dir = _native_source_dir()
    artifacts = tuple(
        NativeArtifact(
            kind="cxx_source",
            path=native_dir / name,
            include_dirs=(native_dir, *arrowcpp_include_dirs()),
            compile_flags=arrowcpp_compile_flags(),
        )
        for name in (
            "irx_parquet_io.cc",
            "irx_parquet_bridge.cc",
            "irx_parquet_api.cc",
        )
    )
    unavailable: str | None = None
    try:
        linker_flags = parquet_linker_flags()
    except RuntimeError as error:
        # Keep the registered symbol contract available to analysis. Only
        # activation of Parquet should fail on an Arrow-only installation.
        unavailable = str(error)
        linker_flags = ()
    return RuntimeFeature(
        name="parquet",
        symbols={
            name: ExternalSymbolSpec(name, _make_declarer(name, ret, args))
            for name, (ret, args) in _SIGNATURES.items()
            if name in PARQUET_SYMBOLS
        },
        artifacts=artifacts,
        linker_flags=linker_flags,
        dependencies=("record_batch",),
        unavailable_reason=unavailable,
        metadata={
            "canonical_name": "parquet",
            "checked_facade_abi": CHECKED_FACADE_ABI_VERSION,
        },
    )


@typechecked
def shared_record_batch_runtime_feature() -> RuntimeFeature:
    """
    title: Build the base ctypes library without optional Parquet dependencies.
    returns: Constructed the base ctypes library without optional Parquet
      dependencies.
    """
    return build_record_batch_runtime_feature()


# Standalone shared-library build (for the ctypes API in irx.record_batch)


@typechecked
def shared_library_path() -> Path:
    """
    title: shared_library_path.
    returns: 'Result of this operation: shared_library_path.'
    """
    return record_batch_library_path()


@typechecked
def shared_library_fingerprint_path(output_path: Path | None = None) -> Path:
    """
    title: Return the fingerprint sidecar path for a shared library.
    parameters:
      output_path: Destination path for generated output.
    returns: The fingerprint sidecar path for a shared library.
    """
    output = output_path or shared_library_path()
    return output.with_name(f"{output.name}.fingerprint")


@typechecked
def record_batch_build_fingerprint(cxx_binary: str = "c++") -> str:
    """
    title: Hash native sources, build inputs, and compiler identity.
    parameters:
      cxx_binary: Cxx binary.
    returns: 'Result of this operation: hash native sources, build inputs,
      and compiler identity.'
    """
    compiler = shutil.which(cxx_binary) or cxx_binary
    try:
        version_result = subprocess.run(
            [compiler, "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        compiler_version = (
            f"{version_result.returncode}\n"
            f"{version_result.stdout}\n{version_result.stderr}"
        )
    except (OSError, subprocess.SubprocessError) as err:
        compiler_version = f"unavailable: {type(err).__name__}: {err}"

    feature = shared_record_batch_runtime_feature()
    build_metadata = {
        "compiler": compiler,
        "compiler_version": compiler_version,
        "compile_flags": [
            list(artifact.compile_flags) for artifact in feature.artifacts
        ],
        "include_dirs": [
            [str(path) for path in artifact.include_dirs]
            for artifact in feature.artifacts
        ],
        "linker_flags": list(feature.linker_flags),
        "metadata": dict(feature.metadata),
        "platform": os.name,
    }

    digest = hashlib.sha256(
        json.dumps(
            build_metadata,
            sort_keys=True,
            default=str,
        ).encode("utf-8")
    )
    native_sources = sorted(
        path
        for path in _native_source_dir().iterdir()
        if path.suffix in {".cc", ".cpp", ".h"}
    )
    native_sources.extend(
        artifact.path
        for artifact in feature.artifacts
        if artifact.path not in native_sources
    )
    for path in native_sources:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


@typechecked
def record_batch_shared_library_is_current(
    output_path: Path | None = None,
    cxx_binary: str = "c++",
) -> bool:
    """
    title: Return whether a shared library matches all current build inputs.
    parameters:
      output_path: Destination path for generated output.
      cxx_binary: Cxx binary.
    returns: Whether a shared library matches all current build inputs.
    """
    output = output_path or shared_library_path()
    fingerprint_path = shared_library_fingerprint_path(output)
    if not output.is_file() or not fingerprint_path.is_file():
        return False
    try:
        actual = fingerprint_path.read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return actual == record_batch_build_fingerprint(cxx_binary)


@contextmanager
@typechecked
def record_batch_build_lock(
    output_path: Path,
    timeout_seconds: float = 120.0,
) -> Generator[None, None, None]:
    """
    title: Serialize native library builds with an OS-managed file lock.
    summary: The lock file is a persistent rendezvous point, while ownership
      is held by the operating system. Process termination therefore releases
      the lock without trusting file contents, process identifiers, or
      cleanup code.
    parameters:
      output_path: Destination path for generated output.
      timeout_seconds: Timeout seconds.
    returns: 'Result of this operation: serialize native library builds
      with an OS-managed file lock.'
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = output_path.with_name(f"{output_path.name}.lock")
    lock = FileLock(lock_path, timeout=timeout_seconds)
    try:
        with lock:
            yield
    except FileLockTimeout:
        raise TimeoutError(
            "timed out waiting for the RecordBatch native build "
            f"lock '{lock_path}'"
        ) from None


@typechecked
def build_record_batch_shared_library(
    output_path: Path | None = None,
    build_dir: Path | None = None,
    cxx_binary: str = "c++",
) -> Path:
    """
    title: Compile irx_record_batch.cpp into a standalone shared library.
    summary: Used by the ctypes-based Python API (``irx.record_batch``) and
      its test suite, which load the library directly rather than going through
      LLVM codegen.
    parameters:
      output_path: Destination path for generated output.
      build_dir: Build dir.
      cxx_binary: Cxx binary.
    returns: 'Result of this operation: compile irx_record_batch.cpp into
      a standalone shared library.'
    """
    output = output_path or shared_library_path()
    work_dir = build_dir or (output.parent / "build")
    work_dir.mkdir(parents=True, exist_ok=True)
    fingerprint = record_batch_build_fingerprint(cxx_binary)

    feature = shared_record_batch_runtime_feature()
    # Shared objects must be position-independent.
    pic_artifacts = tuple(
        replace(a, compile_flags=(*a.compile_flags, "-fPIC"))
        for a in feature.artifacts
    )

    link_inputs = compile_native_artifacts(
        artifacts=pic_artifacts,
        build_dir=work_dir,
        cxx_binary=cxx_binary,
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output.with_name(
        f".{output.name}.{fingerprint[:12]}.tmp"
    )
    temporary_output.unlink(missing_ok=True)
    command = [cxx_binary, "-shared", "-o", str(temporary_output)]
    command.extend(str(obj) for obj in link_inputs.objects)
    command.extend(link_inputs.linker_flags)
    command.extend(feature.linker_flags)
    try:
        subprocess.run(command, check=True)
        temporary_output.replace(output)
    finally:
        temporary_output.unlink(missing_ok=True)

    fingerprint_path = shared_library_fingerprint_path(output)
    temporary_fingerprint = fingerprint_path.with_name(
        f".{fingerprint_path.name}.{fingerprint[:12]}.tmp"
    )
    temporary_fingerprint.write_text(f"{fingerprint}\n", encoding="utf-8")
    temporary_fingerprint.replace(fingerprint_path)
    return output


@typechecked
def ensure_record_batch_shared_library(
    output_path: Path | None = None,
    build_dir: Path | None = None,
    cxx_binary: str = "c++",
) -> Path:
    """
    title: Return a current native library, rebuilding stale artifacts.
    parameters:
      output_path: Destination path for generated output.
      build_dir: Build dir.
      cxx_binary: Cxx binary.
    returns: A current native library, rebuilding stale artifacts.
    """
    output = output_path or shared_library_path()
    if record_batch_shared_library_is_current(output, cxx_binary):
        return output
    with record_batch_build_lock(output):
        if record_batch_shared_library_is_current(output, cxx_binary):
            return output
        return build_record_batch_shared_library(
            output,
            build_dir,
            cxx_binary,
        )
