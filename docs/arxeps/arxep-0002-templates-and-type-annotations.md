# ArxEP 0002 — Templates and type annotations

- **Author** Ivan Ogasawara
- **Status** Draft
- **Type** Standards Track
- **Created** 2026-12-09
- **Resolution** Pending community review.

## Abstract

Declare a type parameter where its scope begins and refer to it by name. In the
proposed Arx, `fn identity<Item>(value: Item) -> Item` introduces `Item` once.
The same rule applies to a class and to a method inside that class. A class
header declares which arguments its public annotation accepts. A parameter such
as `Item: Type` takes a type. A parameter such as `Rows: Literal[i32]` takes an
integer value and lets a caller promise an exact dimension. Ordinary uses need a
type expression such as `Box[str]` and a call such as `Box("arx")`. This draft
uses `<...>` to declare parameters and to specialize calls explicitly, and
`[...]` for type annotations. Ordinary parameters handle forwarding. A bare
callable returns `Any`. A caller can check that result when it needs a specific
type. These examples describe proposed behavior.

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
class Box<Item>:
  item: Item

  fn __init__(self, item: Item) -> none:
    self.item = item

  fn get(self) -> Item:
    return self.item
```

For `word: Box[str] = Box("arx")`, `word.get()` returns a string. If the author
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
can declare `class Settings<Count>` with `retries: Count` and use the same name
in the constructor. An arbitrary collection of named fields cannot supply types
for other declarations in this design.

#### Scoped types in functions and methods

**A function can be generic without a generic class.** In the first function,
each call determines `Item` from the supplied value. The second function has the
same shape and deliberately accepts only a string.

```arx
fn identity<Item>(value: Item) -> Item:
  return value


fn word_length(value: str) -> i64:
  return len(value)
```

`identity("arx")` returns `"arx"`. Calling `word_length(7)` is a build-time
error. A concrete alias such as `type WordBox = Box[str]` gives the specialized
type another name. A nested annotation such as `Box[list[i32]]` stores one list
whose elements are integers.

**A method can introduce one more type.** In this proposed addition to
`Box[Item]`, the argument to `convert` has the enclosing class's `Item`. The
callback's result determines the method's `Out`.

```arx
  fn map<Out>(self, convert: callable[Out, [Item]]) -> Box[Out]:
    mapped: Box[Out] = Box(convert(self.item))
    return mapped
```

With the string box above, `size: Box[i64] = word.map(word_length)` produces a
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


class MyList<
  T
>(
  MyBaseClass
):
  items: list[T]

  fn __init__(self) -> none:
    self.items = []


fn make_empty<T>() -> MyList[T]:
  return MyList<T>()


fn list_example() -> none:
  items: MyList[i32] = MyList<i32>()
  more: auto = make_empty<i32>()
  assert more.version() == items.version()
```

In `items: MyList[i32] = MyList<i32>()`, the left side states a promise and the
right side constructs the value. `more: auto = make_empty()` would fail because
neither a call argument nor the destination supplies `T`. The same spelling
works on a method: `word.map<i64>(word_length)` fixes `Out` before checking the
callback.

#### MyCallable and endpoint registries

**A class can define its own callable type.** The header of `MyCallable` exposes
exactly one type argument. The constructor takes a value of that type. The
instance accepts a string when called.

```arx
class MyCallable<Result>:
  answer: Result

  fn __init__(self, answer: Result) -> none:
    self.answer = answer

  fn __call__(self, query: str) -> Result:
    return self.answer


class WordLength:
  fn __call__(self, query: str) -> i64:
    return len(query)
```

`status: MyCallable[i32] = MyCallable(200)` stores an integer.
`status("health")` returns `200`, and `status(200)` fails its string parameter
check. Both `word.map(status)` and `word.map(WordLength())` have enough
information to infer an output type. The second class exposes no slots.
`WordLength[i64]` would therefore be invalid. Neither class needs an annotation
method or a second declaration of its call parameters.

**Register two implementations of the same endpoint contract.** A lookup can
select either a configured response or a calculation. In this example a route
name and the query passed to its handler are two different strings.

