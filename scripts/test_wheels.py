#!/usr/bin/env python3
"""
title: Audit and smoke-test built package artifacts.
summary: >2-

  The default mode creates an isolated virtual environment and lets pip resolve

  third-party dependencies. `--current-environment` is a local/offline aid: it

  installs the five wheels into a clean target directory without dependencies

  and uses the caller's existing third-party packages. CI and release

  rehearsals

  must use the default isolated mode.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import venv

from dataclasses import dataclass
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile


@dataclass(frozen=True)
class PackageArtifact:
    """
    title: Describe one package artifact contract.
    attributes:
      directory: Directory.
      distribution: Distribution.
      import_name: Name of import.
    """

    directory: str
    distribution: str
    import_name: str


PACKAGES = (
    PackageArtifact("astx", "astx", "astx"),
    PackageArtifact("irx", "pyirx", "irx"),
    PackageArtifact("arx", "arxlang", "arx"),
    PackageArtifact("arxpy", "arxpy", "arxpy"),
    PackageArtifact("arxjit", "arxjit", "arxjit"),
)

REQUIRED_ARX_STDLIB_ASSETS = (
    "arx/bindings/__init__.py",
    "arx/bindings/stdlib/__init__.py",
    "arx/bindings/stdlib/arrow.py",
    "arx/bindings/stdlib/memory.py",
    "arx/bindings/stdlib/socket.py",
    "arx/bindings/stdlib/temporal.py",
    "arx/builtins/files.x",
    "arx/builtins/collections.xi",
    "arx/native/socket.c",
    "arx/native/temporal.c",
    "arx/stdlib/__init__.x",
    "arx/stdlib/arrow.x",
    "arx/stdlib/arrow.xi",
    "arx/stdlib/csv.x",
    "arx/stdlib/csv.xi",
    "arx/stdlib/http.x",
    "arx/stdlib/json.x",
    "arx/stdlib/math.x",
    "arx/stdlib/math.xi",
    "arx/stdlib/memory.xi",
    "arx/stdlib/parquet.x",
    "arx/stdlib/parquet.xi",
    "arx/stdlib/socket.x",
    "arx/stdlib/socket.xi",
    "arx/stdlib/temporal.x",
    "arx/stdlib/temporal.xi",
    "arx/stdlib/toml.x",
    "arx/stdlib/typing.x",
    "arx/stdlib/yaml.x",
)

REQUIRED_IRX_NATIVE_ASSETS = (
    "irx/builder/runtime/arrow/native/irx_arrow_runtime.cc",
    "irx/builder/runtime/arrow/native/irx_arrow_compute.cc",
    "irx/builder/runtime/arrow/native/irx_arrow_compute.h",
    "irx/builder/runtime/arrow/native/irx_arrow_compute_catalog.h",
    "irx/builder/runtime/arrow/native/irx_arrow_common.h",
    "irx/builder/runtime/arrow/native/irx_arrow_series.h",
    "irx/builder/runtime/arrow/native/irx_arrow_c_abi.h",
    "irx/builder/runtime/arrow/native/irx_record_batch.cpp",
    "irx/builder/runtime/arrow/native/irx_record_batch.h",
    "irx/builder/runtime/arrow/native/irx_record_batch_api.cc",
    "irx/builder/runtime/arrow/native/irx_record_batch_api.h",
    "irx/builder/runtime/arrow/native/irx_batch_writer.h",
    "irx/builder/runtime/arrow/native/irx_parquet_io.h",
    "irx/builder/runtime/arrow/native/irx_parquet_options.h",
    "irx/builder/runtime/arrow/native/irx_parquet_commit.h",
    "irx/builder/runtime/parquet.py",
    "irx/builder/runtime/arrow/native/irx_parquet_bridge.cc",
    "irx/builder/runtime/arrow/native/irx_parquet_api.cc",
    "irx/builder/runtime/arrow/native/irx_record_batch_internal.h",
    "irx/builder/runtime/arrow/native/irx_record_batch_api_internal.h",
    "irx/parquet_options.py",
    "irx/table_io.py",
    "irx/builder/runtime/arrow/native/irx_parquet_io.cc",
    "irx/builder/runtime/list/native/irx_list_runtime.c",
    "irx/builder/runtime/list/native/irx_list_runtime.h",
    "irx/builder/runtime/errors/native/irx_error_runtime.c",
    "irx/builder/runtime/file/native/irx_file_runtime.c",
    "irx/builder/runtime/file/native/irx_file_runtime.h",
    "irx/builder/runtime/classes/native/irx_class_runtime.c",
    "irx/builder/runtime/classes/native/irx_class_runtime.h",
)

PURE_ARX_MODULE = """```
title: Installed pure-Arx package and shared Arrow compute smoke
summary: Typed library calls, escaped owners and Arrow IPC interchange.
```
import (rooted as package_sqrt, exponentiated, shifted) from demo_arx_math
import sqrt as direct_sqrt from stdlib.math
import (Schema, BatchBuilder, IPCReader, IPCWriter) from stdlib.arrow

