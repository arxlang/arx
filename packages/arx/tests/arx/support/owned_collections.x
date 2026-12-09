```
title: User-defined collections with private scalar storage
```

import copy from stdlib.memory


@<T>
class MySeries:
  ```
  title: An instance-sized column of independently owned values
  ```
  values: private :: list[@{T}]
  limit: private :: i64 = -1

  fn __init__(self, values: &list[@{T}]) -> none:
    ```
    title: Copy the caller's scalar values into the column
    ```
    self.values = copy(values)

  fn size(self) -> i64:
    ```
    title: Return the current number of values
    ```
    return len(self.values)

  fn get(self, index: i64) -> @{T}:
    ```
    title: Read one element with checked bounds
    ```
    return self.values[index]

  fn replace(self, values: &list[@{T}]) -> none:
    ```
    title: Publish an independent copy for all aliases of this series
    ```
    self.values = copy(values)

  fn snapshot(self) -> MySeries[@{T}]:
    ```
    title: Copy the values and preserve the capacity policy
    ```
    empty: list[@{T}] = []
    result: MySeries[@{T}] = MySeries(&empty)
    result.values = copy(self.values)
    result.limit = self.limit
    return result

  fn set_limit(self, limit: i64) -> none:
    ```
    title: Set the maximum row count for future appends
    ```
    self.limit = limit

  fn appended(self, value: @{T}) -> MySeries[@{T}]:
    ```
    title: Prepare an independent column including one more value
    ```
    if self.limit >= 0 and self.size() >= self.limit:
      raise ValueError("column capacity exceeded")
    values: list[@{T}] = copy(self.values)
    values.append(value)
    empty: list[@{T}] = []
    result: MySeries[@{T}] = MySeries(&empty)
    result.values = values
    result.limit = self.limit
    return result

  fn __slice__(
    self, start: i64 = 0, stop: i64 = self.size(), step: i64 = 1
  ) -> MySeries[@{T}]:
    ```
    title: Copy a contiguous slice of the owned values
    parameters:
      start: Inclusive row offset, relative to the end when negative.
      stop: Exclusive row offset, defaulting to the current length.
      step: Distance between rows. This implementation accepts one.
    returns: Independent snapshot with the original element types.
    ```
    if step != 1:
      raise ValueError("column slice requires unit stride")
    size: i64 = self.size()
    begin: i64 = start
    end: i64 = stop
    if begin < 0:
      begin = begin + size
    if end < 0:
      end = end + size
    if begin < 0:
      begin = 0
    if end > size:
      end = size
    values: list[@{T}] = []
    while begin < end:
      values.append(self.values[begin])
      begin = begin + 1
    empty: list[@{T}] = []
    result: MySeries[@{T}] = MySeries(&empty)
    result.values = values
    result.limit = self.limit
    return result


@<T, ROWS: Value[i32], COLS: Value[i32]>
class MyTensor:
  ```
  title: Fixed-rank row-major tensor
  ```
  data: private :: list[@{T}]
  rows: const :: i32 = @{ROWS}
  cols: const :: i32 = @{COLS}

  fn __init__(self, values: &list[@{T}]) -> none:
    ```
    title: Validate the rectangular shape before copying any data
    ```
    if @{ROWS} < 0 or @{COLS} < 0:
      raise ValueError("negative tensor extent")
    if len(values) != cast(@{ROWS}, i64) * cast(@{COLS}, i64):
      raise ValueError("tensor shape does not match the input length")
    self.data = copy(values)

  fn size(self) -> i64:
    ```
    title: Count the elements in this tensor
    ```
    return len(self.data)

  fn get(self, index: i64) -> @{T}:
    ```
    title: Read a checked flat offset
    ```
    return self.data[index]

  fn at(self, row: i64, col: i64) -> @{T}:
    ```
    title: Read a coordinate after checking each axis
    ```
    if row < 0 or row >= @{ROWS} or col < 0 or col >= @{COLS}:
      raise IndexError("tensor coordinate out of bounds")
    return self.data[row * cast(@{COLS}, i64) + col]


fn shape_size(shape: sequence[i64]) -> i64:
  ```
  title: Compute the signed 64-bit size of a nonnegative shape
  ```
  empty: bool = false
  axis: i64 = 0
  while axis < len(shape):
    extent: i64 = shape[axis]
    if extent < 0:
      raise ValueError("negative tensor extent")
    if extent == 0:
      empty = true
    axis = axis + 1
  if empty:
    return 0
  size: i64 = 1
  axis = 0
  while axis < len(shape):
    size = size * shape[axis]
    axis = axis + 1
  return size


@<T, *DIMS: Value[i64]>
class Volume:
  ```
  title: Owned flat storage with an immutable arbitrary-rank shape
  ```
  data: private :: list[@{T}]
  shape: const :: sequence[i64] = @{DIMS}

  fn __init__(self, values: &list[@{T}]) -> none:
    ```
    title: Check the extent product before copying the input
    ```
    if len(values) != shape_size(@{DIMS}):
      raise ValueError("tensor shape does not match the input length")
    self.data = copy(values)

  fn rank(self) -> i64:
    ```
    title: Count the axes, including a possible rank of zero
    ```
    return len(self.shape)

  fn extent(self, axis: i64) -> i64:
    ```
    title: Read one axis with checked bounds
    ```
    return self.shape[axis]

  fn size(self) -> i64:
    ```
    title: Count the stored scalar elements
    ```
    return len(self.data)

  fn get(self, index: i64) -> @{T}:
    ```
    title: Read one checked flat offset
    ```
    return self.data[index]
