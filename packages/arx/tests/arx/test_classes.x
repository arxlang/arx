```
title: Repository class tests
summary: Cover inheritance, instance methods, field access, and statics.
```

import (copy as duplicate) from stdlib.memory
import tests.arx.support.specializations as layouts
import (Derived as Renamed, DerivedI32) from tests.arx.support.specializations

class BaseCounter:
  ```
  title: BaseCounter
  summary: Stores one inherited counter value.
  ```
  value: public var :: int32 = 41

class Counter(BaseCounter):
  ```
  title: Counter
  summary: Extends BaseCounter with private state and helper methods.
  ```
  version: public static const :: int32 = 3

  internal: private var :: int32 = 5

  fn internal_total(self) -> protected :: int32:
    ```
    title: internal_total
    summary: Combines inherited and private counter state.
    ```
    return self.internal + self.value

  fn get(self) -> public :: int32:
    ```
    title: get
    summary: Returns the inherited public counter value.
    ```
    return self.value

  fn read_internal(self) -> public :: int32:
    ```
    title: read_internal
    summary: Exposes the protected total through one public method.
    ```
    return self.internal_total()

class CounterFactory:
  ```
  title: CounterFactory
  summary: Builds counters and exposes static class metadata.
  ```
  fn make() -> public static :: Counter:
    ```
    title: make
    summary: Builds one default Counter instance.
    ```
    return Counter()

  fn version_value() -> public static :: int32:
    ```
    title: version_value
    summary: Returns the static counter version.
    ```
    return Counter.version

fn take_counter(counter: Counter) -> int32:
  ```
  title: take_counter
  summary: Combines instance method and field access on one counter.
  ```
  return counter.get() + counter.value + counter.read_internal()

class FieldAccumulator:
  ```
  title: Observe compound field evaluation and the final value at release
  ```
  value: i8 = 5
  selections: static var :: i32 = 0
  released_value: static var :: i8 = 0

  fn select(self) -> FieldAccumulator:
    FieldAccumulator.selections = FieldAccumulator.selections + 1
    return self

  fn change(self) -> i8:
    self.value = 9
    return 2

  fn __del__(self) -> none:
    FieldAccumulator.released_value = self.value

class FieldAccumulatorOwner:
  ```
  title: Replace the receiver while a numeric update is in progress
  ```
  current: FieldAccumulator

  fn __init__(self) -> none:
    self.current = FieldAccumulator()

  fn replace(self) -> i8:
    self.current = FieldAccumulator()
    return 2

fn test_compound_instance_field() -> none:
  ```
  title: Evaluate the receiver once and store only after checked addition
  ```
  accumulator: FieldAccumulator = FieldAccumulator()
  FieldAccumulator.selections = 0
  accumulator.select().value += accumulator.change()
  assert FieldAccumulator.selections == 1
  assert accumulator.value == 7
  accumulator.value = 127
  try:
    accumulator.value += 1
    assert false
  except OverflowError:
    assert accumulator.value == 127

  owner: FieldAccumulatorOwner = FieldAccumulatorOwner()
  FieldAccumulator.released_value = 0
  owner.current.value += owner.replace()
  assert owner.current.value == 5
  assert FieldAccumulator.released_value == 7

fn test_class_instance_methods_and_fields() -> none:
  ```
  title: test_class_instance_methods_and_fields
  summary: Verifies construction, instance fields, and instance methods.
  ```
  direct: Counter = Counter()
  assert direct.get() == 41
  assert direct.value == 41
  assert direct.read_internal() == 46

fn test_class_static_members_and_construction() -> none:
  ```
  title: test_class_static_members_and_construction
  summary: Verifies static factory and static field access.
  ```
  built: Counter = CounterFactory.make()
  assert Counter.version == 3
  assert CounterFactory.version_value() == 3
  assert take_counter(built) == 128

class CopyCounter:
  ```
  title: Counter with a class-defined copy operation
  ```
  value: i32 = 5

  fn __copy__(self) -> CopyCounter:
    ```
    title: Duplicate the current counter value
    ```
    result: CopyCounter = CopyCounter()
    result.value = self.value
    return result

class ScaledCopyCounter(CopyCounter):
  ```
  title: Customize copies to include a scale factor
  ```
  scale: i32 = 2

  fn __copy__(self) -> ScaledCopyCounter:
    ```
    title: Apply the scale factor to the copied value
    ```
    result: ScaledCopyCounter = ScaledCopyCounter()
    result.value = self.value * self.scale
    result.scale = self.scale
    return result

fn copy_counter(value: CopyCounter) -> CopyCounter:
  ```
  title: Copy through a base-typed parameter and return the result
  ```
  return duplicate(value)

fn test_class_copy() -> none:
  ```
  title: Exercise independent results and covariant virtual overrides
  ```
  source: CopyCounter = CopyCounter()
  result: auto = duplicate(source)
  result.value = 8
  assert source.value == 5

  derived: ScaledCopyCounter = ScaledCopyCounter()
  derived.scale = 3
  exact: ScaledCopyCounter = duplicate(derived)
  assert exact.scale == 3
  assert exact.value == 15
  virtual: CopyCounter = copy_counter(derived)
  assert virtual.value == 15
  assert derived.value == 5