fn sqrt(value: f64) -> f64:
  return -1.0

fn escaped() -> series[f64]:
  frame: dataframe = dataframe({value: [0.0, 1.0, 4.0]}, schema={"value": f64})
  return package_sqrt(frame.value)

fn append_value(builder: BatchBuilder, col: i32, value: nullable[f64]) -> none:
  if is_null(value):
    builder.append_null(col)
  else:
    builder.append_f64(col, fill_null(value, 0.0))
  return none

fn main() -> i32:
  value: f64 = 4.0
  assert package_sqrt(value=value) == direct_sqrt(value)
  assert sqrt(value) == -1.0
  assert exponentiated(cast(0.0, f64)) == 1.0
  integers: dataframe = dataframe({value:[1, none, 3]},\
      schema={"value": i32 | none})
  offset: i64 = 2147483647
  shifted_values: series[i64 | none] = shifted(integers.value, offset)
  assert fill_null(shifted_values[0], 0) == cast(2147483647, i64) + 1
  assert is_null(shifted_values[1])
  assert fill_null(integers.value[0], 0) == 1
  result: series[f64] = escaped()
  assert result[0] == 0.0
  assert result[1] == 1.0
  assert result[2] == 2.0

  schema: Schema = Schema()
  schema.add("sqrt_scalar", "float64", true)
  schema.add("sqrt_series", "float64", true)
  schema.add("exp_scalar", "float64", true)
  schema.add("exp_series", "float64", true)
  builder: BatchBuilder = BatchBuilder(schema)
  writer: IPCWriter = IPCWriter(schema)
  writer.open_stream("math-output.arrow")
  reader: IPCReader = IPCReader()
  reader.open_stream("math-input.arrow")
  while reader.next():
    frame: dataframe = dataframe(\
      reader.batch(), schema={"root": f64 | none, "exponent": f64 | none}\
    )
    roots: series[nullable[f64]] = package_sqrt(frame.root)
    exponents: series[nullable[f64]] = exponentiated(frame.exponent)
    for index in range(cast(frame.nrows(), i32)):
      append_value(builder, 0, package_sqrt(frame.root[index]))
      append_value(builder, 1, roots[index])
      append_value(builder, 2, exponentiated(frame.exponent[index]))
      append_value(builder, 3, exponents[index])
    writer.write(builder.finish())
  reader.close()
  writer.close()
  return 0
"""

SCALAR_MODULE = """```
title: Installed wheel scalar smoke
```
import temporal from stdlib
import (BatchBuilder, Schema) from stdlib.arrow
import answer from support

fn main() -> i32:
  ```
  title: main
  ```
  instant: timestamp = temporal.parse_timestamp("1970-01-01T00:59:59+01:00")
  assert temporal.format_timestamp(instant) == "1969-12-31T23:59:59Z"
  assert temporal.now() > instant
  schema: Schema = Schema()
  schema.add("instant", "timestamp[ns, tz=UTC]")
  builder: BatchBuilder = BatchBuilder(schema)
  builder.append_timestamp_value(0, instant)
  assert builder.finish().get_timestamp_value(0, 0) == instant
  return answer(value=0)
"""

SUPPORT_MODULE = """```
title: Installed wheel support module
```
fn answer(value: i32 = 0) -> i32:
  ```
  title: answer
  ```
  return value
"""

CLASS_MODULE = """```
title: Installed wheel class lifecycle smoke
```
import (downgrade, upgrade, weak) from stdlib.memory

