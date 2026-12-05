# Classes

Fields start with their names and accept inline declaration modifiers. Methods
keep `fn name(...)`, with an optional group after `->`:
`fn calculate(value: i32) -> public static :: i32:`. The group modifies the
method declaration, not the return type. Parameter `var`/`const` modifiers
remain independent.

## Class Syntax

```arx
class Counter(BaseCounter, Audited):
  version: public static const :: int32 = 1

  value: int32 = 0

  internal: private :: int32 = 1

  fn get(self) -> int32:
    return self.value

  fn process(self, x: int32) -> protected :: int32:
    return x + 1
```

Class visibility and abstractness follow the class name and optional bases:

```arx
class Shape :: public abstract:
  fn area(self) -> public abstract :: float64
```

Template methods retain `@<...>` prefixes on their own lines before `fn`. Method
modifiers move into the return tail:

```arx
class Math:
  @<T: i32 | f64>
  fn identity(value: T) -> public static :: T:
    return value
```

## Generic classes

Declare class parameters on a separate line with `@<...>`. A bare `T` has the
same meaning as `T: Type`. Use `T: i32` to require that exact type,
`T: i32 | i64` to allow either type, and `N: Value[i32]` for a compile-time
integer in the signed 32-bit range. Method parameters introduced by a second
`@<...>` have their own scope and must have distinct names from class binders.

```arx
@<T>
class Box:
  item: T

  fn __init__(self, item: T) -> none:
    self.item = item

  fn get(self) -> T:
    return self.item

fn example() -> i32:
  first: auto = Box<i32>(7)
  second: Box[i32] = Box(8)
  return first.get() + second.get()
```

In `Box<i32>(7)`, the compiler selects the layout from `i32` and checks the
initializer against `7`. The type annotation is spelled `Box[i32]`. Omit the
static arguments on a constructor when its local destination specifies the same
class and all its arguments. With `auto`, supply the arguments explicitly. An
explicit selection must satisfy the destination's ordinary assignment rules.
Renamed imports and qualified names such as `pkg.Box<i32>(7)` select the class
in its defining module.

### Specializing a base

```arx
@<A, B, N: Value[i32]>
class Pair:
  first: A
  second: B

  fn width(self) -> i32:
    return N

@<X, Y>
class Swapped(Pair<Y, X, 4>):
  tag: i32

class IntPair(Pair<i32, i32, 4>):
  tag: i32
```

Supply every argument of a generic base, even if the derived header uses the
same parameter names. Each position can fix, forward, repeat or nest a type. For
example, `Pair[bool, i64, 2]` can occupy one type position in a base list. The
compiler checks forwarded domains at the declaration. Every permitted type or
integer must fit its base slot. `IntPair()` needs no static arguments.
`Swapped<i32, bool>()` inherits `first: bool` and `second: i32`. Both paths
through a diamond must agree on the specialization of their shared ancestor.
Ordinary override, visibility and initialization rules apply to the resulting
members.

## Declaring parameters locally

A class template declares its parameters in `@<...>`. Use those names in field
and method annotations. A subclass declares its own parameters and passes
arguments to the base in the base list. Importing or subclassing a generic class
never introduces its parameter names into the local scope.

````arx
```
title: Typed results for numbered attempts
```

@<RESULT>
class Attempt:
  result: RESULT

  fn read(self) -> RESULT:
    return self.result


@<ITEM>
class NumberedAttempt(Attempt<ITEM>):
  number: i32

  fn __init__(self, number: i32, result: ITEM) -> none:
    self.number = number
    self.result = result


fn main() -> i32:
  text: NumberedAttempt[str] = NumberedAttempt<str>(1, "ready")
  count: NumberedAttempt[i64] = NumberedAttempt<i64>(2, 4294967296)
  message: str = text.read()
  total: i64 = count.read()
  assert message == "ready"
  assert total == 4294967296
  assert count.number == 2
  return 0
