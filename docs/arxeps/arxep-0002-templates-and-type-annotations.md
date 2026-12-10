# ArxEP 0002 — Templates and type annotations

- **Author** Ivan Ogasawara
- **Status** Draft
- **Type** Standards Track
- **Created** 2026-12-09
- **Resolution** Pending community review.

## Abstract

Let an Arx author declare type parameters on a class, function or method and use
those names directly in annotations. A class header would describe what a caller
may write inside its annotation brackets. A caller could ask for the class alone
or for more precise guarantees. For callable values, the caller could require
callability, a particular result, or a result and specific arguments. This
proposal brings templates and annotations together because a single name can
connect a class field, an argument to a callback and a method's result. It also
identifies what Arx would lose by removing template packs.

## Motivation

Arx's HTTP server takes a handler, calls it with a request and writes the
response. Imagine putting a dictionary of routes in front of that server: every
lookup must still produce a handler the server can call. A plugin runner can
also look up a handler, yet it may invoke it purely for a side effect. Giving
both dictionaries the weakest annotation would let a wrong HTTP handler survive
until its first request. Requiring the full HTTP promise from plugins would
constrain results the runner simply discards. [Current HTTP server][http]

Authors face a second problem when defining their own types. Today a class
declares a parameter in `@<T>`, references it as `@{T}` and exposes a
specialized type such as `Box[i32]`. A forwarding function can also bind ordered
positional and named template packs and expand them in multiple places. These
mechanisms do real work. For example, two possible targets can have different
default values and the forwarder preserves the selected one. The question is how
much of that machinery authors of an ordinary class or callback ever need to
see. [Current class contracts][classes] · [Forwarding examples][forward]

### Terms used in this proposal

| Term               | Meaning in an Arx program                                                                                                              |
| ------------------ | -------------------------------------------------------------------------------------------------------------------------------------- |
| Type               | A set of values and the operations a caller may rely on for those values. A class supplies a named instance type as well as behavior.  |
| Type expression    | Source that denotes a type, such as `i32`, `list[str]` or a type parameter in its scope. A type alias gives such an expression a name. |
| Annotation         | A type expression attached to a declaration. It states the promise its producer must satisfy and its consumer may use.                 |
| Template parameter | A name bound by a declaration and substituted when a class, function or method is specialized.                                         |
| Value argument     | Data passed to a constructor or call. A shape tuple can be one value argument regardless of how many dimensions it contains.           |

## Proposal

[ArxEP 0001][baseline] describes shipped syntax. The examples below marked
**proposed** are design examples. They illustrate source an Arx author should be
able to write if the proposal is adopted.

### Using the change

**Proposed — a class and a method each bind one type.** The class introduces
`Data`. The method introduces `Out`. Read the expression `convert(self.data)` to
see why the callback must accept `Data`. Read `Response<Out>(...)` to see who
consumes its result.

```arx
class Response[Data: Type]:
  data: Data

  fn __init__(self, data: Data) -> none:
    self.data = data

  fn map[Out: Type](self, convert: callable[Out, [Data]]) -> Response[Out]:
    return Response<Out>(convert(self.data))


fn length(word: str) -> i64:
  return len(word)


fn double_count(count: i32) -> i64:
  return cast(count + count, i64)
```

For `word: Response[str] = Response<str>("arx")`, `word.map<i64>(length).data`
is `3`. Changing just the callback to `double_count` gives a build-time error at
the callback argument. Both functions return `i64`, and only one accepts the
stored string. Nested annotations compose in the same way: the field of
`Response[list[i32]]` holds a list.

**Proposed — a user-defined callable.** A class can have different constructor
and call arguments. For this class the entire public annotation definition is
the single slot `Result: Type`.

```arx
class MyCallable[Result: Type]:
  answer: Result

  fn __init__(self, answer: Result) -> none:
    self.answer = answer

  fn __call__(self, query: str) -> Result:
    return self.answer
```

`status: MyCallable[i32] = MyCallable<i32>(200)` binds the constructor's
`answer`. Calling `status("health")` checks the instance method's `query` and
returns `200`. Calling `status(200)` is a type error. The same instance can be
passed to `word.map<i32>(status)`. There is no additional call-parameter slot to
keep consistent with the method.

**Proposed — an ordinary class without a template.** A concrete callable needs
no header to participate in that same API.

```arx
class WordLength:
  fn __call__(self, word: str) -> i64:
    return len(word)
```

