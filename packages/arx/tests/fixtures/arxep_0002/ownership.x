```
title: Experimental owned Any with a closed set of checked projections
summary: Use virtual dispatch for type evidence and ordinary class owners.
```

type SmallInt = i16 | i32


@<T: SmallInt>
fn preserve(value: @{T}) -> @{T}:
  ```
  title: Bind a single member of a finite union
  ```
  return value


@<T>
fn identity(value: @{T}) -> @{T}:
  ```
  title: Permit a whole union as one unrestricted argument
  ```
  return value


class Events:
  ```
  title: Count calls and final releases separately
  ```
  calls: static var :: i32 = 0
  handlers: static var :: i32 = 0
  windows: static var :: i32 = 0
  others: static var :: i32 = 0


@<T, N: Value[i64]>
class Window:
  ```
  title: Keep the width in the specialization only
  ```
  fill: @{T}

  fn __init__(self, fill: @{T}) -> none:
    ```
    title: Store just the mutable payload
    ```
    self.fill = fill

  fn width(self) -> i64:
    ```
    title: Read the static binding without an instance field
    ```
    return @{N}

  fn same(self, peer: Window[@{T}, @{N}]) -> bool:
    ```
    title: Require the same specialization on both sides
    ```
    return self.width() == peer.width()

  fn __del__(self) -> none:
    ```
    title: Count the original object once
    ```
    Events.windows = Events.windows + 1


class Other:
  ```
  title: Match the payload layout without matching the class
  ```
  fill: i32 = 7

  fn __del__(self) -> none:
    ```
    title: Track unrelated owners independently
    ```
    Events.others = Events.others + 1


class Erased:
  ```
  title: Reject projections unless a concrete tag implements them
  ```
  fn as_i32(self) -> i32:
    ```
    title: Require active i32 evidence
    ```
    raise TypeError("expected i32")

  fn window(self) -> Window[i32, 4]:
    ```
    title: Check for the width-four specialization
    ```
    raise TypeError("expected Window[i32, 4]")

  fn small(self) -> Window[i32, 2]:
    ```
    title: Check for the width-two specialization
    ```
    raise TypeError("expected Window[i32, 2]")

  fn is_none(self) -> bool:
    ```
    title: Distinguish a retained no-value result
    ```
    return false


class Number(Erased):
  ```
  title: Use common scalar storage with a separate dispatch tag
  ```
  payload: i64 = 0


class Narrow(Number):
  ```
  title: Retain the narrow member after widening
  ```
  fn __init__(self, value: i32) -> none:
    ```
    title: Widen only for storage
    ```
    self.payload = cast(value, i64)

  fn as_i32(self) -> i32:
    ```
    title: Recover the guaranteed narrow member
    ```
    return cast(self.payload, i32)


class Wide(Number):
  ```
  title: Keep the same bits under a different member tag
  ```
  fn __init__(self, value: i64) -> none:
    ```
    title: Retain the wide payload
    ```
    self.payload = value


fn number(wide: bool) -> Number:
  ```
  title: Choose the active member before erasing it
  ```
  if wide:
    return Wide(7)
  return Narrow(7)


class Conversion:
  ```
  title: Select the operation after substitution
  ```
  fn project(self, item: Erased) -> i32:
    ```
    title: Recover by tag without an implicit conversion
    ```
    return item.as_i32()

  fn project(self, item: i64) -> i32:
    ```
    title: Use ordinary numeric conversion for concrete inputs
    ```
    return cast(item, i32)


@<Source>
fn convert(item: @{Source}) -> i32:
  ```
  title: Exercise both source types in one body
  ```
  operation: Conversion = Conversion()
  return operation.project(item)


class WindowView(Erased):
  ```
  title: Read width through an interface with no visible N
  ```
  fn width(self) -> i64:
    ```
    title: Require a concrete implementation
    ```
    raise TypeError("unbound window")


class Four(WindowView):
  ```
  title: Own a width-four window through the broad interface
  ```
  item: Window[i32, 4]

  fn __init__(self, item: Window[i32, 4]) -> none:
    ```
    title: Keep the original instance alive
    ```
    self.item = item

  fn window(self) -> Window[i32, 4]:
    ```
    title: Return another reference to the same object
    ```
    return self.item

  fn width(self) -> i64:
    ```
    title: Dispatch to the original specialization
    ```
    return self.item.width()


