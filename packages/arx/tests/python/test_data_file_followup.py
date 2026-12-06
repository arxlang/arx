"""
title: Compiled unified data files, nullable DataFrames and Parquet scan
  options.
"""

import subprocess

from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from irx.record_batch import ParquetOptions, ParquetStream

from .test_arrow_interop import HAS_NATIVE, compile_program

pytestmark = pytest.mark.skipif(
    not HAS_NATIVE, reason="native compiler required"
)

SCHEMA = (
    '{"id": u64 | none, "label": str | none, "day": date | none, '
    '"clock": time | none, "stamp": timestamp | none}'
)


def test_compiled_nullable_file_conversion(tmp_path: Path) -> None:
    """
    title: Nullable unsigned, string and temporal columns survive compiled
      casts.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = f"""
import (ParquetStream, ParquetOptions, where) from stdlib.parquet
import (RecordBatch, Schema) from stdlib.arrow

fn keep(frame: dataframe) -> dataframe:
  return frame

fn main() -> i32:
  source: ParquetStream = ParquetStream()
  target: ParquetStream = ParquetStream()
  options: ParquetOptions = ParquetOptions()
  options.set_int("atomic", 1)
  source.open_read("input.parquet", batch_size=2)
  schema: Schema = Schema()
  schema.add("id", "uint64", true)
  schema.add("label", "utf8", true)
  schema.add("day", "date32[day]", true)
  schema.add("clock", "time64[us]", true)
  schema.add("stamp", "timestamp[us]", true)
  target.open_write_options("output.parquet", schema, options)
  while source.next():
    batch: RecordBatch = source.batch()
    frame: dataframe = dataframe(batch, schema={SCHEMA})
    first: u64 = batch.get_u64(0, 0)
    batch.close()
    alias: dataframe = keep(frame)
    converted: RecordBatch = cast(alias, RecordBatch)
    assert converted.get_u64(0, 0) == first
    target.write(converted)
  target.close()
  source.close()
  return 0
