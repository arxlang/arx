```
title: Fixed heterogeneous tuples across module and lifetime boundaries
```

import (Trace, objects, partial) from tests.arx.support.tuple_results

fn read_pair(trace: Trace) -> none:
  ```
  title: Read each typed position after the creating function has returned
  ```
  pair: auto = objects(trace)
  assert trace.steps == 12
  assert pair[0].key == 23
  assert pair[-1].score == 42
  assert trace.drops == 0

fn test_owned_tuple() -> none:
  ```
  title: Release both returned values and roll back a partial return
  ```
  trace: Trace = Trace()
  read_pair(trace)
  assert trace.drops == 2
  try:
    partial(trace)
    assert false
  except ValueError as error:
    assert error.message == "second element"
  assert trace.steps == 121
  assert trace.drops == 3
  assert len(objects(trace)) == 2
  assert trace.steps == 12112
  assert trace.drops == 5

fn release_fallible_pair(trace: Trace) -> none:
  ```
  title: Destroy both elements even if the second finalizer raises
  ```
  pair: auto = objects(trace)
  assert pair[1].score == 42
  trace.steps = -1

fn test_tuple_cleanup_error() -> none:
  ```
  title: Carry the finalizer exception past the remaining tuple cleanup
  ```
  trace: Trace = Trace()
  try:
    release_fallible_pair(trace)
    assert false
  except ValueError as error:
    assert error.message == "right finalizer"
  assert trace.drops == 2

fn mixed(label: str) -> tuple[i32, str]:
  ```
  title: Return a scalar and a computed string
  ```
  return (7, label + "!")

@<T>
fn single(value: @{T}) -> tuple[@{T}]:
  ```
  title: Pack one value with a trailing comma
  ```
  return value,

fn test_tuple_positions() -> none:
  ```
  title: Distinguish grouping, singleton packing and nested tuples
  ```
  nested: auto = (single(9), mixed("tuple"))
  assert nested[0][0] == (9)
  assert nested[1][0] == 7
  assert nested[1][1] == "tuple!"
  assert (4,)[0] == 4
  strings: auto = single("tuple")
  assert strings[0] == "tuple"
  assert len(()) == 0
  values: list[i32] = [3, 4]
  packed: auto = (1, values)
  values[0] = 5
  saved: auto = packed[1]
  assert saved[0] == 3
