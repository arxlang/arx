# ArxEP 0002 — Templates and type annotations

- **Author** Ivan Ogasawara
- **Status** Draft
- **Type** Standards Track
- **Created** 2026-12-09
- **Resolution** Pending community review.

## Abstract

Declare a type parameter where its scope begins and refer to it by name. In the
proposed Arx, `fn identity[Item](value: Item) -> Item` introduces `Item` once.
The same rule applies to a class and to a method inside that class. A class
header declares which arguments its public annotation accepts. A parameter such
as `Item: Type` takes a type. A parameter such as `Rows: Literal[i32]` takes an
integer value and lets a caller promise an exact dimension. Ordinary uses need a
type expression such as `Box[str]` and a call such as `Box("arx")`. This draft
proposes retiring `@<...>` and `@{...}` and asks which existing guarantees need
another way to express them. The examples below describe a language for review.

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
class Box[Item]:
  item: Item

  fn __init__(self, item: Item) -> none:
    self.item = item

  fn get(self) -> Item:
    return self.item
```

For `word: Box[str] = Box("arx")`, `word.get()` returns a string. If the author
changes the initializer to `Box(7)`, the destination still requires a box of
strings and the compiler reports the mismatch. The annotation connects the
constructor, field and getter. It never substitutes source text.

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
can declare `Settings[Count]` with `retries: Count` and use the same name in the
constructor. An arbitrary collection of named fields cannot supply types for
other declarations in this design.

#### Scoped types in functions and methods

**A function can be generic without a generic class.** In the first function,
each call determines `Item` from the supplied value. The second function has the
same shape and deliberately accepts only a string.

```arx
fn identity[Item](value: Item) -> Item:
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
  fn map[Out](self, convert: callable[Out, [Item]]) -> Box[Out]:
    mapped: Box[Out] = Box(convert(self.item))
    return mapped
```

With the string box above, `size: Box[i64] = word.map(word_length)` produces a
box containing `3`. A callback taking an integer and returning an `i64` still
fails at build time. The method actually calls `convert(self.item)`, so its
input matters as much as its output.

#### MyCallable and endpoint registries

**A class can define its own callable type.** The header of `MyCallable` exposes
exactly one type argument. The constructor takes a value of that type. The
instance accepts a string when called.

```arx
class MyCallable[Result]:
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

The first invocation discards an integer and the second discards a string. For a
runtime key, the type of `hooks[key]` alone cannot justify assigning the call
result to an integer. A missing key fails at lookup. A present hook with
incompatible arguments fails at invocation.

#### Typed positional and keyword arguments

**Function parameters can accept any number of similar values.** These free
functions bind one type each. The rest parameters describe the arguments that
reach the body.

```arx
fn pipe[Item](value: Item, *steps: callable[Item, [Item]]) -> Item:
  result: var :: Item = value
  for step in steps:
    result = step(result)
  return result


fn all_pass[Item](value: Item, **checks: callable[bool, [Item]]) -> bool:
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

#### MyTensor and shape promises

This library class stores one fill value and a two-dimensional shape. A caller
can ask for any `MyTensor`, for an integer tensor of any shape, or for exactly
two rows and three columns. All three use the same class header.

```arx
type Row3 = tuple[i32, i32, i32]


class MyTensor[
  Item: Type,
  Rows: Literal[i32],
  Cols: Literal[i32]
]:
  fill: Item
  shape: tuple[Rows, Cols]

  fn __init__(self, fill: Item, dimensions: tuple[Rows, Cols]) -> none:
    if dimensions[0] < 0 or dimensions[1] < 0:
      raise ValueError("tensor dimensions must be nonnegative")
    self.fill = fill
    self.shape = dimensions


fn rows(t: MyTensor) -> i32:
  return t.shape[0]


fn fill_value[Item](t: MyTensor[Item]) -> Item:
  return t.fill


fn total(t: MyTensor[i32]) -> i32:
  return t.fill * t.shape[0] * t.shape[1]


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
executes. A negative extent fails earlier in `__init__`.

The shape is fixed after construction, including through a broad alias. For
example, after `alias: MyTensor = tile`, an assignment to `alias.shape` is a
build-time error. This keeps an earlier exact promise valid for every reference
to the same instance. Creating another tensor with different dimensions is
valid.

**Use both types together.** An application can ask an endpoint for the initial
value and keep the dimensions as ordinary named arguments.

