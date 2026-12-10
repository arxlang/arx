# ArxEP 0001 — Arx syntax baseline

- **Author** Ivan Ogasawara
- **Type** Informational
- **Status** Draft
- **Revision** 2026-12-09 ([proposal review][review])
- **Compiler baseline** Arx 1.34.0 at [430b87d][baseline]

Arx is a statically typed language that compiles to native code through LLVM.
You can use the same language to write an ordinary class, iterate over a list,
or work with a typed Apache Arrow column. The Arx frontend parses source into
ASTx nodes. IRx checks their meaning and generates LLVM code. This proposal
records how those programs are written today so future proposals can show
exactly what they would change.

Each complete program below can be saved in its own `.x` file and run with
`arx --run filename.x`. Start with [branches](#choosing-a-branch),
[loops](#loops-and-iteration), [resource scopes](#managing-resources-with-with)
or [exceptions](#handling-errors) to see how a statement affects execution.

## A complete program

Save this module as `tally.x` and run `arx --run tally.x`. Only 5 and 8 reach
the minimum, so the program prints `13`. Execution starts at `main`, which
returns zero to the operating system.

````arx
```
title: Sum qualifying readings
```

type Count = i32


class Tally:
  total: private :: Count = 0

  fn __init__(self, start: Count = 0) -> none:
    self.total = start

  fn add(self, value: Count) -> none:
    self.total = self.total + value

  fn read(self) -> Count:
    return self.total


fn sum_at_least(values: &list[i32], minimum: i32) -> Count:
  ```
  title: Sum readings at or above the minimum.
  parameters:
    values: Borrowed readings.
    minimum: Inclusive lower bound.
  returns: Sum of the qualifying readings, or zero if none qualify.
  ```
  tally: Tally = Tally()
  for value in values:
    if value >= minimum:
      tally.add(value)
  return tally.read()


fn main() -> i32:
  readings: list[i32] = [2, 5, 8]
  print(sum_at_least(&readings, minimum=5))
  return 0
````

### Comments and Douki docstrings

Use `#` for a comment that runs to the end of the line. Arx already supports
structured docstrings in [Douki](https://github.com/arxlang/douki) format. The
triple backticks in `tally.x` are Arx syntax. They enclose a YAML mapping with a
required `title` string. The module uses just that field. The `sum_at_least`
docstring also uses `parameters` and `returns` to explain that the lower bound
is inclusive and that an empty input yields zero.

A module docstring starts at line 1, column 1. Every `.x` file in this
repository begins with one. Put a class docstring before its fields and methods.
An optional function or method docstring goes first in its indented body. The
parser validates the YAML against the Douki schema. For example, removing
`title` from the `sum_at_least` docstring produces `ARX-PARSE-DOCSTRING-001`.
See the [docstring guide](../arx/docstrings.md) for the schema and examples.

### Source files and modules

A colon opens an indented body, with two spaces per level. Dedenting ends the
body. A newline normally ends a statement. Parentheses let expressions, calls
and signatures continue across lines. Identifiers are case-sensitive, may start
with a letter or underscore, and may contain digits after the first character.
Source is UTF-8. See [lexical syntax](../arx/syntax.md) and the
[code style guide](../arx/code-style.md).

A module can import a namespace with `import stdlib.math as math`, then call
`math.square(4)`. To bring one name into scope, write
`import square from stdlib.math`. Grouped imports use parentheses, and relative
imports use leading dots, as in `import helper from .helpers`. A `.xi` interface
can declare a bodyless function prototype such as `fn sample() -> i32` without
the body colon. See [modules](../arx/modules.md) and
[native interfaces](../arx/native-packages.md). A same-stem `.x` file can
implement wrappers for the native functions declared in its companion `.xi`.
Both files share a module. A private top-level function places `private ::`
after the arrow and is callable only in its defining module.

A module can define a numeric or Boolean scalar outside a function. A name such
as `checks: i32 = 0` there is shared by calls within the module. `checks += 1`
in a function updates it, while `checks: i32 = 1` in that function creates a
local. Modules initialize their dependencies before their own runtime
initializers, then run those initializers in declaration order. Expose module
state to another module through a function.

## Names, types and expressions

A declaration puts the name before its type. In `total: i32 = 0`, the colon
introduces a declaration, while a later `total = 5` updates the binding.
`total: auto = 0` infers a fixed type from the initializer. In
`limit: const :: i32 = 8`, the `const` modifier prevents reassignment.
`type Count = i32` gives the same type another name.

| Form                              | Meaning                                                                                                              |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `42`, `3.5`, `1e3`                | Decimal integer and floating-point literals. Use types such as `i32`, `u64` and `f64` to specify the representation. |
| `"sensor"`, `'A'`                 | Double quotes make a string and single quotes make a character.                                                      |
| `true`, `false`, `none`           | Boolean literals and the absence of a value. Use `-> none` for a function that returns no value.                     |
| `a + b * c`, `0 < x < 10`         | Arithmetic and chained comparisons. Parentheses group expressions.                                                   |
| `ready and not empty`, `a or b`   | Scalar Boolean expressions. `and` and `or` short-circuit.                                                            |
| `flags & mask`, `flags << 1`      | Bitwise operations on integers.                                                                                      |
| `total += value`, `++total`       | Update a mutable numeric binding.                                                                                    |
| `cast(value, i64)`, `i32 \| none` | An explicit conversion and a union type. A nullable numeric column uses the union to admit missing values.           |

Use `i8` through `i64` or `u8` through `u64` to select an integer width and
signedness. In an expression, `type(value)` gives the type name and
`isinstance(value, Type)` tests the semantic type. In a type position, `|`
combines alternatives. For example, `type MaybeCount = i32 | none` describes a
nullable integer. A local `count: MaybeCount = none` can be tested with
`is_null(count)`, or given a fallback with `fill_null(count, 0)`. A finite
numeric union uses a common lossless representation where one exists. An
explicit `auto` declaration needs an initializer with a determinate type. Give
an empty list its element type, as in `samples: list[i32] = []`. See
[type annotations](../arx/datatypes.md).

For integer arithmetic, `/` truncates toward zero and `%` keeps the dividend's
sign, so `-7 / 3` is `-2` and `-7 % 3` is `-1`. An out-of-range fixed-width sum
raises `OverflowError` at runtime when its inputs are dynamic. Use
`wrapping_add` when wraparound is intentional. `++count` and `--count` produce
the updated value, while `count += step` is a statement. In an expression, `&`,
`^` and `|` combine integer bits, `~` complements them, and `<<` and `>>` shift
them. Arithmetic binds more tightly than comparisons. Use parentheses when
combining masks, shifts and comparisons.

## Choosing a branch

A standalone `if` runs its body when its condition is `true`. Without an `else`,
execution continues after the body either way. Add an aligned `else:` when
exactly one of two actions should run. For more alternatives, add one or more
`elif condition:` clauses. Arx evaluates these conditions from top to bottom and
stops at the first match. The optional final `else` has no condition.

Here the first `if` handles a missing reading. The second chain classifies
numeric readings. The order matters because zero also satisfies `value < 10`.

````arx
```
title: Classify a reading
```

fn band(value: i32, available: bool = true) -> str:
  if not available:
    return "missing"
  if value == 0:
    return "idle"
  elif value < 10:
    return "low"
  else:
    return "high"


fn main() -> i32:
  assert band(12, available=false) == "missing"
  assert band(0) == "idle"
  assert band(4) == "low"
  assert band(10) == "high"

  count: i32 = 4
  if band(count) == "low":
    count += 1
  else:
    count = 0
  print(count)
  return 0
````

This prints `5`. The assignment in either arm updates the outer `count`. A
declaration such as `count: i32 = 0` inside an arm creates a separate local that
goes out of scope at the end of that arm. The same rule applies in loops.

Conditions take a `bool`. Replacing `if value == 0:` with `if value:` is a
compile-time type error (`IRX-S003`). Scalar `and` and `or` evaluate the right
operand only when needed. A guard such as `i < len(values) and values[i] > 0`
therefore checks the bound before indexing. Comparisons can also be chained, as
in `0 <= value < 10`.

## Loops and iteration

### Repeat while a condition holds

`while` tests its condition before every iteration, including the first. Use it
when the input determines how many steps are needed. This function counts the
positive prefix of a list. An empty list skips the loop, a zero ends it, and a
list containing only positive readings stops at its length.

````arx
```
title: Count consecutive positive readings
```

fn prefix_length(values: &list[i32]) -> i64:
  i: i64 = 0
  while i < len(values) and values[i] > 0:
    i += 1
  return i


fn main() -> i32:
  empty: list[i32] = []
  sample: list[i32] = [4, 7, 0, 9]
  positive: list[i32] = [4, 7, 9]
  assert prefix_length(&empty) == 0
  assert prefix_length(&positive) == 3
  print(prefix_length(&sample))
  return 0
````

This prints `2`. The update advances `i` past each accepted reading. A
`continue` in a `while` goes straight back to the condition, so place any update
needed for progress before that transfer.

### Visit items, ranges or an explicit counter

Use `for item in values:` when the body needs each value. Use `range(stop)` or
`range(start, stop, step)` when it needs a progression of integers. The start is
included and the stop is excluded. A negative step counts down. A range is lazy,
and a zero step raises `AssertionError` even when the interval is empty.

For direct control over the counter, write
`for i: i32 = initial; condition; update:`. The initializer runs once. Each
iteration checks the condition, runs the body, then updates the counter.
`continue` runs the update before the next check. `break` leaves the nearest
loop immediately.

````arx
```
title: Filter readings and visit sample positions
```

fn main() -> i32:
  total: i32 = 0
  for reading in [3, 0, 4, -1, 9]:
    if reading == -1:
      break
    if reading == 0:
      continue
    total += reading
  assert total == 7

  digits: i32 = 0
  for n in range(5, 0, -2):
    digits = digits * 10 + n
  assert digits == 531

  positions: i32 = 0
  for i: i32 = 0; i < 6; i += 2:
    if i == 2:
      continue
    positions += i
  print(positions)
  return 0
````

The first loop skips zero and stops before `9`. The second visits `5, 3, 1`. The
count loop visits `0, 2, 4` and prints `4`. Its counter is local to the loop.
With nested loops, `break` and `continue` act on the innermost one.

### Make a class iterable

An ordinary class can participate in the same `for … in` syntax. Its `__iter__`
method returns a cursor. The cursor's `__next__` returns an item or raises
`StopIteration` when exhausted. Here the countdown is its own cursor, so a
second loop over the same instance sees the position left by the first.

````arx
```
title: Resume a countdown after an early exit
```

class Countdown:
  remaining: i32 = 3

  fn __iter__(self) -> Countdown:
    return self

  fn __next__(self) -> i32:
    if self.remaining == 0:
      raise StopIteration()
    self.remaining = self.remaining - 1
    return self.remaining


fn main() -> i32:
  countdown: Countdown = Countdown()
  for value in countdown:
    assert value == 2
    break
  total: i32 = 0
  for value in countdown:
    total += value
  print(total)
  return 0
````

This prints `1` because the second loop receives `1` and `0`. A reusable
collection can return a new cursor on each call to `__iter__`. Exhaustion during
advancement ends the loop. To advance manually, acquire the cursor with
`iter(countdown)` and call `next(cursor)`. Other errors propagate to the caller.
See [control flow](../arx/control-flow.md) and the
[iteration protocol](../arx/classes.md#iteration-protocol).

## Managing resources with `with`

Use `with expression as name:` inside a function when a resource needs a checked
exit. Arx evaluates the manager expression once and calls its `__enter__`
method. The optional `as` binds the returned value for the body. If the body
needs no binding, use `with expression:`. Nest blocks to manage more than one
resource.

Run this example in a scratch directory. It creates or overwrites `reading.txt`.
The first block closes the output before the second opens the file for reading.
The second block closes its input even though `read_value` returns from inside
it.

````arx
```
title: Write and read one measurement
```

fn read_value(path: str) -> i64:
  with open(path) as source:
    return int(source.read().strip())


fn main() -> i32:
  with open("reading.txt", mode="w") as output:
    assert output.write("42\n") == 3
  print(read_value("reading.txt"))
  return 0
````

The program prints `42`. After successful entry, Arx calls
`__exit__(self, success: bool) -> none` exactly once on fallthrough, `return`,
`break`, `continue` or an exception. The Boolean is `true` for a normal exit or
control transfer and `false` for an exception. If entry itself raises, the body
and exit hook are skipped. Errors leaving the body propagate after cleanup. See
[checked resource scopes](../arx/file-io.md#checked-resource-scopes).

The same statement works with a class you write. This manager records whether
the body completed successfully. Its first use enters without binding a name.
Its second use binds the value returned by `__enter__`, then raises an error.
The handler can inspect the outcome because `with` has already run the exit
hook.

````arx
```
title: Observe both exits from a resource scope
```

class Checkpoint:
  exits: i32 = 0
  completed: bool = false

  fn __enter__(self) -> i32:
    return 42

  fn __exit__(self, success: bool) -> none:
    self.exits += 1
    self.completed = success


fn main() -> i32:
  check: Checkpoint = Checkpoint()
  with check:
    assert check.exits == 0
  assert check.completed

  try:
    with check as value:
      assert value == 42
      raise ValueError("discard reading")
  except ValueError:
    assert not check.completed
  print(check.exits)
  return 0
````

This prints `2`. The `as` target is the integer returned on entry. Its name is
local to the body, while `check` still refers to the manager afterward.

## Handling errors

Use `assert condition`, optionally followed by a comma and a message, to check
an invariant. A failed assertion raises `AssertionError`. Use `raise` when a
caller should be able to distinguish a particular error. A class derived from
`ValueError` can identify invalid readings while allowing an existing handler
for `ValueError` to catch it.

````arx
```
title: Record normal and exceptional exits
```

class ReadingError(ValueError):
  ```
  title: A reading is outside the instrument's range.
  ```


fn outcome(reading: i32) -> i32:
  result: i32 = 0
  try:
    if reading < 0:
      raise ReadingError("negative reading")
    result = reading
  except ValueError as error:
    assert error.message == "negative reading"
    result = -10
  else:
    result += 10
  finally:
    result += 1
  return result


fn main() -> i32:
  assert outcome(-2) == -9
  print(outcome(2))
  return 0
````

The program prints `13`. For `2`, the `try` body completes normally, so the
`else` and `finally` bodies both run. For `-2`, the handler runs before
`finally` and `else` is skipped. An `except` clause catches the named class and
its subclasses. Order handlers from specific to general because the first match
wins. To share a handler, write `except (ValueError, OSError) as error:`. Inside
a handler, bare `raise` propagates the active exception. To attach its cause to
a new error, write `raise ReadingError("invalid input") from error`.

`finally` also runs before leaving through `return`, `break` or `continue`. A
`return` or `raise` inside the finalizer replaces a pending return or error.
Uncaught errors propagate to the caller. A source error such as an unknown
variable is reported before execution. See the
[exception support matrix](../support-matrix.md#exception-capability-boundary).

## Functions, classes and borrows

`fn` introduces both functions and methods. Parameters have names and types, and
`->` introduces the return type. A call can use positional arguments and then
named arguments, as in `sum_at_least(&readings, minimum=5)`. The constructor's
`start: Count = 0` supplies a default when `Tally()` is called. Defaults are
evaluated at call time. The current compiler rejects default parameters on
functions with borrows.

An instance method declares `self` first. Its caller supplies the receiver
before the dot, as in `tally.add(value)`. Construction calls `__init__`, and
`private ::` on the field keeps direct access inside the class. A derived class
lists its bases in parentheses, as in `class PeakTally(Tally):`. A static method
omits `self` and puts `static ::` after the arrow, as in
`fn units() -> static :: str:`. A named function can itself be a value of type
`Callable[[i32], i32]`. A bare `@name` above a top-level function applies a
named decorator. See [functions](../arx/functions.md) and
[classes](../arx/classes.md).

### Signatures, calls and decorators

Supply positional arguments before named ones. A name can fill its parameter
once. Explicit arguments are evaluated in written order. Omitted defaults are
then evaluated in parameter order and can read earlier parameters. For example,
`fn upper(low: i32, high: i32 = low + 1) -> i32:` permits `upper(4)` to use `5`
as its upper bound. A function returning a value uses `return expression`. A
`-> none` function may return early with `return` or finish at the end of its
body.

Use a `Callable` annotation to pass a function as a value. A bare decorator on a
top-level function runs at module initialization and returns the function that
callers will invoke under the original name. This example imports a helper,
installs it as the calibration, and passes the decorated function to another
function.

````arx
```
title: Apply a named calibration function
```

import (square as squared) from stdlib.math

type Calibration = Callable[[i32], i32]


fn adjusted(value: i32) -> i32:
  return squared(value) + 3


fn use_adjusted(original: Calibration) -> Calibration:
  assert original(3) == 3
  return adjusted


@use_adjusted
fn calibrate(value: i32) -> i32:
  return value


fn apply(operation: Calibration, value: i32) -> i32:
  return operation(value)


fn main() -> i32:
  print(apply(calibrate, 3))
  return 0
````

This prints `12`. `Callable[[i32], i32]` describes one positional `i32`
parameter and an `i32` result. A call through `operation` uses that signature.
With stacked decorators, the one nearest the definition runs first.

### Fields, inheritance and dispatch

Put field modifiers between the colon and `::`. Put method modifiers between
`->` and `::`. An instance field belongs to each object. A `static` member
belongs to the class. A `private` member is accessible within its declaring
class, a `protected` member is also accessible to derived classes, and a
`public` member is accessible to other callers. A `const` binding requires an
initializer and holds its value or reference fixed.

````arx
```
title: Store a reading through a base reference
```

class Reading:
  value: i32 = 0

  fn measure(self) -> i32:
    return self.value


class Doubled(Reading):
  factor: static const :: i32 = 2

  fn measure(self) -> i32:
    return self.value * Doubled.factor


fn main() -> i32:
  sample: Doubled = Doubled()
  base: Reading = sample
  base.value = 7
  assert sample.value == 7
  print(base.measure())
  return 0
````

Both variables refer to the same instance. A call through the base reference
dispatches to the derived implementation and prints `14`. To require a subclass
to provide a method, an abstract class can declare a bodyless signature such as
`fn measure(self) -> public abstract :: i32`. A static method has no `self`
parameter and is called through the class. The lifecycle hooks `__init__` and
`__del__` run on construction and final release. For independent copies, a class
can implement `__copy__(self)` and callers can import `copy` from
`stdlib.memory`. For a reference that can outlive the object without keeping it
alive, `downgrade(object)` creates a `weak[T]` handle, and `upgrade(handle)`
returns the live object or `none`. See
[weak references](../arx/classes.md#weak-references).

### Ownership and explicit borrows

`&list[i32]` lets the function read a list the caller owns. The matching
`&readings` is part of the call syntax. Change only that argument to `readings`
and semantic analysis reports `IRX-S013`, requiring an explicit `&` borrow. For
a function that appends to the caller's list, use `&&list[i32]` in the
declaration and `&&readings` at the call.

Ordinary assignment of an owned list moves its storage to the new binding. For
an independent list, import `copy` from `stdlib.memory`. For a temporary view of
scalar storage, declare a local alias. An exclusive alias can write to its
target. Its scope determines when the owner can be accessed directly again.

````arx
```
title: Measure a change with a shared and an exclusive borrow
```

fn main() -> i32:
  reading: i32 = 40
  if reading > 0:
    edit: &&i32 = &&reading
    edit += 2
  view: &i32 = &reading
  print(view)
  return 0
````

This prints `42`. The exclusive borrow ends at the dedent. Several read-only
aliases may coexist, while a live exclusive alias is the only way to access its
target. The same `&` token in `bits & mask` is a bitwise operator between two
integers.

## Collections and columnar data

### Lists, sets and tuples

Brackets have different meanings in type and expression positions. `list[i32]`
describes a list's element type, `[2, 5, 8]` creates a list, and `readings[0]`
reads its first element. A set uses braces, as in `seen: set[i32] = {2, 5}`, and
supports membership with `value in seen`. A tuple such as `(5, "ok")` has the
fixed positional type `tuple[i32, str]`. For a rectangular numeric grid,
`tensor[i32, 2, 2]` gives the element type and shape, and `grid[1, 0]` selects
one element.

Choose a list when position and repetition matter, a set for distinct keys, and
a tuple for a fixed group whose positions may have different types. The
following function counts distinct readings and adds each one only once. It
returns both results in a tuple.

````arx
```
title: Collect distinct readings and their total
```

fn summarize(readings: &list[i32]) -> tuple[i64, i32]:
  seen: set[i32] = {}
  total: i32 = 0
  for reading in readings:
    if reading not in seen:
      seen.add(reading)
      total += reading
  return len(seen), total


fn main() -> i32:
  readings: list[i32] = [2, 5]
  readings.append(2)
  totals: auto = summarize(&readings)
  assert totals[0] == 2
  print(totals[1])
  return 0
````

This prints `7`. The annotation gives the empty set its key type. A set supports
membership and algebra such as `left & right` for intersection and
`left | right` for union. Its iteration order is unspecified. A tuple index is a
compile-time integer because the index selects the result type. `totals[-1]`
also selects the last position. The trailing comma in `(value,)` makes a
singleton tuple. The parentheses in `(value)` group an expression.

### Text, bytes and temporal values

Double-quoted `str` values contain UTF-8 text. `len(text)` counts Unicode code
points, and `text[i]` selects one by index. The slice `text[start:stop]` uses
nonnegative bounds and excludes the stop. Use `int(text)` to parse decimal
input, or `cast(value, Type)` to convert a numeric value. A single-quoted
character literal such as `'A'` has the low-level `char` type. For arbitrary
octets, including zero, construct `bytes` from integer values in the range
0–255.

````arx
```
title: Decode a dated reading
```

fn main() -> i32:
  record: str = " R08 "
  clean: str = record.strip()
  value: i64 = int(clean[1:])
  packet: bytes = bytes([0, 8])
  recorded: date = date("2026-01-15")
  assert recorded < date("2026-01-16")
  assert len(packet) == 2 and packet[1] == value
  print(value)
  return 0
````

This prints `8`. `date`, `time`, `datetime` and `timestamp` construct typed
values from string literals. A `datetime` represents calendar fields and a
`timestamp` represents a UTC instant. Use `stdlib.temporal` to parse text
received at runtime. See [built-in types](../arx/built-in-types.md).

### Tensors, DataFrames and Series

An Arrow-backed DataFrame names its columns. In this program the schema allows a
missing reading. Selecting the column keeps that information in its type. The
assertion checks the missing value before `fill_null` replaces it with zero.
Running the module prints `13`.

````arx
```
title: Read a nullable column
```

fn main() -> i32:
  grid: tensor[i32, 2, 2] = [[2, 5], [8, 13]]
  assert grid[0, 1] + grid[1, 0] == grid[1, 1]
  frame: dataframe = dataframe(
    {reading: [5, none, 8]},
    schema={"reading": i32 | none}
  )
  readings: series[i32 | none] = frame.reading
  assert is_null(readings[1])
  assert fill_null(readings[0:2][0], 0) == 5
  filled: series[i32] = fill_null(readings, 0)
  print(filled[0] + filled[1] + filled[2])
  return 0
````

The tensor annotation fixes the element type and both extents. Each row of a
fixed-shape tensor literal must match the declared shape. Nested lists can have
rows of different lengths. A `sequence[i32]` parameter can read a rank-one
numeric tensor, a list, or a typed Series using `len`, indexing and iteration.

In the frame constructor, `{reading: [...]}` supplies a named column of data,
and `schema={"reading": i32 | none}` declares its type. For a known schema,
`frame.reading` and `frame["reading"]` select the column. Slicing the Series
with `[0:2]` selects the first two rows. Arithmetic and comparisons on Series
work element by element, propagate missing values, and require equal lengths for
two Series operands. Scalar operands broadcast. For data read at runtime,
`dataframe(frame, schema=...)` checks names, order and types before named column
access. The [CSV](../arx/csv.md) and [Parquet](../arx/parquet.md) guides show
the corresponding file workflows.

See [collections and Apache Arrow](../arx/collections.md) for the supported
container operations and [preview contracts](../arx/specification.md) for
numeric evaluation and ownership. The
[capability matrix](../arx/capability-matrix.md) summarizes the implemented
boundaries across these language features.

## Revision history

The [original 2021 proposal][original] was titled “ArxEP 1” and indexed
as 2021000. Its accepted [submission workflow](workflow.md) has its own page.
This draft uses the first number in the monorepo, 0001, for the syntax baseline.
The [2022 docstrings and comments proposal][original-docstrings] records the
earlier design discussion.

[review]: https://github.com/arxlang/arx/pull/316
[baseline]:
  https://github.com/arxlang/arx/commit/430b87dd76dfc9beb074abf270f7beb10e59f4d6
[original]:
  https://github.com/arxlang/arxeps/blob/23229e49168bd4d3aa040c28e9671e5a3d4dd895/arxeps/arxep-2021000-arxep-template.md
[original-docstrings]:
  https://github.com/arxlang/arxeps/blob/23229e49168bd4d3aa040c28e9671e5a3d4dd895/arxeps/arxep-2022001-docstrings-and-comments.md
