```
title: Arrow Parquet native functions
```

fn irx_rb_api_parquet_frame(box: ArrowParquetHandle) -> dataframe[...]
fn irx_rb_api_parquet_write_frame(box: ArrowParquetHandle, frame: dataframe[...]) -> none
fn read_parquet(path: str) -> dataframe[...]
fn write_parquet(frame: dataframe[...], path: str) -> none

fn irx_rb_api_parquet_new() -> ArrowParquetHandle
fn irx_rb_api_parquet_destroy(box: ArrowParquetHandle) -> none
fn irx_rb_api_parquet_close(box: ArrowParquetHandle) -> none
fn irx_rb_api_parquet_next(box: ArrowParquetHandle) -> i32
fn irx_rb_api_parquet_batch(box: ArrowParquetHandle, out: ArrowBatchHandle) -> none
fn irx_rb_api_parquet_schema(box: ArrowParquetHandle, out: ArrowSchemaHandle) -> none
fn irx_rb_api_parquet_write(box: ArrowParquetHandle, batch: ArrowBatchHandle) -> none
fn irx_rb_api_parquet_open_read(box: ArrowParquetHandle, path: str, batch_size: i64) -> none
fn irx_rb_api_parquet_open_read_as(box: ArrowParquetHandle, path: str, schema: ArrowSchemaHandle, batch_size: i64) -> none
fn irx_rb_api_parquet_open_write(box: ArrowParquetHandle, path: str, schema: ArrowSchemaHandle, compression: str, row_group_size: i64) -> none
fn irx_rb_api_options_new() -> ArrowOptionsHandle
fn irx_rb_api_options_destroy(box: ArrowOptionsHandle) -> none
fn irx_rb_api_options_int(box: ArrowOptionsHandle, name: str, value: i64) -> none
fn irx_rb_api_options_text(box: ArrowOptionsHandle, name: str, value: str) -> none
fn irx_rb_api_parquet_read_options(box: ArrowParquetHandle, path: str, options: ArrowOptionsHandle) -> none
fn irx_rb_api_parquet_write_options(box: ArrowParquetHandle, path: str, schema: ArrowSchemaHandle, options: ArrowOptionsHandle) -> none

fn where(column: str, operation: str) -> ParquetFilter
fn irx_rb_api_options_filters(box: ArrowOptionsHandle, filters: ArrowOptionsHandle) -> none
fn irx_rb_api_filter_i64(out: ArrowOptionsHandle, source: ArrowOptionsHandle, column: str, operation: str, value: i64) -> none
fn irx_rb_api_filter_f64(out: ArrowOptionsHandle, source: ArrowOptionsHandle, column: str, operation: str, value: f64) -> none
fn irx_rb_api_filter_bool(out: ArrowOptionsHandle, source: ArrowOptionsHandle, column: str, operation: str, value: i32) -> none
fn irx_rb_api_filter_text(out: ArrowOptionsHandle, source: ArrowOptionsHandle, column: str, operation: str, value: str) -> none
fn irx_rb_api_filter_null(out: ArrowOptionsHandle, source: ArrowOptionsHandle, column: str, operation: str) -> none
