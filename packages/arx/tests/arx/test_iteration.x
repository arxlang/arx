```
title: Class iteration protocol
summary: Exercise cursor acquisition, advancement, and cleanup.
```

class Counter:
  ```
  title: Stateful integer iterator
  ```
  position: i32 = 0
  stop: i32 = 3
  released: static :: i32 = 0

  fn __iter__(self) -> Counter:
    return self

  fn __next__(self) -> i32:
    if self.position == self.stop:
      raise StopIteration()
    value: i32 = self.position
    self.position = self.position + 1
    return value

  fn __del__(self) -> none:
    Counter.released = Counter.released + 1

class Counters:
  ```
  title: Iterable that creates a new cursor each time
  ```
  acquisitions: static :: i32 = 0

  fn __iter__(self) -> Counter:
    Counters.acquisitions = Counters.acquisitions + 1
    return Counter()

fn test_class_iteration() -> none:
  ```
  title: Acquire once and distinguish break from exhaustion
  ```
  before: i32 = Counter.released
  acquired: i32 = Counters.acquisitions
  values: Counters = Counters()
  total: i32 = 0
  for value in values:
    if value == 0:
      continue
    total = total + value
  for value in values:
    assert value == 0
    break
  assert total == 3
  assert Counters.acquisitions == acquired + 2
  assert Counter.released == before + 2

fn test_explicit_iteration() -> none:
  ```
  title: Use iter and next on the same cursor and catch exhaustion
  ```
  cursor: Counter = iter(Counters())
  assert next(cursor) == 0
  for value in cursor:
    assert value == 1
    break
  assert next(cursor) == 2
  try:
    next(cursor)
    assert false
  except StopIteration:
    assert true

fn test_class_materialization() -> none:
  ```
  title: Materialize a class iterable with an explicit bound
  ```
  values: list[i32] = list(Counters(), max_items=3)
  assert len(values) == 3
  assert values[2] == 2

@<I: iterable[i32]>
fn total_items(values: @{I}) -> i32:
  ```
  title: Sum values from any concrete iterable of i32
  ```
  total: i32 = 0
  for item in values:
    total = total + item
  return total

@<I: iterator[i32]>
fn take_item(cursor: @{I}) -> i32:
  ```
  title: Advance a concrete iterator of i32
  ```
  return next(cursor)

fn test_iterable_constraints() -> none:
  ```
  title: Specialize the same consumer for builtins and custom classes
  ```
  assert total_items(Counters()) == 3
  assert total_items(range(4)) == 6
  assert take_item(Counter()) == 0

class EndOfCounter(StopIteration):
  ```
  title: A nominal subtype also signals exhaustion
  ```

class NullableCounter:
  ```
  title: Yield a null value followed by an integer
  ```
  position: i32 = 0

  fn __iter__(self) -> NullableCounter:
    return self

  fn __next__(self) -> nullable[i32]:
    self.position = self.position + 1
    if self.position == 1:
      return none
    if self.position == 2:
      return cast(self.position, nullable[i32])
    raise EndOfCounter()

fn test_null_is_an_item() -> none:
  ```
  title: A nullable item is distinct from exhaustion
  ```
  count: i32 = 0
  for value in NullableCounter():
    if count == 0:
      assert is_null(value)
    else:
      assert not is_null(value)
    count = count + 1
  assert count == 2

class OwnedItem:
  ```
  title: Reference-counted yielded value
  ```
  released: static :: i32 = 0

  fn __del__(self) -> none:
    OwnedItem.released = OwnedItem.released + 1

class FailingCounter:
  ```
  title: Yield an owned item and then fail with a different exception
  ```
  ready: bool = true
  released: static :: i32 = 0

  fn __iter__(self) -> FailingCounter:
    return self

  fn __next__(self) -> OwnedItem:
    if self.ready:
      self.ready = false
      return OwnedItem()
    raise ValueError("step failed")

  fn __del__(self) -> none:
    FailingCounter.released = FailingCounter.released + 1

fn test_iterator_failure_releases_values() -> none:
  ```
  title: Dispose the yielded reference and cursor on failed advancement
  ```
  items: i32 = OwnedItem.released
  cursors: i32 = FailingCounter.released
  try:
    for item in FailingCounter():
      continue
    assert false
  except ValueError as error:
    assert error.message == "step failed"
  assert OwnedItem.released == items + 1
  assert FailingCounter.released == cursors + 1

fn first_item() -> OwnedItem:
  ```
  title: Transfer an owned item to the caller while releasing the cursor
  ```
  for item in FailingCounter():
    return item
  return OwnedItem()

fn test_iterator_return_transfers_ownership() -> none:
  ```
  title: Return the item with the cursor already released
  ```
  items: i32 = OwnedItem.released
  cursors: i32 = FailingCounter.released
  item: OwnedItem = first_item()
  assert OwnedItem.released == items
  assert FailingCounter.released == cursors + 1

fn test_body_stop_iteration_propagates() -> none:
  ```
  title: Only advancement consumes StopIteration
  ```
  before: i32 = Counter.released
  try:
    for item in Counters():
      raise StopIteration("from the loop body")
    assert false
  except StopIteration as error:
    assert error.message == "from the loop body"
  assert Counter.released == before + 1

class ShiftedCounter(Counter):
  ```
  title: Override advancement while inheriting cursor acquisition
  ```

  fn __next__(self) -> i32:
    if self.position == self.stop:
      raise StopIteration()
    value: i32 = self.position + 10
    self.position = self.position + 1
    return value

fn take_base_item(cursor: Counter) -> i32:
  ```
  title: Advance a cursor through a base-typed reference
  ```
  for item in cursor:
    return item
  return 0

fn test_virtual_next() -> none:
  ```
  title: Dispatch the loop hook to the concrete cursor override
  ```
  assert take_base_item(ShiftedCounter()) == 10
