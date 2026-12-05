```
title: User-defined collections with private scalar storage
```

import copy from stdlib.memory


@<T>
class MySeries:
  ```
  title: An instance-sized column of independently owned values
  ```
  values: private :: list[T]

  fn __init__(self, values: &list[T]) -> none:
    ```
    title: Copy the caller's scalar values into the column
    ```
    self.values = copy(values)

  fn size(self) -> i64:
    ```
    title: Return the current number of values
    ```
    return len(self.values)

  fn get(self, index: i64) -> T:
    ```
    title: Read one element with checked bounds
    ```
    return self.values[index]

  fn replace(self, values: &list[T]) -> none:
    ```
    title: Publish an independent copy for all aliases of this series
    ```
    self.values = copy(values)


@<T, ROWS: Value[i32], COLS: Value[i32]>
class MyTensor:
  ```
  title: Fixed-rank row-major tensor
  ```
  data: private :: list[T]
  rows: const :: i32 = ROWS
  cols: const :: i32 = COLS

  fn __init__(self, values: &list[T]) -> none:
    ```
    title: Validate the rectangular shape before copying any data
    ```
    if ROWS < 0 or COLS < 0:
      raise ValueError("negative tensor extent")
    if len(values) != cast(ROWS, i64) * cast(COLS, i64):
      raise ValueError("tensor shape does not match the input length")
    self.data = copy(values)

  fn size(self) -> i64:
    ```
    title: Count the elements in this tensor
    ```
    return len(self.data)

  fn get(self, index: i64) -> T:
    ```
    title: Read a checked flat offset
    ```
    return self.data[index]

  fn at(self, row: i64, col: i64) -> T:
    ```
    title: Read a coordinate after checking each axis
    ```
    if row < 0 or row >= ROWS or col < 0 or col >= COLS:
      raise IndexError("tensor coordinate out of bounds")
    return self.data[row * cast(COLS, i64) + col]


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
  data: private :: list[T]
  shape: const :: sequence[i64] = DIMS

  fn __init__(self, values: &list[T]) -> none:
    ```
    title: Check the extent product before copying the input
    ```
    if len(values) != shape_size(DIMS):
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

  fn get(self, index: i64) -> T:
    ```
    title: Read one checked flat offset
    ```
    return self.data[index]
