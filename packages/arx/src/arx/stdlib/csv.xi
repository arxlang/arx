```
title: Arrow CSV native functions
```

fn irx_rb_api_csv_frame(box: ArrowCsvHandle) -> dataframe[...]
fn irx_rb_api_csv_write_frame(box: ArrowCsvHandle, frame: dataframe[...]) -> none
fn read_csv(path: str) -> dataframe[...]
fn write_csv(frame: dataframe[...], path: str) -> none

fn irx_rb_api_csv_new() -> ArrowCsvHandle
fn irx_rb_api_csv_destroy(box: ArrowCsvHandle) -> none
fn irx_rb_api_csv_close(box: ArrowCsvHandle) -> none
fn irx_rb_api_csv_next(box: ArrowCsvHandle) -> i32
fn irx_rb_api_csv_batch(box: ArrowCsvHandle, out: ArrowBatchHandle) -> none
fn irx_rb_api_csv_schema(box: ArrowCsvHandle, out: ArrowSchemaHandle) -> none
fn irx_rb_api_csv_write(box: ArrowCsvHandle, batch: ArrowBatchHandle) -> none
fn irx_rb_api_csv_open_read(box: ArrowCsvHandle, path: str, delimiter: str, header: i32, block_size: i32) -> none
fn irx_rb_api_csv_open_read_as(box: ArrowCsvHandle, path: str, schema: ArrowSchemaHandle, delimiter: str, header: i32, block_size: i32) -> none
fn irx_rb_api_csv_open_write(box: ArrowCsvHandle, path: str, schema: ArrowSchemaHandle, delimiter: str, header: i32) -> none
