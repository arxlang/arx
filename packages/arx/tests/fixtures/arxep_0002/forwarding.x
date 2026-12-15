```
title: Experimental call binding with a runtime keyword
summary: Compare captured parameter forwarding to direct and virtual calls.
```


class Trace:
  ```
  title: Record callee, query, value, default and body as digits 1 to 5
  ```
  order: static var :: i32 = 0

  fn mark(digit: i32) -> static :: none:
    ```
    title: Append one evaluation to the trace
    ```
    Trace.order = Trace.order * 10 + digit

  fn expect(order: i32) -> static :: none:
    ```
    title: Check exact order and reset for the next call
    ```
    assert Trace.order == order
    Trace.order = 0


fn query() -> str:
  ```
  title: Evaluate the positional operand
  ```
  Trace.mark(2)
  return "arx"


fn supplied(value: i32) -> i32:
  ```
  title: Evaluate the keyword operand
  ```
  Trace.mark(3)
  return value


fn fallback(value: i32) -> i32:
  ```
  title: Evaluate a selected default
  ```
  Trace.mark(4)
  return value


fn search(query: str, limit: i32 = fallback(10)) -> i32:
  ```
  title: Use the first default owner
  ```
  Trace.mark(5)
  return limit


fn another(query: str, limit: i32 = fallback(20)) -> i32:
  ```
  title: Use a distinct default behind the same interface
  ```
  Trace.mark(5)
  return limit


@<[*A, **K], R>
fn choose(
  first: Callable[[*@{A}, **@{K}], @{R}],
  second: Callable[[*@{A}, **@{K}], @{R}],
  use_second: bool
) -> Callable[[*@{A}, **@{K}], @{R}]:
  ```
  title: Evaluate the callee and retain its actual defaults
  ```
  Trace.mark(1)
  if use_second:
    return second
  return first


@<[*A, **K], R>
fn invoke(
  target: Callable[[*@{A}, **@{K}], @{R}],
  *args: @{A},
  **kwargs: @{K}
) -> @{R}:
  ```
  title: Forward a captured call through existing parameter packs
  ```
  return target(*args, **kwargs)


@<[*A, **K]>
fn bind(
  target: Callable[[*@{A}, **@{K}], i32],
  text: str,
  name: str,
  value: i32
) -> i32:
  ```
  title: Bind one dynamic label after the positional query
  ```
  if name == "query":
    raise TypeError("duplicate query")
  if name == "limit":
    return invoke(target, text, limit=value)
  raise TypeError("unexpected keyword")


class Base:
  ```
  title: Supply the public labels and receiver-dependent default
  ```
  value: i32 = 4

  fn read(self, a: i32 = fallback(self.value), b: i32 = a + 1) -> i32:
    ```
    title: Fail if virtual dispatch enters the base body
    ```
    assert false
    return 0


class Derived(Base):
  ```
  title: Override both parameter names and defaults
  ```
  fn read(self, renamed: i32 = 8, other: i32 = 9) -> i32:
    ```
    title: Use the arguments prepared by the selected interface
    ```
    Trace.mark(5)
    return renamed * 10 + other


fn forward_read(base: Base, name: str, value: i32) -> i32:
  ```
  title: Forward a runtime label through the selected base interface
  ```
  if name == "b":
    return base.read(b=value)
  raise TypeError("unexpected keyword")


fn main() -> i32:
  ```
  title: Compare direct, forwarded and failed calls
  ```
  assert search(query()) == 10
  Trace.expect(245)
  assert another(query()) == 20
  Trace.expect(245)
  assert search(query(), limit=supplied(5)) == 5
  Trace.expect(235)
  assert invoke(choose(search, another, false), query()) == 10
  Trace.expect(1245)
  assert invoke(choose(search, another, true), query()) == 20
  Trace.expect(1245)
  assert invoke(choose(search, another, true), query(), limit=supplied(5)) == 5
  Trace.expect(1235)

  assert bind(
    choose(search, another, false), query(), "limit", supplied(5)
  ) == 5
  Trace.expect(1235)
  try:
    bind(choose(search, another, true), query(), chr(113) + "uery", supplied(5))
    assert false
  except TypeError:
    Trace.expect(123)

  base: Base = Derived()
  assert base.read(b=supplied(7)) == 47
  Trace.expect(345)
  assert forward_read(base, chr(98), supplied(7)) == 47
  Trace.expect(345)
  return 0