````

`NumberedAttempt<str>(1, "ready")` binds the local `ITEM` to `str` and calls the
initializer. The explicit base `Attempt<ITEM>` binds `Attempt`’s own `RESULT` to
that same type. The inherited field `result` therefore stores a `str` and
`read()` returns a `str`. The annotation `NumberedAttempt[str]` names that
concrete type. In the second call the initializer, field and return type all use
`i64`. The attempt number stays `i32` in both.

### Type and value parameters

A bare type parameter accepts a complete type. `Value[i64]` accepts a
compile-time integer representable as an `i64`. Inside the class, a type
parameter can annotate a field or method and a value parameter can appear in an
expression. Each distinct value selects its own specialization.

```arx
@<T, N: Value[i64]>
class Window:
  fill: T

  fn __init__(self, fill: T) -> none:
    self.fill = fill

  fn width(self) -> i64:
    return N


fn example() -> i64:
  four: Window[i32, 4] = Window(7)
  two: auto = Window<i32, 2>(7)
  return four.width() + two.width()
```

Both constructor forms check the same specialized initializer. Supply an integer
literal or forward a bound integer parameter in a value position. The declared
width determines the accepted range.

### Statically typed method packs

A template can bind positional types with `*ARGS` and named types with
`**KWARGS`. Group them in brackets when a fixed parameter follows. Here the
group describes the inputs and `R` supplies the return type.

```arx
fn offset(base: i64, delta: i64 = 1) -> i64:
  return base + delta

@<[*ARGS, **KWARGS], R>
fn shift(*args: ARGS, **kwargs: KWARGS) -> R:
  return offset(*args, **kwargs)

@<**FIELDS>
class Shifter:
  marker: i32

  @<*INPUTS>
  fn apply(self, *args: INPUTS, **row: FIELDS) -> i64:
    return shift<[*INPUTS, **FIELDS], i64>(*args, **row)

fn example() -> i64:
  shifter: auto = Shifter<delta: i64>()
  return shifter.apply<i64>(40, delta=2)
```

The constructor binds `FIELDS` to `delta: i64`. The method call binds `INPUTS`
to one positional `i64`. Inside `apply`, the angle arguments specialize `shift`
with `[i64, delta: i64]` and `i64`. The parentheses forward the values `40` and
`delta=2`. The result is `42`. `shifter.apply<i64>(40, 2)` fails because `delta`
is keyword-only. Every named entry requires a value, and keyword expressions run
once in written order. A bound such as `**FIELDS: i32 | i64` checks each field.

Each bracket group permits fixed positions, then one optional positional pack
and one optional named pack. Separate groups like `[**LEFT], [**RIGHT]` keep
independent schemas. Passing a bare pack as a static argument preserves its
group. Spreading it inserts the entries into the surrounding list. An integer
pack such as `*DIMS: Value[i64]` can supply static extents in `Base<*DIMS>` or
integer operands in `area(*DIMS)`. In an expression, bare `DIMS` is a read-only
sequence with static storage. A class can declare
`shape: const :: sequence[i64] = DIMS`, read `len(self.shape)`, and index
`self.shape[axis]`. An empty pack retains its declared integer width.

Supply the complete static arguments for functions and methods declaring packs.
Write `<>` for an empty argument list or `[]` for one empty group. For example,
`shift<[i64], i64>(40)` forwards one positional argument and an empty keyword
pack, so `offset` supplies its default and returns `41`. Ordinary scalar
templates retain type inference.

### Schema projection and metadata

A named type pack can describe an empty frame. A field declared as
`schema: const :: Map[str, Type] = SCHEMA` holds the ordered schema for the
specialization. An individual type binder can supply `dtype: const :: Type = T`.
Both values have program lifetime and remain usable after the instance drops.

For example, a frame can expose the types it accepts before its first row
arrives.

