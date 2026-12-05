```
title: Owned schema-indexed records and frames
```

import MySeries from tests.arx.support.owned_collections

@<[**FIELDS]>
class Record:
  ```
  title: One owned field per schema label
  ```
  **FIELDS

@<**SCHEMA+>
class MyDF:
  ```
  title: A column-oriented frame with an immutable ordered schema
  ```
  columns: private :: Record[MapTypes[SCHEMA, MySeries]]
  rows: private :: i64
  schema: const :: Map[str, Type] = SCHEMA

  fn __init__(self, columns: Record[MapTypes[SCHEMA, MySeries]]) -> none:
    ```
    title: Validate lengths and take an independent snapshot of each input
    ```
    owned: Record[MapTypes[SCHEMA, MySeries]] = Record()
    size: i64 = -1
    for key in SCHEMA:
      if size < 0:
        size = columns[key].size()
      if size != columns[key].size():
        raise ValueError("column lengths differ")
      owned[key] = columns[key].snapshot()
    self.columns = owned
    self.rows = size

  fn nrows(self) -> i64:
    return self.rows

  fn append(self, **row: SCHEMA) -> none:
    ```
    title: Prepare every replacement column before publishing the row
    ```
    prepared: Record[MapTypes[SCHEMA, MySeries]] = Record()
    for key in SCHEMA:
      prepared[key] = self.columns[key].appended(row[key])
    size: i64 = self.rows + 1
    self.columns = prepared
    self.rows = size

  @<**SELECTED>
  fn __columns__(self) -> Record[MapTypes[SELECTED, MySeries]]:
    ```
    title: Copy the selected column into its own record
    ```
    result: Record[MapTypes[SELECTED, MySeries]] = Record()
    for key in SELECTED:
      result[key] = self.columns[key].snapshot()
    return result

  @<**SELECTED>
  fn __project__(self) -> MyDF[**SELECTED]:
    ```
    title: Construct a frame in the requested column order
    ```
    selected: Record[MapTypes[SELECTED, MySeries]] = Record()
    for key in SELECTED:
      selected[key] = self.columns[key]
    return MyDF<**SELECTED>(selected)

  fn __slice__(
    self, start: i64 = 0, stop: i64 = self.rows, step: i64 = 1
  ) -> MyDF[**SCHEMA]:
    ```
    title: Copy the same interval from every column
    parameters:
      start: Inclusive row offset, relative to the end when negative.
      stop: Exclusive row offset, defaulting to the current length.
      step: Distance between rows. This implementation accepts one.
    returns: Independent snapshot with the original element types.
    ```
    selected: Record[MapTypes[SCHEMA, MySeries]] = Record()
    for key in SCHEMA:
      selected[key] = self.columns[key][start:stop:step]
    return MyDF<**SCHEMA>(selected)
