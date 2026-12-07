```
title: Compiled class lifecycle regression
summary: Verifies constructor keywords, aliases, returns, and final destruction.
```

import stdlib.memory as memory
import (weak as Observer, downgrade) from stdlib.memory

import (MySeries, MyTensor, Volume) from tests.arx.support.owned_collections


class Counter:
  ```
  title: Counter
  ```
  value: i32 = 0
  destroyed: public static var :: i32 = 0

  fn __init__(self, value: i32 = 1) -> none:
    ```
    title: __init__
    ```
    self.value = value
    return none

  fn __del__(self) -> none:
    ```
    title: __del__
    ```
    Counter.destroyed = Counter.destroyed + 1
    return none

fn make_counter() -> Counter:
  ```
  title: make_counter
  ```
  return Counter(value=7)

fn use_aliases() -> none:
  ```
  title: use_aliases
  ```
  counter: Counter = make_counter()
  alias: Counter = counter
  counter = counter
  counter = Counter()
  assert alias.value == 7
  assert counter.value == 1
  return none

fn test_class_lifecycle() -> none:
  ```
  title: test_class_lifecycle
  ```
  Counter.destroyed = 0
  use_aliases()
  assert Counter.destroyed == 2

class Tagged:
  ```
  title: Immutable fields shared by several strong handles
  ```
  key: const :: i32 = 17
  enabled: const :: bool = true
  destroyed: static var :: i32 = 0

  fn __del__(self) -> none:
    ```
    title: Count finalized instances
    ```
    Tagged.destroyed = Tagged.destroyed + 1

  fn sum_key(self, key: &i32) -> i32:
    ```
    title: Read the receiver and its borrowed field in one call
    ```
    return self.key + key

  fn twice(self) -> i32:
    ```
    title: Borrow an immutable field through the method receiver
    ```
    return self.sum_key(&self.key)

class Padding:
  ```
  title: Give the second base a non-prefix object layout
  ```
  pad: i64 = 123

class DerivedTagged(Padding, Tagged):
  ```
  title: Locate a borrowed field through a non-prefix base view
  ```

class EmptyTagged:
  ```
  title: Keep an empty class reference for checked field access
  ```
  item: Tagged

fn read_tag(key: &i32, offset: i32) -> i32:
  ```
  title: Pass an immutable field address to a free function
  ```
  return key + offset

fn use_const_field_borrows() -> none:
  ```
  title: Keep receiver storage alive through retargeting and call cleanup
  ```
  first: Tagged = Tagged()
  alias: Tagged = first
  second: Tagged = DerivedTagged()
  key: &i32 = &first.key
  alias = second
  assert key == 17
  assert Tagged.destroyed == 0
  assert first.twice() == 34
  key = &second.key
  first = second
  assert Tagged.destroyed == 1
  assert key == 17
  assert read_tag(&second.key, 1) == 18
  enabled: auto = &second.enabled
  assert enabled

  empty: Tagged = EmptyTagged().item
  count: i32 = 0
  try:
    read_tag(&empty.key, ++count)
    assert false
  except RuntimeError:
    assert count == 0
    assert key == 17

fn test_const_field_borrows() -> none:
  ```
  title: Release each receiver exactly once after the borrows expire
  ```
  Tagged.destroyed = 0
  use_const_field_borrows()
  assert Tagged.destroyed == 2

class FallibleCopy:
  ```
  title: Count copy hook invocations and release temporary instances
  ```
  value: i32 = 0
  invoked: static var :: i32 = 0
  released: static var :: i32 = 0

  fn __init__(self, value: i32) -> none:
    ```
    title: Set the value used to select the failure path
    ```
    self.value = value

  fn __copy__(self) -> FallibleCopy:
    ```
    title: Count receiver evaluation and optionally fail the copy
    ```
    FallibleCopy.invoked = FallibleCopy.invoked + 1
    if self.value == 0:
      raise ValueError("copy hook failed")
    return FallibleCopy(self.value + 2)

  fn __del__(self) -> none:
    ```
    title: Fail when releasing a negative-valued receiver
    ```
    FallibleCopy.released = FallibleCopy.released + 1
    if self.value < 0:
      raise RuntimeError("copy receiver cleanup failed")

fn test_class_copy_cleanup() -> none:
  ```
  title: Roll back copy results and preserve the previous destination
  ```
  FallibleCopy.invoked = 0
  FallibleCopy.released = 0
  destination: FallibleCopy = FallibleCopy(3)
  try:
    destination = memory.copy(FallibleCopy(0))
    assert false
  except ValueError:
    assert destination.value == 3
    assert FallibleCopy.released == 1
  try:
    destination = memory.copy(FallibleCopy(-1))
    assert false
  except RuntimeError:
    assert destination.value == 3
    assert FallibleCopy.released == 3
  assert FallibleCopy.invoked == 2

class WeakChild:
  ```
  title: Store a weak back-reference to the parent
  ```
  parent: Observer[WeakParent]

class WeakParent:
  ```
  title: Own a child while its back-reference can expire
  ```
  child: WeakChild = WeakChild()
  value: i32 = 42
  destroyed: static var :: i32 = 0

  fn __del__(self) -> none:
    ```
    title: Observe expiry before destroying the payload
    ```
    assert is_null(memory.upgrade(self.child.parent))
    WeakParent.destroyed = WeakParent.destroyed + 1

