```
title: Observe construction and release across a tuple return
```

class Trace:
  ```
  title: Record the order of construction and the number of releases
  ```
  steps: i32 = 0
  drops: i32 = 0

class Left:
  ```
  title: Keep the first value and its release counter
  ```
  trace: Trace
  key: i32 = 23

  fn __init__(self, trace: Trace) -> none:
    ```
    title: Record the first construction
    ```
    self.trace = trace
    trace.steps = trace.steps * 10 + 1

  fn __del__(self) -> none:
    ```
    title: Count the release of the first value
    ```
    self.trace.drops = self.trace.drops + 1

class Right:
  ```
  title: Keep the second value and its release counter
  ```
  trace: Trace
  score: i64 = 42

  fn __init__(self, trace: Trace) -> none:
    ```
    title: Record the second construction
    ```
    self.trace = trace
    trace.steps = trace.steps * 10 + 2

  fn __del__(self) -> none:
    ```
    title: Count the release of the second value
    ```
    self.trace.drops = self.trace.drops + 1
    if self.trace.steps < 0:
      raise ValueError("right finalizer")

fn objects(trace: Trace) -> tuple[Left, Right]:
  ```
  title: Return two owned results from a separate module
  ```
  return Left(trace), Right(trace)

fn fail_right() -> Right:
  ```
  title: Interrupt the construction of the second value
  ```
  raise ValueError("second element")

fn partial(trace: Trace) -> tuple[Left, Right]:
  ```
  title: Roll back an already constructed first value
  ```
  return (Left(trace), fail_right())
