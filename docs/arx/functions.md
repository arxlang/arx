# Functions

Functions keep `fn name(parameters) -> return_type:`. Optional declaration
modifiers precede the return type:
`fn calculate(value: i32) -> private :: i32:`. The modifier group describes the
function, not its returned value. Omission means `public`; explicit `public ::`
is equivalent. `private` restricts access to the defining Arx module, including
from-imports and namespace calls; it does not change native symbol linkage or
the extern ABI. `protected`, `static`, `abstract`, and inline `extern` are
method-only policies.

Parameter bindings are separate: `value: const :: i32` prevents callee-side
rebinding without restricting the caller's binding or freezing an object.
Omitted parameter modifiers mean `var`. Callable names do not accept `var` or
`const`, and return types remain explicit.

Signatures may wrap parameters, modifiers, and the return type across lines,
including placing the final `:` on its own line. Header continuation does not
open a block; body indentation is relative to the `fn` declaration. This does
not introduce general multiline expressions or new wrapping rules inside type
expressions. See the template example below for a complete wrapped program.

## Definition Syntax

````arx
```
title: Function definition
summary: Shows the structure of a function declaration.
```
fn add(x: i32, y: i32) -> i32:
  ```
  title: add
  summary: Returns x plus y.
  ```
  return x + y
````

## Returning a tuple

Use `tuple[i32, str]` for a fixed pair with an integer in position zero and a
string in position one. A comma packs the elements into one immutable value.
`return count, label` and `return (count, label)` are equivalent. `(count)`
groups a scalar, `(count,)` packs a singleton, and `()` is the empty tuple.

````arx
```
title: Read both positions of a returned tuple
```
fn describe(count: i32) -> tuple[i32, str]:
  ```
  title: Return a count and its label
  ```
  return count, "items"

fn main() -> i32:
  ```
  title: Read the label and return the count
  ```
  result: auto = describe(3)
  print(result[1])
  return result[0]
````

Each element is evaluated once, from left to right. If an element raises, Arx
releases values already acquired by the tuple. A constant integer index selects
a statically typed position. Negative indices count from the end. Arx rejects a
dynamic index, an out-of-range index, and assignment to a tuple position.

## Calling Functions

An argument list may end with a trailing comma, whether the call fits on one
line or spans several lines.

````arx
```
title: Function call example
summary: Defines a helper function and calls it from main.
```
fn double(v: i32) -> i32:
  ```
  title: double
  summary: Returns v multiplied by two.
  ```
  return v * 2

fn main() -> i32:
  ```
  title: main
  summary: Calls double with a constant input.
  ```
  return double(10)
````

## Keyword Arguments

Ordinary functions and instance/static methods accept named arguments, including
through imported aliases and module namespaces:

```text
add(y=2, x=1)
add(1, y=2)
helpers.add(x=1, y=2)
counter.read(offset=3)
identity<i32>(value=7)
```

Positional arguments must precede keywords. Names are case-sensitive and must
match the resolved declaration. Existing ordinary function-call lookup remains
module-visible and separate from lexical local-value lookup; builtin/class
shadowing rules are unchanged. Duplicate names, positional/name collisions,
unknown names, and missing required parameters are compilation errors. Unpacking
(`*args`, `**kwargs`) and keyword-only/positional-only parameter declarations
are not supported.

The receiver is evaluated first, then all explicitly supplied values exactly
once in source order, even when their names reverse parameter order. Omitted
defaults run afterward in parameter declaration order. Unlike Python, Arx
already evaluates defaults at **call time**; they may reference earlier bound
parameters, and method defaults may read `self`. For `f(a, b=a+1, c=b+1)`,
`f(c=9, a=2)` calls with `(2, 3, 9)` and does not evaluate `c`'s default.
Dynamic methods bind names/defaults through the statically selected interface,
then dispatch positional values to the override.