fn pass_observer(parent: Observer[WeakParent]) -> Observer[WeakParent]:
  ```
  title: Retain and return an ordinary weak parameter
  ```
  return parent

fn test_weak_class_handles() -> none:
  ```
  title: Exercise strong promotion and expiration through a weak field
  ```
  WeakParent.destroyed = 0
  empty: Observer[WeakParent]
  assert is_null(memory.upgrade(empty))
  parent: WeakParent = WeakParent()
  child: WeakChild = parent.child
  assert is_null(memory.upgrade(child.parent))
  child.parent = downgrade(parent)
  watcher: auto = pass_observer(child.parent)
  watcher = watcher

  strong: WeakParent | none = memory.upgrade(watcher)
  assert not is_null(strong)
  assert cast(strong, WeakParent).value == 42
  parent = WeakParent()
  assert WeakParent.destroyed == 0
  assert not is_null(memory.upgrade(child.parent))
  strong = none
  assert WeakParent.destroyed == 1
  assert is_null(memory.upgrade(child.parent))

  try:
    cast(memory.upgrade(watcher), WeakParent)
    assert false
  except RuntimeError:
    assert is_null(memory.upgrade(watcher))
  assert is_null(memory.upgrade(downgrade(WeakParent())))

fn test_weak_downgrade_cleanup() -> none:
  ```
  title: Release an unpublished weak token when its temporary receiver raises
  ```
  stable: FallibleCopy = FallibleCopy(4)
  observer: Observer[FallibleCopy] = downgrade(stable)
  try:
    observer = downgrade(FallibleCopy(-1))
    assert false
  except RuntimeError:
    current: FallibleCopy | none = memory.upgrade(observer)
    assert cast(current, FallibleCopy).value == 4


fn test_owned_shapes() -> none:
  ```
  title: Preserve independent storage and row-major indexing across shapes
  ```
  values: list[i32] = [10, 20, 30, 40, 50, 60]
  series: MySeries[i32] = MySeries(&values)
  matrix: MyTensor[i32, 2, 3] = MyTensor(&values)
  transposed_shape: MyTensor[i32, 3, 2] = MyTensor(&values)
  volume: Volume[i32, 1, 2, 3] = Volume(&values)
  values[0] = 99
  assert series.get(0) == 10
  assert matrix.at(1, 0) == 40
  assert transposed_shape.at(1, 0) == 30
  assert volume.rank() == 3
  assert volume.extent(1) == 2
  assert volume.size() == 6
  assert volume.get(5) == 60
  alias: MySeries[i32] = series
  series.replace(&values)
  assert alias.get(0) == 99


fn test_owned_shape_boundaries() -> none:
  ```
  title: Check flat indices, individual coordinates, and shape products
  ```
  empty: list[f32] = []
  series: MySeries[f32] = MySeries(&empty)
  assert series.size() == 0
  try:
    series.get(0)
    assert false
  except IndexError:
    assert series.size() == 0

  zero: MyTensor[f32, 0, 3] = MyTensor(&empty)
  assert zero.rows == 0
  assert zero.cols == 3
  try:
    wrong: MyTensor[f32, 2, 3] = MyTensor(&empty)
    assert false
  except ValueError:
    assert len(empty) == 0

  one: list[i8] = [-3]
  scalar: Volume[i8] = Volume(&one)
  assert scalar.rank() == 0
  assert scalar.get(0) == -3
  try:
    scalar.extent(0)
    assert false
  except IndexError:
    assert scalar.size() == 1

  huge: Volume[f32, 9223372036854775807, 2, 0] = Volume(&empty)
  assert huge.size() == 0
  try:
    overflow: Volume[f32, 9223372036854775807, 2] = Volume(&empty)
    assert false
  except OverflowError:
    assert len(empty) == 0
  try:
    negative: Volume[f32, 0, -1] = Volume(&empty)
    assert false
  except ValueError:
    assert huge.extent(2) == 0

  values: list[i16] = [-1, 2, 3, 4, 5, 6]
  matrix: MyTensor[i16, 2, 3] = MyTensor(&values)
  assert matrix.at(0, 0) == -1
  assert matrix.at(1, 2) == 6
  try:
    matrix.at(0, 3)
    assert false
  except IndexError:
    assert matrix.size() == 6
  try:
    matrix.at(-1, 2)
    assert false
  except IndexError:
    assert matrix.get(0) == -1
  try:
    matrix.get(6)
    assert false
  except IndexError:
    assert matrix.get(5) == 6


class FallibleHandler:
  ```
  title: Count final releases after a checked indirect call fails
  ```
  drops: static var :: i32 = 0

  fn __call__(self) -> i32:
    ```
    title: Raise an exception through an empty known signature
    ```
    raise ValueError("callback failed")

  fn __del__(self) -> none:
    ```
    title: Record the final release
    ```
    FallibleHandler.drops = FallibleHandler.drops + 1


fn call_fallible_handler() -> i32:
  ```
  title: Unwind both list and local owners of the same receiver
  ```
  handler: Callable[[], i32] = FallibleHandler()
  callbacks: list[Callable[[], i32]] = [handler]
  return callbacks[0]()


fn test_callable_unwind() -> none:
  ```
  title: Preserve the raised error and drop the receiver exactly once
  ```
  before: i32 = FallibleHandler.drops
  try:
    call_fallible_handler()
    assert false
  except ValueError as error:
    assert error.message == "callback failed"
  assert FallibleHandler.drops == before + 1