```arx
type QueryHandler = callable[i64, [str]]


fn dispatch(routes: &dict[str, QueryHandler], path: str, query: str) -> i64:
  handler: QueryHandler = routes[path]
  return handler(query)


fn route_examples() -> none:
  fixed: MyCallable[i64] = MyCallable(200)
  routes: dict[str, QueryHandler] = {"status": fixed, "length": WordLength()}
  assert dispatch(&routes, "status", "arx") == 200
  assert dispatch(&routes, "length", "arx") == 3
```

Both entries accept a string and return an `i64`. An endpoint that instead
requires an integer cannot enter this table, even if it also returns `i64`. The
error belongs at insertion, before a request reaches that endpoint. A parameter
declared `MyCallable[i64]` would specifically require an instance of that class
or a compatible subclass. The structural `QueryHandler` alias also admits
`WordLength()`.

**Keep only the common result when inputs differ.** Consider a second handler
that computes the same result type from zero arguments.

```arx
fn ready() -> i64:
  return 1


fn call_without_input(handler: callable[i64]) -> i64:
  return handler()


fn run_ready(handler: callable[i64, []]) -> i64:
  return handler()
```

| Caller                                                                               | Outcome under the proposal                                                                                            |
| ------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------- |
| `run_ready(ready)`                                                                   | Returns `1`. The declaration guarantees a zero-argument call.                                                         |
| `run_ready(WordLength())`                                                            | Build-time error at the argument. The instance requires a string.                                                     |
| `call_without_input(handler)` after a runtime lookup from a table of `callable[i64]` | The selected `ready` returns `1`. The selected `WordLength()` raises a catchable argument error before its body runs. |

**Discard mixed results at a plugin boundary.** This runner cares only that each
hook can handle the event. It discards the result of the actual call.

```arx
fn echo(event: str) -> str:
  return event


fn notify(hook: callable, event: str) -> none:
  hook(event)


fn plugin_examples() -> none:
  status: MyCallable[i32] = MyCallable(200)
  hooks: dict[str, callable] = {"status": status, "echo": echo}
  notify(hooks["status"], "startup")
  notify(hooks["echo"], "startup")
```

The first invocation discards an integer and the second discards a string.
Calling a bare `callable` produces static type `Any`. To keep an integer result
from this table, the caller can state the required type immediately or recover
it later. Both paths perform the same checked assignment. Arx spells its cast
`cast(value, Type)`.

```arx
fn read_status(hooks: &dict[str, callable], path: str) -> i32:
  code: i32 = hooks[path]("startup")
  return code


fn read_status_later(hooks: &dict[str, callable], path: str) -> i32:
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
  parse_bytes: callable[i32, [bytes]] = parse
  parser: callable[i32] = parse_bytes
  return parser(bytes([97, 114, 120]))
```

This returns `1`. Binding the overload group directly to `callable[i32]` or
`callable` is ambiguous here. Report both candidates at that binding. After
widening `parse_bytes`, the selected target still accepts bytes. `parser("arx")`
fails its argument check and cannot switch to the string overload. There is no
standalone `parse<[bytes], i32>` expression. C++ also uses the destination type
to select a function from an overload set. In Arx the full callable annotation
selects the entry at binding. [Current overload selection][overload] · [C++
overload sets][cpp-overload]

#### Typed positional and keyword arguments

**Function parameters can accept any number of similar values.** These free
functions bind one type each. The rest parameters describe the arguments that
reach the body.

```arx
fn pipe<Item>(value: Item, *steps: callable[Item, [Item]]) -> Item:
  result: var :: Item = value
  for step in steps:
    result = step(result)
  return result


fn all_pass<Item>(value: Item, **checks: callable[bool, [Item]]) -> bool:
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

**A wrapper can forward an unknown call.** Keep `*args` and `**kwargs` on
ordinary parameters and at the call that unpacks their values. There is no
corresponding parameter pack in a template.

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

Preserve supplied argument order, positional arguments, keyword names and
omissions. Evaluate supplied expressions once in source order. The selected
target binds them and evaluates its defaults only for omitted arguments.
`search("arx", 5, limit=6)` has a visible duplicate binding at build time. The
broad wrapper accepts the outer arguments in
`invoke(search, "arx", 5, limit=6)`; binding them to the target reports the
duplicate before entering `search`. The wrapper thus gives up the build-time
guarantee of the current signature-capturing fixture. A wrapper with an ordinary
fixed signature can still check its callers at build time. [Current forwarding
calls][forward] · [Current duplicate diagnostic][diagnostics]

#### MyTensor and shape promises

This library class stores one fill value and a two-dimensional shape. A caller
can ask for any `MyTensor`, an integer tensor of any shape, one with two rows,
or one with exactly two rows and three columns. All four use the same header.

```arx
type Row3 = tuple[i32, i32, i32]