`word.map<i64>(WordLength())` returns a response containing `3`. The class
annotation is `WordLength`. Writing `WordLength[i64]` would be a build-time
error because its author declared no public slot. A method's return type alone
does not define new annotation syntax.

**Proposed — a free function with typed rest parameters.** Some authors need any
number of arguments of one kind. The star belongs to the parameter they iterate
over.

```arx
fn pipe[Item: Type](value: Item, *steps: callable[Item, [Item]]) -> Item:
  result: var :: Item = value
  for step in steps:
    result = step(result)
  return result


fn twice(n: i32) -> i32:
  return n * 2


fn positive(n: i32) -> bool:
  return n > 0


fn all_pass[Item: Type](value: Item, **checks: callable[bool, [Item]]) -> bool:
  for name in checks:
    if not checks[name](value):
      return false
  return true
```

`pipe<i32>(3)` returns `3`. Calling `pipe<i32>(3, twice, twice)` returns `12`.
`all_pass<i32>(3, quantity=positive)` returns true. Replacing `positive` with
`twice` fails the result requirement at build time. The keyword `quantity` is
chosen by the caller. A function with a fixed keyword such as `limit: i32 = 10`
should declare it as an ordinary parameter so the compiler can diagnose a
misspelled name. A pipeline whose result type changes at every step can use
successive `map` calls. The single `Item` in `pipe` deliberately requires the
same type at every step.

### Rules and consequences

**Binding and composition.** Use one bracketed declaration after the name,
including across lines. Its type parameters have lexical scope in the
declaration and its body. Bare names such as `Data` replace explicit template
interpolation there. Capitalization is a reading convention. Each declaration
binds its own names. A subclass supplies arguments to its generic base, and a
method can refer to its enclosing class's parameters. In the following proposed
example, reading an inherited member makes the order of the base arguments
observable.

```arx
class Pair[First: Type, Second: Type]:
  first: First
  second: Second


class Flipped[Left: Type, Right: Type](Pair<Right, Left>):
  tag: i32


fn first_value(pair: Flipped[i32, bool]) -> bool:
  return pair.first
```

Here `pair.first` is a `bool` and `pair.second` is an `i32`. Changing the return
expression to `pair.second` fails the declared `bool` promise. An imported alias
retains the identity of the original class. Review must settle collisions where
today's explicit template and value references can coexist.

**Declaring versus using a type.** In a type position `Response[str]` expresses
a promise. At a constructor `Response<str>("arx")` explicitly selects a
specialization and then supplies a string. A concrete expected type can supply a
uniquely determined specialization as in
`word: Response[str] = Response("arx")`. Ambiguity requires an explicit
argument. A bare annotation such as `Response` promises membership in the class.
It gives the consumer no particular `Data` to use as an `i32`. Bare annotations
also allow a caller to stop at a useful depth, as in `list[Response]`. An empty
`Response[]` is invalid. Ordinary parameters in `__init__` and `__call__` do not
automatically become public annotation slots.

**Callable promises.** The first public slot is always the result. The inner
list, when present, describes the positional arguments a caller may supply. The
following forms denote different promises.

| Proposed annotation          | What code using that annotation may rely on                                                                            |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| `callable`                   | Invoke for an effect. The result can be discarded. Using it as a specific type requires further evidence.              |
| `callable[Reply]`            | A normal return yields a `Reply`. The annotation leaves the accepted arguments unspecified.                            |
| `callable[Reply, []]`        | Calling with zero arguments is valid and a normal return yields a `Reply`.                                             |
| `callable[Reply, [Request]]` | Calling with one positional `Request` is valid and a normal return yields a `Reply`.                                   |
| `callable[none, [Request]]`  | The handler's return contract is `none`. A side-effect-only caller that can discard any result needs a weaker promise. |

For a dictionary of HTTP endpoints with the shared type
`dict[str, callable[Reply, [Request]]]`, check known handlers when inserted. A
lookup by a runtime path may then be called with a request and its result sent
as a reply. If the same table instead holds a count handler and a text handler
under bare `callable`, lookup establishes callability. Assigning its result to
`Reply` requires a checked boundary. A destination annotation alone cannot prove
that an integer is a reply. A missing key, invalid arguments and an exception
raised by a correctly typed handler are three separate outcomes.

Check a known mismatch in semantic analysis. Where the promise leaves inputs
unknown, check supplied arguments against the selected target before its body
runs. Evaluate supplied expressions once. A normal result must satisfy the
promised type before a typed consumer sees it. An exception propagates and a
discarded owned result must be released exactly once. An argument check can
prevent entry to the handler. Side effects of evaluating the arguments have
already occurred. The public spelling of an explicit result check remains open.

