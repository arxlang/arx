```
title: Integer range workflows
summary: Cover lazy values, independent cursors, and explicit bounded copies.
```

fn test_range_returns_zero_based_values() -> none:
  ```
  title: test_range_returns_zero_based_values
  summary: Verifies that range(start, stop) returns zero-based values.
  ```
  values: range = range(0, 4)
  first: i32 = values[0]
  second: i32 = values[1]
  third: i32 = values[2]
  fourth: i32 = values[3]
  assert first == 0, "range(0, 4)[0] should be 0"
  assert second == 1, "range(0, 4)[1] should be 1"
  assert third == 2, "range(0, 4)[2] should be 2"
  assert fourth == 3, "range(0, 4)[3] should be 3"

fn test_range_supports_inline_indexing() -> none:
  ```
  title: test_range_supports_inline_indexing
  summary: Verifies that range results can be indexed inline.
  ```
  value: i32 = range(0, 3)[2]
  assert value == 2, "range(0, 3)[2] should be 2"

fn test_range_supports_custom_step() -> none:
  ```
  title: test_range_supports_custom_step
  summary: Verifies that range(start, stop, step) honors custom steps.
  ```
  values: range = range(2, 8, 2)
  first: i32 = values[0]
  second: i32 = values[1]
  third: i32 = values[2]
  assert first == 2, "range(2, 8, 2)[0] should be 2"
  assert second == 4, "range(2, 8, 2)[1] should be 4"
  assert third == 6, "range(2, 8, 2)[2] should be 6"

fn test_range_supports_descending_step() -> none:
  ```
  title: test_range_supports_descending_step
  summary: Verifies that range(start, stop, step) supports negative steps.
  ```
  values: range = range(5, 0, 0 - 1)
  first: i32 = values[0]
  second: i32 = values[1]
  third: i32 = values[2]
  fourth: i32 = values[3]
  fifth: i32 = values[4]
  assert first == 5, "range(5, 0, -1)[0] should be 5"
  assert second == 4, "range(5, 0, -1)[1] should be 4"
  assert third == 3, "range(5, 0, -1)[2] should be 3"
  assert fourth == 2, "range(5, 0, -1)[3] should be 2"
  assert fifth == 1, "range(5, 0, -1)[4] should be 1"

fn test_range_empty_intervals() -> none:
  ```
  title: test_range_empty_intervals
  summary: Equal endpoints and wrong-direction steps produce empty ranges.
  ```
  count: i32 = 0
  for value in range(7, 7):
    count = count + 1
  for value in range(7, 7, 0 - 1):
    count = count + 1
  for value in range(3, 0):
    count = count + 1
  for value in range(0, 3, 0 - 1):
    count = count + 1
  assert count == 0

class RangeOwner:
  ```
  title: Observe body-local cleanup on cursor transfers.
  ```
  released: static :: i32 = 0
  argument_order: static :: i32 = 0
  calls: static :: i32 = 0

  fn __del__(self) -> none:
    RangeOwner.released = RangeOwner.released + 1

fn record_argument(value: i32) -> i32:
  ```
  title: Observe range evaluation order without changing the returned endpoint.
  ```
  RangeOwner.argument_order = RangeOwner.argument_order * 10 + value
  return value

fn first_range_value(values: range) -> i32:
  ```
  title: Borrow a range value and leave its cursor through a return.
  ```
  for item in values:
    owner: RangeOwner = RangeOwner()
    return item
  return -1

fn make_range() -> range:
  ```
  title: Return a range without allocating collection storage.
  ```
  RangeOwner.calls = RangeOwner.calls + 1
  return range(4)

@<T: i64 | u8>
fn first_typed_range(values: range[@{T}], fallback: @{T}) -> @{T}:
  ```
  title: Infer a template argument from a typed range
  ```
  if len(values) == 0:
    return fallback
  return values[0]

fn test_range_integer_element_types() -> none:
  ```
  title: Infer or select range elements independently of the step type
  ```
  values: list[i64] = [10, 20]
  indices: range[i64] = range(len(values))
  total: i64 = 0
  for index in indices:
    assert isinstance(index, i64)
    total += values[index]
  assert total == 30
  assert first_typed_range(indices, 10) == 0
  assert first_typed_range(range<u8>(0), 10) == 10
  copy: list[i64] = list(indices)
  assert len(copy) == 2 and copy[1] == 1
  assert isinstance(range<i64>(3)[2], i64)
  assert isinstance(range<i32>(len(values))[1], i32)

  start: i32 = -1
  stop: u32 = 5
  mixed: range[i64] = range(start, stop)
  assert mixed[0] == -1
  assert mixed[5] == 4
  small: u8 = 2
  inferred: range[u8] = range(0, small)
  assert inferred[1] == 1
  octets: range[u8] = range<u8>(256)
  assert octets[255] == 255
  assert len(bytes(octets)) == 256
  assert len(range<u8>(400, 200)) == 0
  assert range<i8>(127, 300, 200)[0] == 127

  limit: i64 = 257
  try:
    range<u8>(limit)
    assert false, "a yielded value would overflow u8"
  except OverflowError:
    assert true
  try:
    range<u8>(0, 0, 0)
    assert false, "an empty range still requires a nonzero step"
  except AssertionError:
    assert true

