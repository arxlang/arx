```
title: Apache Arrow interoperability
summary: RecordBatches, schemas, IPC, TCP and C Data interoperability.
```

# Match the native TemporalValueKind discriminants.
DATE_VALUE_KIND: const :: i32 = 0
TIME_VALUE_KIND: const :: i32 = 1
DATETIME_VALUE_KIND: const :: i32 = 2
TIMESTAMP_VALUE_KIND: const :: i32 = 3

extern irx_rb_api_schema_new() -> ArrowSchemaHandle
extern irx_rb_api_batch_new() -> ArrowBatchHandle
extern irx_rb_api_reader_new() -> ArrowReaderHandle
extern irx_rb_api_builder_new(schema: ArrowSchemaHandle) -> ArrowBuilderHandle
extern irx_rb_api_writer_new(schema: ArrowSchemaHandle) -> ArrowWriterHandle
extern irx_rb_api_schema_destroy(box: ArrowSchemaHandle) -> none
extern irx_rb_api_schema_close(box: ArrowSchemaHandle) -> none
extern irx_rb_api_batch_destroy(box: ArrowBatchHandle) -> none
extern irx_rb_api_batch_close(box: ArrowBatchHandle) -> none
extern irx_rb_api_builder_destroy(box: ArrowBuilderHandle) -> none
extern irx_rb_api_builder_close(box: ArrowBuilderHandle) -> none
extern irx_rb_api_reader_destroy(box: ArrowReaderHandle) -> none
extern irx_rb_api_reader_close(box: ArrowReaderHandle) -> none
extern irx_rb_api_writer_destroy(box: ArrowWriterHandle) -> none
extern irx_rb_api_writer_close(box: ArrowWriterHandle) -> none
extern irx_rb_api_schema_add_name(box: ArrowSchemaHandle, name: str, type: str, nullable: i32) -> none
extern irx_rb_api_schema_count(box: ArrowSchemaHandle) -> i32
extern irx_rb_api_schema_name(box: ArrowSchemaHandle, col: i32) -> str
extern irx_rb_api_schema_type(box: ArrowSchemaHandle, col: i32) -> i32
extern irx_rb_api_schema_nullable(box: ArrowSchemaHandle, col: i32) -> i32
extern irx_rb_api_schema_type_name(box: ArrowSchemaHandle, col: i32) -> str
extern irx_rb_api_schema_equal(box: ArrowSchemaHandle, other: ArrowSchemaHandle) -> i32
extern irx_rb_api_builder_finish(box: ArrowBuilderHandle, out: ArrowBatchHandle) -> none
extern irx_rb_api_batch_rows(box: ArrowBatchHandle) -> i64
extern irx_rb_api_batch_columns(box: ArrowBatchHandle) -> i32
extern irx_rb_api_batch_schema(box: ArrowBatchHandle, out: ArrowSchemaHandle) -> none
extern irx_rb_api_batch_null(box: ArrowBatchHandle, col: i32, row: i64) -> i32
extern irx_rb_api_append_u8(box: ArrowBuilderHandle, col: i32, value: u8) -> none
extern irx_rb_api_get_u8(box: ArrowBatchHandle, col: i32, row: i64) -> u8
extern irx_rb_api_append_u16(box: ArrowBuilderHandle, col: i32, value: u16) -> none
extern irx_rb_api_get_u16(box: ArrowBatchHandle, col: i32, row: i64) -> u16
extern irx_rb_api_append_u32(box: ArrowBuilderHandle, col: i32, value: u32) -> none
extern irx_rb_api_get_u32(box: ArrowBatchHandle, col: i32, row: i64) -> u32
extern irx_rb_api_append_u64(box: ArrowBuilderHandle, col: i32, value: u64) -> none
extern irx_rb_api_get_u64(box: ArrowBatchHandle, col: i32, row: i64) -> u64
extern irx_rb_api_append_i8(box: ArrowBuilderHandle, col: i32, value: i8) -> none
extern irx_rb_api_get_i8(box: ArrowBatchHandle, col: i32, row: i64) -> i8
extern irx_rb_api_append_i16(box: ArrowBuilderHandle, col: i32, value: i16) -> none
extern irx_rb_api_get_i16(box: ArrowBatchHandle, col: i32, row: i64) -> i16
extern irx_rb_api_append_i32(box: ArrowBuilderHandle, col: i32, value: i32) -> none
extern irx_rb_api_get_i32(box: ArrowBatchHandle, col: i32, row: i64) -> i32
extern irx_rb_api_append_i64(box: ArrowBuilderHandle, col: i32, value: i64) -> none
extern irx_rb_api_get_i64(box: ArrowBatchHandle, col: i32, row: i64) -> i64
extern irx_rb_api_append_f32(box: ArrowBuilderHandle, col: i32, value: f32) -> none
extern irx_rb_api_get_f32(box: ArrowBatchHandle, col: i32, row: i64) -> f32
extern irx_rb_api_append_f64(box: ArrowBuilderHandle, col: i32, value: f64) -> none
extern irx_rb_api_get_f64(box: ArrowBatchHandle, col: i32, row: i64) -> f64
extern irx_rb_api_append_bool(box: ArrowBuilderHandle, col: i32, value: i32) -> none
extern irx_rb_api_get_bool(box: ArrowBatchHandle, col: i32, row: i64) -> i32
extern irx_rb_api_append_date(box: ArrowBuilderHandle, col: i32, value: i64) -> none
extern irx_rb_api_get_date(box: ArrowBatchHandle, col: i32, row: i64) -> i64
extern irx_rb_api_append_timestamp(box: ArrowBuilderHandle, col: i32, value: i64) -> none
extern irx_rb_api_get_timestamp(box: ArrowBatchHandle, col: i32, row: i64) -> i64
extern irx_rb_api_append_time(box: ArrowBuilderHandle, col: i32, value: i64) -> none
extern irx_rb_api_get_time(box: ArrowBatchHandle, col: i32, row: i64) -> i64
extern irx_rb_api_append_temporal_value(box: ArrowBuilderHandle, col: i32, kind: i32, value: i64) -> private :: none
extern irx_rb_api_get_temporal_value(box: ArrowBatchHandle, col: i32, row: i64, kind: i32) -> private :: i64
extern irx_rb_api_append_utf8(box: ArrowBuilderHandle, col: i32, value: str) -> none
extern irx_rb_api_get_utf8(box: ArrowBatchHandle, col: i32, row: i64) -> str
extern irx_rb_api_append_null(box: ArrowBuilderHandle, col: i32) -> none
extern irx_rb_api_reader_file(box: ArrowReaderHandle, path: str) -> none
extern irx_rb_api_reader_stream(box: ArrowReaderHandle, path: str) -> none
extern irx_rb_api_reader_tcp(box: ArrowReaderHandle, host: str, port: i32, timeout: i32) -> none
extern irx_rb_api_writer_file(box: ArrowWriterHandle, path: str) -> none
extern irx_rb_api_writer_stream(box: ArrowWriterHandle, path: str) -> none
extern irx_rb_api_writer_tcp(box: ArrowWriterHandle, host: str, port: i32, timeout: i32) -> none
extern irx_rb_api_writer_write(box: ArrowWriterHandle, batch: ArrowBatchHandle) -> none
extern irx_rb_api_reader_next(box: ArrowReaderHandle) -> i32
extern irx_rb_api_reader_batch(box: ArrowReaderHandle, out: ArrowBatchHandle) -> none
extern irx_rb_api_reader_schema(box: ArrowReaderHandle, out: ArrowSchemaHandle) -> none
extern irx_rb_api_batch_export_stream(box: ArrowBatchHandle, address: i64) -> i32
extern irx_rb_api_batch_export(box: ArrowBatchHandle, array: i64, schema: i64) -> i32
extern irx_rb_api_batch_import(box: ArrowBatchHandle, array: i64, schema: i64) -> none
extern irx_rb_api_reader_import(box: ArrowReaderHandle, address: i64) -> none