"""
    binary = tmp_path / "convert"
    compile_program(source, binary)
    batch = pa.record_batch(
        [
            pa.array([2**64 - 1, None, 1], type=pa.uint64()),
            pa.array(["λ", None, ""], type=pa.string()),
            pa.array(
                [date(2025, 1, 1), None, date(1970, 1, 1)], type=pa.date32()
            ),
            pa.array([time(1, 2, 3), None, time(0)], type=pa.time64("us")),
            pa.array(
                [datetime(2025, 1, 1), None, datetime(1970, 1, 1)],
                type=pa.timestamp("us"),
            ),
        ],
        names=["id", "label", "day", "clock", "stamp"],
    )
    pq.write_table(pa.Table.from_batches([batch]), tmp_path / "input.parquet")
    result = subprocess.run(
        [str(binary)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert pq.read_table(tmp_path / "output.parquet").equals(
        pa.Table.from_batches([batch])
    )


def test_compiled_nullable_literal_and_filter(tmp_path: Path) -> None:
    """
    title: Construct nullable literals and push a native predicate into a scan.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = """
import (ParquetStream, ParquetOptions, where) from stdlib.parquet
import RecordBatch from stdlib.arrow
type Frame = dataframe
fn main() -> i32:
  frame: Frame = dataframe({id: [1, none, 3], label: ["a", none, "c"]},\
      schema={"id": i64 | none, "label": str | none})
  batch: RecordBatch = cast(frame, RecordBatch)
  target: ParquetStream = ParquetStream()
  target.open_write("literal.parquet", batch.schema())
  target.write(batch)
  target.close()
  source: ParquetStream = ParquetStream()
  options: ParquetOptions = ParquetOptions()
  options.set_text("column", "label")
  options.set_filters(where("id", ">", 1))
  source.open_read_options("literal.parquet", options)
  rows: i64 = 0
  while source.next():
    result: RecordBatch = source.batch()
    rows = rows + result.nrows()
  source.close()
  print(rows)
  return 0
"""
    binary = tmp_path / "literal"
    compile_program(source, binary)
    result = subprocess.run(
        [str(binary)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1"
    assert pq.read_table(tmp_path / "literal.parquet").to_pydict() == {
        "id": [1, None, 3],
        "label": ["a", None, "c"],
    }


def test_compiled_temporal_literals(tmp_path: Path) -> None:
    """
    title: Resolve nullable calendar literals to exact Arrow epoch units.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = """
import ParquetStream from stdlib.parquet
import RecordBatch from stdlib.arrow
type Frame = (
  dataframe
)
fn main() -> i32:
  frame: Frame = dataframe({
    day: [date("1969-12-31"), none],
    clock: [time("01:02:03"), none],
    dt: [datetime("1969-12-31T23:59:58"), none],
    ts: [timestamp("1969-12-31T23:59:59"), none],
  },\
      schema={"day": date | none,\
          "clock": time | none,\
          "dt": datetime | none,\
          "ts": timestamp | none})
  batch: RecordBatch = cast(frame, RecordBatch)
  target: ParquetStream = ParquetStream()
  target.open_write("temporal.parquet", batch.schema())
  target.write(batch)
  target.close()
  return 0
"""
    binary = tmp_path / "temporal"
    compile_program(source, binary)
    result = subprocess.run(
        [str(binary)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    table = pq.read_table(tmp_path / "temporal.parquet")
    assert table.schema.types == [
        pa.date32(),
        pa.time64("us"),
        pa.timestamp("us"),
        pa.timestamp("us"),
    ]
    assert table.to_pydict() == {
        "day": [date(1969, 12, 31), None],
        "clock": [time(1, 2, 3), None],
        "dt": [datetime(1969, 12, 31, 23, 59, 58), None],
        "ts": [datetime(1969, 12, 31, 23, 59, 59), None],
    }


def test_compiled_typed_temporal_ipc_roundtrip(tmp_path: Path) -> None:
    """
    title: Round-trip temporal scalars and raw nanoseconds through PyArrow.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    schema = pa.schema(
        [
            pa.field("day", pa.date64(), metadata={b"unit": b"day"}),
            pa.field("clock", pa.time64("ns")),
            pa.field("local", pa.timestamp("ms")),
            pa.field("utc", pa.timestamp("us", tz="UTC")),
            pa.field("zoned", pa.timestamp("ns", tz="America/Sao_Paulo")),
            pa.field("raw", pa.timestamp("ns", tz="UTC")),
        ],
        metadata={b"source": b"pyarrow"},
    )
    ticks = [-86400000, 1000, -1, -1, -1000, -1]
    expected = pa.RecordBatch.from_arrays(
        [
            pa.array([value, None], type=field.type)
            for value, field in zip(ticks, schema, strict=True)
        ],
        schema=schema,
    )
    with pa.ipc.new_file(str(tmp_path / "input.arrow"), schema) as writer:
        writer.write_batch(expected)

    source = """
import (BatchBuilder, IPCReader, IPCWriter) from stdlib.arrow
import (RecordBatch, Schema) from stdlib.arrow

fn main() -> i32:
  reader: IPCReader = IPCReader()
  reader.open_file("input.arrow")
  assert reader.next()
  incoming: RecordBatch = reader.batch()
  schema: Schema = incoming.schema()
  builder: BatchBuilder = BatchBuilder(schema)
  builder.append_date_value(0, incoming.get_date_value(0, 0))
  builder.append_time_value(1, incoming.get_time_value(1, 0))
  builder.append_datetime_value(2, incoming.get_datetime_value(2, 0))
  builder.append_timestamp_value(3, incoming.get_timestamp_value(3, 0))
  builder.append_timestamp_value(4, incoming.get_timestamp_value(4, 0))
  builder.append_timestamp(5, incoming.get_timestamp(5, 0))
  for col in range(incoming.ncols()):
    assert incoming.is_null(col, 1)
    builder.append_null(col)
  output: IPCWriter = IPCWriter(schema)
  output.open_file("output.arrow")
  output.write(builder.finish())
  output.close()
  reader.close()
  return 0
"""
    binary = tmp_path / "temporal_ipc"
    compile_program(source, binary)
    result = subprocess.run(
        [str(binary)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    with pa.ipc.open_file(str(tmp_path / "output.arrow")) as reader:
        assert reader.num_record_batches == 1
        actual = reader.get_batch(0)
        assert actual.schema.equals(schema, check_metadata=True)
        assert actual.equals(expected)
        for column, value in zip(actual.columns, ticks, strict=True):
            assert column.view(pa.int64()).to_pylist() == [value, None]


def test_compiled_recursive_copy_with_encryption(tmp_path: Path) -> None:
    """
    title: Compiled programs copy recursive batches and use caller-configured
      encryption.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = """
import (ParquetStream, ParquetOptions, where) from stdlib.parquet
import RecordBatch from stdlib.arrow
fn keep_dynamic(frame: dataframe) -> dataframe:
  return frame
fn main() -> i32:
  reader: ParquetStream = ParquetStream()
  writer: ParquetStream = ParquetStream()
  options: ParquetOptions = ParquetOptions()
  options.encryption_key_hex("30313233343536373839616263646566")
  reader.open_read("rich.parquet")
  writer.open_write_options("encrypted.parquet", reader.schema(), options)
  while reader.next():
    batch: RecordBatch = reader.batch()
    frame: dataframe = cast(batch, dataframe)
    batch.close()
    saved: dataframe = keep_dynamic(frame)
    writer.write(cast(saved, RecordBatch))
  writer.close()
  reader.close()
  return 0
"""
    batch = pa.record_batch(
        [
            pa.array([[b"a", None], None, []], type=pa.list_(pa.binary())),
            pa.array([b"0" * 16, None, b"1" * 16], type=pa.uuid()),
            pa.array(['{"key":1}', None, "[]"], type=pa.json_()),
            pa.array(
                [Decimal("1.23"), None, Decimal("4.56")],
                type=pa.decimal128(10, 2),
            ),
            pa.array(
                [1, None, 123456789], type=pa.timestamp("ns", "Europe/London")
            ),
        ],
        names=["items", "uuid", "json", "amount", "instant"],
    ).replace_schema_metadata({b"application": b"retained"})
    # Keep the original item name, not Parquet's default rename.
    pq.write_table(
        pa.Table.from_batches([batch]),
        tmp_path / "rich.parquet",
        use_compliant_nested_type=False,
    )
    binary = tmp_path / "encrypted-copy"
    compile_program(source, binary)
    result = subprocess.run(
        [str(binary)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    with ParquetStream() as reader:
        reader.open_read(
            tmp_path / "encrypted.parquet",
            options=ParquetOptions(encryption_key=b"0123456789abcdef"),
        )
        result_batch = reader.next_batch()
        assert result_batch is not None
        assert result_batch.to_arrow().equals(batch, check_metadata=True)
        result_batch.release()