Current Arx already checks a dynamically selected positional call with a known
result. For example, `Callable[..., i32]` can accept a stored handler, return an
integer on a valid invocation and raise a catchable `TypeError` when required
arguments are missing. The result-only row gives that contract a shorter
spelling. The bare row would add the ability to omit the result promise too.
[Executable callback example][dynamic]

**Values and dimensions.** The proposed template header binds types. It has no
`*DIMS`, `**FIELDS` or `N: Value[i32]` binder. Stars remain available in
function parameters and at calls that expand arguments. A finite list of field
names and types belongs in a declaration, or in an ordinary schema value when
the names are supplied at runtime. A class that needs two dimensions can take
two integer constructor arguments. A class that processes a shape as one value
can take a tuple. A fixed two-element tuple and an arbitrary-rank shape carry
different information. Neither requires template expansion. Keep the existing
tensor user cases `tensor[i32, 2, 2]` and `tensor[i32, ...]` as compatibility
cases. The first fixes both extents. The second reads the shape at runtime. This
proposal does not require changing the tensor implementation or adding schema
slots to `dataframe`. The dataframe constructor already accepts a schema when a
consumer needs to check one. [Tensor examples][tensor] · [Dataframe
boundary][frame]

**Candidate for user-defined value refinements.** A concrete example for review
is a library class which publishes a stable field as an optional annotation
detail. Here the receiver-qualified name identifies exactly which value supplies
the promise. The question mark belongs to the annotation slot. The constructor
still requires both arguments.

```arx
type Shape = tuple[i32, i32]


class Grid[
  Item: Type,
  self.shape?: Shape
]:
  fill: Item

  fn __init__(self, fill: Item, shape: Shape) -> none:
    self.fill = fill
    self.shape = shape
```

Under this candidate the header declares the field `shape` of type `Shape`.
`Grid[i32]` describes any shape for that element type. `Grid[i32, (2, 3)]`
additionally requires the constructed instance to have that shape. Compare the
same initializer with one dimension changed:

```arx
fits: Grid[i32, (2, 3)] = Grid<i32>(0, (2, 3))
wrong: Grid[i32, (2, 3)] = Grid<i32>(0, (3, 2))
```

Reject the second assignment at build time when provable, otherwise at the
checked boundary. Both constructors satisfy the shorter `Grid[i32]` promise. A
shape used as lasting evidence must remain stable through aliases. For
positional slots, allow only trailing optional details, supplied in order.
Omitting a detail weakens the promise while preserving the constructor
requirements and the stored value. This example needs no special grammar for
dataframe columns. Whether Arx needs the field syntax at all is an open
decision.

## Alternatives

| Approach                                                                            | Benefit and tradeoff for the same caller                                                                                                                                                                                                                                                     |
| ----------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Keep the current explicit template references, value parameters and packs.          | A library can forward a target's signature and specialize a class by integer value today. A simple wrapper must spell out the same relation in several places.                                                                                                                               |
| Adopt scoped type parameters and retain signature capture only for forwarding APIs. | Ordinary classes get simpler and `invoke` keeps today's diagnostics. Wrapper authors must still learn a separate capture mechanism. If no pack-free design preserves keyword and default binding, either keep this facility for those callers or explicitly decide to give up the guarantee. |
| Require only bare `callable` everywhere.                                            | A plugin registry is easy to declare. The HTTP router loses early evidence that it can call each handler with a request and send the result.                                                                                                                                                 |
| Require a full signature everywhere.                                                | The router gets both guarantees. A plugin runner or mixed registry must invent a common signature, introduce adapters, or maintain separate tables.                                                                                                                                          |
| Give each class an annotation hook, a string grammar, or a second annotation block. | A library can define unusual forms. A reader must find a second definition to learn that `MyCallable[i32]` fixes the result. No example here needs user-executed code during parsing.                                                                                                        |
| Keep value promises entirely in constructors and ordinary validation.               | A grid is easy to construct from runtime dimensions. A consumer that requires precisely two rows must repeat a check or use a dedicated class. This is a credible simpler alternative to the field-slot candidate.                                                                           |

Python's type parameter declarations show how a scoped type name can be reused
in annotations. Its parameter specifications address the harder case of one
callable forwarding another's signature. Rust const generics show why an author
might deliberately want a width to participate in type identity. Arx can learn
from all three while choosing which promises its own callers need. [PEP
695][pep695] · [PEP 612][pep612] · [Rust generic parameters][rust]