class Schema:
  ```
  title: Schema
  summary: Scoped owner of a native Arrow schema.
  ```
  handle: private :: ArrowSchemaHandle

  fn __init__(self) -> none:
    ```
    title: __init__
    summary: Creates one native owner.
    ```
    self.handle = irx_rb_api_schema_new()
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    summary: Releases the native box at the last class reference.
    ```
    irx_rb_api_schema_destroy(self.handle)
    return none

  fn close(self) -> none:
    ```
    title: close
    summary: Releases native resources idempotently; aliases observe closure.
    ```
    irx_rb_api_schema_close(self.handle)
    return none

  fn native_handle(self) -> ArrowSchemaHandle:
    ```
    title: native_handle
    summary: Borrows the opaque handle for trusted native integrations only.
    ```
    return self.handle

  fn add(self, name: str, type_name: str, nullable: bool = false) -> none:
    ```
    title: add
    summary: Adds a field using a checked Arrow scalar type name. Use
      timestamp[us, tz=UTC] for a UTC timestamp field.
    ```
    irx_rb_api_schema_add_name(self.handle, name, type_name, cast(nullable, i32))
    return none

  fn nfields(self) -> i32:
    ```
    title: nfields
    summary: Returns the field count.
    ```
    return irx_rb_api_schema_count(self.handle)

  fn name(self, col: i32) -> str:
    ```
    title: name
    summary: Inspects one field without erasing Arrow type information.
    ```
    return irx_rb_api_schema_name(self.handle, col)

  fn type(self, col: i32) -> i32:
    ```
    title: type
    summary: Inspects one field without erasing Arrow type information.
    ```
    return irx_rb_api_schema_type(self.handle, col)

  fn type_name(self, col: i32) -> str:
    ```
    title: type_name
    summary: Inspects one field without erasing Arrow type information.
    ```
    return irx_rb_api_schema_type_name(self.handle, col)

  fn nullable(self, col: i32) -> bool:
    ```
    title: nullable
    summary: Returns whether the schema permits null values.
    ```
    return irx_rb_api_schema_nullable(self.handle, col) != 0

  fn equals(self, other: Schema) -> bool:
    ```
    title: equals
    summary: Compares names, types, nullability and metadata exactly.
    ```
    return irx_rb_api_schema_equal(self.handle, other.native_handle()) != 0


class RecordBatch:
  ```
  title: RecordBatch
  summary: Scoped owner of a native Arrow batch.
  ```
  handle: private :: ArrowBatchHandle

  fn __init__(self) -> none:
    ```
    title: __init__
    summary: Creates one native owner.
    ```
    self.handle = irx_rb_api_batch_new()
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    summary: Releases the native box at the last class reference.
    ```
    irx_rb_api_batch_destroy(self.handle)
    return none

  fn close(self) -> none:
    ```
    title: close
    summary: Releases native resources idempotently; aliases observe closure.
    ```
    irx_rb_api_batch_close(self.handle)
    return none

  fn native_handle(self) -> ArrowBatchHandle:
    ```
    title: native_handle
    summary: Borrows the opaque handle for trusted native integrations only.
    ```
    return self.handle

  fn nrows(self) -> i64:
    ```
    title: nrows
    summary: Returns the row count.
    ```
    return irx_rb_api_batch_rows(self.handle)

  fn ncols(self) -> i32:
    ```
    title: ncols
    summary: Returns the column count.
    ```
    return irx_rb_api_batch_columns(self.handle)

  fn schema(self) -> Schema:
    ```
    title: schema
    summary: Returns an independently owned schema snapshot.
    ```
    result: Schema = Schema()
    irx_rb_api_batch_schema(self.handle, result.native_handle())
    return result

  fn is_null(self, col: i32, row: i64) -> bool:
    ```
    title: is_null
    summary: Checks validity before using a typed getter.
    ```
    return irx_rb_api_batch_null(self.handle, col, row) != 0

  fn get_u8(self, col: i32, row: i64) -> u8:
    ```
    title: Read an unsigned 8-bit value; reject null slots.
    ```
    return irx_rb_api_get_u8(self.handle, col, row)

  fn get_u16(self, col: i32, row: i64) -> u16:
    ```
    title: Read an unsigned 16-bit value; reject null slots.
    ```
    return irx_rb_api_get_u16(self.handle, col, row)

  fn get_u32(self, col: i32, row: i64) -> u32:
    ```
    title: Read an unsigned 32-bit value; reject null slots.
    ```
    return irx_rb_api_get_u32(self.handle, col, row)

  fn get_u64(self, col: i32, row: i64) -> u64:
    ```
    title: Read an unsigned 64-bit value; reject null slots.
    ```
    return irx_rb_api_get_u64(self.handle, col, row)

  fn get_i8(self, col: i32, row: i64) -> i8:
    ```
    title: get_i8
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_i8(self.handle, col, row)

  fn get_i16(self, col: i32, row: i64) -> i16:
    ```
    title: get_i16
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_i16(self.handle, col, row)

  fn get_i32(self, col: i32, row: i64) -> i32:
    ```
    title: get_i32
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_i32(self.handle, col, row)

  fn get_i64(self, col: i32, row: i64) -> i64:
    ```
    title: get_i64
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_i64(self.handle, col, row)

  fn get_f32(self, col: i32, row: i64) -> f32:
    ```
    title: get_f32
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_f32(self.handle, col, row)

  fn get_f64(self, col: i32, row: i64) -> f64:
    ```
    title: get_f64
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_f64(self.handle, col, row)

  fn get_bool(self, col: i32, row: i64) -> bool:
    ```
    title: get_bool
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_bool(self.handle, col, row) != 0

  fn get_date(self, col: i32, row: i64) -> i64:
    ```
    title: get_date
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_date(self.handle, col, row)

  fn get_timestamp(self, col: i32, row: i64) -> i64:
    ```
    title: get_timestamp
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_timestamp(self.handle, col, row)

  fn get_time(self, col: i32, row: i64) -> i64:
    ```
    title: get_time
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_time(self.handle, col, row)

  fn get_date_value(self, col: i32, row: i64) -> date:
    ```
    title: Read a non-null Arrow date32 or whole-day date64 as a date.
    ```
    days: i64 = irx_rb_api_get_temporal_value(
      self.handle, col, row, DATE_VALUE_KIND
    )
    return cast(cast(days, i32), date)

  fn get_time_value(self, col: i32, row: i64) -> time:
    ```
    title: Read a non-null Arrow time32 or time64 as a time of day.
    summary: Requires an in-day value exactly representable in microseconds.
    ```
    return cast(irx_rb_api_get_temporal_value(
      self.handle, col, row, TIME_VALUE_KIND
    ), time)

  fn get_datetime_value(self, col: i32, row: i64) -> datetime:
    ```
    title: Read a non-null timezone-free Arrow timestamp as a datetime.
    summary: Preserves local calendar fields at microsecond precision.
    ```
    return cast(irx_rb_api_get_temporal_value(
      self.handle, col, row, DATETIME_VALUE_KIND
    ), datetime)

  fn get_timestamp_value(self, col: i32, row: i64) -> timestamp:
    ```
    title: Read a non-null timezone-aware Arrow timestamp as a UTC instant.
    summary: Requires an instant exactly representable in microseconds.
    ```
    return cast(irx_rb_api_get_temporal_value(
      self.handle, col, row, TIMESTAMP_VALUE_KIND
    ), timestamp)

  fn get_utf8(self, col: i32, row: i64) -> str:
    ```
    title: get_utf8
    summary: Reads a non-null value with a checked Arrow type and bounds.
    ```
    return irx_rb_api_get_utf8(self.handle, col, row)

  fn export_stream(self, address: i64) -> i32:
    ```
    title: export_stream
    summary: Exports to a caller-owned ArrowArrayStream address; returns native status.
    ```
    return irx_rb_api_batch_export_stream(self.handle, address)

  fn export_c(self, array: i64, schema: i64) -> i32:
    ```
    title: export_c
    summary: Exports to caller-owned C Data structs; returns native status.
    ```
    return irx_rb_api_batch_export(self.handle, array, schema)

  fn import_c(self, array: i64, schema: i64) -> none:
    ```
    title: import_c
    summary: Moves C Data from trusted addresses into this batch.
    ```
    irx_rb_api_batch_import(self.handle, array, schema)
    return none


