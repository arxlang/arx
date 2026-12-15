# ArxEP 0002 — Templates and type annotations

- **Author** Ivan Ogasawara
- **Status** Accepted
- **Type** Standards Track
- **Created** 2026-12-09
- **Resolution** [Accepted for implementation by the author in PR
  #325][decision] without the
  [usual seven-day community final call](workflow.md#call-for-acceptance).

## Abstract

An annotation states what its consumer may rely on. A function taking `Box` can
accept any box. One taking `Box![T]` can use the same `T` in its result. A list
of `callable![..., i32]` may hold handlers with different inputs. Every normal
return yields an `i32`. A consumer asking for a stronger promise must have
static evidence or perform a checked operation at runtime. Widening an
annotation preserves the underlying value, its ownership and its obligations.

The outermost `![` opens a type context. Classes, methods and functions use it
to declare template parameters. An annotation such as `Box![str]` and an
explicit call such as `Box![str]("arx")` use it to supply arguments. Nesting
uses ordinary brackets, as in `list![callable[..., i32]]`. A union can open its
own context with `![i16 | i32]`. Simple types such as `i32` stand alone.
Callable inputs come first and the result comes last. The examples below
describe the accepted design. The current compiler does not yet implement the
new syntax.

## Motivation

An author writing a box wants its getter to return the type of the stored item.
Here is the same declaration at the design baseline and under the proposal. In
the current spelling, the author must repeat the interpolation syntax every time
the type is mentioned. [Current class contracts][classes]

**Current Arx**

```arx
@<Item>
class Box:
  item: @{Item}

  fn __init__(self, item: @{Item}) -> none:
    self.item = item

  fn get(self) -> @{Item}:
    return self.item
```

**Proposed Arx**

```arx
class Box![Item]:
  item: Item

  fn __init__(self, item: Item) -> none:
    self.item = item

  fn get(self) -> Item:
    return self.item
```

For `word: Box![str] = Box("arx")`, `word.get()` returns a string. If the author
changes the initializer to `Box(7)`, the destination still requires a box of
strings and the compiler reports the mismatch. The scoped name `Item` connects
the constructor, field and getter. It never substitutes source text.

Python's type parameter syntax provides the model for **where a name is declared
and where it is visible**. In Python, `class Box[T]` and
`def identity[T](value: T) -> T` both introduce a scoped type name. Arx would
use its own `fn` syntax, its own callable promises, and its own build-time and
runtime checks. Python's runtime does not enforce its type annotations. [PEP
695][pep695] · [Python typing reference][typing]

## Proposal

### Using the change

All examples in this section use proposed syntax. They are fragments with
ordinary Arx values and calls so reviewers can trace each promise to its use.
Start with [settings](#settings-with-fixed-fields),
[callable objects and endpoint registries](#mycallable-and-endpoint-registries),
or [tensor shapes and element types](#mytensor-and-shape-promises).

#### Settings with fixed fields

A service accepts an integer retry count and a Boolean flag. The class owns both
field types. Its caller only supplies their values.

```arx
class Settings:
  retries: i32
  strict: bool

  fn __init__(self, retries: i32, strict: bool = false) -> none:
    self.retries = retries
    self.strict = strict


fn retry_count(settings: Settings) -> i32:
  return settings.retries
```

`retry_count(Settings(4))` returns `4`. `Settings(strict=true, retries=4)` also
works. `Settings(retries="four")` fails at build time. There is no template on
this class. If an application genuinely needs different count types, its author
can declare `class Settings![Count]` with `retries: Count` and use the same name
in the constructor. An arbitrary collection of named fields cannot supply types
for other declarations in this design.

#### Scoped types in functions and methods

**A function can be generic without a generic class.** In the first function,
each call determines `Item` from the supplied value. The second function has the
same shape and deliberately accepts only a string.

```arx
fn identity![Item](value: Item) -> Item:
  return value


fn word_length(value: str) -> i64:
  return len(value)
```

`identity("arx")` returns `"arx"`. Calling `word_length(7)` is a build-time
error. A concrete alias such as `type WordBox = Box![str]` gives the specialized
type another name. A nested annotation such as `Box![list[i32]]` stores one list
whose elements are integers.

**A bare box and a generic box make different promises.** A function declared
`fn transform(box: Box) -> Box` may receive a string box and return an integer
box. A declaration `fn transform![T](box: Box![T]) -> Box![T]` promises to
preserve the element type. The following operations take place inside a function
receiving a bare `box: Box`.

| Operation                                | Outcome                                                                                  |
| ---------------------------------------- | ---------------------------------------------------------------------------------------- |
| `raw: auto = box.get()`                  | Reads the element as `Any` and retains its value and type.                               |
| `word: str = box.get()`                  | Checks the element and raises `TypeError` if it is incompatible.                         |
| `box.item = 7`                           | Build-time error. This reference can also designate a string box.                        |
| `ints: Box![i32] = cast(box, Box![i32])` | Checks the specialization. On success, `ints.item = 7` is a valid write to the same box. |

For a write that works for every element type, use
`fn replace![T](box: Box![T], value: T) -> none` and assign `box.item = value`.
A failed narrowing leaves the box and its aliases untouched.

**Generic storage is invariant.** For a given generic class, assignment between
fully specified specializations requires identical type arguments after alias
resolution. Mutable collections follow the same rule, including nested types.
With `ints: Box![i32] = Box(7)`, the assignment `wide: Box![i64] = ints` is a
build-time error even though an individual `i32` can widen to `i64`. Writing a
large `i64` through `wide` would violate the original box. Likewise, a
`list![Dog]` cannot be assigned to `list![Animal]` even if `Dog` derives from
`Animal`: an alias could insert a different animal. A separate, explicitly
constructed list of animals is valid. `Box![Any]` is a concrete specialization,
not the bare `Box` view.

Ordinary inheritance is unaffected: a derived class can satisfy its declared
specialized base after substitution. A bare or partially specified view may hide
arguments, as with `MyTensor![i32]`, but cannot change a known argument, grant
additional mutation rights or implicitly copy the value. These rules are
independent of the input and result variance of callable signatures. An
individual compatible handler can enter a registry; that does not make two
differently typed mutable registries assignable.

**A method can introduce one more type.** In this proposed addition to
`Box![Item]`, the argument to `convert` has the enclosing class's `Item`. The
callback's result determines the method's `Out`.

```arx
  fn map![Out](self, convert: callable![[Item], Out]) -> Box![Out]:
    mapped: Box![Out] = Box(convert(self.item))
    return mapped
```

With the string box above, `size: Box![i64] = word.map(word_length)` produces a
box containing `3`. A callback taking an integer and returning an `i64` still
fails at build time. The method actually calls `convert(self.item)`, so its
input matters as much as its output.

**A constructor can need an explicit type.** This list starts empty, so its
arguments give the compiler no element type. The base supplies an ordinary
inherited method. A multiline header uses two spaces for each continued item and
each block level. Closing delimiters align with the declaration. [ArxEP 0001,
source files and modules][indent]

```arx
class MyBaseClass:
  fn version(self) -> i32:
    return 1


class MyList![
  T
](
  MyBaseClass
):
  items: list![T]

  fn __init__(self) -> none:
    self.items = []


fn make_empty![T]() -> MyList![T]:
  return MyList![T]()


fn list_example() -> none:
  items: MyList![i32] = MyList![i32]()
  more: auto = make_empty![i32]()
  assert more.version() == items.version()
```

In `items: MyList![i32] = MyList![i32]()`, the left side states a promise and
the right side constructs the value. `more: auto = make_empty()` would fail
because neither a call argument nor the destination supplies `T`. The same
spelling works on a method: `word.map![i64](word_length)` fixes `Out` before
checking the callback.

#### MyCallable and endpoint registries

**A class can define its own callable type.** The header of `MyCallable` exposes
exactly one type argument. The constructor takes a value of that type. The
instance accepts a string when called.

```arx
class MyCallable![Result]:
  answer: Result

  fn __init__(self, answer: Result) -> none:
    self.answer = answer

  fn __call__(self, query: str) -> Result:
    return self.answer


class WordLength:
  fn __call__(self, query: str) -> i64:
    return len(query)
```

`status: MyCallable![i32] = MyCallable(200)` stores an integer.
`status("health")` returns `200`, and `status(200)` fails its string parameter
check. Both `word.map(status)` and `word.map(WordLength())` have enough
information to infer an output type. The second class exposes no slots.
`WordLength![i64]` would therefore be invalid. Neither class needs an annotation
method or a second declaration of its call parameters.

**Register two implementations of the same endpoint contract.** A lookup can
select either a configured response or a calculation. In this example a route
name and the query passed to its handler are two different strings.

```arx
type QueryHandler = callable![[str], i64]


fn dispatch(routes: &dict![str, QueryHandler], path: str, query: str) -> i64:
  handler: QueryHandler = routes[path]
  return handler(query)


fn route_examples() -> none:
  fixed: MyCallable![i64] = MyCallable(200)
  routes: dict![str, QueryHandler] = {"status": fixed, "length": WordLength()}
  assert dispatch(&routes, "status", "arx") == 200
  assert dispatch(&routes, "length", "arx") == 3
```

Both entries accept a string and return an `i64`. An endpoint that instead
requires an integer cannot enter this table, even if it also returns `i64`. The
error belongs at insertion, before a request reaches that endpoint. A parameter
declared `MyCallable![i64]` would specifically require an instance of that class
or a compatible subclass. The structural `QueryHandler` alias also admits
`WordLength()`.

**Keep only the common result when inputs differ.** This list accepts two
handlers that return an `i32`. Only one accepts a zero-argument call.

```arx
fn ready() -> i32:
  return 1


fn score(query: str) -> i32:
  return 7


fn call_without_input(handler: callable![..., i32]) -> i32:
  return handler()


fn run_ready(handler: callable![[], i32]) -> i32:
  return handler()


fn handler_list() -> none:
  handlers: list![
    callable[..., i32]
  ] = [ready, score]
  assert call_without_input(handlers[0]) == 1
  assert handlers[1]("arx") == 7
```

Calling `call_without_input(handlers[1])` raises a catchable `TypeError` before
entering `score`. Passing `score` to `run_ready` fails at build time at the
binding. Passing `ready` succeeds and the call returns `1`. An entry declared to
return `i64` fails the list's result contract at insertion. [Current list
fixture][handler-list]

**Discard mixed results at a plugin boundary.** This runner cares only that each
hook can handle the event. It discards the result of the actual call.

```arx
fn echo(event: str) -> str:
  return event


fn notify(hook: callable, event: str) -> none:
  hook(event)


fn plugin_examples() -> none:
  status: MyCallable![i32] = MyCallable(200)
  hooks: dict![str, callable] = {"status": status, "echo": echo}
  notify(hooks["status"], "startup")
  notify(hooks["echo"], "startup")
```

The first invocation discards an integer and the second discards a string. If
registration must guarantee that every hook accepts the event, declare the
entries and the runner's parameter as `callable![[str], Any]`. Now a hook that
requires an integer fails at registration. Both forms let the runner ignore the
result. To keep an integer result from the bare table, a caller can state the
required type immediately or recover it later.

```arx
fn read_status(hooks: &dict![str, callable], path: str) -> i32:
  code: i32 = hooks[path]("startup")
  return code


fn read_status_later(hooks: &dict![str, callable], path: str) -> i32:
  raw: auto = hooks[path]("startup")
  code: auto = cast(raw, i32)
  return code
```

For the two hooks above, either reader returns `200` for `"status"`. For
`"echo"` the hook runs once and the result check fails. Even the string `"200"`
would fail an `i32` check. The same rule applies to a user-defined `Reply`. A
caller can use `reply: Reply = handler(request)` or keep the `Any` and write
`cast(raw, Reply)` later. A missing key fails at lookup. A present hook with
incompatible arguments fails before the target body runs.

**Choose an overload before storing a function value.** Here `parse` is a
callable object with two overloads. Both return integers, so the result alone
cannot select the target.

```arx
class Parser:
  fn __call__(self, value: bytes) -> i32:
    return 1

  fn __call__(self, value: str) -> i32:
    return 2


fn parser_example() -> i32:
  parse: auto = Parser()
  parse_bytes: callable![[bytes], i32] = parse
  parser: callable![..., i32] = parse_bytes
  return parser(bytes([97, 114, 120]))
```

This returns `1`. Binding the overload group directly to `callable![..., i32]`
or `callable` is ambiguous here. Report both candidates at that binding. After
widening `parse_bytes`, the selected target still accepts bytes. `parser("arx")`
fails its argument check and cannot switch to the string overload. There is no
standalone `parse![[bytes], i32]` expression. C++ also uses the destination type
to select a function from an overload set. In Arx the full callable annotation
selects the entry at binding. [Current overload selection][overload] · [C++
overload sets][cpp-overload]

#### Typed positional and keyword arguments

**Function parameters can accept any number of similar values.** These free
functions bind one type each. The rest parameters describe the arguments that
reach the body.

```arx
fn pipe![Item](value: Item, *steps: callable![[Item], Item]) -> Item:
  result: var :: Item = value
  for step in steps:
    result = step(result)
  return result


fn all_pass![Item](value: Item, **checks: callable![[Item], bool]) -> bool:
  for name in checks:
    if not checks[name](value):
      return false
  return true


fn twice(n: i32) -> i32:
  return n * 2


fn positive(n: i32) -> bool:
  return n > 0
```

For `n: i32 = 3`, `pipe(n)` returns `3` and `pipe(n, twice, twice)` returns
`12`. `all_pass(n, quantity=positive)` returns true.
`all_pass(n, quantity=twice)` fails because the callback returns an integer. The
caller chooses the label `quantity`. For a fixed keyword such as `limit`,
declare an ordinary named parameter with its own type and default.

**A wrapper can forward an unknown call.** Use `*args` and `**kwargs` on
ordinary parameters and unpack them at the call. This wrapper can forward a
selected target without declaring callable signature packs in a template.

```arx
fn search(query: str, limit: i32 = 10) -> i32:
  return limit


fn another(query: str, limit: i32 = 20) -> i32:
  return limit


fn invoke(target: callable, *args: Any, **kwargs: Any) -> Any:
  return target(*args, **kwargs)


fn forwarded_limits() -> none:
  first: i32 = invoke(search, "arx")
  second: i32 = invoke(another, "arx")
  explicit: i32 = invoke(search, "arx", limit=5)
  assert first == 10 and second == 20 and explicit == 5
```

A typed client can promise both forms of the search call with one annotation.

```arx
type Search = callable![[str, limit: i32 = ...], i32]


fn use_search(handler: Search) -> tuple![i32, i32]:
  return handler("arx"), handler("arx", limit=5)
```

`use_search(search)` returns `(10, 5)` and `use_search(another)` returns
`(20, 5)`. The marker `= ...` promises that the keyword can be omitted. The
selected interface supplies its default. No ellipsis value is passed. Removing
the default from the implementation makes it ineligible for `Search`. Removing
the marker from the **annotation** makes `limit` required at calls through that
annotation. With just `callable![[str], i32]`, the client is entitled to the
one-positional-argument call. Both implementations satisfy it.

Forwarding preserves the direct call through the same selected interface.
Evaluate the callee and supplied expressions once in source order, validate
binding, then evaluate omitted defaults in parameter declaration order. An
override may change parameter names and defaults. A method selected through a
base reference keeps the base interface's labels and defaults before dispatch to
the override. The existing fixture's `base.read(b=7)` returns `47`; the
equivalent forwarded invocation must also return `47`. [Override
fixture][override-defaults]

A direct `search("arx", 5, limit=6)` fails at build time. With
`invoke(search, "arx", 5, limit=6)`, the outer arguments bind to the broad
wrapper. The duplicate raises `TypeError` when binding to `search`, before any
target default or body runs. This is the cost of giving up the current wrapper's
static signature capture. [Forwarding fixture][forward] · [Duplicate
diagnostic][diagnostics] · [Python callable defaults][callables]

#### MyTensor and shape promises

This library class stores one fill value and a two-dimensional shape. A caller
can ask for any `MyTensor`, an integer tensor of any shape, one with two rows,
or one with exactly two rows and three columns. All four use the same header.

```arx
type Row3 = tuple![i32, i32, i32]


class MyTensor![
  Item: Type,
  Rows?: Literal[i32],
  Cols?: Literal[i32]
]:
  fill: Item
  shape: tuple![Rows, Cols]

  fn __init__(self, fill: Item, dimensions: tuple![Rows, Cols]) -> none:
    if dimensions[0] < 0 or dimensions[1] < 0:
      raise ValueError("tensor dimensions must be nonnegative")
    self.fill = fill
    self.shape = dimensions


fn rows(t: MyTensor) -> i32:
  return t.shape[0]


fn fill_value![Item](t: MyTensor![Item]) -> Item:
  return t.fill


fn total(t: MyTensor![i32]) -> i32:
  return t.fill * t.shape[0] * t.shape[1]


fn width_of_two_rows(t: MyTensor![i32, 2]) -> i32:
  return t.shape[1]


fn as_two_rows(t: MyTensor![i32, 2, 3]) -> tuple![Row3, Row3]:
  row: Row3 = (t.fill, t.fill, t.fill)
  return (row, row)


fn example_shapes() -> none:
  tile: auto = MyTensor(7, (2, 3))
  tall: MyTensor![i32, 3, 2] = MyTensor(7, (3, 2))
  words: MyTensor![str] = MyTensor("arx", (4, 1))

  assert rows(words) == 4
  assert fill_value(words) == "arx"
  assert total(tile) == 42
  assert total(tall) == 42
  assert width_of_two_rows(MyTensor(7, (2, 5))) == 5
  assert as_two_rows(tile)[1][2] == 7
```

**How the constructor binds the dimensions.** The header introduces `Rows` and
`Cols` once. In a type position, each name describes an `i32` equal to that
instance's bound value. For `MyTensor(7, (2, 3))`, match `7` against `Item`
(inferred as `i32` here) and match the tuple against `tuple![Rows, Cols]` in
order. The first element binds `Rows = 2` and the second binds `Cols = 3`.
Because both integers are known, `auto` preserves `MyTensor![i32, 2, 3]`. A
later call uses that type directly. Every binding must also agree with any
explicit destination.

The field and parameter share the same scoped names. The assignment
`self.shape = dimensions` therefore preserves both dimensions. Reversing them in
the constructor body would fail the field check for a rectangular tensor. A
parameter written `tuple![i32, i32]` would establish only that both entries are
integers. Its spelling alone could not tell the caller which entry binds `Rows`.
The tuple field is declared in the class body and initialized once in the
constructor under this proposal.

| Case                                              | Expected result                                                                                               |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `as_two_rows(tile)`                               | Returns two rows, each containing three sevens. The inferred shape satisfies the parameter.                   |
| `as_two_rows(tall)`                               | Build-time error at the call. A three-by-two tensor also has six cells, but its rows have a different length. |
| `bad: MyTensor![i32, 2, 3] = MyTensor(7, (3, 2))` | Build-time error at construction. The destination requires two rows and the supplied tuple establishes three. |
| `as_two_rows(MyTensor("x", (2, 3)))`              | Build-time element-type error. The dimensions match.                                                          |
| `MyTensor(7, 2, 3)`                               | Build-time arity error. The constructor takes one shape tuple.                                                |

**A shape supplied at runtime.** A function can read two dimensions from an
input file and construct a tensor before it knows whether a consumer will need a
particular shape.

```arx
fn read_tile(height: i32, width: i32) -> tuple![Row3, Row3]:
  input: MyTensor![i32] = MyTensor(7, (height, width))
  return as_two_rows(input)
```

Construction checks the two integers and the constructor's nonnegative rule. For
runtime input, `as_two_rows(input)` checks the stored shape before target entry.
A two-by-three tensor succeeds. A three-by-two tensor raises `TypeError`. A
negative extent raises the constructor's own `ValueError`.

Retain each known dimension independently. For
`tile: auto = MyTensor(7, (2, width))`, `width_of_two_rows(tile)` already has
its row proof. Calling `as_two_rows(tile)` checks only that `width == 3`. With
`tuple![N, N]` as the input to a square constructor, the two occurrences must
bind the same `N`. Reject `(2, 3)` at build time. For `(height, width)` from
input, check equality before entering the constructor body. Unequal values raise
`TypeError` even if no later consumer asks for an exact size.

The shape is fixed after construction, including through a broad alias. For
example, after `alias: MyTensor = tile`, an assignment to `alias.shape` is a
build-time error. This keeps an earlier exact promise valid for every reference
to the same instance. Creating another tensor with different dimensions is
valid.

**Omission and defaults express different promises.** With the header above,
`MyTensor![i32, 2]` accepts any column count. If the author instead declares
`Cols: Literal[i32] = 3` as the final slot, the **same annotation** promises
three columns and rejects a two-by-five tensor. If both dimension slots are
required, supplying just the row count is an arity error. The bare family name
remains valid in all three designs.

Supply positional slots from left to right. A caller cannot skip `Rows` to
specify `Cols`. The header must place required slots first. Mark an omittable
slot with `?` for an unconstrained omission or with `= value` for a default.
Combining both on one slot is invalid. A default must fit its declared slot.
These rules govern type arguments. Even when both dimension slots are optional,
`MyTensor(7)` still lacks its required constructor argument. An ordinary
inferred call binds the supplied dimensions first. A default fills only an
otherwise unbound slot. Supplying an explicit type argument list, in a call or
an annotation, applies the declared defaults to omitted slots. Python also
places defaulted type parameters after required ones. The unconstrained literal
slot is a separate Arx choice. [Python type parameter defaults][defaults]

**Rank-independent parameters.** The fixed-rank `MyTensor` always has two axes.
A column-only spelling such as `MyTensor![i32, ..., 3]` is invalid. Current Arx
accepts a runtime shape on a parameter written `tensor[i32, ...]`. The proposed
spelling is `tensor![i32, ...]` with the same restriction to parameter
positions. [Built-in tensor fixture][tensor] · [Tensor parameter
rule][tensor-parameter]

That built-in tensor spelling is an existing rank-independent parameter view,
not a rule for declaring or expanding variadic user-defined templates.

For a user-defined arbitrary-rank volume, a library could instead declare one
type parameter and accept the dimensions as an ordinary integer sequence in the
constructor. Retain an immutable shape, validate nonnegative extents and the
checked extent product, and require the input length to match. An empty shape
has rank zero and one element; a shape containing one zero extent has rank one
and no elements. Neither is an unknown shape.

In this alternative, `Volume![i8]` promises the element type, not the rank.
Consumers needing an exact shape can use a fixed-rank class such as `MyTensor`
or check the runtime shape explicitly. This proposal does not introduce `*DIMS`
or a `Volume![i8, ...]` parameter view. The existing pack-based fixture requires
a deliberate migration. [Volume definition][volume] · [Rank-zero
caller][scalar-volume]

**Use both types together.** An application can ask an endpoint for the initial
value and keep the dimensions as ordinary named arguments.

```arx
fn fill_from![Item](
  source: callable![[str], Item],
  query: str,
  height: i32,
  width: i32
) -> MyTensor![Item]:
  return MyTensor(source(query), (height, width))


fn example_fill() -> none:
  score: MyCallable![i32] = MyCallable(7)
  image: MyTensor![i32] = fill_from(score, "health", height=2, width=3)
  assert rows(image) == 2
  assert fill_value(image) == 7
```

Passing `WordLength()` in place of `score` would infer `MyTensor![i64]`. A call
with that argument and an explicit `MyTensor![i32]` destination has conflicting
type requirements. Passing `ready` instead fails the callback's string-input
requirement. Neither the shape tuple nor the callback arguments require a
template pack.

### Rules and consequences

**Declaration, use and inference.** The outer `![...]` after a class, method or
function name declares scoped parameters. Its matching `]` ends that context.
Each parameter or result annotation then starts afresh. The following entries
are written inside a declaration list such as `class Box![Item: Type]`.

Template declarations have a fixed number of named slots, subject to the
optional-slot and default rules above. Variadic template parameters and pack
expansion are outside this proposal: `*ARGS`, `**KWARGS` and
`*DIMS: Literal[i64]` are not supported declarations in the proposed grammar.
Ordinary function parameters `*args` and `**kwargs` and their call-site
unpacking remain distinct, supported constructs.

| Declaration            | Argument at use               | Meaning                                                                                                 |
| ---------------------- | ----------------------------- | ------------------------------------------------------------------------------------------------------- |
| `Item` or `Item: Type` | `i32`, `str`, or another type | Binds a type.                                                                                           |
| `Item: i32 \| f64`     | `i32` or `f64`                | Restricts the choice of type.                                                                           |
| `Rows: Literal[i32]`   | An integer such as `2`        | Binds one value representable as `i32`. In an annotation, `Rows` then describes precisely that integer. |

A type name such as `i32` in the `Rows` slot, a number in the `Item` slot, or a
literal outside the `i32` range is a build-time error.

In `value: Item`, the name denotes the type bound by the enclosing declaration.
In a value expression it supplies the corresponding `Type` descriptor.
`fn declared_type![T]() -> Type` can simply `return T`. Aliases preserve
identity. Two classes named `Tag` in different modules have distinct
descriptors, as do specializations with different arguments. A type operand such
as `cast(value, Item)` refers to the bound type. [Descriptor
fixture][descriptors]

**Specialization identity survives a wider view.** A class specialization is
identified by its declaring class and canonical arguments, including bound
literals, not by its LLVM layout. For the migrated `Window` fixture,
`window: Window = Window![i32, 4](7)` must still return `4` from
`window.width()`, even though `N` is not stored as a user-declared field.
`cast(window, Window![i32, 4])` recovers the same instance; recovery as
`Window![i32, 2]` raises `TypeError`. A statically established conflicting
argument is instead a build-time error. The compiler must retain the evidence
for hidden arguments, selected implementation and final cleanup across
assignment, calls, returns and storage in `Any`. Widening never retags or
reconstructs an object. All aliases observe the original object and final
release occurs once. Runtime shape evidence may be carried by an instance; this
does not require emitting a new LLVM specialization for every runtime extent.
[Window fixture][window]

A method can use enclosing class parameters and its own fresh parameters. A
sibling method cannot see those fresh names. Diagnose an out-of-scope name at
its reference. Reject a value parameter or inner type parameter that hides an
enclosing type parameter, with locations for both declarations. Inside
`class Box![Item]`, `fn put(self, item: Item)` is valid. Both
`fn put(self, Item: i32)` and `fn put![Item](self, item: Item)` are rejected.
Capitalization has no binding or parsing power.

Infer bindings from concrete operands before choosing types for untyped
literals. For `fn identity![T](value: T) -> T`, `wide: i64 = identity(7)` can
bind `T` to `i64` using the destination. If `narrow` already has type `i32`,
`wide: i64 = identity(narrow)` binds `T` to `i32`. Ordinary lossless assignment
then widens the result. Conflicting concrete bindings fail during analysis. An
`auto` destination preserves known literal dimensions. An empty type argument
list `Box![]` is invalid. Ordinary constructor and method parameters do not
implicitly become annotation slots. [Numeric inference][numeric]

**Repeated parameters bind once across the whole signature.** In inference, each
concrete occurrence of a type parameter must agree with its other occurrences,
including inside parameterized types. Do not widen conflicting inferred types to
find a common binder. An explicitly selected type parameter may use the ordinary
argument conversion rules, but cannot change an invariant container or class
specialization. For a literal parameter, each occurrence must supply the same
integer in its declared domain. Check all known conflicts during analysis. When
literal evidence is available only at runtime, evaluate operands once in
ordinary call order and check all required equalities during argument binding,
before entering the callee. A failed check raises `TypeError`; argument
evaluation effects are not undone. The result uses that same binding, rather
than independently inferring a new one. For example, extend the fixed-rank
`MyTensor` above with this consumer:

```arx
fn shared_extent![N: Literal[i32]](
  left: MyTensor![i32, 2, N],
  right: MyTensor![i32, N, 2]
) -> i32:
  return N
```

`shared_extent(MyTensor(7, (2, 3)), MyTensor(7, (3, 2)))` returns `3`. Replacing
the second shape with `(4, 2)` is a build-time error; if those extents arrive
from input instead, the mismatch raises `TypeError` before the body. This is the
same equality rule as `tuple![N, N]` applied across arguments. General
arithmetic constraints on dimensions and variadic templates are not required.

**The parser determines where a type context begins and ends.** The opening
delimiter consists of adjacent `!` and `[` characters. A space, comment or
newline between them prevents the pair from opening a context. Newlines and
ordinary indentation are allowed inside, through the matching `]`. For example,
the handler list above has one opener across multiple lines. A separated
`Box! [i32](7)` fails at the split opener. An unclosed context reports the
missing `]` with the location of its opener.

- In a declaration, `fn first![T](values: list![T]) -> T` introduces `T` in the
  first list and uses it in a separate parameter annotation. The result is a
  simple name. Fields, variables, base types, return types, alias targets and
  the type operand of `cast(value, Box![T])` follow the same annotation rule.
- Inside an open context use ordinary type syntax. In
  `list![callable[[Request], i32]]`, the callable accepts one `Request` and
  returns an `i32`. The inner `[Request]` lists its inputs. In
  `list![callable[..., i32]]`, the inputs are unspecified. Report a redundant
  `!` in `list![callable![..., i32]]` at the inner marker. Outside an open
  context, report a missing opener at the first `[` in an annotation such as
  `value: list[i32]`.
- In a value expression, `Box![i32](7)`, `identity![i32](7)` and
  `word.map![i64](word_length)` explicitly specialize calls.
  `Box![list[i32]]([7])` constructs a box from a list literal. An inferred call
  such as `Box(7)` needs no marker. Explicit specialization in a value
  expression requires a following call. Diagnose `make_empty![i32]` without that
  call. Ordinary `routes[key](query)` indexes the table and then calls the
  result. The same parse applies to `Box[Key](x)` even when `Box` names a class.
  If the target cannot be indexed, report the error at the subscript.
  Comparisons such as `a<b>(c)` have the same parse as `a < b > (c)`.
- At the start of a value expression, prefix `!` still negates its operand. The
  existing `assert ![true, false, true][j]` indexes the Boolean list and negates
  the selected element. After a value target, `f![T](x)` explicitly specializes
  the call. At a type operand, including after `:` or `->`, `![i16 | i32]` opens
  an anonymous type context. Each choice follows from grammar position and
  source adjacency. Semantic analysis checks the chosen operation and its
  arguments. A failed check cannot change an indexed call into a specialization.
  [Negated list fixture][negated-list]

**A union is one type.** Use a single outer context for a union written in an
annotation or on the right of a type alias. It contains one complete type
expression. The `|` separates its alternatives. Simple names can be used without
grouping, as in `value: i32`. `![i16, i32]` is a syntax error at the comma and
`![]` lacks a type. Inside a named context, the union uses `|` directly. For
example, `list![i16 | i32]` allows each element to have either type.
`![list[i16] | list[i32]]` describes either of two list types. In a value
expression, `left | right` keeps its bitwise meaning.

```arx
type SmallInt = ![i16 | i32]


fn nochange(value: ![i16 | i32]) -> ![i16 | i32]:
  return value


fn preserve![T: SmallInt](value: T) -> T:
  return value
```

Both parameter and result of `nochange` could be written `SmallInt`. Its body
returns its input, while its signature permits either member as the result for
either input. The signature of `preserve` connects input and result through the
same `T`. A union alias used as a bound is equivalent to the inline
`T: i16 | i32`; resolve the alias to its alternatives before checking
membership. An `i16` argument binds `T` to `i16`, an `i32` argument binds it to
`i32`, and an `i64` argument fails at build time. A finite union bound selects
one member, not the entire union or an implicitly convertible type. An
unrestricted type parameter can still explicitly select a union as a type
argument. This preserves the existing distinction between a bound and a type
argument. [Current union parser][union-parser] · [Type bound
membership][type-bound-membership]

A class header can open two independent type contexts on one line. In
`class Flipped![Left, Right](Pair![Right, Left]):`, the first list declares two
names and the base type uses them in reverse order. If `Pair![First, Second]`
declares `first: First` and `second: Second`, then for `p: Flipped![i32, bool]`,
`p.first` is a `bool` and `p.second` is an `i32`. Returning the second member
from a function declared to return `bool` is a build-time error. An import alias
preserves the identity of the original class. [Current base
specialization][classes]

**Callable annotations express what a consumer needs.** A parameterized callable
takes two slots, the input signature and the result. A list describes the calls
the consumer may make. An unlabelled entry promises a positional argument. A
labelled entry promises a keyword. The single `...` in the input slot leaves the
signature unspecified. Write `callable![..., i32]` for a result-only promise.
The one-slot spelling `callable![i32]` is invalid.

| Proposed annotation           | Promise                                                                                                                                |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `callable`                    | The selected target checks the supplied arguments. A normal return can be discarded or kept as `Any`.                                  |
| `callable![..., Reply]`       | Every normal return yields a `Reply`. Inputs are checked against the selected target.                                                  |
| `callable![[], Reply]`        | A zero-argument call is guaranteed.                                                                                                    |
| `callable![[Request], Any]`   | One positional `Request` is guaranteed. A more specific result needs a check.                                                          |
| `callable![[Request], Reply]` | One positional `Request` is guaranteed and the caller can use its `Reply`.                                                             |
| `callable![[Request], none]`  | The handler must have a no-value return contract. A value-producing handler fails this binding even if the caller discards the result. |

A handler fits a slot if it accepts every call the slot promises and provides
its result on every normal return. For a slot that sends only `SpecialRequest`,
a handler accepting its base class `Request` qualifies. A handler returning
`DetailedReply` qualifies for a `Reply` result if `DetailedReply` derives from
it. Match scalar widths and passing modes. A required keyword `strict` must bind
under that name. Additional defaulted parameters are compatible when all
promised calls still work. [Current keyword fixture][keywords] · [Python
callable assignability][callables]

Passing modes are part of the callable promise, including when the input type is
a nested specialization. For a function `fn count(values: &list![i32]) -> i64`
returning `len(values)`, the matching annotation is
`callable![[&list[i32]], i64]`. The by-value `callable![[list[i32]], i64]` and
exclusive-borrow `callable![[&&list[i32]], i64]` annotations cannot bind that
function. A shared borrow (`&`) and exclusive borrow (`&&`) keep their ordinary
access and lifetime rules. A call through a supported borrowed signature must
acquire and release the same loan as a direct call, including on failure. A
stored callable may retain an owned receiver but cannot extend a borrow's
lifetime by erasing its signature or storing it in `Any`. A known unsupported
indirect borrow must be diagnosed at binding or analysis; a dynamically selected
target must be checked before entry, never lowered as a by-value call. The
current borrowed callable fixture rejects such conversions. Supporting them
requires evidence at the native boundary, not just accepting the annotation.
[Borrowed callable diagnostic][borrowed-callable]

At registration or replacement, reject statically incompatible handlers during
semantic analysis. When the source is a bare callable selected at runtime, check
its retained signature before publishing a stronger entry. A failed replacement
raises `TypeError` and preserves the old entry. A target declared `-> Any` can
enter an `i32` registry through an adapter that checks each result and itself
promises `-> i32`. A stored bound method keeps its selected overload and
receiver alive. [HTTP caller][http] · [Current dynamic calls][dynamic]

**Checked recovery from Any.** A typed assignment, argument, return and
`cast(raw, T)` check whether the stored value already satisfies `T`. An `i64`
containing `7` fails an `i32` recovery with `TypeError`. To request numeric
conversion, recover the `i64` first, then use the ordinary numeric cast. Nominal
subtypes satisfy their base class. Retained `none` satisfies a type admitting
`none`. Recovery as `Reply` fails.

**Cast inside templates.** Determine the operation after substituting the
statically selected type arguments for the source and target types. Between
concrete numeric types, `cast` retains ordinary checked numeric conversion
rules. A statically `Any` operand cast to a non-`Any` type instead requires
checked recovery of the retained type; it is not a request to perform a numeric
conversion based on the runtime tag. There is no implicit second conversion. A
generic body uses the same rule as an equivalent non-generic body. For example:

```arx
fn convert![Source, Target](value: Source) -> Target:
  return cast(value, Target)


fn cast_examples() -> none:
  wide: i64 = 7
  raw: Any = wide
  narrow: i32 = convert![i64, i32](wide)
  assert narrow == 7
  recovered: i64 = convert![Any, i64](raw)
  assert cast(recovered, i32) == 7
```

`convert![Any, i32](raw)` raises `TypeError`, just like `cast(raw, i32)`. The
explicit `Any` binding is not re-inferred as `i64` from the payload. An
unsupported concrete cast is a semantic error for that specialization; an
out-of-range numeric conversion follows the ordinary numeric error contract.
This avoids adding another cast form while keeping recovery distinct from
conversion. [Numeric casts][numeric-casts]

The order of checks is observable in
`reply: Reply = hooks[path](make_request())`.

| Event                 | Observable outcome                                                                                          |
| --------------------- | ----------------------------------------------------------------------------------------------------------- |
| Missing key           | Lookup raises `KeyError`. Neither `make_request` nor the target runs.                                       |
| Incompatible argument | The argument expression runs once. Binding raises `TypeError` before target entry.                          |
| Target raises         | Its original exception propagates.                                                                          |
| Wrong result          | The target runs once. Recovery raises `TypeError` after its effects.                                        |
| Owned result          | The retained value and its type evidence survive the handler and registry. The last owner releases it once. |

Discarding a no-value result succeeds. Retaining it yields `none`. Discard and
failed recovery release any temporarily owned result exactly once. Existing
owners remain valid, and putting a borrow into `Any` cannot extend its lifetime.

The router example requires lookup by a runtime string in a dictionary holding
callable receivers. Current IRx's ordinary dictionary subscript path requires a
literal dictionary. The existing list fixture covers callability independently.
The router needs both dictionary lookup and callable receiver ownership.
[Current dictionary analysis][dict-analysis] · [List fixture][handler-list]

**Values and shapes.** The header `N: Literal[i64]` binds one integer. In a type
position, `N` denotes the type of that exact integer. In a value expression,
`return N` reads the immutable integer bound for this instance or call. A value
learned at runtime is available to ordinary arithmetic. A context requiring a
compile-time constant still requires static evidence. Reading an optional slot
requires proof that it was bound. For `MyTensor`, supplying `tuple![Rows, Cols]`
to its constructor binds both dimensions even when the destination hides them.

Construction, argument passing, assignment and return enforce the same
exact-shape promise. A field supplying runtime evidence must be initialized
exactly once on every successful constructor path. Diagnose missing or repeated
initialization during analysis. A constructor that raises publishes no instance.
The field stays immutable through all aliases. Other fields, such as `fill`, can
be updated through a reference with a compatible known type. If an exact shape
can neither be proved nor checked against a retained binding or stable field,
reject the narrowing. A dataframe can continue to validate a schema at
construction. [Dataframe boundary][frame]

Python's generic constructor checking uses class-scoped names in an initializer
signature. Its `Literal[2]` denotes one particular integer. A checker can widen
an unannotated constructor's dimensions to `int`. In proposed Arx the author
writes `Literal[i32]` **in the header** to ask the compiler to retain a known
integer supplied at construction. The caller can then write `2` directly.
[Python constructors][constructors] · [Python literal types][literals]

## Alternatives

- **Keep the existing template language.** Explicit references let an author
  distinguish a value and a type parameter with the same name. They also support
  value specializations and static pack lookups. The cost is visible in every
  mention of `Item` in the original box. Retaining literal packs would also
  preserve exact arbitrary-rank type identities in `Volume`. A runtime shape
  avoids general pack binding and expansion but shifts exact-shape checks to the
  library and its consumers. Fixed-rank literal slots remain available.
- **Mark explicit calls only.** An annotation such as `list[callable[..., i32]]`
  would keep its current bracket convention. An explicit call would still use
  `f![T](x)`. Marking every outer type context gives readers the same opener in
  declarations, annotations and calls. The cost is one extra character per outer
  list and migration of existing annotations. Marking nested applications as
  well would repeat the signal in `list![callable![..., i32]]`.
- **Adopt scoped type names and retain signature capture for forwarders.**
  Ordinary classes get simpler and wrappers can keep their existing checks.
  Library authors still have to learn how to capture a signature. This is worth
  revisiting if users of broad wrappers need the current build-time diagnostic
  for a keyword that also binds a positional argument. Python's `ParamSpec`
  addresses this particular relationship. [PEP 612][pep612]
- **Put the result first.** A result-only shorthand saves a few characters for a
  mixed handler list. Input-first `callable![..., i32]` preserves current Arx
  and Python ordering, reads like `fn handle(request: Request) -> i32`, and
  distinguishes unspecified inputs from `callable![[], i32]`. The full signature
  remains available when an HTTP server needs to validate an endpoint before its
  first request. [Python callable forms][callables]
- **Check every write through a bare box at runtime.** This would allow
  `box.item = 7` to succeed or fail depending on the instance. A checked
  narrowing makes that requirement visible before mutation and allows several
  writes through the checked alias. A generic setter covers writes that are
  valid for all boxes.

- **Let classes define their annotation with a hook or custom grammar.** This
  can describe unusual classes. For `MyCallable![Result]`, it adds a second
  place to learn the same rule. A concrete class whose useful public form cannot
  be expressed by declared slots would justify revisiting it.
- **Use constructor validation for all shapes.** A library can check a shape
  when the data exists. A constructor taking `tuple![i32, i32]` suffices for
  consumers that only read the shape. A consumer requiring two rows of three
  would have to repeat the check or accept a dedicated checked class. Rust const
  generics illustrate the stronger alternative where a dimension participates in
  type identity. [Rust generic parameters][rust]

## Drawbacks and compatibility

Removing the braces works directly for a bound _name_. It does not turn every
expression between braces into an ordinary Arx type. Compare these migrations
against existing callers. [Current class contracts][classes] · [PR
#312][pack-review]

- Move the current `@<Item>` prefix onto the class, function or method name as
  `![Item]`. Migrate the base in `class Derived(Base<i32>):` to
  `class Derived(Base![i32]):`. Migrate both current constructor forms,
  `Box<i32>(7)` and `Box[i32](7)`, to `Box![i32](7)`. A generic function call
  such as `identity<i32>(7)` similarly becomes `identity![i32](7)`. Preserve
  ordinary lookups and comparisons. [Current explicit call parser][parser] ·
  [Base class syntax][base-parser] · [Constructor and indexed
  calls][postfix-parser]
- In type positions, migrate `Box[list[i32]]` to `Box![list[i32]]` and a
  top-level `i16 | i32` to `![i16 | i32]`. A migration tool must identify the
  original source context. An earlier `routes[key](query)` lookup still calls
  the selected handler, and negation before a list literal keeps its meaning.
  [Negated list fixture][negated-list]
- `@{Item}` becomes `Item` wherever the type parameter is in scope. An argument
  formerly named `Item` may need renaming under the proposed collision rule.
- A type binder is available as a descriptor in expressions. Migrate
  `return @{T}` to `return T` in `fn declared_type![T]() -> Type`.
- Migrate `@{self.item.type}` to its visible binder when one exists. For
  `Rearranged![X, Y]` inheriting `Storage![Y, X, Y, 4]`, the first field's type
  is `Y`. For a field with no accessible binder, allow the restricted query
  `self.field.type` in a member type annotation. Resolve its declared type after
  substituting base arguments. Respect member visibility and diagnose a missing
  field or cyclic projection at the query. No instance access executes.
  [Inherited-field fixture][inherited]

- Classes that previously selected a field type from a named pack must name that
  type in the declaration. The `Settings` example uses `i32` for its fixed retry
  count. Programs that generated different member types from an arbitrary field
  collection lose that capability.
- `Callable[[Request], Reply]` becomes `callable![[Request], Reply]`.
  `Callable[..., Reply]` becomes `callable![..., Reply]`. Replacing the latter
  with bare `callable` would discard useful information.
- The current user-defined `MyTensor` declares `ROWS: Value[i32]` and
  `COLS: Value[i32]` in its template. Its caller already distinguishes
  `MyTensor[i32, 2, 3]` from `MyTensor[i32, 3, 2]`. The proposed
  `MyTensor![i32, 2, 3]` keeps the same positional arguments. Inferring the
  dimensions from a constructor tuple, initializing its shape field there, and
  recovering an exact promise from a broad reference are proposed capabilities.
  [Current definition][owned-tensor] · [Current caller][owned-caller]
- The existing `@<T, *DIMS: Value[i64]>` declaration of `Volume` relies on a
  variadic literal pack. No replacement pack declaration is proposed. Moving
  dimensions to ordinary constructor data would preserve shape validation but
  lose arbitrary-rank shape identity in the static type. Migrate affected
  callers and prove rank-zero, zero-extent and nonempty shape behavior before
  retiring the existing implementation. Consumers requiring exact static shapes
  need a fixed-rank contract or a separately designed replacement. [Volume
  definition][volume] · [Rank-zero caller][scalar-volume]
- A class using an integer without a backing field keeps that capability. An
  instance of `Window![i32, 4]` returns `4` from `width()`. In the proposed
  `class Window![T, N: Literal[i64]]`, the method body reads `return N`. A
  method can forward the same binding in `Window![T, N]`. [Window declaration
  and caller][window] · [Tensor arithmetic][tensor-at]

## Decision and evidence

The [native experiments][decision] showed that a recovered object can keep its
identity after its creator exits, that forwarding can preserve the selected
defaults, and that a lookup can keep a receiver alive across replacement. They
used a fixed set of checked conversions and a bounded hash table. The general
implementation must meet the same requirements.

1. Return an owned object through `Any`, let the handler go out of scope, and
   recover it through another reference. Compare discard, successful recovery,
   failed recovery and a no-value return. Count target entries and final
   releases.
2. Forward mixed positional and keyword arguments to targets with defaults `10`
   and `20`. Compare with direct calls, including the base-interface override
   case. Count supplied expressions, defaults and target entries in order. A
   duplicate must leave both default and target-entry counts at zero.
   [Forwarding fixture][forward] · [Override fixture][override-defaults]
3. Insert a bound callable object into a string-keyed registry, release the
   original local, retrieve the handler with a runtime key and invoke it. The
   receiver must remain alive. Try an incompatible replacement and call the
   original entry again. A missing key must fail before argument evaluation. A
   list alone cannot demonstrate this lookup and lifetime contract.

The same checks apply to nearby cases. Reject a write through a differently
specialized alias. Recover an owned `Window` through a broad view and observe
its original width and final release. Compare numeric conversion with `Any`
recovery inside the same generic body. Reject unequal known repeated dimensions
and check runtime mismatches before entry. Distinguish a union alias bound from
an unrestricted union argument. Check passing modes and loan cleanup or reject
an unsupported indirect call before target entry.

## Future work

**Revisit the `![` spelling.** Keep `![` as the outer type-context opener for
now. Before migrating existing source, compare it with marking only explicit
calls. The parser must still distinguish specialization in `Box![T](x)` from
indexing followed by a call in `Box[T](x)`, without looking up `Box`. Prefix
negation in `![true, false][j]` must also remain unambiguous. A spelling change
that produces the same syntax tree can preserve the rules for type binding,
ownership and dispatch.

Variadic template parameters (type, literal and signature packs) and pack
expansion are deferred. Signature-changing decorators, heterogeneous pipelines,
relations between variable-rank shapes and key-specific result inference each
need a caller of their own. Defer `tuple![T, ...]` to a separate decision. In
Python it denotes one tuple containing zero or more elements of type `T`. The
proposed fixed tuple `tuple![Rows, Cols]` contains exactly two elements. A shape
tuple is one constructor argument. Ordinary `*args` forwards a sequence of
arguments. [Current tuple fixture][tuple-fixture] · [Python tuple
types][python-tuples]

Configurable variance, anonymous axis wildcards and binding an unspecialized
generic function as a first-class callable are deferred. Use an ordinary
concrete function wrapper for the latter in the meantime. This does not defer
ordinary callable values with an already concrete signature, including bound
methods of specialized classes. Native-binding generalization and retiring `.xi`
files are separate work and are not prerequisites for this proposal.

## Discussions

- [Draft proposal review, PR #313][review]
- [Type promises and input-first callables, PR #317][promise-review]
- [Deferral of variadic template parameters, PR #321][pack-deferral]
- [Template and callable guarantees, PR #322][guarantees]
- [Issue #297, existing templates and callable design][issue]
- [Issue #323, implementation plan][plan]
- [Native experiments and acceptance for implementation, PR #325][decision]

## References

- [ArxEP 0001, syntax baseline][baseline]
- [Arx class and template contracts][classes] and [callable fixtures][forward]
  at upstream `e0143c3`
- [PEP 695, type parameter syntax][pep695], [Python typing reference][typing],
  [Python constructor typing][constructors], [Python literal types][literals],
  [PEP 612, parameter specification variables][pep612] and [Rust generic
  parameters][rust]

## Changelog

- 2026-12-09 — Initial draft bringing template binding and annotation promises
  into one proposal.
- 2026-12-09 — Reorganized the draft around scoped type names, inferred calls,
  and the migration of explicit template references. Separated the choice of
  explicit specialization syntax from the core binding rule.
- 2026-12-10 — Removed named-pack field selection from the design. Added
  settings, endpoint dispatch, mixed hooks and tensor-shape examples.
- 2026-12-10 — Replaced the optional shape-field slot with literal parameters in
  the class header. Specified positional constructor inference, shape checks at
  exact consumers and stability through aliases.
- 2026-12-10 — Recorded the review decisions on delimiters, optional and
  defaulted literals, dynamic results, forwarding, overloads, scope and shape
  access. Added examples for each and identified the remaining validation.
- 2026-12-10 — Adopted input-first callable promises and optional named
  arguments. Specified checked recovery, forwarding, bare boxes, shape evidence
  and rank-independent parameters. Restored scoped literal values, type
  descriptors and restricted field-type queries. Recorded the three
  pre-acceptance demonstrations.
- 2026-12-10 — Corrected declaration headers and parameterized base types to use
  square brackets. Reserved angle brackets for explicit specialization in value
  expressions and documented how to migrate square-bracket constructors.
- 2026-12-10 — Superseded the earlier delimiter choices with an outer `![` for
  declarations, type applications, union annotations and explicit calls.
  Specified ordinary brackets inside the context and preserved prefix negation
  and indexed calls in value expressions.
- 2026-12-14 — Deferred all variadic template parameters, including literal
  dimension packs. Distinguished the built-in rank-independent tensor view from
  user-defined packs and recorded the `Volume` migration tradeoff.
- 2026-12-14 — Clarified invariant generic storage, specialization identity,
  consistent parameter binding, union alias bounds, casts after substitution and
  callable passing modes.
- 2026-12-14 — Accepted the design for implementation and left the spelling of
  the outer type-context opener for follow-up.

[baseline]: arxep-0001-arx-syntax.md
[cpp-overload]: https://eel.is/c++draft/over.over
[defaults]:
  https://typing.python.org/en/latest/spec/generics.html#defaults-for-type-parameters
[indent]: arxep-0001-arx-syntax.md#source-files-and-modules
[parser]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/src/arx/parser/core.py#L660-L714
[union-parser]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/src/arx/parser/types.py#L1075-L1115
[negated-list]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/python/test_codegen_ast_output.py#L1366-L1382
[base-parser]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/src/arx/parser/declarations.py#L335-L365
[postfix-parser]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/src/arx/parser/expressions.py#L292-L375
[overload]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/test_functions.x#L244-L280
[classes]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/docs/arx/classes.md
[http]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/src/arx/stdlib/http.x#L228-L260
[forward]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/test_functions.x#L185-L281
[dynamic]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/python/test_function_values.py#L205-L220
[diagnostics]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/python/test_function_values.py#L349-L365
[tensor]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/test_tensor.x#L8-L36
[owned-tensor]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/support/owned_collections.x#L105-L123
[tensor-at]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/support/owned_collections.x#L137-L144
[owned-caller]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/test_class_lifecycle.x#L270-L285
[constructors]: https://typing.python.org/en/latest/spec/constructors.html
[literals]: https://typing.python.org/en/latest/spec/literal.html
[frame]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/test_schema_frame.x#L116-L143
[pack-review]: https://github.com/arxlang/arx/pull/312
[review]: https://github.com/arxlang/arx/pull/313
[promise-review]: https://github.com/arxlang/arx/pull/317
[pack-deferral]: https://github.com/arxlang/arx/pull/321
[guarantees]: https://github.com/arxlang/arx/pull/322
[plan]: https://github.com/arxlang/arx/issues/323#issuecomment-7717592713
[decision]: https://github.com/arxlang/arx/pull/325
[issue]: https://github.com/arxlang/arx/issues/297
[pep695]: https://peps.python.org/pep-0695/
[typing]:
  https://docs.python.org/3/library/typing.html#annotating-callable-objects
[pep612]: https://peps.python.org/pep-0612/
[rust]: https://doc.rust-lang.org/reference/items/generics.html
[handler-list]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/test_functions.x#L146-L179
[override-defaults]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/python/test_keyword_calls.py#L133-L165
[descriptors]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/test_templates.x#L245-L263
[numeric]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/docs/arx/specification.md#L85-L109
[keywords]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/python/test_function_values.py#L270-L294
[dict-analysis]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/irx/src/irx/analysis/handlers/_expressions/literals.py#L1506-L1514
[tensor-parameter]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/irx/src/irx/analysis/annotations.py#L719-L739
[volume]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/support/owned_collections.x#L168-L194
[scalar-volume]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/test_class_lifecycle.x#L313-L321
[inherited]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/support/specializations.x#L23-L44
[window]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/test_classes.x#L276-L312
[tuple-fixture]:
  https://github.com/arxlang/arx/blob/50b68a33ed101595dc0065f0fb60ebf88684fd4c/packages/arx/tests/arx/test_tuples.x#L55-L79
[callables]: https://typing.python.org/en/latest/spec/callables.html
[python-tuples]: https://typing.python.org/en/latest/spec/tuples.html
[type-bound-membership]:
  https://github.com/arxlang/arx/blob/055346e6a9a1e06315c4b0f7add2e62098355069/packages/irx/src/irx/analysis/type_bounds.py#L22-L48
[borrowed-callable]:
  https://github.com/arxlang/arx/blob/055346e6a9a1e06315c4b0f7add2e62098355069/packages/arx/tests/python/test_function_values.py#L302-L346
[numeric-casts]:
  https://github.com/arxlang/arx/blob/055346e6a9a1e06315c4b0f7add2e62098355069/docs/arx/specification.md#L104-L109