class MyTensor<
  Item: Type,
  Rows?: Literal[i32],
  Cols?: Literal[i32]
>:
  fill: Item
  shape: tuple[Rows, Cols]

  fn __init__(self, fill: Item, dimensions: tuple[Rows, Cols]) -> none:
    if dimensions[0] < 0 or dimensions[1] < 0:
      raise ValueError("tensor dimensions must be nonnegative")
    self.fill = fill
    self.shape = dimensions


fn rows(t: MyTensor) -> i32:
  return t.shape[0]


fn fill_value<Item>(t: MyTensor[Item]) -> Item:
  return t.fill


fn total(t: MyTensor[i32]) -> i32:
  return t.fill * t.shape[0] * t.shape[1]


fn width_of_two_rows(t: MyTensor[i32, 2]) -> i32:
  return t.shape[1]


fn as_two_rows(t: MyTensor[i32, 2, 3]) -> tuple[Row3, Row3]:
  row: Row3 = (t.fill, t.fill, t.fill)
  return (row, row)


fn example_shapes() -> none:
  tile: auto = MyTensor(7, (2, 3))
  tall: MyTensor[i32, 3, 2] = MyTensor(7, (3, 2))
  words: MyTensor[str] = MyTensor("arx", (4, 1))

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
(inferred as `i32` here) and match the tuple against `tuple[Rows, Cols]` in
order. The first element binds `Rows = 2` and the second binds `Cols = 3`.
Because both integers are known, `auto` preserves `MyTensor[i32, 2, 3]`. A later
call uses that type directly. Every binding must also agree with any explicit
destination.

The field and parameter share the same scoped names. The assignment
`self.shape = dimensions` therefore preserves both dimensions. Reversing them in
the constructor body would fail the field check for a rectangular tensor. A
parameter written `tuple[i32, i32]` would establish only that both entries are
integers. Its spelling alone could not tell the caller which entry binds `Rows`.
The tuple field is declared in the class body and initialized once in the
constructor under this proposal.

| Case                                             | Expected result                                                                                               |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------- |
| `as_two_rows(tile)`                              | Returns two rows, each containing three sevens. The inferred shape satisfies the parameter.                   |
| `as_two_rows(tall)`                              | Build-time error at the call. A three-by-two tensor also has six cells, but its rows have a different length. |
| `bad: MyTensor[i32, 2, 3] = MyTensor(7, (3, 2))` | Build-time error at construction. The destination requires two rows and the supplied tuple establishes three. |
| `as_two_rows(MyTensor("x", (2, 3)))`             | Build-time element-type error. The dimensions match.                                                          |
| `MyTensor(7, 2, 3)`                              | Build-time arity error. The constructor takes one shape tuple.                                                |

**A shape supplied at runtime.** A function can read two dimensions from an
input file and construct a tensor before it knows whether a consumer will need a
particular shape.

```arx
fn read_tile(height: i32, width: i32) -> tuple[Row3, Row3]:
  input: MyTensor[i32] = MyTensor(7, (height, width))
  return as_two_rows(input)
```

Construction checks the two integers and the constructor's nonnegative rule. The
broad annotation requires no exact extent. If the dimensions are only known at
runtime, the call checks the stored shape before entering `as_two_rows`. For
`(2, 3)` it succeeds. For `(3, 2)` it raises a shape error before the callee
executes. The same input passed to `width_of_two_rows` checks only its first
extent. It accepts `(2, 5)` and rejects `(3, 5)`. A negative extent fails
earlier in `__init__`.

The shape is fixed after construction, including through a broad alias. For
example, after `alias: MyTensor = tile`, an assignment to `alias.shape` is a
build-time error. This keeps an earlier exact promise valid for every reference
to the same instance. Creating another tensor with different dimensions is
valid.