class Two(WindowView):
  ```
  title: Own a width-two window with the same payload layout
  ```
  item: Window[i32, 2]

  fn __init__(self, item: Window[i32, 2]) -> none:
    ```
    title: Keep the narrow instance alive
    ```
    self.item = item

  fn small(self) -> Window[i32, 2]:
    ```
    title: Return the stored width-two window
    ```
    return self.item

  fn width(self) -> i64:
    ```
    title: Dispatch to the narrow specialization
    ```
    return self.item.width()


class Unrelated(Erased):
  ```
  title: Own an unrelated class with identical fields
  ```
  item: Other = Other()


class NoValue(Erased):
  ```
  title: Represent a retained no-value result
  ```
  fn is_none(self) -> bool:
    ```
    title: Report the explicit none case
    ```
    return true


class Factory:
  ```
  title: Produce an owner from a bound callback
  ```
  fn __call__(self) -> Erased:
    ```
    title: Allocate once and transfer through the broad view
    ```
    Events.calls = Events.calls + 1
    value: Window[i32, 4] = Window(7)
    view: WindowView = Four(value)
    assert view.width() == 4
    return view

  fn __del__(self) -> none:
    ```
    title: Observe the handler lifetime independently of its result
    ```
    Events.handlers = Events.handlers + 1


fn create() -> Erased:
  ```
  title: End the receiver scope before recovery
  ```
  handler: Callable[[], Erased] = Factory()
  return handler()


fn recover() -> Window[i32, 4]:
  ```
  title: Mutate through one alias and recover through another
  ```
  raw: Erased = create()
  assert Events.handlers == 1 and Events.windows == 0
  saved: Erased = raw
  alias: Window[i32, 4] = raw.window()
  alias.fill = 31
  try:
    saved.small()
    assert false
  except TypeError:
    assert Events.windows == 0
  return saved.window()


fn observe() -> none:
  ```
  title: Verify identity after both temporary views have gone
  ```
  owned: Window[i32, 4] = recover()
  assert owned.width() == 4 and owned.fill == 31
  assert owned.same(owned)
  assert Events.windows == 0
  narrow: WindowView = Two(Window<i32, 2>(9))
  assert narrow.width() == 2
  assert narrow.small().fill == 9


fn no_result() -> none:
  ```
  title: Count invocation even when no value is returned
  ```
  Events.calls = Events.calls + 1


fn retain_none(callback: Callable[[], none]) -> Erased:
  ```
  title: Publish the none tag only after normal completion
  ```
  callback()
  return NoValue()


fn extent(left: tuple[i32, i32], right: tuple[i32, i32]) -> i32:
  ```
  title: Compare stable tuple evidence before entering the consumer
  ```
  if left[1] != right[0]:
    raise TypeError("different inner dimensions")
  return enter(left[1])


fn enter(size: i32) -> i32:
  ```
  title: Count entries after the equality guard
  ```
  Events.calls = Events.calls + 1
  return size


fn main() -> i32:
  ```
  title: Check recovery failures and final releases
  ```
  observe()
  assert Events.windows == 2
  create()
  assert Events.windows == 3
  try:
    create().small()
    assert false
  except TypeError:
    assert Events.windows == 4
  assert Events.calls == 3 and Events.handlers == 3
  try:
    raw: Erased = Unrelated()
    raw.window()
    assert false
  except TypeError:
    assert Events.others == 1
  keep: Erased = retain_none(no_result)
  assert keep.is_none()
  try:
    keep.window()
    assert false
  except TypeError:
    assert Events.calls == 4
  retain_none(no_result)
  assert Events.calls == 5

  value: SmallInt = preserve<i32>(7)
  assert identity<SmallInt>(value) == 7
  assert convert<i64>(7) == 7
  small: Number = number(false)
  large: Number = number(true)
  assert small.payload == large.payload
  assert convert<Erased>(small) == 7
  try:
    convert<Erased>(large)
    assert false
  except TypeError:
    assert Events.calls == 5
  assert extent((2, 3), (3, 2)) == 3
  try:
    extent((2, 3), (2, 3))
    assert false
  except TypeError:
    assert Events.calls == 6
  return 0