class Counter:
  ```
  title: Counter
  ```
  value: i32 = 0
  destroyed: public static var :: i32 = 0

  fn __init__(self, value: i32 = 1) -> none:
    ```
    title: __init__
    ```
    self.value = value
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    ```
    Counter.destroyed = Counter.destroyed + 1
    return none

fn make() -> Counter:
  ```
  title: make
  ```
  return Counter(value=7)

fn use() -> none:
  ```
  title: use
  ```
  counter: Counter = make()
  watcher: weak[Counter] = downgrade(counter)
  assert not is_null(upgrade(watcher))
  alias: Counter = counter
  counter = Counter()
  assert alias.value == 7
  return none

fn main() -> i32:
  ```
  title: main
  ```
  use()
  return Counter.destroyed - 2
"""

LIST_MODULE = """```
title: Installed wheel lazy range and list smoke
```
import copy from stdlib.memory
import List as Element from stdlib.typing
import stdlib.typing as shapes

@{Element}
class History(list<element>):
  fn first(self) -> element:
    return self[0]

@{shapes.Set}
class Seen(set<element>):
  fn has(self, value: element) -> bool:
    return self.contains(value)

fn main() -> i32:
  ```
  title: main
  ```
  progression: range = range(1, 4)
  assert len(progression) == 3
  assert progression[2] == 3
  total: var :: i32 = 0
  for value in progression:
    total = total + value
  assert total == 6
  values: list[i32] = list(range(1, 4))
  assert len(values) == 3
  duplicate: list[i32] = copy(values)
  duplicate[0] = 9
  assert values[0] == 1
  history: History[i32] = History<i32>()
  history.append(8)
  seen: Seen[i32] = Seen<i32>()
  seen.add(history.first())
  assert seen.has(8)
  return values[2] - 3
"""

CONTRACT_MODULE = """```
title: A user dataframe with an imported tensor parameter contract
```
import Tensor as Layout from stdlib.typing

@{Layout}
class dataframe:
  item: dtype

  fn read(self) -> dtype:
    return self.item

fn main() -> i32:
  explicit: auto = dataframe<i32, 2>()
  explicit.item = 7
  dynamic: dataframe[i32, ...] = dataframe()
  dynamic.item = 1
  return explicit.read() + dynamic.read() - 8
"""

TENSOR_MODULE = """```
title: Installed wheel tensor smoke
```
fn second(values: tensor[i32, ...]) -> i32:
  return values[1]

fn main() -> i32:
  ```
  title: main
  ```
  values: tensor[i32, 2] = [4, 5]
  return second(values) - 5
"""

FILE_MODULE = """```
title: Installed wheel file I/O smoke
```
fn main() -> i32:
  ```
  title: main
  ```
  output: File = File("file-smoke.txt", mode="w")
  alias: file = output
  assert alias.write(text="hello") == 5
  output.close()
  input: file = open(file="file-smoke.txt")
  assert input.read() == "hello"
  return 0
"""

NATIVE_MODULE = """```
title: Installed external native package smoke
```
import Resource from native_fixture.owned
import atoi as from_text from native_fixture.platform
import (Samples, Meter) from native_fixture.samples
fn write_payload() -> none:
  ```
  title: write_payload
  ```
  sample: Samples[i32] = Samples<i32>(7)
  alias: Samples[i32] = sample
  alias.set_value(11)
  assert sample.read() == 11
  assert Meter(13).read() == 13
  resource: Resource = Resource(size=1)
  assert resource.note(label="wheel π", value=cast(2, f64)) == 0
  assert resource.write(path="native-smoke.jpg") == 0
  return none
fn main() -> i32:
  ```
  title: main
  ```
  assert from_text(text="42") == 42
  write_payload()
  return 0
"""

CSV_MODULE = """```
title: Stream CSV through checked DataFrame conversions
summary: Run from the repository root; input and output must be distinct files.
```
import (Schema, RecordBatch) from stdlib.arrow
import CSVStream from stdlib.csv

fn main() -> i32:
  ```
  title: Convert every CSV batch without discarding rows
  ```
  schema: Schema = Schema()
  schema.add("id", "int64", false)
  reader: CSVStream = CSVStream()
  reader.open_read_as("input.csv", schema)
  writer: CSVStream = CSVStream()
  writer.open_write("compiled.csv", schema)
  while reader.next():
    batch: RecordBatch = reader.batch()
    frame: dataframe = dataframe(batch, schema={"id": i64})
    output: RecordBatch = cast(frame, RecordBatch)
    writer.write(output)
  writer.close()
  reader.close()
  return 0
"""

PARQUET_MODULE = """```
title: Installed Parquet interoperability and DataFrame smoke
```
import ParquetStream from stdlib.parquet
import (RecordBatch, Schema) from stdlib.arrow

fn main() -> i32:
  ```
  title: Convert all Python-produced Parquet batches in compiled Arx
  ```
  reader: ParquetStream = ParquetStream()
  reader.open_read("python.parquet", batch_size=1)
  schema: Schema = Schema()
  schema.add("id", "int64", false)
  writer: ParquetStream = ParquetStream()
  writer.open_write("compiled.parquet", schema, row_group_size=2)
  while reader.next():
    batch: RecordBatch = reader.batch()
    frame: dataframe = dataframe(batch, schema={"id": i64})
    copy: RecordBatch = cast(frame, RecordBatch)
    writer.write(copy)
  writer.close()
  reader.close()
  return 0
"""

NULLABLE_MODULE = """```
title: Installed wheel nullable Series smoke
```
fn main() -> i32:
  frame: dataframe = dataframe({x:[1, none]}, schema={"x": i32 | none})
  values: series[i32 | none] = frame.x + frame.x
  assert is_null(values[1])
  assert fill_null(values[0], 0) == 2
  reversed: series[i32 | none] = values[::-1]
  assert is_null(reversed[0])
  assert fill_null(series_sum(values), cast(0, i64)) == 2
  values[1] = 4
  assert fill_null(values[1], 0) == 4
  absent: nullable[i32] = none
  assert is_null(absent)
  rich: dataframe = dataframe({amount:["1.25"]},\
      schema={"amount": decimal128[8,2]})
  assert rich.nrows() == 1
  return 0
"""

TABLE_IO_MODULE = """```
title: Installed format modules and table I/O
```
import (read_csv, write_csv, CSVStream) from stdlib.csv
import Schema from stdlib.arrow
import (read_parquet, write_parquet, where, ParquetOptions) from stdlib.parquet

fn main() -> i32:
  ```
  title: Read chunked data and filter through canonical imports
  ```
  frame: dataframe = read_csv("input.csv")
  write_parquet(\
    frame, "tables.parquet",\
    options=ParquetOptions(atomic=true), row_group_size=1\
  )
  result: dataframe = read_parquet(\
    "tables.parquet", filters=where("id", ">", 1)\
  )
  typed: dataframe = dataframe(result, schema={"id": i64})
  assert typed.nrows() == 2
  write_csv(typed, "tables.csv")
  schema: Schema = Schema()
  schema.add("id", "int64")
  sink: CSVStream = CSVStream()
  sink.open_write("tables-stream.csv", schema)
  sink.write(typed)
  sink.close()
  return 0
"""

SMOKE_DRIVER = r"""
import ctypes
import struct
import subprocess
import sys

from pathlib import Path
from importlib import metadata

import arx
import arxjit
import astx
import irx
import pyarrow as pa
import pyarrow.parquet as pq

from arxpy import ArtifactKind, ArxError, CompileError, Compiler
from irx.table_io import (
    read_csv, write_csv, read_parquet, write_parquet, where,
)
from irx.record_batch import (
    CSVStream,
    ParquetStream,
    ParquetOptions,
    ParquetPredicate,
    RecordBatch,
    IrxColumnType,
    RecordBatchBuilder,
    RecordBatchSchema,
    RecordBatchStreamWriter,
    RecordBatchStreamReader,
)

root = Path.cwd()
# An editable checkout must not substitute for any of the five core wheels.
for module in (arx, arxjit, astx, irx, sys.modules["arxpy"]):
    if not Path(module.__file__).resolve().is_relative_to(root):
        raise RuntimeError(f"{module.__name__} was not loaded from its wheel")
from irx.builder.runtime.arrow_compute import (
    COMPUTE_SIGNATURES, build_arrow_compute_runtime_feature,
)
from irx.builder.runtime.linking import compile_native_artifacts
from irx.native import COMPUTE_CATALOG

feature = build_arrow_compute_runtime_feature()
work = root / "compute-abi"
work.mkdir()
inputs = compile_native_artifacts(feature.artifacts, work)
library = work / "compute.so"
subprocess.run([
    "c++", "-shared", *(str(path) for path in inputs.objects),
    *inputs.linker_flags, *feature.linker_flags, "-o", str(library),
], check=True)
native = ctypes.CDLL(str(library))
pointer = ctypes.c_void_p
types = {
    "v": None, "p": pointer, "pp": ctypes.POINTER(pointer),
    "i32": ctypes.c_int32, "i64": ctypes.c_uint64,
    "i32p": ctypes.POINTER(ctypes.c_int32),
    "i64p": ctypes.POINTER(ctypes.c_uint64),
}
for name, signature in COMPUTE_SIGNATURES.items():
    function = getattr(native, name)
    function.restype = types[signature[0]]
    function.argtypes = [types[item] for item in signature[1:]]
assert native.irx_arrow_compute_abi_version() == 2
for name in ("sqrt", "exp"):
    operation = COMPUTE_CATALOG[name].operation_id
    output, bits, valid = pointer(), ctypes.c_uint64(), ctypes.c_int32()
    assert native.irx_arrow_compute(
        2, operation, 1, 0, 12, 1, 12, None, 0, 1,
        0, None, 0, 0, 12,
        ctypes.byref(output), ctypes.byref(bits), ctypes.byref(valid),
    ) == 0
    result = struct.unpack("=d", struct.pack("=Q", bits.value))[0]
    assert output.value is None and valid.value == 1
    assert result == (0.0 if name == "sqrt" else 1.0)

compiler = Compiler()
contract_path = root / "contract_smoke.x"
contract_ir = compiler.compile_file(contract_path, kind=ArtifactKind.LLVM_IR)
assert contract_ir.llvm_ir is not None
assert "irx_arrow_" not in contract_ir.llvm_ir
assert "irx_rb_" not in contract_ir.llvm_ir
invalid_path = root / "invalid_contract.x"
invalid_path.write_text(contract_path.read_text().replace(
    "dataframe<i32, 2>()", "dataframe<i32>()"
))
try:
    compiler.check(compiler.parse_file(invalid_path))
except CompileError as error:
    assert any(
        "expects at least 2" in d.message and Path(d.filename) == invalid_path
        for d in error.diagnostics
    )
else:
    raise AssertionError("installed contract accepted a missing dimension")
math_input = pa.record_batch(
    [pa.array([0.0, None, 4.0]), pa.array([0.0, None, 0.0])],
    names=["root", "exponent"],
)
with pa.OSFile(str(root / "math-input.arrow"), "wb") as sink:
    with pa.ipc.new_stream(sink, math_input.schema) as stream:
        stream.write_batch(math_input)
pq.write_table(
    pa.table({"id": [1, 2, 3]}), root / "python.parquet", row_group_size=1
)
for source_name in (
    "main.x",
    "class_smoke.x",
    "list_smoke.x",
    "contract_smoke.x",
    "tensor_smoke.x",
    "file_smoke.x",
    "native_smoke.x",
    "pure_arx_smoke.x",
    "csv_smoke.x",
    "parquet_smoke.x",
    "nullable_smoke.x",
    "table_io_smoke.x",
):
    print(f"Compiling {source_name}", flush=True)
    try:
        artifact = compiler.compile_file(
            root / source_name,
            output=root / source_name.removesuffix(".x"),
        )
        result = compiler.run(artifact, timeout=30)
    except ArxError as error:
        for diagnostic in error.diagnostics:
            location = diagnostic.filename
            if diagnostic.line is not None:
                location += f":{diagnostic.line}"
                if diagnostic.column is not None:
                    location += f":{diagnostic.column}"
            code = f" [{diagnostic.code}]" if diagnostic.code else ""
            print(
                f"{location}: {diagnostic.severity.value}{code}: "
                f"{diagnostic.message}",
                file=sys.stderr,
                flush=True,
            )
        raise
    if result.exit_code != 0:
        raise RuntimeError(
            f"{source_name} returned {result.exit_code}: {result.stderr}"
        )

compiler.compile_file(root / "native_smoke.x", kind=ArtifactKind.OBJECT,
                      output=root / "native_smoke.o")
subprocess.run([sys.executable, "-m", "arx", str(root / "native_smoke.x"),
                "--output-file", str(root / "native-cli"), "--run"],
               check=True)
with pa.ipc.open_stream(root / "math-output.arrow") as stream:
    math_result = stream.read_all()
expected_math = pa.table({
    "sqrt_scalar": pa.array([0.0, None, 2.0]),
    "sqrt_series": pa.array([0.0, None, 2.0]),
    "exp_scalar": pa.array([1.0, None, 1.0]),
    "exp_series": pa.array([1.0, None, 1.0]),
})
if not math_result.equals(expected_math):
    raise RuntimeError("Pure-Arx installed math/Arrow interchange failed")

if pq.read_table(root / "compiled.parquet").to_pydict() != {"id": [1, 2, 3]}:
    raise RuntimeError("Compiled Parquet wheel smoke returned wrong data")

dependency = metadata.distribution("arx-native-fixture")
if not any(path.name == "bridge.xi" for path in dependency.files):
    raise RuntimeError("native fixture wheel is missing its Arx interface")
expected = next(
    path for path in dependency.files if path.name == "expected.jpg"
)
if (root / "native-smoke.jpg").read_bytes() != Path(
    dependency.locate_file(expected)
).read_bytes():
    raise RuntimeError("external native wheel wrote unexpected JPEG bytes")

schema = RecordBatchSchema()
schema.add_field("value", IrxColumnType.INT32, nullable=False)
builder = RecordBatchBuilder(schema)
builder.append_int32(0, 42)
batch = builder.finish()
writer = RecordBatchStreamWriter.open_buffer(schema)
writer.write_batch(batch)
writer.close()
data = writer.buffer_data()
table = pa.ipc.open_stream(pa.py_buffer(data)).read_all()
if table.column("value").to_pylist() != [42]:
    raise RuntimeError("RecordBatch/PyArrow wheel smoke returned wrong data")
with RecordBatchStreamWriter.open_csv(schema, root / "python.csv") as csv:
    csv.write_batch(batch)
csv_reader = RecordBatchStreamReader.open_csv(
    root / "python.csv", schema=schema
)
with csv_reader as csv:
    csv_batch = csv.next_batch()
    if csv_batch is None or csv_batch.get_int32(0, 0) != 42:
        raise RuntimeError("CSV wheel smoke returned wrong data")
    csv_batch.release()
with CSVStream() as source, ParquetStream() as target:
    source.open_read(root / "python.csv", schema=schema)
    target.open_write(root / "facade.parquet", schema)
    for copied in source:
        target.write_batch(copied)
if pq.read_table(root / "facade.parquet").column("value").to_pylist() != [42]:
    raise RuntimeError("Unified CSV/Parquet wheel smoke returned wrong data")
batch.release()
builder.release()
writer.release()
schema.release()
rich = pa.record_batch(
    [pa.array([[b"a", None], None], type=pa.list_(pa.binary()))],
    names=["items"],
)
rich_schema = RecordBatchSchema.from_arrow(rich.schema)
rich_batch = RecordBatch.from_arrow(rich)
with ParquetStream() as target:
    target.open_write(root / "rich.parquet", rich_schema,
                      options=ParquetOptions(atomic=True))
    target.write_batch(rich_batch)
rich_batch.release()
rich_schema.release()
with ParquetStream() as source:
    source.open_read(root / "rich.parquet", options=ParquetOptions(
        columns=("items",),
        predicates=(ParquetPredicate("items", "is_valid"),),
    ))
    copied = source.next_batch()
    if copied is None or not copied.to_arrow().equals(rich.slice(0, 1)):
        raise RuntimeError("Rich Parquet wheel smoke returned wrong data")
    copied.release()
table = read_csv(root / "tables.csv")
if not read_csv(root / "tables-stream.csv").equals(table):
    raise RuntimeError("Streaming table I/O wheel smoke returned wrong data")
if table.column("id").to_pylist() != [2, 3]:
    raise RuntimeError("Compiled table I/O wheel smoke returned wrong data")
write_parquet(table, root / "python-tables.parquet", row_group_size=1)
selected = read_parquet(root / "python-tables.parquet",
                        filters=where("id", "==", 3))
write_csv(selected, root / "python-tables.csv")
if read_csv(root / "python-tables.csv").column("id").to_pylist() != [3]:
    raise RuntimeError("Python table I/O wheel smoke returned wrong data")
print("wheel smoke passed")
"""


def _single_artifact(directory: Path, pattern: str) -> Path:
    """
    title: Return exactly one artifact matching a package build pattern.
    parameters:
      directory: Directory.
      pattern: Pattern.
    returns: Exactly one artifact matching a package build pattern.
    """
    matches = sorted(directory.glob(pattern))
    if len(matches) != 1:
        raise RuntimeError(
            f"expected one {pattern} in {directory}, found {len(matches)}"
        )
    return matches[0]


def python_requirement(project_dir: Path) -> str:
    """
    title: Read a project's declared Python requirement.
    parameters:
      project_dir: Project dir.
    returns: Read a project's declared Python requirement.
    raises:
      ValueError: If the requirement is not a string.
    """
    path = project_dir / "pyproject.toml"
    with path.open("rb") as manifest:
        requirement = tomllib.load(manifest)["project"]["requires-python"]
    if not isinstance(requirement, str):
        raise ValueError(f"{path}: requires-python must be a string")
    return requirement


def audit_arx_stdlib_assets(wheel: Path, names: set[str]) -> None:
    """
    title: Validate where the standard library sources and bindings ship.
    parameters:
      wheel: Wheel path for diagnostics.
      names: Paths packaged in the wheel.
    """
    missing = set(REQUIRED_ARX_STDLIB_ASSETS).difference(names)
    if missing:
        raise RuntimeError(f"{wheel} is missing stdlib: {missing}")
    unexpected = sorted(
        name
        for name in names
        if name.startswith("arx/stdlib/") and not name.endswith((".x", ".xi"))
    )
    if unexpected:
        raise RuntimeError(
            f"{wheel} has non-Arx files in stdlib: {unexpected}"
        )


def audit_artifacts(workspace: Path) -> tuple[Path, ...]:
    """
    title: Validate artifact completeness and return the wheel paths.
    summary: Package manifests must agree with the root Python requirement,
      and wheel metadata must match it. Reject stale or inconsistent artifacts.
    parameters:
      workspace: Workspace.
    returns: 'Result of this operation: validate artifact completeness and
      return the wheel paths.'
    """
    expected_license = (workspace / "LICENSE").read_bytes()
    expected_python = python_requirement(workspace)
    wheels: list[Path] = []
    versions: set[str] = set()

    for package in PACKAGES:
        package_dir = workspace / "packages" / package.directory
        package_python = python_requirement(package_dir)
        if package_python != expected_python:
            raise RuntimeError(
                f"{package_dir} declares Requires-Python {package_python!r}, "
                f"expected {expected_python!r} from the root manifest"
            )
        dist_dir = package_dir / "dist"
        wheel = _single_artifact(dist_dir, "*.whl")
        sdist = _single_artifact(dist_dir, "*.tar.gz")
        wheels.append(wheel)

        with ZipFile(wheel) as archive:
            names = archive.namelist()
            metadata_name = next(
                name for name in names if name.endswith(".dist-info/METADATA")
            )
            metadata = BytesParser().parsebytes(archive.read(metadata_name))
            if metadata["Name"] != package.distribution:
                raise RuntimeError(
                    f"{wheel} has distribution name {metadata['Name']!r}"
                )
            versions.add(str(metadata["Version"]))
            if metadata["Requires-Python"] != expected_python:
                raise RuntimeError(
                    f"{wheel} has unexpected Requires-Python "
                    f"{metadata['Requires-Python']!r}; "
                    f"expected {expected_python!r} from the manifest"
                )

            license_names = [
                name for name in names if name.endswith("/licenses/LICENSE")
            ]
            if len(license_names) != 1:
                raise RuntimeError(f"{wheel} must contain exactly one LICENSE")
            if archive.read(license_names[0]) != expected_license:
                raise RuntimeError(f"{wheel} contains a stale LICENSE")

            typed_marker = f"{package.import_name}/py.typed"
            if typed_marker not in names:
                raise RuntimeError(f"{wheel} is missing {typed_marker}")

            if package.directory == "arx":
                audit_arx_stdlib_assets(wheel, names)

            if package.directory == "irx":
                native_missing = [
                    asset
                    for asset in REQUIRED_IRX_NATIVE_ASSETS
                    if asset not in names
                ]
                if native_missing:
                    raise RuntimeError(
                        f"{wheel} is missing native source assets: "
                        f"{native_missing}"
                    )

        with tarfile.open(sdist, "r:gz") as archive:
            required_assets = (
                REQUIRED_ARX_STDLIB_ASSETS
                if package.directory == "arx"
                else REQUIRED_IRX_NATIVE_ASSETS
                if package.directory == "irx"
                else ()
            )
            for asset in required_assets:
                if not any(
                    name.endswith("/src/" + asset)
                    for name in archive.getnames()
                ):
                    raise RuntimeError(f"{sdist} is missing {asset}")
            license_members = [
                member
                for member in archive.getmembers()
                if member.name.endswith("/LICENSE")
            ]
            if len(license_members) != 1:
                raise RuntimeError(f"{sdist} must contain exactly one LICENSE")
            extracted = archive.extractfile(license_members[0])
            if extracted is None or extracted.read() != expected_license:
                raise RuntimeError(f"{sdist} contains a stale LICENSE")

    if len(versions) != 1:
        raise RuntimeError(f"package artifacts are not lockstep: {versions}")
    return tuple(wheels)


def _venv_python(environment: Path) -> Path:
    """
    title: Return the Python executable inside a virtual environment.
    parameters:
      environment: Environment used by the subprocess or compiler.
    returns: The Python executable inside a virtual environment.
    """
    if os.name == "nt":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def _install_wheels(
    wheels: tuple[Path, ...],
    work_dir: Path,
    current_environment: bool,
) -> tuple[Path, dict[str, str]]:
    """
    title: Install wheels and return the smoke Python plus environment.
    parameters:
      wheels: Wheels.
      work_dir: Work dir.
      current_environment: Whether to use current environment.
    returns: 'Result of this operation: install wheels and return the smoke
      Python plus environment.'
    """
    env = dict(os.environ)
    if current_environment:
        target = work_dir / "installed"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-deps",
                "--target",
                str(target),
                *(str(wheel) for wheel in wheels),
            ],
            check=True,
        )
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = (
            str(target) if not existing else f"{target}{os.pathsep}{existing}"
        )
        return Path(sys.executable), env

    environment = work_dir / "venv"
    venv.EnvBuilder(with_pip=True, clear=True).create(environment)
    python = _venv_python(environment)
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            *(str(wheel) for wheel in wheels),
        ],
        check=True,
    )
    env.pop("PYTHONPATH", None)
    return python, env


def build_native_fixture_wheel(workspace: Path, output: Path) -> Path:
    """
    title: Package the independent native test dependency without build hooks.
    parameters:
      workspace: Workspace.
      output: Output destination or generated result.
    returns: 'Result of this operation: package the independent native test
      dependency without build hooks.'
    """
    return build_source_fixture_wheel(
        workspace / "packages/arx/tests/fixtures/native-package",
        output,
        "arx_native_fixture",
        "native_fixture_data",
    )


def build_pure_arx_fixture_wheel(workspace: Path, output: Path) -> Path:
    """
    title: Package the typed Arrow math library without native adapters.
    parameters:
      workspace: Workspace.
      output: Output destination or generated result.
    returns: 'Result of this operation: package the typed Arrow math library
      without native adapters.'
    """
    fixture = workspace / "packages/arx/tests/fixtures/pure-arx-package"
    if any(
        path.is_file() and path.suffix not in (".x", ".xi", ".toml")
        for path in fixture.rglob("*")
    ):
        raise ValueError("pure-Arx fixture must contain only sources/metadata")
    manifest = tomllib.loads((fixture / ".arxproject.toml").read_text())
    if "native" in manifest:
        raise ValueError("pure-Arx fixture must not declare native providers")
    return build_source_fixture_wheel(
        fixture, output, "demo_arx_math", "pure_arx_fixture_data"
    )


def build_source_fixture_wheel(
    fixture: Path, output: Path, distribution: str, resource: str
) -> Path:
    """
    title: Build an independent fixture distribution from source resources.
    parameters:
      fixture: Fixture.
      output: Output destination or generated result.
      distribution: Distribution.
      resource: Resource.
    returns: Constructed an independent fixture distribution from source
      resources.
    """
    if not (fixture / ".arxproject.toml").is_file():
        raise FileNotFoundError(f"wheel fixture is missing: {fixture}")
    wheel = output / f"{distribution}-0.0.0-py3-none-any.whl"
    info = f"{distribution}-0.0.0.dist-info"
    entries: dict[str, bytes] = {}
    for path in fixture.rglob("*"):
        if not path.is_file():
            continue
        name = f"{resource}/{path.relative_to(fixture).as_posix()}"
        entries[name] = path.read_bytes()
    entries[f"{info}/METADATA"] = (
        f"Metadata-Version: 2.1\nName: {distribution}\nVersion: 0.0.0\n"
    ).encode()
    entries[f"{info}/WHEEL"] = (
        b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    )
    entries[f"{info}/RECORD"] = "\n".join(
        f"{name},," for name in (*entries, f"{info}/RECORD")
    ).encode()
    with ZipFile(wheel, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return wheel


def run_smoke(
    workspace: Path,
    wheels: tuple[Path, ...],
    current_environment: bool,
) -> None:
    """
    title: Install and execute the wheel-only compiler and runtime smoke set.
    parameters:
      workspace: Workspace.
      wheels: Wheels.
      current_environment: Whether to use current environment.
    """
    smoke_root = workspace / ".tmp" / "wheel-smoke"
    smoke_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="run-",
        dir=smoke_root,
    ) as temporary_path:
        work_dir = Path(temporary_path)
        dependency = build_native_fixture_wheel(workspace, work_dir)
        pure_arx = build_pure_arx_fixture_wheel(workspace, work_dir)
        python, env = _install_wheels(
            (*wheels, dependency, pure_arx),
            work_dir,
            current_environment,
        )

        (work_dir / "input.csv").write_text("id\n1\n2\n3\n", encoding="utf-8")
        sources = {
            "main.x": SCALAR_MODULE,
            "support.x": SUPPORT_MODULE,
            "class_smoke.x": CLASS_MODULE,
            "list_smoke.x": LIST_MODULE,
            "tensor_smoke.x": TENSOR_MODULE,
            "contract_smoke.x": CONTRACT_MODULE,
            "file_smoke.x": FILE_MODULE,
            "native_smoke.x": NATIVE_MODULE,
            "pure_arx_smoke.x": PURE_ARX_MODULE,
            "csv_smoke.x": CSV_MODULE,
            "parquet_smoke.x": PARQUET_MODULE,
            "nullable_smoke.x": NULLABLE_MODULE,
            "table_io_smoke.x": TABLE_IO_MODULE,
        }
        (work_dir / ".arxproject.toml").write_text(
            '[project]\nname="wheel-consumer"\nversion="0"\n'
            'dependencies=["arx-native-fixture", "demo-arx-math"]\n',
            encoding="utf-8",
        )
        for name, content in sources.items():
            (work_dir / name).write_text(content, encoding="utf-8")
        driver = work_dir / "smoke.py"
        driver.write_text(SMOKE_DRIVER, encoding="utf-8")
        env["IRX_NATIVE_CACHE_DIR"] = str(work_dir / "native-cache")
        subprocess.run(
            [str(python), str(driver)],
            cwd=work_dir,
            env=env,
            check=True,
            timeout=300,
        )


def main() -> int:
    """
    title: Run artifact audits and the selected installed-wheel smoke
      mode.
    returns: 'Result of this operation: run artifact audits and the
      selected installed-wheel smoke mode.'
    """
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--audit-only",
        action="store_true",
        help="inspect artifacts without installing or running them",
    )
    parser.add_argument(
        "--current-environment",
        action="store_true",
        help="reuse installed third-party dependencies (not for CI/release)",
    )
    args = parser.parse_args()

    workspace = Path(__file__).resolve().parents[1]
    wheels = audit_artifacts(workspace)
    if not args.audit_only:
        run_smoke(
            workspace,
            wheels,
            args.current_environment,
        )
    print("wheel artifact audit passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