**Omission and defaults express different promises.** With the header above,
`MyTensor[i32, 2]` accepts any column count. If the author instead declares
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

**Use both types together.** An application can ask an endpoint for the initial
value and keep the dimensions as ordinary named arguments.

```arx
fn fill_from<Item>(
  source: callable[Item, [str]],
  query: str,
  height: i32,
  width: i32
) -> MyTensor[Item]:
  return MyTensor(source(query), (height, width))


fn example_fill() -> none:
  score: MyCallable[i32] = MyCallable(7)
  image: MyTensor[i32] = fill_from(score, "health", height=2, width=3)
  assert rows(image) == 2
  assert fill_value(image) == 7
```

Passing `WordLength()` in place of `score` would infer `MyTensor[i64]`. A call
with that argument and an explicit `MyTensor[i32]` destination has conflicting
type requirements. Passing `ready` instead fails the callback's string-input
requirement. Neither the shape tuple nor the callback arguments require a
template pack.

### Rules and consequences

**Declaration, use and inference.** Angle brackets on the class, function or
method name introduce scoped parameters. Its header determines which arguments
may appear in the public annotation and which may be omitted.

| Declaration            | Argument at use               | Meaning                                                                                                 |
| ---------------------- | ----------------------------- | ------------------------------------------------------------------------------------------------------- |
| `Item` or `Item: Type` | `i32`, `str`, or another type | Binds a type.                                                                                           |
| `Item: i32 \| f64`     | `i32` or `f64`                | Restricts the choice of type.                                                                           |
| `Rows: Literal[i32]`   | An integer such as `2`        | Binds one value representable as `i32`. In an annotation, `Rows` then describes precisely that integer. |

A type name such as `i32` in the `Rows` slot, a number in the `Item` slot, or a
literal outside the `i32` range is a build-time error.

In `value: Item`, the name denotes the type bound by the enclosing declaration.
At `return value`, the expression denotes the value supplied by the caller. The
type parameter can also appear in an explicit type operand such as the
destination of `cast(value, Item)`, subject to the usual conversion rules. An
annotation never executes a user-defined function to discover its grammar.

A method can use enclosing class parameters and its own fresh parameters. A
sibling method cannot see those fresh names. Diagnose an out-of-scope name at
its reference. Reject a value parameter or inner type parameter that hides an
enclosing type parameter, with locations for both declarations. Inside
`class Box<Item>`, `fn put(self, item: Item)` is valid. Both
`fn put(self, Item: i32)` and `fn put<Item>(self, item: Item)` are rejected.
Capitalization has no binding or parsing power.

A call infers every binding justified by its supplied arguments and expected
type. A literal parameter preserves a known integer even with an `auto`
destination. A broad annotation may omit the exact dimensions. Conflicting
evidence is a build-time error. A bare annotation such as `Box` promises only
membership in the class. A consumer of `list[Box]` cannot assume every box
contains an integer. Through a bare reference, a write must preserve the hidden
element type even if another reference still sees `Box[str]`. An empty
annotation `Box[]` is invalid. Constructors and methods do not implicitly expose
their ordinary parameters as annotation slots.

**Delimiters identify the operation.** Write `Box[str]` in a type annotation. In
an expression, `boxes[index]` indexes a value and `routes[path](query)` calls
the result of a lookup. An explicit specialization uses an angle list attached
to the callee and followed by a call: `Box<str>("arx")`, `make_empty<i32>()` or
`word.map<i64>(word_length)`. Apply the same rule to imported names and aliases.
`Box[str]("arx")` never requests specialization. A bare `make_empty<i32>` cannot
manufacture a specialized function value. A spaced comparison such as `a < b`
keeps its usual meaning. The current parser already looks for an attached `<`
and a following call before committing to this interpretation. [Explicit call
parsing][parser]

A subclass still supplies arguments to its base in their declared order. For a
base `Pair[First, Second]` with `first: First` and `second: Second`, consider a
derived header `class Flipped<Left, Right>(Pair<Right, Left>):`. Base lists keep
their current specialization delimiter. For `p: Flipped[i32, bool]`, reading
`p.first` gives a `bool` and reading `p.second` gives an `i32`. Returning the
second member from a function declared to return `bool` is a build-time error.
An import alias must preserve the identity of the original class. [Current base
specialization][classes]