class BatchBuilder:
  ```
  title: BatchBuilder
  summary: Scoped owner of a native Arrow builder.
  ```
  handle: private :: ArrowBuilderHandle

  fn __init__(self, schema: Schema) -> none:
    ```
    title: __init__
    summary: Creates one native owner.
    ```
    self.handle = irx_rb_api_builder_new(schema.native_handle())
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    summary: Releases the native box at the last class reference.
    ```
    irx_rb_api_builder_destroy(self.handle)
    return none

  fn close(self) -> none:
    ```
    title: close
    summary: Releases native resources idempotently; aliases observe closure.
    ```
    irx_rb_api_builder_close(self.handle)
    return none

  fn native_handle(self) -> ArrowBuilderHandle:
    ```
    title: native_handle
    summary: Borrows the opaque handle for trusted native integrations only.
    ```
    return self.handle

  fn append_u8(self, col: i32, value: u8) -> none:
    ```
    title: Append an unsigned 8-bit value without signed narrowing.
    ```
    irx_rb_api_append_u8(self.handle, col, value)
    return none

  fn append_u16(self, col: i32, value: u16) -> none:
    ```
    title: Append an unsigned 16-bit value without signed narrowing.
    ```
    irx_rb_api_append_u16(self.handle, col, value)
    return none

  fn append_u32(self, col: i32, value: u32) -> none:
    ```
    title: Append an unsigned 32-bit value without signed narrowing.
    ```
    irx_rb_api_append_u32(self.handle, col, value)
    return none

  fn append_u64(self, col: i32, value: u64) -> none:
    ```
    title: Append an unsigned 64-bit value without signed narrowing.
    ```
    irx_rb_api_append_u64(self.handle, col, value)
    return none

  fn append_i8(self, col: i32, value: i8) -> none:
    ```
    title: append_i8
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_i8(self.handle, col, value)
    return none

  fn append_i16(self, col: i32, value: i16) -> none:
    ```
    title: append_i16
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_i16(self.handle, col, value)
    return none

  fn append_i32(self, col: i32, value: i32) -> none:
    ```
    title: append_i32
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_i32(self.handle, col, value)
    return none

  fn append_i64(self, col: i32, value: i64) -> none:
    ```
    title: append_i64
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_i64(self.handle, col, value)
    return none

  fn append_f32(self, col: i32, value: f32) -> none:
    ```
    title: append_f32
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_f32(self.handle, col, value)
    return none

  fn append_f64(self, col: i32, value: f64) -> none:
    ```
    title: append_f64
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_f64(self.handle, col, value)
    return none

  fn append_bool(self, col: i32, value: bool) -> none:
    ```
    title: append_bool
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_bool(self.handle, col, cast(value, i32))
    return none

  fn append_date(self, col: i32, value: i64) -> none:
    ```
    title: append_date
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_date(self.handle, col, value)
    return none

  fn append_timestamp(self, col: i32, value: i64) -> none:
    ```
    title: append_timestamp
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_timestamp(self.handle, col, value)
    return none

  fn append_time(self, col: i32, value: i64) -> none:
    ```
    title: append_time
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_time(self.handle, col, value)
    return none

  fn append_date_value(self, col: i32, value: date) -> none:
    ```
    title: Append a calendar date to an Arrow date32 or date64 field.
    ```
    irx_rb_api_append_temporal_value(
      self.handle, col, DATE_VALUE_KIND, cast(cast(value, i32), i64)
    )

  fn append_time_value(self, col: i32, value: time) -> none:
    ```
    title: Append a time of day in the field's exact Arrow time unit.
    ```
    irx_rb_api_append_temporal_value(
      self.handle, col, TIME_VALUE_KIND, cast(value, i64)
    )

  fn append_datetime_value(self, col: i32, value: datetime) -> none:
    ```
    title: Append a datetime to a timezone-free Arrow timestamp field.
    summary: The field's unit must represent the value exactly.
    ```
    irx_rb_api_append_temporal_value(
      self.handle, col, DATETIME_VALUE_KIND, cast(value, i64)
    )

  fn append_timestamp_value(self, col: i32, value: timestamp) -> none:
    ```
    title: Append a UTC instant to a timezone-aware Arrow timestamp field.
    summary: Preserves the field's timezone and requires an exact unit conversion.
    ```
    irx_rb_api_append_temporal_value(
      self.handle, col, TIMESTAMP_VALUE_KIND, cast(value, i64)
    )

  fn append_utf8(self, col: i32, value: str) -> none:
    ```
    title: append_utf8
    summary: Appends a value with exact Arrow type validation.
    ```
    irx_rb_api_append_utf8(self.handle, col, value)
    return none

  fn append_null(self, col: i32) -> none:
    ```
    title: append_null
    summary: Appends null only to a nullable field.
    ```
    irx_rb_api_append_null(self.handle, col)
    return none

  fn finish(self) -> RecordBatch:
    ```
    title: finish
    summary: Finishes equal-length columns and resets the builder for reuse.
    ```
    result: RecordBatch = RecordBatch()
    irx_rb_api_builder_finish(self.handle, result.native_handle())
    return result


extern irx_rb_api_reader_csv(box: ArrowReaderHandle, path: str, delimiter: str, header: i32, block_size: i32) -> none
extern irx_rb_api_reader_csv_as(box: ArrowReaderHandle, path: str, schema: ArrowSchemaHandle, delimiter: str, header: i32, block_size: i32) -> none
extern irx_rb_api_writer_csv(box: ArrowWriterHandle, path: str, delimiter: str, header: i32) -> none

class IPCReader:
  ```
  title: IPCReader
  summary: Scoped owner of a native Arrow reader.
  ```
  handle: private :: ArrowReaderHandle

  fn __init__(self) -> none:
    ```
    title: __init__
    summary: Creates one native owner.
    ```
    self.handle = irx_rb_api_reader_new()
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    summary: Releases the native box at the last class reference.
    ```
    irx_rb_api_reader_destroy(self.handle)
    return none

  fn close(self) -> none:
    ```
    title: close
    summary: Releases native resources idempotently; aliases observe closure.
    ```
    irx_rb_api_reader_close(self.handle)
    return none

  fn native_handle(self) -> ArrowReaderHandle:
    ```
    title: native_handle
    summary: Borrows the opaque handle for trusted native integrations only.
    ```
    return self.handle

  fn open_file(self, path: str) -> none:
    ```
    title: open_file
    summary: Opens Arrow IPC file format at a filesystem path.
    ```
    irx_rb_api_reader_file(self.handle, path)
    return none

  fn open_stream(self, path: str) -> none:
    ```
    title: open_stream
    summary: Opens Arrow IPC stream format at a filesystem path.
    ```
    irx_rb_api_reader_stream(self.handle, path)
    return none

  fn connect(self, host: str, port: i32, timeout_ms: i32 = 30000) -> none:
    ```
    title: connect
    summary: Connects to a numeric IP address for IPC streaming over TCP.
    ```
    irx_rb_api_reader_tcp(self.handle, host, port, timeout_ms)
    return none

  fn next(self) -> bool:
    ```
    title: next
    summary: Advances one batch; false means an orderly end, not an empty batch.
    ```
    return irx_rb_api_reader_next(self.handle) == 0

  fn batch(self) -> RecordBatch:
    ```
    title: batch
    summary: Returns an independently owned snapshot.
    ```
    result: RecordBatch = RecordBatch()
    irx_rb_api_reader_batch(self.handle, result.native_handle())
    return result

  fn schema(self) -> Schema:
    ```
    title: schema
    summary: Returns an independently owned snapshot.
    ```
    result: Schema = Schema()
    irx_rb_api_reader_schema(self.handle, result.native_handle())
    return result

  fn import_stream(self, address: i64) -> none:
    ```
    title: import_stream
    summary: Moves a caller-provided ArrowArrayStream into this reader.
    ```
    irx_rb_api_reader_import(self.handle, address)
    return none


