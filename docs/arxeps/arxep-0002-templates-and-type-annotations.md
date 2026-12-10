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
header also tells readers which type arguments its public annotation accepts.
Ordinary uses need a type expression such as `Box[str]` and a call such as
`Box("arx")`. This draft proposes retiring `@<...>` and `@{...}` and asks which
existing guarantees need another way to express them. The examples below
describe a language for review.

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

### Rules and consequences

**Declaration, use and inference.** A name in a generic header introduces a type
parameter. `[Item]` is the ordinary spelling and `[Item: Type]` makes the same
domain explicit. In `value: Item` the name denotes the type bound by the
enclosing declaration. At `return value`, the expression denotes the value
supplied by the caller. The type parameter can also appear in an explicit type
operand such as the destination of `cast(value, Item)`, subject to the usual
conversion rules. An annotation never executes a user-defined function to
discover its grammar.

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

A call may infer a specialization when the supplied arguments and expected type
determine one compatible binding for each parameter. Conflicting evidence is a
build-time error. A bare annotation such as `Box` promises only membership in
the class. A consumer of `list[Box]` cannot assume every box contains an
integer. Through a bare reference, a write must preserve the hidden element type
even if another reference still sees `Box[str]`. An empty annotation `Box[]` is
invalid. Constructors and methods do not implicitly expose their ordinary
parameters as annotation slots.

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

**Values and shapes.** The proposed template header binds types. Dimensions may
be ordinary integer arguments or one tuple argument. A two-element tuple and a
value holding an arbitrary number of dimensions have different types. Neither
requires a star in a template. Keep the current tensor use cases
`tensor[i32, 2, 2]` and `tensor[i32, ...]` as compatibility cases. The first
fixes two extents and the second leaves the shape to runtime. Dataframes
continue to use `dataframe` and can validate a schema at construction. [Tensor
examples][tensor] · [Dataframe boundary][frame]

A library author might want a stronger promise about an instance field. The
following is a **candidate** for review. It shows what one additional annotation
slot would buy. The type-only design above also works without it.

```arx
type Shape = tuple[i32, i32]


class Grid[
  Item,
  self.shape?: Shape
]:
  fill: Item

  fn __init__(self, fill: Item, shape: Shape) -> none:
    self.fill = fill
    self.shape = shape
```

The second header slot would declare the stable field `shape`. A bare `Grid`
promises a grid. `Grid[i32]` adds an element type. `Grid[i32, (2, 3)]` also
promises the stored shape. For a destination with that last annotation,
`Grid(0, (2, 3))` fits and `Grid(0, (3, 2))` fails. A known disagreement is
diagnosed at build time. A runtime shape requires a check at the boundary.
Changing that shape through an alias must never silently invalidate the checked
promise. Only trailing positional details may be optional. Omitting a detail in
an annotation leaves the constructor's required arguments untouched.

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
  when the data exists, with no field-slot syntax. A consumer requiring a fixed
  shape must repeat the check or accept a dedicated checked class. Rust const
  generics illustrate the stronger alternative where a dimension participates in
  type identity. [Rust generic parameters][rust]

## Drawbacks and compatibility

Removing the braces works directly for a bound *name*. It does not turn every
expression between braces into an ordinary Arx type. Compare these migrations
against existing callers. [Current class contracts][classes] · [PR
#312][pack-review]

- `@{Item}` becomes `Item` wherever the type parameter is in scope. An argument
  formerly named `Item` may need renaming under the proposed collision rule.
- `@{self.item.type}` can become `Item` when the field is declared `item: Item`.
  An inferred or inherited field with no accessible type name still needs a way
  to refer to its declared type.
- `@{FIELDS["retries"]}` currently selects a type at specialization time.
  Stripping the braces to produce `FIELDS["retries"]` would suggest ordinary
  indexing. If the set of fields is fixed, the author can explicitly name the
  relevant type. Static selection from an arbitrary named pack has no agreed
  replacement.
- `Callable[[Request], Reply]` becomes `callable[Reply, [Request]]`.
  `Callable[..., Reply]` becomes `callable[Reply]`. Replacing the latter with
  bare `callable` would discard useful information.
- Today's `Window<i32, 4>(7)` and `Window<i32, 2>(7)` denote distinct
  specializations. An ordinary constructor argument can supply the width but
  would lose that difference in type identity. The same caution applies to
  changing the public contract of a tensor. [Value specializations][classes]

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
4. **Which evidence remains valid through an alias?** Decide whether a shape
   refines one instance or changes its type identity. Attempt to mutate that
   shape after a check. Try writing an integer through a bare `Box` alias of a
   `Box[str]` as a second test of this rule.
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
  [PEP 612, parameter specification variables][pep612] and [Rust generic
  parameters][rust]

## Changelog

- 2026-12-09 — Initial draft bringing template binding and annotation promises
  into one proposal.
- 2026-12-09 — Reorganized the draft around scoped type names, inferred calls,
  and the migration of explicit template references. Separated the choice of
  explicit specialization syntax from the core binding rule.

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
[typing]: https://docs.python.org/3/library/typing.html#annotating-callable-objects
[pep612]: https://peps.python.org/pep-0612/
[rust]: https://doc.rust-lang.org/reference/items/generics.html