## Drawbacks and compatibility

Existing `Callable[[Request], Reply]` would read `callable[Reply, [Request]]`.
Existing `Callable[..., Reply]` corresponds to `callable[Reply]`. Converting it
to bare `callable` would lose its result promise. Simple type templates have a
direct rewrite from `@<T>` and `@{T}` to a declaration slot and scoped name.
Existing value specializations and forwarding packs do **not** have a general
textual rewrite.

For example, today's `Window<i32, 4>(7)` and `Window<i32, 2>(7)` are distinct
specializations and the width is available inside each method. Moving width to a
constructor argument can preserve the value returned by `width()` while losing
distinct type identities. Similarly, erasing the signature in a reusable wrapper
can move an invalid call from build time to runtime. Review those losses
explicitly before retiring the existing mechanisms. Authors of wrappers and
specialized containers bear most of this migration cost. Dynamic calls also
require runtime argument checks. Their cost under the proposed design remains
unmeasured. [Value-specialized class][classes] · [Existing
diagnostics][diagnostics]

Two source forms deserve special attention during review. A typed receiver field
such as `@{self.item.type}` currently follows the declared field type through
specialization. A computed reference such as `@{FIELDS["retries"]}` can select a
type from a named pack. Reusing a named `Item` can cover the first case when the
field has that declared type. For the second, an ordinary dictionary lookup
yields a value, and preserving a statically selected member type would require
an explicit declaration or another justified mechanism. [Current class
contracts][classes] · [Design in PR #312][pack-review]

## Open decisions

| Decision before acceptance                                                                              | Example that distinguishes the choices                                                                                                                                                                                                                                                                                                 |
| ------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| How can a generic wrapper refer to the selected target's parameters without template packs?             | `invoke(search, "arx")` must use `search`'s default of 10, while selecting `another` yields 20. The existing compiler rejects `invoke(search, "arx", 5, limit=6)` before execution. Preserve evaluation order, keyword ownership and duplicate detection. A catch-all list and dictionary convey too little for that build-time check. |
| How can a consumer safely obtain a typed result from a bare callback?                                   | Select a callback returning an integer from a mixed table and demand a reply. Decide the explicit operation and when it reports the mismatch, including whether an already-known return declaration permits rejecting the call before side effects.                                                                                    |
| Should a user-defined value slot be public, and does it refine one instance or select a distinct class? | Compare two grids with different shapes, then try changing a checked shape via an alias. Compare the operations available on a bare grid and on a grid after a successful shape check.                                                                                                                                                 |
| What does a shortened annotation preserve for generic methods and mutable collections?                  | Put a `Response[str]` behind bare `Response`. Reading its data as an integer needs evidence. Writing an integer through that reference must not invalidate the original string promise.                                                                                                                                                |
| How do names, parameter modes and overloads resolve?                                                    | A method with a value parameter named like the class type parameter works under today's explicit references. Decide on a diagnostic or disambiguation. For an overloaded callable object, a full input signature can select an overload. A return-only annotation may leave multiple candidates.                                       |

## Future work

Signature-changing decorators, type-changing variadic pipelines, arbitrary-rank
shape relationships and key-specific result inference for heterogeneous
registries each need a caller of their own. They can be evaluated separately.
Any engineering plan follows a decision on the language contract.

## Discussions

- [Proposal review, PR #313][review]
- [Issue #297, existing template and callable design][issue]
- The proposal is open for review. A final call has not been announced.

## References

- [ArxEP 0001, syntax baseline][baseline]
- [Current class and template contracts][classes], [forwarding
  fixtures][forward] and [negative binding examples][diagnostics] at upstream
  `e0143c3`
- [Python type parameter syntax][pep695], [parameter specification
  variables][pep612] and [Rust generic parameters][rust]

## Changelog

- 2026-12-09 — Initial draft bringing template binding and annotation promises
  into one language proposal.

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
[frame]:
  https://github.com/arxlang/arx/blob/e0143c3854c0a219290008b4096b5283ee787d0c/packages/arx/tests/arx/test_schema_frame.x#L116-L143
[pack-review]: https://github.com/arxlang/arx/pull/312
[review]: https://github.com/arxlang/arx/pull/313
[issue]: https://github.com/arxlang/arx/issues/297
[pep695]: https://peps.python.org/pep-0695/
[pep612]: https://peps.python.org/pep-0612/
[rust]: https://doc.rust-lang.org/reference/items/generics.html
