```
title: Arrow RecordBatch native functions
```

fn irx_rb_api_schema_new() -> ArrowSchemaHandle
fn irx_rb_api_batch_new() -> ArrowBatchHandle
fn irx_rb_api_reader_new() -> ArrowReaderHandle
fn irx_rb_api_builder_new(schema: ArrowSchemaHandle) -> ArrowBuilderHandle
fn irx_rb_api_writer_new(schema: ArrowSchemaHandle) -> ArrowWriterHandle
fn irx_rb_api_schema_destroy(box: ArrowSchemaHandle) -> none
fn irx_rb_api_schema_close(box: ArrowSchemaHandle) -> none
fn irx_rb_api_batch_destroy(box: ArrowBatchHandle) -> none
fn irx_rb_api_batch_close(box: ArrowBatchHandle) -> none
fn irx_rb_api_builder_destroy(box: ArrowBuilderHandle) -> none
fn irx_rb_api_builder_close(box: ArrowBuilderHandle) -> none
fn irx_rb_api_reader_destroy(box: ArrowReaderHandle) -> none
fn irx_rb_api_reader_close(box: ArrowReaderHandle) -> none
fn irx_rb_api_writer_destroy(box: ArrowWriterHandle) -> none
fn irx_rb_api_writer_close(box: ArrowWriterHandle) -> none
fn irx_rb_api_schema_add_name(box: ArrowSchemaHandle, name: str, type: str, nullable: i32) -> none
fn irx_rb_api_schema_count(box: ArrowSchemaHandle) -> i32
fn irx_rb_api_schema_name(box: ArrowSchemaHandle, col: i32) -> str
fn irx_rb_api_schema_type(box: ArrowSchemaHandle, col: i32) -> i32
fn irx_rb_api_schema_nullable(box: ArrowSchemaHandle, col: i32) -> i32
fn irx_rb_api_schema_type_name(box: ArrowSchemaHandle, col: i32) -> str
fn irx_rb_api_schema_equal(box: ArrowSchemaHandle, other: ArrowSchemaHandle) -> i32
fn irx_rb_api_builder_finish(box: ArrowBuilderHandle, out: ArrowBatchHandle) -> none
fn irx_rb_api_batch_rows(box: ArrowBatchHandle) -> i64
fn irx_rb_api_batch_columns(box: ArrowBatchHandle) -> i32
fn irx_rb_api_batch_schema(box: ArrowBatchHandle, out: ArrowSchemaHandle) -> none
fn irx_rb_api_batch_null(box: ArrowBatchHandle, col: i32, row: i64) -> i32
fn irx_rb_api_append_u8(box: ArrowBuilderHandle, col: i32, value: u8) -> none
fn irx_rb_api_get_u8(box: ArrowBatchHandle, col: i32, row: i64) -> u8
fn irx_rb_api_append_u16(box: ArrowBuilderHandle, col: i32, value: u16) -> none
fn irx_rb_api_get_u16(box: ArrowBatchHandle, col: i32, row: i64) -> u16
fn irx_rb_api_append_u32(box: ArrowBuilderHandle, col: i32, value: u32) -> none
fn irx_rb_api_get_u32(box: ArrowBatchHandle, col: i32, row: i64) -> u32
fn irx_rb_api_append_u64(box: ArrowBuilderHandle, col: i32, value: u64) -> none
fn irx_rb_api_get_u64(box: ArrowBatchHandle, col: i32, row: i64) -> u64
fn irx_rb_api_append_i8(box: ArrowBuilderHandle, col: i32, value: i8) -> none
fn irx_rb_api_get_i8(box: ArrowBatchHandle, col: i32, row: i64) -> i8
fn irx_rb_api_append_i16(box: ArrowBuilderHandle, col: i32, value: i16) -> none
fn irx_rb_api_get_i16(box: ArrowBatchHandle, col: i32, row: i64) -> i16
fn irx_rb_api_append_i32(box: ArrowBuilderHandle, col: i32, value: i32) -> none
fn irx_rb_api_get_i32(box: ArrowBatchHandle, col: i32, row: i64) -> i32
fn irx_rb_api_append_i64(box: ArrowBuilderHandle, col: i32, value: i64) -> none
fn irx_rb_api_get_i64(box: ArrowBatchHandle, col: i32, row: i64) -> i64
fn irx_rb_api_append_f32(box: ArrowBuilderHandle, col: i32, value: f32) -> none
fn irx_rb_api_get_f32(box: ArrowBatchHandle, col: i32, row: i64) -> f32
fn irx_rb_api_append_f64(box: ArrowBuilderHandle, col: i32, value: f64) -> none
fn irx_rb_api_get_f64(box: ArrowBatchHandle, col: i32, row: i64) -> f64
fn irx_rb_api_append_bool(box: ArrowBuilderHandle, col: i32, value: i32) -> none
fn irx_rb_api_get_bool(box: ArrowBatchHandle, col: i32, row: i64) -> i32
fn irx_rb_api_append_date(box: ArrowBuilderHandle, col: i32, value: i64) -> none
fn irx_rb_api_get_date(box: ArrowBatchHandle, col: i32, row: i64) -> i64
fn irx_rb_api_append_timestamp(box: ArrowBuilderHandle, col: i32, value: i64) -> none
fn irx_rb_api_get_timestamp(box: ArrowBatchHandle, col: i32, row: i64) -> i64
fn irx_rb_api_append_time(box: ArrowBuilderHandle, col: i32, value: i64) -> none
fn irx_rb_api_get_time(box: ArrowBatchHandle, col: i32, row: i64) -> i64
fn irx_rb_api_append_temporal_value(box: ArrowBuilderHandle, col: i32, kind: i32, value: i64) -> private :: none
fn irx_rb_api_get_temporal_value(box: ArrowBatchHandle, col: i32, row: i64, kind: i32) -> private :: i64
fn irx_rb_api_append_utf8(box: ArrowBuilderHandle, col: i32, value: str) -> none
fn irx_rb_api_get_utf8(box: ArrowBatchHandle, col: i32, row: i64) -> str
fn irx_rb_api_append_null(box: ArrowBuilderHandle, col: i32) -> none
fn irx_rb_api_reader_file(box: ArrowReaderHandle, path: str) -> none
fn irx_rb_api_reader_stream(box: ArrowReaderHandle, path: str) -> none
fn irx_rb_api_reader_tcp(box: ArrowReaderHandle, host: str, port: i32, timeout: i32) -> none
fn irx_rb_api_writer_file(box: ArrowWriterHandle, path: str) -> none
fn irx_rb_api_writer_stream(box: ArrowWriterHandle, path: str) -> none
fn irx_rb_api_writer_tcp(box: ArrowWriterHandle, host: str, port: i32, timeout: i32) -> none
fn irx_rb_api_writer_write(box: ArrowWriterHandle, batch: ArrowBatchHandle) -> none
fn irx_rb_api_reader_next(box: ArrowReaderHandle) -> i32
fn irx_rb_api_reader_batch(box: ArrowReaderHandle, out: ArrowBatchHandle) -> none
fn irx_rb_api_reader_schema(box: ArrowReaderHandle, out: ArrowSchemaHandle) -> none
fn irx_rb_api_batch_export_stream(box: ArrowBatchHandle, address: i64) -> i32
fn irx_rb_api_batch_export(box: ArrowBatchHandle, array: i64, schema: i64) -> i32
fn irx_rb_api_batch_import(box: ArrowBatchHandle, array: i64, schema: i64) -> none
fn irx_rb_api_reader_import(box: ArrowReaderHandle, address: i64) -> none

fn irx_rb_api_reader_csv(box: ArrowReaderHandle, path: str, delimiter: str, header: i32, block_size: i32) -> none
fn irx_rb_api_reader_csv_as(box: ArrowReaderHandle, path: str, schema: ArrowSchemaHandle, delimiter: str, header: i32, block_size: i32) -> none
fn irx_rb_api_writer_csv(box: ArrowWriterHandle, path: str, delimiter: str, header: i32) -> none
