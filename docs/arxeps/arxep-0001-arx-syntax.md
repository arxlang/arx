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

### Reading a source file

A colon opens an indented body, with two spaces per level. Parentheses allow a
call to continue across lines. See [lexical syntax](../arx/syntax.md) and the
[code style guide](../arx/code-style.md).

A module can import a namespace with `import stdlib.math as math`, then call
`math.square(4)`. To bring one name into scope, write
`import square from stdlib.math`. Grouped imports use parentheses, and relative
imports use leading dots, as in `import helper from .helpers`. A `.xi` interface
can declare a bodyless function prototype such as `fn sample() -> i32` without
the body colon. See [modules](../arx/modules.md) and
[native interfaces](../arx/native-packages.md).

### Names, types and expressions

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

### Functions, classes and borrows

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

`&list[i32]` lets the function read a list the caller owns. The matching
`&readings` is part of the call syntax. Change only that argument to `readings`
and semantic analysis reports `IRX-S013`, requiring an explicit `&` borrow. For
a function that appends to the caller's list, use `&&list[i32]` in the
declaration and `&&readings` at the call.

### Control flow and errors

- `if`, `elif` and `else` select a branch. Conditions must be Boolean. A
  declaration inside a branch or loop body is local to that block.
- `while ready:` repeats while the condition holds. `for i in range(3):` visits
  0, 1 and 2. A count loop can spell out the update:
  `for i: i32 = 0; i < 3; i += 1:`. Use `continue` for the next iteration and
  `break` to leave the nearest loop.
- `return value` exits a function. `assert count > 0, "empty batch"` checks a
  condition. `raise ValueError("empty batch")` raises a typed exception. A
  `try:` block can catch it with `except ValueError as error:`. Its `else:` runs
  on normal completion and `finally:` runs on exit.
- `with manager as value:` binds the result of entering a context and runs the
  manager's exit hook when the block exits.

See [control flow](../arx/control-flow.md) and the
[exception support matrix](../support-matrix.md#exception-capability-boundary).

## Collections and columnar data

Brackets have different meanings in type and expression positions. `list[i32]`
describes a list's element type, `[2, 5, 8]` creates a list, and `readings[0]`
reads its first element. A set uses braces, as in `seen: set[i32] = {2, 5}`, and
supports membership with `value in seen`. A tuple such as `(5, "ok")` has the
fixed positional type `tuple[i32, str]`. For a rectangular numeric grid,
`tensor[i32, 2, 2]` gives the element type and shape, and `grid[1, 0]` selects
one element.

An Arrow-backed DataFrame names its columns. In this program the schema allows a
missing reading. Selecting the column keeps that information in its type. The
assertion checks the missing value before `fill_null` replaces it with zero.
Running the module prints `13`.

````arx
```
title: Read a nullable column
```

fn main() -> i32:
  frame: dataframe = dataframe(
    {reading: [5, none, 8]},
    schema={"reading": i32 | none}
  )
  readings: series[i32 | none] = frame.reading
  assert is_null(readings[1])
  filled: series[i32] = fill_null(readings, 0)
  print(filled[0] + filled[1] + filled[2])
  return 0
````

See [collections and Apache Arrow](../arx/collections.md) for the supported
container operations and [preview contracts](../arx/specification.md) for
numeric evaluation and ownership. The
[built-in types guide](../arx/built-in-types.md) covers binary data and temporal
types such as `bytes`, `date` and `timestamp`.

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