**Callable annotations express what a consumer needs.** The result comes first
in the proposed Arx spelling. A supplied argument list describes the positional
call the consumer is entitled to make.

| Proposed annotation          | Promise                                                                                                   |
| ---------------------------- | --------------------------------------------------------------------------------------------------------- |
| `callable`                   | May be invoked. The caller can discard, store or check the `Any` result.                                  |
| `callable[Reply]`            | Every normal return yields a `Reply`. The accepted arguments remain unspecified.                          |
| `callable[Reply, []]`        | The caller may supply zero arguments and use the returned `Reply`.                                        |
| `callable[Reply, [Request]]` | The caller may pass one positional `Request` and use the returned `Reply`.                                |
| `callable[none, [Request]]`  | The handler must have a no-value return contract. Discarding an arbitrary result is a weaker requirement. |

A router that sends the result can store handlers in
`dict[str, callable[Reply, [Request]]]`. Check the handler when inserting it if
its signature is known. A plugin runner can store bare `callable` entries when
it invokes them for side effects. For a table containing both integer and text
results, lookup by a runtime string establishes only the common promise. A
caller assigning the result to `Reply` needs a checked boundary. A missing key,
a mismatched argument, and an exception from a valid target have distinct
outcomes. [HTTP caller][http] · [Current dynamic calls][dynamic]

Check known incompatibilities during semantic analysis. Where information is
available only at runtime, evaluate the supplied argument expressions once and
check their binding before entering the selected target. On normal return, check
any remaining result obligation before the caller consumes the value. Propagate
a target exception to the caller. Today Arx already supports a fixed result and
runtime positional checks through `Callable[..., R]`. The proposed bare spelling
additionally allows a consumer to omit the result promise and keep an `Any`. A
discarded result is released once. A retained `Any` keeps its value and the type
evidence needed for a later check, including after the handler returns.
Discarding a no-value result succeeds. If retained, it represents `none`;
checking it as `Reply` fails. A failed result check does not undo effects of a
completed call or invoke the target again. This contract does not prescribe a
native representation.

**Values and shapes.** The constructor takes an ordinary tuple value. The flat
annotation `MyTensor[i32, 2, 3]` names two exact dimensions. Construction,
argument passing and assignment check the same relationship wherever an exact
shape is required. An unknown dimension can be checked against the stored value
at runtime. A field that stores the dimensions used by such a check is
initialized once in the constructor. This preserves the evidence through every
alias, regardless of the field's name. The ordinary `fill` field can still be
updated with a compatible value. A narrowing check requires a retained binding
or a stable field linked to the literal slot. If neither is available and the
compiler cannot prove the promise, it must reject the narrowing. The four forms
above cover a fixed-rank user class. Arx's built-in `tensor[i32, 2, 2]` and
`tensor[i32, ...]` keep their existing contracts. Dataframes can continue to
validate a schema at construction. [Built-in tensor examples][tensor] ·
[Dataframe boundary][frame]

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
  mention of `Item` in the original box.
- **Adopt scoped type names and retain signature capture for forwarders.**
  Ordinary classes get simpler and wrappers can keep their existing checks.
  Library authors still have to learn how to capture a signature. This is worth
  revisiting if users of broad wrappers need the current build-time diagnostic
  for a keyword that also binds a positional argument. Python's `ParamSpec`
  addresses this particular relationship. [PEP 612][pep612]
- **Require either a full signature everywhere or only bare callability.** The
  first forces a plugin runner to promise results it discards. The second leaves
  an HTTP server unable to verify an endpoint before its first request. The
  three levels of callable promise let the consuming operation choose.
- **Let classes define their annotation with a hook or custom grammar.** This
  can describe unusual classes. For `MyCallable[Result]`, it adds a second place
  to learn the same rule. A concrete class whose useful public form cannot be
  expressed by declared slots would justify revisiting it.
- **Use constructor validation for all shapes.** A library can check a shape
  when the data exists. A constructor taking `tuple[i32, i32]` suffices for
  consumers that only read the shape. A consumer requiring two rows of three
  would have to repeat the check or accept a dedicated checked class. Rust const
  generics illustrate the stronger alternative where a dimension participates in
  type identity. [Rust generic parameters][rust]

