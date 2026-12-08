# Collections and Apache Arrow

A list or set subclass supplies the element type in its base, for example
`class History(list<element>):` under a reusable `@{Element}` contract. See
[the compiled example](classes.md#reusing-a-parameter-contract).

Arx collection families have deliberately different semantics:

| Surface type     | Purpose                                | Runtime representation                 |
| ---------------- | -------------------------------------- | -------------------------------------- |
| `range`          | Immutable lazy integer progressions    | Inline fixed-size value                |
| `list[T]`        | General owned ordered values           | IRx dynamic-list runtime               |
| `tensor[T, ...]` | Homogeneous N-dimensional numeric data | Apache Arrow C++ `arrow::Tensor`       |
| `dataframe`      | Heterogeneous named columns            | Apache Arrow C++ `arrow::Table`        |
| `series[T]`      | One typed DataFrame column             | Apache Arrow C++ `arrow::ChunkedArray` |

`list` is not an Arrow container. Tensor, DataFrame, and Series storage is
provided by IRx's native Arrow C++ runtime.

## Lists

```arx
fn sum_values() -> i32:
  values: list[i32] = [0, 1, 2 + 1]
  values.append(4)
  assert len(values) == 4
  total: i32 = 0
  for value in values:
    total = total + value
  return total
```

Ordinary list assignment moves ownership. Owned locals and non-transferred
temporaries are released on normal and exceptional lexical exits and
replacement. Returning an owned list moves it to the caller. A list moved into a
pending return cannot be read or reassigned through that binding in `finally`.
The finalizer can return a fresh owner.

Use `copy(values)` from `stdlib.memory` for an independent list of the same
type. It reads an owned list or a borrowed list parameter and copies numeric and
Boolean values inline. Each string in the copy owns its own bytes, and child
lists are copied recursively. The source remains usable and assignment replaces
its destination only after the copy succeeds. Bind an empty literal to a typed
list before copying it.

```arx
import (copy) from stdlib.memory

values: list[i32] = [10, 20]
backup: list[i32] = copy(values)
values.append(30)
assert len(backup) == 2
```

Function and method parameters take lists through an explicit call-scoped
borrow. Use `&list[T]` with `&values` to read, or `&&list[T]` with `&&values` to
read and append. Migrate a plain `list[T]` parameter to `&list[T]` and add `&`
to its call operands. Bind temporary lists to a local before borrowing them.

```arx
fn grow(values: &&list[i32]) -> none:
  values.append(42)

fn edit() -> i64:
  values: list[i32] = [1]
  grow(&&values)
  return len(values)
```

The caller keeps ownership and sees growth even if the callee raises. A borrowed
parameter has a fixed target and cannot be returned as an owned list. The
parameter and source must have exactly the same element type. A named borrowed
parameter can be borrowed again for a nested call with compatible access.
Multiple read-only loans to one list can coexist in a call. With a read-only
loan, another argument can read the same named list's length, as in
`measure(&values, len(values) - 1)`. Other overlapping list accesses remain
restricted, including length reads alongside an exclusive loan. Exclusive call
borrows require writable storage outside active iteration. Borrow sources are
named locals or borrowed parameters. Functions with borrow parameters require
explicit operands and cannot have default arguments or return generators.
Instance methods, static methods, and constructors accept the same borrow
spellings. The borrow mode participates in method overload selection and
inherited dispatch.

Local aliases can borrow a numeric or Boolean element of an owned local list or
a borrowed list parameter. The index is evaluated and bounds-checked once when
the alias is formed or retargeted. A failed check raises `IndexError` before
changing the target. Use an integer index up to 64 bits.

```arx
values: list[i32] = [10, 20]
item: &&i32 = &&values[0]
item = 42
assert values[1] == 20
```

Read-only loans can overlap. An exclusive loan requires writable storage outside
active iteration. The compiler can prove distinct nonnegative literal indices
are disjoint and treats other indices conservatively. A live element loan
prevents append, ownership transfer, replacement, and an exclusive call borrow
of the entire list. A whole-list read conflicts with an exclusive element loan.
Use the same syntax to pass an element to a borrowed scalar parameter:

```arx
fn increment(value: &&i32) -> none:
  ++value

fn edit() -> i32:
  values: list[i32] = [10, 20]
  increment(&&values[0])
  return values[0]
```

The parameter and element must have the same type and access mode. A call loan
lasts until the call returns or raises. Arx evaluates its index once and checks
its bounds before evaluating later arguments. Other operands, including the
receiver and nested calls, may use disjoint places or compatible direct
read-only loans. A shared loan also permits reading a named list's length as
described above. A borrowed scalar parameter can be forwarded with compatible
access. The parameter's target stays fixed throughout the call.

While a `for ... in` loop borrows a list, replacing that owner binding anywhere
in the body is a compile-time ownership error (`IRX-S013`), including nested
branches and exception clauses. Move the replacement after the loop or build a
different list inside it; distinct shadowed bindings remain independent. Unlike
Python, Arx does not retain the original list object across rebinding. In-place
`append` remains allowed on owned locals, but iteration keeps its initial
length, so appended elements are not visited. Returning the owner from the loop
still moves it to the caller.

Bracket expressions evaluate once, left to right, and produce owned lists; only
an explicit fixed-shape tensor target selects tensor storage. An explicit list
target types fresh literal elements first. Otherwise all elements must have a
common lossless domain, independent of order. Empty lists need a target, for
example `values: list[i64] = []`. List literals can span multiple lines. Inside
their brackets, line breaks and continuation indentation are treated as
whitespace.

Lists can nest to any depth and can include empty or ragged rows. Each index
selects an element, and the next index uses the rules for that element's type.
For example, `labels[i][j]` selects a character from a `list[str]`. Inserting a
child list copies it recursively. Indexing and iteration yield independent child
values. Chained reads can use a child's storage directly when the next index
expression cannot mutate its owner.

Lists with matching element types support `==` and `!=`. A list literal on
either side can take its element type from the other list. Equality checks
lengths first, then compares corresponding elements in order and recursively
compares child lists. String elements compare by contents. Floating-point
elements follow scalar equality rules, including equal signed zeros and unequal
NaNs. A comparison evaluates its operands once and protects the left list's
storage while the right operand is evaluated.

```arx
rows: list[list[i64]] = [[10, 20], []]
rows.append([30])
assert rows[2][0] == 30
row: list[i64] = rows[0]
row.append(40)
assert len(rows[0]) == 2
```

Use an assignment statement with one or more indices to update a mutable list
binding or an exclusive list parameter. Arx evaluates the right-hand side once,
then evaluates and checks the indices from outermost to innermost. Deeper index
expressions can read the target list. Mutating that list within a deeper index
expression is a compile-time error. Replacing a string or child list copies the
incoming value before releasing the old element.

```arx
layers: list[list[list[i64]]] = [[[10, 20], []]]
layers[0][0][1] = 25
layers[0][1] = [30]
```

Direct indexing of an integer literal list such as `[-1, 0, 1][index]` can use
static data and still checks bounds. For other lists and for fixed-shape tensors
reused in a hot loop, construct the collection before the loop to avoid repeated
allocations.

`len(values)` returns `i64`; narrowing it requires a checked `cast`. String
insertion copies the bytes, and indexing or iterating a string list produces
independent strings that survive list replacement. Failed construction drops
initialized elements without replacing an existing destination. See the
[enforced list contract](../irx/runtime-ownership.md#enforced-dynamic-list-contract).
Ranges are allocation-free values; see
[range workflows](control-flow.md#for-loop-for-in-style). Rank-one numeric
tensors and typed Series also support `len`.

## Sets

A `set[T]` stores unique, non-nullable keys of one type. Keys may be fixed-width
integers, Booleans, or strings. A set expression evaluates its elements once in
source order and stores each distinct key once. `set()` and `{}` need a key type
from the declaration, return type, or explicit `set<T>()` specialization.
`set(items)` copies keys from a list or another set. `len(values)` counts
distinct keys, `in` and `not in` test membership, and `for key in values` visits
each key once in unspecified order.

```arx
visited: set[i64] = {1, 2, 2}
frontier: set[i64] = set([2, 3])
assert 2 in visited
assert visited & frontier == {2}
visited |= frontier
assert visited.issuperset({1, 3})
```

| Operation        | Methods and operators                                                                                                                            |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| New sets         | `copy()`, `union(other)` or `a \| b`, `intersection(other)` or `a & b`, `difference(other)` or `a - b`, `symmetric_difference(other)` or `a ^ b` |
| Relations        | `==`, `!=`, `issubset(other)` or `<=`, `issuperset(other)` or `>=`, strict subset `<`, strict superset `>`, and `isdisjoint(other)`              |
| In-place algebra | `update(other)`, `intersection_update(other)`, `difference_update(other)`, `symmetric_difference_update(other)`, and `\|=`, `&=`, `-=`, `^=`     |
| Key updates      | `add(key)`, `remove(key)`, `discard(key)`, `pop()`, and `clear()`                                                                                |
| Queries          | `contains(key)`, `is_empty()`, and `len(values)`                                                                                                 |

Binary set operations take one set with the same key type. In a comparison, a
set literal on either side can take its key type from the other set. Adding a
duplicate or discarding a missing key is harmless. `remove` raises `KeyError`
for a missing key, and `pop` removes an unspecified key or raises `KeyError` on
an empty set. Non-mutating operations return independent owners.

Set locals and return values follow list-style move semantics. Use `&set[T]`
parameters for shared access, `&&set[T]` for mutation, and `copy()` for
independent storage. Mutation requires a writable owner outside active
iteration. Nested and field storage for sets is currently unsupported.

## Read-only numeric consumers

`sequence[T]` borrows its input for the duration of a call. A constant bound
directly to a specialized integer value pack can store its read-only shape with
static lifetime. Like Python's `collections.abc.Sequence`, it offers ordered
iteration, integer indexing, and `len -> i64`. Unlike Python sequences, negative
indices, slicing, Boolean elements, and implicit element conversions are not
supported. Numeric elements are signed/unsigned 8-64-bit integers or
`f32`/`f64`.

```arx
@<T: i32 | i64 | f64>
fn first(values: sequence[T]) -> T:
  return values[0]
```

Pass a matching `list[T]`, rank-one static/runtime tensor, or typed numeric
Series directly. No flattening or conversion to `f64` occurs; large integers
remain exact. Nullable Series require `sequence[nullable[T]]`: explicitly fill
or filter nulls for a nonnullable consumer. NaN and infinity remain floating
values; algorithms needing finite input must check them. See the executable
`examples/numeric-sequences.x` for inferred/explicit calls, nested template
types, and nullable input. Ranges are not contiguous borrowed storage;
materialize them explicitly with `list(range(...), max_items=N)` for these
calls.

Adapters live through the call or iteration, including exceptional exits. Lists
borrow their owner; tensors pin their owner and preserve strides; Series retain
independent zero-copy chunk snapshots so subsequent alias replacement does not
invalidate the view. Sequence descriptors cannot be returned, stored, captured
by a generator, reassigned, or used to mutate the source. Materialize an owned
result instead:

```arx
owned: list[i64] = list(values, max_items=1000)
```

`list(input, max_items=N)` copies nonnullable numeric values once, including
lazy ranges. Sized inputs may omit the bound; exceeding a supplied nonnegative
bound raises `ValueError` without publishing a truncated list. Allocation sizes
remain overflow-checked. Nullable storage is deliberately not supported in owned
lists; fill/filter first.

IRx single-pass generators are **not** sequences and require `max_items`.
Materialization probes at most `N + 1` items to detect excess, releasing partial
output and owned temporary frames on failure. Consumption is not rolled back.
Named frames remain owned by their lexical owner, but the acquired cursor is
closed on success, early transfer, or failure. A second acquisition, including
nested consumption, raises `RuntimeError`; an acquisition failure caught inside
an active loop does not close that loop's cursor. Arx source-level generator
declarations are still unsupported; this iterator workflow is available to
ASTx/IRx hosts, not new Arx `yield` syntax.

## Tensors

Fixed-shape tensors use one or more integer dimensions:

```arx
fn pick(grid: tensor[i32, 2, 2]) -> i32:
  return grid[1, 0]

fn main() -> i32:
  grid: tensor[i32, 2, 2] = [[1, 2], [3, 4]]
  return pick(grid)
```

Rules:

- supported elements: signed/unsigned 8-64-bit integers, `f32`, and `f64`
- literals must be rectangular and match the declared shape
- indexing supplies one index per static dimension
- variables, fields, and returns require at least one static dimension
- Tensor storage is readonly in the current implementation

`tensor[T, ...]` accepts runtime shape/stride metadata at a function or extern
parameter boundary:

```arx
fn accept(values: tensor[i32, ...]) -> none:
  return none
```

Indexing uses runtime rank, shape, strides, and offset. All indices must be
nonnegative and in bounds, including dynamic indices into static-shaped tensors.
Rank mismatch and invalid metadata fail before reading; byte-offset arithmetic
is overflow-checked. Rank-one tensors also support `len` and ordered iteration.

## DataFrames and Series

```arx
fn main() -> i32:
  rows: dataframe = dataframe({
    id: [1, 2, 3],
    score: [0.5, 0.8, 1.0],
  }, schema={"id": i32, "score": f64})
  scores: series[f64] = rows.score
  ids: series[i32] = rows["id"]
  print(rows.ncols())
  return cast(rows.nrows(), i32)
```

Rules:

- columns support signed/unsigned numeric, Boolean and string values
- nullable columns use `T | none`; date/time/timestamp columns can be populated
  through literal constructors or checked RecordBatch conversions
- the constructor accepts list-literal columns with equal row counts; it does
  not add implicit signed-to-unsigned coercion
- a `schema=` mapping defines column names, order, types and nullability.
  `dataframe(schema={"id": i64})` creates an empty, one-column table
- statically known columns use `rows.name` or `rows["name"]`
- `nrows()` and `ncols()` return `i64`
- `dataframe` supports runtime-schema locals, parameters and returns, preserving
  rich Arrow types/metadata through RecordBatch casts; its columns cannot be
  accessed statically by name or silently narrowed

Use `read_csv` / `write_csv` from `stdlib.csv` and `read_parquet` /
`write_parquet` from `stdlib.parquet` for file I/O. Reads return independently
owned runtime-schema frames; writes borrow frames and check finalization. No
format-specific DataFrame methods or `to_*` aliases are added. `CSVStream` and
`ParquetStream` in those modules support explicit streaming via `frame()` and
`write(frame)`.

`Schema`, `BatchBuilder`, `RecordBatch` and IPC remain in `stdlib.arrow`. File
workflows and format-specific safety limits live in [CSV](csv.md) and
[Parquet](parquet.md); exact casts follow the shared conversion contract below.

`IPCReader.next()` advances one batch; `batch()` and `schema()` return
independent snapshots. `open_file` selects IPC file format, `open_stream`
selects streaming format at a path, and `connect` exchanges IPC streaming bytes
over TCP. Writers reject schema mismatches, including metadata and nullability.
Check `is_null` before typed getters. Objects close on their last scoped
reference; explicit `close()` is idempotent. See the
[interoperability workflow and ownership contract](../apache-arrow.md#compiled-arx-interoperability-stdlib-arrow).

Previously, `rows: dataframe[id: i64]` placed the column type in the annotation.
Write `rows: dataframe = dataframe(schema={"id": i64})` to create a zero-row
frame. The schema must contain at least one column. File readers and function
signatures also use bare `dataframe`.

## Checked DataFrame conversion

`dataframe(frame, schema={"id": i64})` and
`dataframe(batch, schema={"id": i64})` assert exact names, order, physical
types, and every chunk's reachable nullability. They do not project, coerce,
fill nulls, or infer compile-time types. Metadata and independent ownership are
preserved; `cast(frame, RecordBatch)` bridges back to batch APIs. Runtime-schema
frames preserve rich Arrow data without permitting unchecked static column
access.

Fixed-row-count casts, owned globals, generator locals, aggregate-owned fields,
and arbitrary DataFrame FFI are unsupported. See
[parameterized schemas](#parameterized-static-dataframe-schemas) for nested
nullability and exact physical parameters. File-format restrictions still apply
independently of what an in-memory frame can hold.

## Runtime boundary

IRx activates native Arrow features only when lowering requires them. Generated
LLVM calls opaque C ABI functions; Arrow C++ object layouts and ownership do not
leak into LLVM structs or Arx syntax.

See [Native Apache Arrow Support](../apache-arrow.md) for arrays, Arrow C Data,
RecordBatch IPC, and current interoperability details.

## Nullable scalars and Series expressions

Use `nullable[T]` or `T | none` to annotate a nullable scalar. Both forms store
a fixed-width numeric or Boolean scalar plus a validity bit. The two spellings
work in variable, field, parameter, return, and type alias annotations.
`none | T` and `T | none | none` are equivalent. Use a single spelling for each
payload, such as `nullable[i64]` or `i64 | none`. Use `series[T | none]` for a
nullable column. Indexing a nullable column returns `nullable[T]`, and indexing
a non-nullable column returns `T`. Indices are zero-based. Negative or
out-of-range indices fail at runtime.

````arx
```
title: Nullable column expressions
```
fn main() -> i32:
  frame: dataframe = dataframe({x:[1, none, 3]}, schema={"x": i32 | none})
  doubled: series[i32 | none] = frame.x + frame.x
  missing: i32 | none = doubled[1]
  assert is_null(missing)
  assert fill_null(doubled[2], 0) == 6
  filled: series[i32] = fill_null(doubled, 7)
  assert filled[1] == 7
  empty: nullable[i32] = none
  assert is_null(empty)
  return 0
````

Supported operators are `+`, `-`, `*`, `/`, `==`, `!=`, `<`, `<=`, `>` and `>=`.
Numeric operands use IRx common-type promotion. Column casts are checked; values
that cannot be represented by the promoted type fail explicitly. Series/scalar
operations broadcast the scalar. Series/Series operations require equal lengths.
Integer arithmetic is checked: overflow and division by zero fail instead of
wrapping. Null operands produce null outputs, including comparisons. Boolean
`and` and `or` propagate nulls strictly, not with Kleene semantics. These
operations are eager, not short-circuiting.

`is_null` returns `bool` for a nullable scalar or a non-nullable Boolean Series
mask. `fill_null(value, replacement)` eagerly evaluates a matching non-null
scalar replacement and returns a non-nullable scalar or Series. Nullable scalars
cannot implicitly become non-nullable values or conditions. Nullable scalar
globals support numeric/Boolean literal or `none` initializers. Direct `none` is
accepted in nullable declarations, assignments, returns, and function
arguments/defaults. It never implicitly fills a non-nullable value.

These scalar operations currently cover `i8`–`i64`, `u8`–`u64`, `f32`, `f64` and
`bool`. String, temporal, decimal and nested Series retain their data and schema
but cannot yet be indexed into language scalars or used in these operators.
Unary `+` and checked `-` support signed numeric values; Boolean `!`/`not`
invert validity-preserving masks. Unsigned negation requires an explicit cast.
Word `not` binds below comparisons, as in `not frame.x == 3`; see the
[Boolean evaluation contract](specification.md#boolean-evaluation). Remainder
`%` is scalar-only and is rejected for nullable values and Series.
`column[start:stop:step]` follows Python's bound clipping and negative-stride
rules; omitted bounds are allowed and a zero step fails. Slicing, `is_null` and
`series_count` also work on rich column storage.

`series_sum`, `series_min`, `series_max`, `series_mean`, `series_any` and
`series_all` skip nulls and return nullable scalars: empty/all-null input has a
null result. `series_count` returns the non-null count as `i64`. Integer sums
use checked `i64`/`u64` accumulators; floating sums and means return `f64`.
Boolean reductions require Boolean columns.

`column[index] = value` updates a mutable numeric/Boolean Series binding with
bounds, type and nullability checks. Aliases of that handle observe updates; the
originating DataFrame and previously computed/sliced Series do not. Construction
completes before publication, so failed updates leave the old column intact.
Concurrent access to a mutated handle is unsupported. Updates are statements,
not value-producing assignment expressions.

Returned Series own independent references; temporary columns and aliases are
released by normal scope-lifetime cleanup.

## Parameterized static DataFrame schemas

Checked RecordBatch casts additionally accept:

- `decimal128[precision, scale]` and `decimal256[precision, scale]`.
- `timestamp["unit"]`, `timestamp["unit", "timezone"]`, and `time["unit"]`, with
  units `s`, `ms`, `us` or `ns`.
- `binary`, `binary[positive_size]`, `large_binary`, and `large_string`.
- `arrow_list[T]`, `large_list[T]`, and `fixed_list[T, positive_size]`.
- `dictionary[index_type, value_type]` (unordered).
- `arrow_map[key_type, value_type]` and `arrow_struct[name:T, ...]`.

For example,
`dataframe(schema={"amount": decimal128[12, 3] | none, "items": arrow_list[nullable[i32]] | none})`
declares nullable decimal and list columns. Nested children are non-nullable
unless wrapped in `nullable[T]`; this wrapper models child nullability even for
types that cannot be language scalars. Map keys cannot be nullable.

Use these descriptors in a constructor schema or a checked RecordBatch
conversion. Casts check names, order, exact physical parameters and nested
nullability; non-nullable top-level columns also check actual batch null counts.
They do not rescale decimals, change time units, or decode dictionaries
implicitly. Input schema and field metadata are preserved.

Unparameterized `time` uses time64 microseconds. Both `timestamp` and `datetime`
columns use timezone-naive timestamp microseconds. Preserve an explicit Arrow
timezone or use a different unit with a parameterized timestamp schema or
checked Arrow import. See [Temporal scalars](built-in-types.md#temporal-scalars)
for runtime parsing and the scalar timestamp contract.

Rich DataFrame literals use the declared schema rather than inference. Decimal
cells use exact strings or integers (not binary floats); binary cells use UTF-8
strings, with fixed widths checked in bytes. Parameterized temporal cells use
integer storage units, without timezone conversion. Lists use nested lists;
structs use positional lists matching declared field order; maps use lists of
`[key, value]` pairs. Dictionaries encode literal values with checked index
capacity. Nested nullability, widths, precision, scale and shape are validated
during semantic analysis. Lowering embeds validated Arrow IPC bytes, not a
Python interpreter or handwritten serialization format. Standalone rich scalar
variables remain unsupported.