```arx
@<**SCHEMA>
class FrameInfo:
  schema: const :: Map[str, Type] = SCHEMA

fn accepts_missing_scores() -> bool:
  frame: FrameInfo[id: i32, score: nullable[f64]] = FrameInfo()
  return frame.schema["score"].nullable
```

Here `accepts_missing_scores()` returns `true`. In a type annotation,
`SCHEMA["score"]` selects `nullable[f64]`. For example, a cursor can declare
`last_id: var :: SCHEMA["id"]` to track a processed ID using the exact type
chosen by its schema. A missing literal key fails when the class is specialized.
Labels use identifier syntax. Keys match the exact decoded Unicode spelling,
including case. Static strings must be valid UTF-8 without embedded NUL.

In an expression, `SCHEMA["score"]` gives the selected type descriptor. Use
`len(frame.schema)` to count fields and `frame.schema[key]` to look up a runtime
string. A missing runtime key raises `KeyError`. Descriptors compare by complete
type, including nested types and the declaring module of a class. Their
`.nullable` field reports whether the outer type admits `none`. Schemas compare
by ordered labels and descriptors. Both are read-only through aliases. Passing
`describe(**SCHEMA)` supplies each descriptor by keyword.

### Owned records and column selection

A class can expand a named type pack into instance fields. Each field has the
type supplied for its label. The usual class ownership rules apply to reads,
assignments and destruction.

```arx
@<[**FIELDS]>
class Record:
  **FIELDS

fn job_priority() -> i32:
  job: Record[[name: str, priority: i32]] = Record()
  job.name = "build"
  job["priority"] = 3
  return job.priority
```

For a frame declared with `@<**SCHEMA+>`, the private field
`columns: private :: Record[MapTypes[SCHEMA, MySeries]]` stores one
`MySeries[T]` per label. The compiler checks the unary template's bound for
every dtype. A method can use `for key in SCHEMA` to check its body once per
label. For example, with `**row: SCHEMA`, the expressions `row[key]` and
`self.columns[key]` have matching scalar and series element types. The frame
prepares every replacement column before publishing the new record. A failed
append leaves the row count and all columns intact. Schema loop iterations have
separate local scopes. A `break` or `continue` cannot target a schema loop.