## Drawbacks and compatibility

Removing the braces works directly for a bound _name_. It does not turn every
expression between braces into an ordinary Arx type. Compare these migrations
against existing callers. [Current class contracts][classes] · [PR
#312][pack-review]

- `@{Item}` becomes `Item` wherever the type parameter is in scope. An argument
  formerly named `Item` may need renaming under the proposed collision rule.
- `@{self.item.type}` can become `Item` when the field is declared `item: Item`.
  An inferred or inherited field with no accessible type name still needs a way
  to refer to its declared type.
- Classes that previously selected a field type from a named pack must name that
  type in the declaration. The `Settings` example uses `i32` for its fixed retry
  count. Programs that generated different member types from an arbitrary field
  collection lose that capability.
- `Callable[[Request], Reply]` becomes `callable[Reply, [Request]]`.
  `Callable[..., Reply]` becomes `callable[Reply]`. Replacing the latter with
  bare `callable` would discard useful information.
- The current user-defined `MyTensor` declares `ROWS: Value[i32]` and
  `COLS: Value[i32]` in its template. Its caller already distinguishes
  `MyTensor[i32, 2, 3]` from `MyTensor[i32, 3, 2]`. The proposed header
  preserves that flat spelling. Inferring the dimensions from a constructor
  tuple, initializing its shape field there, and recovering an exact promise
  from a broad reference are proposed capabilities. [Current
  definition][owned-tensor] · [Current caller][owned-caller]
- Existing value parameters can also appear in method bodies as integers. This
  proposal specifies how a literal parameter participates in annotations. In the
  proposed tensor, code that needs the dimensions reads `self.shape`. Direct use
  of `Rows` or `Cols` as a value expression is rejected. Read `self.shape[0]` or
  `self.shape[1]` in arithmetic. Classes using a compile-time integer with no
  stored value have no direct migration under this proposal. [Current use in
  arithmetic][tensor-at]

## Open decisions

The seven language choices in this review are recorded above: `Any` result
recovery, target-owned defaults in forwarders, declaration and call delimiters,
optional and defaulted literal slots, name collisions, overload selection and
access to bound dimensions. The proposal remains Draft. Two checks could still
change the design before acceptance:

- Can a native handler return an owned object through `Any`, leave the handler,
  and let a caller recover it later through another reference? Compare discard,
  a successful checked assignment, a failing cast and a no-value return. The
  target must run once and ownership must balance on each path. Current
  fixed-result callable tests cannot establish this.
- Can a dynamically selected target bind mixed positional and keyword arguments
  with the same defaults and evaluation order as a direct call? Use the two
  different defaults above and the existing counter-based default fixture. Count
  each supplied expression and default evaluation, then trigger a duplicate
  binding and verify the target body never runs. The later diagnostic is an
  intentional cost for authors of broad wrappers. [Forwarding fixture][forward]

## Future work

Signature-changing decorators, heterogeneous pipelines, arbitrary-rank shape
relations and key-specific result inference can each be investigated with a
caller of their own. An implementation plan can follow agreement on the language
contract.

Ordinary type names also do not express the type of an unnamed inherited field
or an unstored compile-time literal used in arithmetic. Those migration cases
would need a concrete caller before extending the language.

## Discussions

- [Draft proposal review, PR #313][review]
- [Issue #297, existing templates and callable design][issue]
- The proposal is open for discussion. A final call has not been announced.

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

[baseline]: arxep-0001-arx-syntax.md
[cpp-overload]: https://eel.is/c++draft/over.over
[defaults]:
  https://typing.python.org/en/latest/spec/generics.html#defaults-for-type-parameters
[indent]: arxep-0001-arx-syntax.md#source-files-and-modules
[parser]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/src/arx/parser/core.py#L660-L714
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
[issue]: https://github.com/arxlang/arx/issues/297
[pep695]: https://peps.python.org/pep-0695/
[typing]:
  https://docs.python.org/3/library/typing.html#annotating-callable-objects
[pep612]: https://peps.python.org/pep-0612/
[rust]: https://doc.rust-lang.org/reference/items/generics.html