Fixed extern parameter names can be used; any existing C variadic tail stays
positional and uses existing promotions. Keywords do not enable unsupported FFI
types. Parser intrinsics and collection operations without a named-call schema
still reject keywords. The range intrinsic accepts named `start`, `stop`, and
`step`; a single positional operand denotes `stop` unless `stop` is supplied by
name. See [range workflows](control-flow.md#for-loop-for-in-style).

## Default Parameter Values

Function, method, and extern parameters can declare trailing default values with
`=`. Calls may omit defaulted parameters, including a middle default when a
later parameter is supplied by name.

````arx
```
title: Default argument example
summary: Calls a helper using an optional offset.
```
fn add_offset(value: i32, offset: i32 = 1) -> i32:
  ```
  title: add_offset
  summary: Adds an optional offset to value.
  ```
  return value + offset

fn main() -> i32:
  ```
  title: main
  summary: Uses the declared default offset.
  ```
  return add_offset(4)
````

## Template Functions

Use `@<T>` or `@<T: Type>` on the line before a function or method. Both let
each caller select a type. `Type` is a compile-time constraint here. Omitting
the constraint supplies no argument. Prefer `UPPER_SNAKE_CASE` for template
names. Mixed-case names remain valid and case-sensitive.

```arx
@<T>
fn identity(value: @{T}) -> @{T}:
  return value

@<T: Type>
fn forward(value: @{T}) -> @{T}:
  return identity<@{T}>(value)
```

Place the opening `<` directly after the callee name. A space before `<` leaves
it available for comparison. Use `|` to compose unions and module-local aliases
to name them.

Both `identity(7)` and `forward<i32>(7)` return an `i32`. If no operand
determines a parameter, supply all type arguments explicitly. A singleton bound
such as `@<T: i32>` requires exactly that type. A finite bound such as
`@<T: i8 | i32>` accepts either member individually. An unrestricted parameter
can select the complete union with `identity<i8 | i32>(7)`. Storage and
ownership rules apply to every concrete signature. For example, returning a
borrowed string parameter directly as an owned string is invalid.

Parentheses group a complete type in an annotation or alias and allow multiline
layout, including unions and nested parameterized types. Continuation
indentation, blank lines, and comments inside the type group do not change body
indentation. Grouping does not introduce tuple types or change type validity.
When a parameter annotation spans lines, prefer a multiline parameter list with
one parameter per line.

````arx
```
title: Template function example
summary: Uses one bounded template parameter with inferred and explicit calls.
```
type SignedInteger = i8 | i16 | i32 | i64
type Float = f32 | f64
type Real = (
  SignedInteger
  | Float
)

@<T: Real>
fn add(
  x: (
    @{T}
  ),
  y: @{T}
) -> private :: (
  @{T}
):
  ```
  title: add
  summary: Adds two values that share one template-bound type.
  ```
  return x + y

fn main(
) ->
  public ::
  i32
:
  ```
  title: main
  summary: Calls template specializations through inference and explicit args.
  ```
  print(add(1, 2))
  assert add<f64>(1.5, 2.5) == 4.0
  return 0
````

Here each call selects one member of `Real`. The inferred types for both
operands must agree. Use two parameters such as `@<A: Real, B: Real>` when the
operands vary independently. Arithmetic still checks overflow at the operand
width before converting the result to a wider return type.

The compiler checks declarations and specializes bodies on demand. A change from
earlier releases is that an invalid operation for an unused combination can
remain undetected until a call requests it. Exercise the combinations your API
promises in tests. Recursive calls to an unrestricted template must preserve its
type arguments.

Untyped numeric literals and floating literal arithmetic use explicit or
concrete sibling context first. Otherwise, inference keeps a source default
admitted by the bound or uses its unique compatible non-nullable numeric member.
Ambiguous choices require explicit specialization. Typed values retain their
actual types; inference does not implicitly choose a nullable wrapper.

## Function Values

Write `Callable[[Param1, Param2], Result]` to annotate a function value.

Use `Callable[[], Result]` for a function with no parameters. Use
`Callable[..., Result]` to accept functions with an unspecified parameter list
and the given result type. When you invoke an ellipsis-typed value, the supplied
positional argument types must match its stored signature. A mismatch raises
`TypeError`.

````arx
```
title: Call a typed function value
```
fn increment(value: i32) -> i32:
  return value + 1

fn apply(operation: Callable[[i32], i32], value: i32) -> i32:
  return operation(value)

fn main() -> i32:
  handler: Callable[[i32], i32] = increment
  assert apply(handler, 4) == 5
  return 0
````

A class instance with one compatible public `__call__` method can be passed,
returned, or stored in a list through a `Callable` type. The callable retains
the instance. Copies share its state until the last owner releases it.

Each entry in a fixed callable signature is required. For example, a value
`check: Callable[[i32, strict: bool], bool]` accepts `check(3, strict=true)`. An
unlabeled entry takes a positional argument. A labeled entry takes a keyword
argument and can be supplied in any keyword order. Direct calls to the
declaration retain its ordinary default arguments.

Signatures can use numeric scalars, Booleans, strings, bytes, classes, and
function values. A function can also return `none`.

### Forwarding a callable’s parameters

A template can capture a callable’s parameter list with a grouped pair of packs.
Use `@{ARGS}` and `@{KWARGS}` together to forward the arguments a caller
supplies. The target keeps its parameter names, calling modes, and defaults.

```arx
@<[*ARGS, **KWARGS], R>
fn invoke(
  target: Callable[[*@{ARGS}, **@{KWARGS}], @{R}],
  *args: @{ARGS},
  **kwargs: @{KWARGS}
) -> @{R}:
  return target(*args, **kwargs)

fn search(query: str, limit: i32 = 10) -> i32:
  return limit
```

Here `invoke(search, "arx")` returns `10`. Both `invoke(search, "arx", 5)` and
`invoke(search, "arx", limit=5)` return `5`. Supplying `limit` twice is a
compile-time error. Each target evaluates its own defaults when omitted.

With an explicit group, `invoke<[str, limit: i32], i32>(search, "arx", limit=5)`
requires a positional string and a named `limit`. An inferred group also works
in a return type. A caller receiving `search` through that type can omit `limit`
and get the default from `search`.

Capture accepts a named function or a callable value with a known signature. For
a callable object, first assign it to a fixed `Callable` type to select its
`__call__` overload. That fixed type determines which arguments can be
forwarded. A value typed as `Callable[..., @{R}]` has no static parameter list
to capture.

## Function Decorators

Place `@name` above an ordinary top-level function to pass that function to a
named decorator during
[module initialization](modules.md#module-initialization). The decorator returns
a function with the same `Callable` signature. The original name then calls the
returned function and retains its parameter names and defaults. A decorator can
return its argument after registering it.

````arx
```
title: Replace a function at startup
```

type Operation = Callable[[i32], i32]

fn double(value: i32) -> i32:
  return value * 2

fn use_double(original: Operation) -> Operation:
  assert original(3) == 3
  return double

@use_double
fn transform(value: i32) -> i32:
  return value

fn main() -> i32:
  assert transform(3) == 6
  return 0
````

When multiple decorators are stacked, the one nearest the definition runs first.
A call before the decorated binding is ready raises an assertion error. The
supported form uses top-level, non-template functions and a bare decorator name,
including names brought into scope by an import.

## Function Body Rules

- The block starts after `:`.
- The next line must be indented.
- A function docstring (if present) must be the first element in the function
  block.
- Function docstrings must use Douki YAML and include at least `title`.

Example:

````arx
```
title: Function docstring placement
summary: Function docstring appears as the first body element.
```
fn add(x: i32, y: i32) -> i32:
  ```
  title: Add two numbers
  summary: Returns x + y.
  ```
  return x + y
````

## Native function declarations

Declare a C function with a bodyless `fn` in a module’s `.xi` file. The
declaration names the exported symbol. Parameters retain their ordinary names
and defaults for Arx callers.

````arx
```
title: Interface for a native provider
```
fn vendor_call(x: i32) -> i32
````

The earlier spelling, `extern vendor_call(x: i32) -> i32` in `.x`, is deprecated
starting with the next minor release (target 1.35.0). Existing declarations
still compile. See
[native packages](native-packages.md#migrating-a-standalone-declaration) for the
provider mapping, including directly linked system functions.

## Native file construction

[`File` and `open`](file-io.md) share checked construction and return ordinary
File references. Their restricted native settings are not arbitrary Python
keyword forwarding. [Class constructors](classes.md) bind keywords through
`__init__`; ordinary function/method binding follows the rules above.

## Typed method packs

A function or method can declare `@<[*ARGS, **KWARGS], R>` and accept
`*args: @{ARGS}` and `**kwargs: @{KWARGS}`. A method can also use packs declared
by its class. Each named entry becomes a required keyword parameter. See
[the Shifter example](classes.md#statically-typed-method-packs) for a method
that forwards both kinds of pack to a free function.