The compiled
[frame example](https://github.com/arxlang/arx/blob/main/packages/arx/tests/arx/support/schema_frame.x)
implements these selections for `frame: MyDF[id: i64, score: f32]`.

| Expression                        | Result                                             |
| --------------------------------- | -------------------------------------------------- |
| `frame.score` or `frame["score"]` | An independent `MySeries[f32]`                     |
| `frame[["score"]]`                | `MyDF[score: f32]`                                 |
| `frame[["score", "id"]]`          | `MyDF[score: f32, id: i64]`                        |
| `frame[1:3]`                      | `MyDF[id: i64, score: f32]` with the selected rows |
| `frame.score[:1]`                 | `MySeries[f32]` with at most one value             |

Frame authors opt in with instance methods. For one label, `__columns__` accepts
the selected named template pack and returns a record containing that field. For
a list of labels, `__project__` receives the pack in selection order and returns
the corresponding frame specialization. Missing, repeated, dynamic and empty
label selections fail during semantic analysis. A declared member takes
precedence in dot syntax. Brackets can always name a column. The `__slice__`
method declares defaulted `i64` parameters named `start`, `stop` and `step`.
Written bounds are passed by name. An omitted bound uses the method’s own
default, so a frame can use its row count as the stop. The result preserves the
receiver type. This example implements unit-stride slices and rejects other
strides. Its schema requires at least one column and can describe any number of
rows, including zero.

### Static and runtime collection layouts

A class has one `@<...>` header. In `@<T: i32 | i64>`, the union specifies the
types allowed for `T`. The native collections also need to describe whether
their layout is known at compile time.

- Tensor declares `@<DTYPE, *DIMS: Value[i64]+ | ...>`. In `tensor[i32, 2, 3]`,
  `DTYPE` is `i32` and `DIMS` contains two extents. A function accepting
  `tensor[i32, ...]` knows the element type and reads the shape at runtime.
  `DTYPE` is required in both cases.
- Dataframe declares `@<**COLUMNS+ | ...>`. In `dataframe[id: i64]` the column
  name and type are known at compile time. [`read_csv`](csv.md) returns
  `dataframe[...]` because the file determines the schema.

The `+` requires at least one static entry. The optional `| ...` applies only to
that final nonempty pack. At the use site, supply the static entries or the
single `...` marker. An omitted pack and a mixture of entries and `...` are
invalid. The runtime form leaves the static pack unbound, so members cannot
require that pack. Native operations require a registered implementation.

## Modifier Rules

Class modifiers follow the header in `class Name(Base) :: public abstract:`.
Field modifiers follow the field name in `name: modifiers :: type`. Method
modifiers follow the signature in `fn name(...) -> modifiers :: type`.

Visibility is `public`, `private`, or `protected`. Fields support `static` and
`var`/`const`. Methods support `static` and `abstract`. An `extern` method
modifier parses and is rejected during semantic analysis. Declare a foreign
method as a bodyless `fn` in a
[native handle class](native-packages.md#native-handle-classes) in `.xi`.
Bodyless abstract methods in ordinary classes keep their existing meaning.
Neither `var` nor `const` modifies a method name. Parameters use
`name: [var|const ::] type` inside the existing method signature. The implicit
`self` receiver is unchanged. Class `const` fields require declaration-site
initialization, not deferred assignment in `__init__`.

`override`, `virtual`, `final`, `sealed`, `readonly`, and `inline` remain
unsupported. See the
[declaration contract](syntax.md#declarations-and-modifiers) for binding
stability, inference, and removed annotation spellings.

## Defaults

Defaults are applied during parsing and normalization, not written back as
implicit modifier groups.

- Fields default to `public` visibility and `var` binding policy.
- Methods default to `public` visibility.
- Only explicitly written modifiers are preserved as explicit metadata on the
  emitted IRx/ASTx nodes.

For example, these declarations are equivalent semantically:

```arx
value: int32 = 0

fn get(self) -> int32:
  return self.value
```

```arx
value: public var :: int32 = 0

fn get(self) -> public :: int32:
  return self.value
```

## Construction And Typed Class Values

Declared classes can be used in type annotations and construction expressions.
`Counter()` remains valid when no required initializer parameters are declared.
An optional `__init__` hook adds positional arguments, constructor keywords, and
literal defaults; an optional `__del__` hook runs at final release.

```arx
class Counter:
  version: public static const :: int32 = 3

  fn get(self) -> int32:
    return 1

class CounterFactory:
  fn make() -> public static :: Counter:
    return Counter()

fn take_counter(counter: Counter) -> int32:
  return counter.get()

fn main() -> int32:
  counter: Counter = CounterFactory.make()
  return take_counter(counter) + Counter.version
```

This surface syntax maps directly onto IRx-owned class nodes:

- `Counter` in annotations becomes `astx.ClassType`
- `Counter(...)` becomes `astx.ClassConstruct` with ordered arguments/keywords
- `Counter.version` becomes `astx.StaticFieldAccess`
- `CounterFactory.make()` becomes `astx.StaticMethodCall`

## Lifecycle Hooks

```arx
class Counter:
  value: i32 = 0

  fn __init__(self, value: i32 = 1) -> none:
    self.value = value
    return none

  fn __del__(self) -> none:
    print(self.value)
    return none

fn main() -> i32:
  counter: Counter = Counter(value=7)
  alias: Counter = counter
  counter = Counter(3)
  assert alias.value == 7
  return 0
```

The two variables initially refer to the same object; copying a reference does
not copy fields. Reassignment releases only the replaced reference. Locals,
discarded temporaries, loop-body locals, and early returns release their
references on ordinary lexical exits. Final release calls `__del__` exactly
once, then drops owned fields and frees storage. Returns preserve object
identity and can outlive the creating function. Calls borrow objects; evaluated
class arguments and receivers are pinned before later arguments can replace
fields. Rebinding a class parameter replaces its independent local reference,
not the caller's binding.

Hook rules:

- Double-underscore (dunder) method names are reserved for language protocols.
  The supported lifecycle names are `__init__` and `__del__`; unknown names such
  as `__inti__` or `__str__` are semantic errors, including on static methods.
  Lifecycle hooks cannot be declared as fields. Plain `init` and `deinit` are
  ordinary method names, not compatibility aliases. `with` uses ordinary
  `__enter__(self)` calls (including defaults) and
  `__exit__(self, success: bool) -> none`. The Boolean reports body completion,
  not Python exception arguments; exit cannot suppress failures. See
  [checked resource scopes](file-io.md#checked-resource-scopes) and the
  [IRx contract](../irx/semantic-contract.md#context-manager-contract).
- Dunders identify language-defined behavior, not private visibility or
  inheritance from a universal builtin superclass. Implementations are written
  by users; normal visibility annotations still apply.
- `__init__(self, ...) -> none` and `__del__(self) -> none` are compiler entry
  points, not ordinary callable methods. Explicit calls are rejected.
- Lifecycle hooks cannot be static, abstract, external, overloaded, templated,
  or variadic. Constructor defaults are existing scalar/string literals, not
  resource values.
- Constructor arguments bind by parameter name, excluding `self`. Unknown,
  duplicate, missing, excessive, and incompatible arguments are errors. Supplied
  expressions evaluate once in source order, including keywords.
- A class without its own `__init__` has a zero-argument constructor. Base hooks
  run with their defaults; a base requiring arguments is rejected when
  constructing the derived class. Explicit base-argument forwarding is deferred.
- Shared ancestors initialize once in canonical base-first storage order. Each
  phase initializes its declared fields before calling its own `__init__`. Final
  release reverses those phases, calling each `__del__` before dropping its
  fields in reverse declaration order. This also works through a base-typed
  reference; non-prefix multiple-inheritance views locate concrete storage.
- Inside lifecycle hooks, `self` is only a field-access receiver: it cannot be
  aliased, returned, passed elsewhere, or used to invoke an ordinary self
  method. This prevents escape during construction and resurrection during
  destruction.

These names are familiar from Python, but Arx keeps its own lifecycle contract:
normal final-reference release synchronously runs cleanup, base phases chain
automatically, and direct hook calls and resurrection are forbidden. This does
not add Python's garbage collector, `super()` chaining, `__new__`, or unwinding
after fatal errors. Ordinary operations such as `close()` remain callable and
are separate from object destruction.

Ordinary instance and static methods also accept named arguments. An instance
receiver is implicit; it cannot be supplied as a keyword. Keywords bind against
the statically selected declaration, including through inheritance and dynamic
dispatch. Values evaluate in source order, then omitted defaults in declaration
order. See [Functions](functions.md#keyword-arguments). Direct lifecycle-hook
calls remain forbidden.

## Iteration Protocol

An iterable class implements a public instance method `__iter__(self)` that
returns a cursor class. The cursor implements `__next__(self) -> T`, where `T`
is the concrete item type. An iterator that owns its current position usually
returns `self` from its own `__iter__`. A reusable collection can return a fresh
cursor on every call.

````arx
```
title: Countdown iterator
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

fn sum_countdown() -> i32:
  total: i32 = 0
  for value in Countdown():
    total = total + value
  return total
````

`for` acquires the cursor once. It stops when advancement raises the builtin
`StopIteration` or a subclass. A yielded null is an item. Other exceptions from
advancement, and exceptions from acquisition or the loop body, propagate. A loop
releases its cursor on every exit. Breaking out of a loop leaves a cursor held
by the caller at its current position.

Use `iter(value)` and `next(cursor)` to call the corresponding hooks explicitly.
`next` exposes `StopIteration` to the caller. Both methods take only `self`. To
copy numeric items into a list, call `list(value, max_items=N)`.

Use `iterable[T]` and `iterator[T]` as structural template bounds when a
function accepts multiple concrete implementations. Item types match exactly.
`iterable[T]` accepts class iterables and builtin values such as integer ranges
and lists. `iterator[T]` also requires the value itself to implement
advancement. Template calls specialize on the concrete type.

```arx
@<I: iterable[i32]>
fn sum_items(values: I) -> i32:
  total: i32 = 0
  for value in values:
    total = total + value
  return total
```

## Copying Instances

Import `copy` from `stdlib.memory` to ask a class to duplicate itself. A copy
hook is an instance method `__copy__(self)` that returns its declaring class and
takes no additional arguments. The method chooses which fields to duplicate or
share. Normal visibility and method dispatch apply.

A subclass can override the hook with its own return type. A call through a
base-typed reference dispatches to the override and keeps the base static result
type. Copying a subclass-typed value requires a hook that returns that subclass.
A missing hook is a compile-time error.

## Weak References

Import `weak`, `downgrade`, and `upgrade` from `stdlib.memory`. A `weak[T]`
handle can be stored in a class field, copied, passed, or returned. It keeps the
lifetime record available while the last strong reference destroys the payload.
A weak field can close a back-reference without forming a strong ownership
cycle. Weak handles are thread-confined.

```arx
import (weak, downgrade, upgrade) from stdlib.memory

class Counter:
  value: i32 = 42

fn read(observer: weak[Counter]) -> i32:
  current: Counter | none = upgrade(observer)
  if is_null(current):
    return 0
  return cast(current, Counter).value

fn main() -> i32:
  counter: Counter = Counter()
  observer: weak[Counter] = downgrade(counter)
  assert read(observer) == 42
  return 0
```

An empty or expired weak handle upgrades to `none`. A successful upgrade holds a
strong reference until replaced or released. Use `is_null` to check the optional
result. `cast(current, Counter)` checks that the result is live and raises
`RuntimeError` for `none`.

## Owned Fields And Boundaries

Scalar fields keep their existing behavior. Instance strings own independent
heap copies (or move fresh owned results); replacing a string field safely
releases its previous allocation. String-field reads produce owned snapshots, so
evaluated arguments, local copies, and returns survive later replacement of that
field. Acyclic class-reference fields hold strong references and default to
empty; dereferencing an empty class value reports a checked runtime error rather
than using a null pointer. Field declarations may refer to already initialized
fields through `self`.

A named receiver's `const` numeric or Boolean instance field can be borrowed
with `&`. Use a local alias or pass the borrow to a read-only scalar parameter.
The receiver remains live for the loan. Assigning to its binding requires ending
or retargeting the local alias first. Other strong handles can share the
instance and read its immutable fields.

```arx
class Tag:
  code: const :: i32 = 7

fn read(code: &i32) -> i32:
  return code

fn example() -> i32:
  tag: Tag = Tag()
  return read(&tag.code)
```

A public `File` (or lowercase `file`) field holds an ordinary class reference.
It may be initialized with `File(...)`, `open(...)`, or another File reference,
and may be replaced or shared. Empty fields use the normal checked class
reference behavior. The builtin File class itself owns one private native handle
initialized once by its compiler-provided constructor; users cannot extract or
replace that handle. Final File release invokes normal owned-field cleanup. See
the
[owned-file example](https://github.com/arxlang/arx/blob/main/examples/class-lifecycle.x)
and [file API](file-io.md). File subclassing and reopening are deferred.

An instance field can own a list of numeric, Boolean, or string elements.
Declare the field private when changing its length would invalidate a shape. In
a constructor taking `values: &list[T]`, validate the length before assigning
`self.data = copy(values)` using `copy` from `stdlib.memory`. The caller keeps
its list. Assignment of the class reference shares the instance. A fresh list or
an owned local moves into the field. A successful replacement releases the
previous buffer. Use `len(self.data)` and `self.data[index]` for direct reads,
or `copy(self.data)` for a list that can outlive the receiver. Failed
construction releases the initialized buffers.

This reference-counted subset is synchronous and non-atomic. Cyclic field-type
graphs are rejected conservatively, including edges through assignable subtypes,
even if a particular program would not create a cycle. Class values in
containers/unions/struct fields, owned globals/statics, generator capture, and
nested list, Arrow, and other resource aggregate fields are unsupported.
Package-owned native classes use the handle ABI described above. Weak references
use `downgrade` and `upgrade` from `stdlib.memory`. There is no garbage
collector, resurrection, explicit deletion, or thread-safe reference counting.

Allocation and empty-reference failures use `ARX-RUNTIME-CLASS-001`. Checked
compiler-local construction failures release initialized fields, run only
completed base-phase destructors, and free partial storage. Native field-release
errors preserve the first error while continuing remaining field releases and
freeing the object. Generated calls propagate exceptions through those cleanup
edges; an implicit destructor failure preserves an existing primary exception.
Unrecoverable native failures do not promise cleanup. See the
[exception boundary](../support-matrix.md#exception-capability-boundary).

## IRx Alignment

Arx now emits IRx/ASTx nodes directly instead of maintaining a separate Arx
class AST layer. This is a hard repository boundary: new AST node types or new
lowering behavior for class features belong in IRx/ASTx, not in Arx.

- `class` declarations lower into `astx.ClassDefStmt`.
- Base classes become `astx.ClassType` entries.
- Fields become `astx.VariableDeclaration` with visibility and mutability set
  directly, plus `is_static` when present.
- Methods become `astx.FunctionDef` plus `astx.FunctionPrototype`, with
  visibility set directly and `is_static`, `is_abstract`, or `is_extern`
  attached to the prototype when written.
- Instance member syntax like `self.value` lowers into `astx.FieldAccess`.

This keeps Arx syntax aligned with the IRx semantic boundary while preserving
explicit modifier intent on the same nodes that later lowering consumes.

A runtime-schema `dataframe[...]` method parameter also accepts a statically
typed DataFrame, without converting its data. An exact static-schema overload
wins if present. This permits `CSVStream.write(frame)` and
`ParquetStream.write(frame)` for both kinds of frame; it does not permit
implicit narrowing or general numeric conversion-ranked overloads.

Method overloads can share value parameters when their template bounds differ. A
call with explicit type arguments considers only template overloads whose bounds
accept those types. Calls without type arguments infer template types from the
value arguments and prefer an ordinary method when equally good matches exist.
Multiple eligible overloads of the same rank are ambiguous.

## Native list and set bases

A subclass of `list` or `set` declares its own parameters and passes the element
type to its base. For example, `History[i32]` binds `ITEM` to `i32` in this
declaration.

```arx
@<ITEM>
class History(list<ITEM>):
  count: i32 = 0

  fn record(self, item: ITEM) -> none:
    self.append(item)
    self.count += 1
```

Each instance starts with an empty collection. Assigning a subclass value shares
the instance, including its fields and collection. To give `stdlib.memory.copy`
independent subclass semantics, define `__copy__` and initialize both the new
instance's collection and its fields. The inherited `set.copy()` method returns
an independently owned base set.

A named subclass instance can be passed to a compatible `&list[T]`, `&&list[T]`,
`&set[T]` or `&&set[T]` parameter. The call pins the instance and releases its
loan on return or exception. Shared reads can coexist. Conflicting access
through an alias raises `RuntimeError`. Releasing the last strong reference also
releases the embedded collection.