fn test_range_full_width_boundaries() -> none:
  ```
  title: Iterate and index ranges even when their length exceeds i64
  ```
  high: u64 = 18446744073709551615
  previous: u64 = high - 1
  down: range[u64] = range(high, previous, -1)
  for item in down:
    assert isinstance(item, u64)
    assert item == high
  assert len(down) == 1

  entire: range[u64] = range<u64>(high, -1, -1)
  assert entire[0] == high
  assert entire[high] == 0
  for item in entire:
    assert item == high
    break
  try:
    len(entire)
    assert false, "the full u64 domain exceeds i64 length"
  except OverflowError:
    assert true
  try:
    list(entire, max_items=10)
    assert false, "max_items must reject a full-width range before allocation"
  except ValueError:
    assert true
  try:
    list(entire)
    assert false, "materialized length must fit in i64"
  except OverflowError:
    assert true
  try:
    entire[-1]
    assert false, "negative indexing fails even for a full-width range"
  except IndexError:
    assert true

  low: i64 = -9223372036854775807 - 1
  middle: u64 = 9223372036854775808
  signed: range[i64] = range<i64>(low, middle)
  assert signed[high] == 9223372036854775807
  assert signed[middle] == 0
  wide_step: range[i64] = range<i64>(low, high, high)
  assert len(wide_step) == 2
  assert wide_step[1] == 9223372036854775807
  three: range[i64] = range<i64>(low, high - 3, 9223372036854775807)
  assert len(three) == 3
  assert three[2] == 9223372036854775806
  assert len(range<u64>(0, high, high)) == 1

fn test_lazy_range_workflows() -> none:
  ```
  title: Use independent positions, checked access, and explicit materialization.
  ```
  minimum: i32 = 0 - 2147483647 - 1
  full: range = range(minimum, 2147483647)
  assert len(full) == 4294967295
  assert full[0] == minimum
  assert full[4294967294] == 2147483646
  assert len(range(stop=0)) == 0
  assert len(range(stop=-5)) == 0
  assert len(range(4, stop=8, step=2)) == 2
  RangeOwner.argument_order = 0
  named: auto = range(stop=record_argument(6), step=record_argument(2), start=record_argument(0))
  assert RangeOwner.argument_order == 620
  assert len(named) == 3
  assert named[2] == 4

  total: i32 = 0
  for outer in range(3):
    for inner in range(3):
      total = total + outer + inner
  assert total == 18
  values: range = make_range()
  assert RangeOwner.calls == 1
  saved: range = values
  total = 0
  for item in values:
    values = range(100)
    total = total + item
  assert total == 6
  assert len(values) == 100
  assert len(saved) == 4
  total = 0
  for item in make_range():
    total = total + item
  assert total == 6
  assert RangeOwner.calls == 2
  assert first_range_value(saved) == 0
  assert first_range_value(saved) == 0
  assert RangeOwner.released == 2

  for item in full:
    owner: RangeOwner = RangeOwner()
    if item == minimum:
      continue
    break
  assert RangeOwner.released == 4
  try:
    for item in full:
      owner: RangeOwner = RangeOwner()
      raise ValueError("body")
  except ValueError as error:
    assert error.message == "body"
  assert RangeOwner.released == 5
  count: i32 = 0
  for item in range(3):
    try:
      continue
    finally:
      count = count + 1
  assert count == 3

  copied: list[i32] = list(saved, max_items=4)
  copied.append(9)
  assert len(copied) == 5
  assert copied[3] == 3
  assert len(saved) == 4
  try:
    copied = list(range(5), max_items=2)
    assert false, "a bounded copy must not publish a truncated prefix"
  except ValueError:
    assert copied[4] == 9
  assert len(list(range(0), max_items=0)) == 0
  assert len(bytes(range(256))) == 256
  try:
    saved[-1]
    assert false, "negative range indices are unsupported"
  except IndexError:
    assert true
  try:
    saved[4]
    assert false, "index at length must fail"
  except IndexError:
    assert true
  try:
    range(0)[0]
    assert false, "empty range access must fail"
  except IndexError:
    assert true