```arx
fn fill_from[Item](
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

**Declaration, use and inference.** Brackets on the class, function or method
introduce scoped parameters. The declaration determines what each position
accepts.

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

Use a single pair of brackets on the declaration, with line breaks allowed. A
method can use enclosing class parameters and its own fresh parameters. A name
bound by one method is unavailable to a sibling method. A misspelled or
out-of-scope type name gets a diagnostic at the reference. Capitalization helps
the reader distinguish names but has no binding power. For discussion, this
draft favors diagnosing a value parameter or inner type parameter that would
hide an in-scope type parameter. For example, in a class binding `Item`, write
`get(self, item: Item)`. A method declaring `get(self, Item: i32)` would have to
rename that argument. This choice makes lookup predictable once the braces
disappear.

A call infers every binding justified by its supplied arguments and expected
type. A literal parameter preserves a known integer even with an `auto`
destination. A broad annotation may omit the exact dimensions. Conflicting
evidence is a build-time error. A bare annotation such as `Box` promises only
membership in the class. A consumer of `list[Box]` cannot assume every box
contains an integer. Through a bare reference, a write must preserve the hidden
element type even if another reference still sees `Box[str]`. An empty
annotation `Box[]` is invalid. Constructors and methods do not implicitly expose
their ordinary parameters as annotation slots.

**Class specialization at the use site.** `Box[str]` in a declaration already
has an unambiguous meaning. A separate spelling question arises when inference
cannot supply a type. The current explicit constructor form is
`Box<str>("arx")`. A Python-style candidate is `Box[str]("arx")`. Both would
select a box of strings before checking its constructor. Review this choice
separately from retiring `@{...}`: a subscript on an ordinary value, such as
`boxes[index]`, must continue to index that value. The examples above use
inferred calls so the core design does not depend on this choice. Python's
generic declaration syntax also gives no automatic answer for explicitly
specializing an Arx free function or method at a call.

A subclass still supplies arguments to its base in their declared order. For a
base `Pair[First, Second]` with `first: First` and `second: Second`, consider a
derived `Flipped[Left, Right]` forwarding `Right` then `Left`. For
`p: Flipped[i32, bool]`, reading `p.first` gives a `bool` and reading `p.second`
gives an `i32`. Returning the second member from a function declared to return
`bool` is a build-time error. An import alias must preserve the identity of the
original class. [Current base specialization][classes]

**Callable annotations express what a consumer needs.** The result comes first
in the proposed Arx spelling. A supplied argument list describes the positional
call the consumer is entitled to make.

| Proposed annotation          | Promise                                                                                                   |
| ---------------------------- | --------------------------------------------------------------------------------------------------------- |
| `callable`                   | Invoke for an effect and discard the result.                                                              |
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
a target exception and release a discarded owned result exactly once. Today Arx
already supports a fixed result and runtime positional checks through
`Callable[..., R]`. The proposed bare spelling additionally allows a consumer to
omit the result promise.

**Values and shapes.** The constructor takes an ordinary tuple value. The flat
annotation `MyTensor[i32, 2, 3]` names two exact dimensions. Construction,
argument passing and assignment check the same relationship wherever an exact
shape is required. An unknown dimension can be checked against the stored value
at runtime. A field that stores the dimensions used by such a check is
initialized once in the constructor. This preserves the evidence through every
alias, regardless of the field's name. The ordinary `fill` field can still be
updated with a compatible value. The three forms above cover a fixed-rank user
class. Arx's built-in `tensor[i32, 2, 2]` and `tensor[i32, ...]` keep their
existing contracts. Dataframes can continue to validate a schema at
construction. [Built-in tensor examples][tensor] · [Dataframe boundary][frame]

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
  considering if a pack-free alternative loses target-owned defaults or
  build-time keyword diagnostics. Python's `ParamSpec` addresses this particular
  relationship. [PEP 612][pep612]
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
  of a literal parameter in arithmetic remains an open migration question.
  [Current use in arithmetic][tensor-at]

## Open decisions

1. **What should happen to an arbitrary forwarding wrapper?** Keep the target
   and caller fixed. `invoke(search, "arx")` must use the target's default of
   10, while substituting `another` yields 20. Today's compiler rejects
   `invoke(search, "arx", 5, limit=6)` before execution. Ordinary homogeneous
   rest parameters cannot express all three facts. Decide whether to keep
   signature capture for this use, express the relation another way, or accept a
   documented loss of checking. [Forwarding examples][forward] · [Existing
   diagnostics][diagnostics]
2. **How should a caller ask for a checked result?** Select a count handler from
   a mixed registry and demand a `Reply`. Which expression states that demand?
   When can the compiler reject it before the target has side effects? Requiring
   a result and discarding it must remain distinguishable.
3. **How far should Python-style spelling extend?** The scope and substitution
   rules work with inferred ordinary calls. Compare `Box[str]("arx")` with
   today's explicit angle-bracket call, including a class alias and the
   expression `boxes[index]`. For a function whose type parameter appears only
   in its result, consider a call without a typed destination. It must either
   have a way to select the type or give a useful inference diagnostic.
4. **Which partial shapes should a class expose?** The tensor example needs
   bare, element-only and exact two-dimensional forms. A row-only contract such
   as `MyTensor[i32, 2]` would make a fourth promise. Decide how a class author
   would express that requirement before admitting this extra form. Omission in
   an annotation never supplies a default constructor argument.
5. **What if the name or the target is ambiguous?** Test a value parameter named
   `Item` inside `Box[Item]` against the proposed collision diagnostic. Test an
   overloaded callable with the same result and two distinct input types. A
   result-only annotation cannot by itself select one overload.

## Future work

Signature-changing decorators, heterogeneous pipelines, arbitrary-rank shape
relations and key-specific result inference can each be investigated with a
caller of their own. An implementation plan can follow agreement on the language
contract.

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

[baseline]: arxep-0001-arx-syntax.md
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
