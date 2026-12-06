"""
title: CSV and checked DataFrame conversion integration regressions.
"""

import subprocess

from pathlib import Path

import pytest

from irx.analysis import SemanticError
from irx.builder.runtime.exceptions import (
    exception_record_env,
    parse_exception_output,
)

from .test_arrow_interop import HAS_NATIVE, compile_program

pytestmark = pytest.mark.skipif(
    not HAS_NATIVE, reason="native compiler required"
)

PIPELINE = """
import CSVStream from stdlib.csv
import Schema from stdlib.arrow
import RecordBatch as Batch from stdlib.arrow

fn keep(frame: dataframe) -> dataframe:
  return frame

fn convert(frame: dataframe) -> Batch:
  return cast(frame, Batch)

fn main() -> i32:
  reader: CSVStream = CSVStream()
  reader.open_read("input.csv", block_size=128)
  schema: Schema = Schema()
  schema.add("id", "int64", false)
  writer: CSVStream = CSVStream()
  writer.open_write("output.csv", schema)
  rows: i64 = 0
  while reader.next():
    batch: const :: auto = reader.batch()
    checked: auto = dataframe(batch, schema={"id": i64})
    column: const :: auto = checked.id
    frame: dataframe = checked
    assert series_count(column) == frame.nrows()
    assert frame.ncols() == 1
    batch.close()
    alias: const :: auto = keep(frame)
    frame = alias
    result: const :: auto = convert(alias)
    rows = rows + result.nrows()
    writer.write(result)
  writer.close()
  reader.close()
  print(rows)
  return 0
"""


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """
    title: Compile once through parsing, analysis, LLVM verification and
      linking.
    parameters:
      tmp_path_factory: Factory for shared temporary test directories.
    returns: 'Result of this operation: compile once through parsing, analysis,
      LLVM verification and linking.'
    """
    binary = tmp_path_factory.mktemp("csv-pipeline") / "csv"
    compile_program(PIPELINE, binary)
    return binary


def test_csv_dataframe_roundtrip(tmp_path: Path, pipeline: Path) -> None:
    """
    title: Process every batch and preserve aliases, replacements and returns.
    parameters:
      tmp_path: Temporary directory for this test.
      pipeline: Pipeline.
    """
    contents = "id\n" + "".join(f"{row}\n" for row in range(1000))
    (tmp_path / "input.csv").write_text(contents, encoding="utf-8")
    result = subprocess.run(
        [str(pipeline)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "1000"
    assert (tmp_path / "output.csv").read_text().replace('"', "") == contents


@pytest.mark.parametrize(
    "contents,message",
    [
        ("id\n1\n\n", "null values"),
        ("id\ntext\n", "expected"),
        ("other\n1\n", "expected"),
        ("id\n1.5\n", "expected"),
    ],
)
def test_compiled_conversion_reports_data_errors(
    tmp_path: Path,
    pipeline: Path,
    contents: str,
    message: str,
) -> None:
    """
    title: Data-dependent failures use structured Arrow errors, not pointer
      casts.
    parameters:
      tmp_path: Temporary directory for this test.
      pipeline: Pipeline.
      contents: Contents.
      message: Diagnostic or output message.
    """
    (tmp_path / "input.csv").write_text(contents)
    result = subprocess.run(
        [str(pipeline)],
        env=exception_record_env(),
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "ARX-RUNTIME-ARROW-001" in result.stderr
    assert message in result.stderr
    assert parse_exception_output(result.stderr) is not None


def test_unregistered_recordbatch_name_is_not_a_capability(
    tmp_path: Path,
) -> None:
    """
    title: A user class with the same name cannot activate a native conversion.
    parameters:
      tmp_path: Temporary directory for this test.
    """
    source = """
class RecordBatch:
  ```
  title: Not the native RecordBatch
  ```
  value: i32 = 1
fn main() -> i32:
  batch: RecordBatch = RecordBatch()
  frame: dataframe = dataframe(batch, schema={"id": i64})
  return 0
"""
    with pytest.raises(SemanticError):
        compile_program(source, tmp_path / "fake")