@<value_type>
class Cell(BaseCounter):
  ```
  title: Store an item with the type supplied by the caller
  ```
  item: @{value_type}

  fn __init__(self, item: @{value_type}) -> none:
    self.item = item

  fn read(self) -> @{value_type}:
    stored: @{value_type} = self.item
    return stored

@<value_type>
class Reading(BaseCounter):
  measurement: @{value_type}

  fn measure(self) -> @{value_type}:
    return self.measurement

@<T>
class CountedCell(Reading<@{T}>):
  ```
  title: Count reads while retaining the typed base storage
  ```
  reads: i32

@<T>
class WideCell(CountedCell<@{T}>):
  ```
  title: Forward the type parameter to inherited members
  ```

@<COUNT>
class Meter(BaseCounter):
  ```
  title: Store a typed count alongside an ordinary inherited field
  ```
  ticks: @{COUNT}


@<key, value>
class Entry:
  key: @{key}
  value: @{value}

fn test_annotation_contracts() -> none:
  ```
  title: Check independent class layouts and positional slots
  ```
  small: auto = Cell<i32>(3)
  wide: Cell[i64] = Cell(4294967296)
  missing: nullable[i64] = none
  optional: Cell[i64 | none] = Cell(missing)
  assert is_null(optional.read())
  pair: Entry[bool, i64] = Entry()
  pair.key = true
  pair.value = wide.read()
  assert small.read() == 3
  assert wide.value == 41
  assert pair.key
  assert pair.value == 4294967296
  inherited: WideCell[i64] = WideCell()
  inherited.measurement = 4294967296
  inherited.reads = 2
  assert inherited.measure() == 4294967296
  assert inherited.value == 41
  assert inherited.reads == 2
  meter: Meter[i64] = Meter<i64>()
  meter.ticks = 4294967296
  assert meter.value == 41
  assert meter.ticks == 4294967296


@<T, N: Value[i64]>
class Window:
  fill: @{T}

  fn __init__(self, fill: @{T}) -> none:
    self.fill = fill

  fn width(self) -> i64:
    return @{N}

  fn forward(self) -> i64:
    other: Window[@{T}, @{N}] = Window(self.fill)
    return other.width()


fn combine(number: i32, strict: bool, extra: i32) -> i32:
  assert strict
  return number + extra


@<[*ARGS], [**KWARGS], R>
class Mapper:
  calls: i32

  fn map(self, *args: @{ARGS}, **kwargs: @{KWARGS}) -> @{R}:
    return combine(*args, **kwargs)


fn test_shape_values() -> none:
  ```
  title: Bind a type, constant, and two ordered static packs.
  ```
  wide: Window[i32, 4] = Window(7)
  small: auto = Window<i32, 2>(8)
  assert wide.width() == 4
  assert small.width() == 2
  assert small.forward() == 2
  op: Mapper[[i32], [strict: bool, extra: i32], i32] = Mapper()
  assert op.map(2, extra=3, strict=true) == 5
  empty: PackCounter[[], []] = PackCounter()
  assert empty.zero() == 0


@<[*ARGS], [**KWARGS]>
class PackCounter:
  count: i32

  fn zero(self, *args: @{ARGS}, **kwargs: @{KWARGS}) -> i32:
    return self.count

fn test_imported_specializations() -> none:
  ```
  title: Check concrete layouts and inherited methods through imports
  ```
  text: auto = Renamed<str>()
  assert text.marker == 7
  fixed: auto = DerivedI32()
  fixed.item = 17
  assert layouts.read_integer(fixed) == 17
  pair: auto = layouts.Rearranged<bool, i64>()
  pair.first = 4294967296
  pair.second = true
  pair.third = pair.first
  assert pair.third == 4294967296
  assert pair.second
  assert pair.width() == 4
  base: auto = layouts.Base<i64>()
  base.item = 4294967296
  assert layouts.read_base(base) == 4294967296
  assert base.echo<i32>(9) == 9
  diamond: auto = layouts.Diamond()
  diamond.item = 19
  assert layouts.read_integer(diamond) == 19
  assert layouts.read_base(fixed) == 17
  assert layouts.contextual<i16>(22) == 22
  nested: auto = layouts.Nested<i32>()
  nested.marker = 6
  assert nested.marker == 6
  signed: auto = layouts.Narrow<-128>()
  assert signed.width() == -128

class SequenceCounter:
  count: var :: i32

  fn take(self) -> i32:
    self.count = self.count + 1
    return self.count

fn test_schema_keyword_order() -> none:
  ```
  title: Forward an imported schema and evaluate reordered keywords once.
  ```
  batch: auto = layouts.Batch<left: i32, right: i32>()
  counter: auto = SequenceCounter()
  assert batch.append(right=counter.take(), left=counter.take()) == 21
  assert batch.calls == 1
  assert counter.count == 2
  assert layouts.score<right: i32, left: i32>(left=3, right=4) == 34

fn area(width: i64, height: i64) -> i64:
  return width * height

@<*DIMS: Value[i64]>
class Rectangle:
  marker: i32

  fn size(self) -> i64:
    return area(*@{DIMS})

@<*EXTENTS: Value[i64]>
class WideRectangle(Rectangle<*@{EXTENTS}>):
  tag: i32

fn test_forward_static_extents() -> none:
  ```
  title: Spread two integer dimensions into a base and a value call.
  ```
  wide: auto = WideRectangle<3000000000, 2>()
  assert wide.size() == 6000000000