class IPCWriter:
  ```
  title: IPCWriter
  summary: Scoped owner of a native Arrow writer.
  ```
  handle: private :: ArrowWriterHandle

  fn __init__(self, schema: Schema) -> none:
    ```
    title: __init__
    summary: Creates one native owner.
    ```
    self.handle = irx_rb_api_writer_new(schema.native_handle())
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    summary: Releases the native box at the last class reference.
    ```
    irx_rb_api_writer_destroy(self.handle)
    return none

  fn close(self) -> none:
    ```
    title: close
    summary: Releases native resources idempotently; aliases observe closure.
    ```
    irx_rb_api_writer_close(self.handle)
    return none

  fn native_handle(self) -> ArrowWriterHandle:
    ```
    title: native_handle
    summary: Borrows the opaque handle for trusted native integrations only.
    ```
    return self.handle

  fn open_file(self, path: str) -> none:
    ```
    title: open_file
    summary: Opens Arrow IPC file format at a filesystem path.
    ```
    irx_rb_api_writer_file(self.handle, path)
    return none

  fn open_stream(self, path: str) -> none:
    ```
    title: open_stream
    summary: Opens Arrow IPC stream format at a filesystem path.
    ```
    irx_rb_api_writer_stream(self.handle, path)
    return none

  fn connect(self, host: str, port: i32, timeout_ms: i32 = 30000) -> none:
    ```
    title: connect
    summary: Connects to a numeric IP address for IPC streaming over TCP.
    ```
    irx_rb_api_writer_tcp(self.handle, host, port, timeout_ms)
    return none

  fn write(self, batch: RecordBatch) -> none:
    ```
    title: write
    summary: Writes one batch with exact schema validation.
    ```
    irx_rb_api_writer_write(self.handle, batch.native_handle())
    return none
