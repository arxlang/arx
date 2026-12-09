# Arx design cases

Use these cases independently. Arx fragments quoted as current refer to upstream
commit `23205134c140372c25725a1e3aa444a1bae70790`. Case variations in prose are
thought experiments. Verify the revision before reusing a conclusion.

## 1. The router with a return promise

The HTTP server takes `Callable[[Request], Response]`. After parsing a request
it passes `handler(incoming)` directly to `send`. The example application adapts
a business handler accepting an integer ID into the router's request interface.
This is a caller with concrete knowledge of both sides of the call. Follow one
request from parsing through the adapter to the response writer.
[Server](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/src/arx/stdlib/http.x#L228-L260)
·
[Item endpoint](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/examples/http-items.x)

Change only the handler's required input from Request to an integer and keep the
result Response. Then restore Request and change only the result to an integer.
Which promise could registration check? Which caller first consumes it? With a
wrong argument, does the error appear while assembling the router or only after
a request reaches an infrequently used route? A user-defined handler can also
raise on an otherwise valid call. Keep that case in the test set. Acceptance of
the function and success of its business logic are different observations.

## 2. Same dictionary operation, three different contracts

All three examples below select `routes[path]` with a runtime path. The
collection syntax and storage strategy are deliberately open. A key lookup has
the same mechanics in each case. The caller's next operation changes what needs
to be known.

| Registry                                                                                       | What the caller does                                               | Question that distinguishes designs                                                                                                                   |
| ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Routes all returning Response, with differing inputs                                           | The router chooses arguments for a route and sends the result      | Can a bad return declaration be rejected at registration? Where does the router learn which argument list applies?                                    |
| A closed table with a count handler returning an integer and a page handler returning Response | One client branches on a key, another consumes an arbitrary lookup | Could a literal key preserve the exact result? What can the arbitrary key promise? Does a union preserve the correspondence between input and output? |
| Hooks contributed by plugins with additional future result types                               | An event loop invokes each for its side effect                     | Would enumerating results buy the client anything? Who releases an owned result that the loop discards? How does the caller observe an exception?     |

The dictionary needs a value contract supporting its operations. It need not
enumerate all return types if its clients make no such promise. A concrete
promise, a finite set of possibilities, and an unknown result with restricted
uses are different contracts. Compare the same two entries under at least two
contracts. For writes, take a second reference to the table, replace an entry,
then read it through the original reference. Ask when cached knowledge stops
being valid. Also try a missing key to keep lookup failure distinct from a call
mismatch.

Current evidence includes a compiled **list** of handlers with a common integer
result and different arities. Selecting an entry dynamically preserves the
integer result while wrong positional arguments raise a catchable error. A list
fixture demonstrates signature behavior. Dictionary key typing, literal-key
narrowing, and mutation require their own evidence.
[Compiled case](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/test_functions.x#L146-L179)

## 3. Using a result, ignoring it, and demanding no value

Take a selected callback that creates an owned Response, another returning an
integer, and another that raises. Compare four clients: invoke as a statement,
bind to an explicit Response, bind to an inferred local, and require a function
declared to return no value. Discarding an owned result requires cleanup.
Requiring no return value is a constraint on what may be invoked. An expected
destination may supply a check, but its mere presence cannot make a mismatched
integer into a Response. A conversion that constructs a new value, a check that
refines an existing value, and an unchecked assertion all have different
consequences.

Put a counter in the argument expression, another at handler entry and a third
in the result destructor. Run the good path, the wrong-argument path, the
wrong-result path and an exception path. Note each counter independently. A
pre-entry check of a trustworthy declaration can reject a side-effecting handler
before its body runs. Checking a boxed result after return can observe a
discrepancy at a different time. Foreign handlers with an unreliable declaration
may require different evidence. If no expected result is available, compare
rejecting inference, retaining a dynamic result, or inferring a common type when
known. None of these outcomes follows from the word “callable.”

The open PR at `6748c6e` exercises an IRx host interface for positional by-value
cases with a native registry. It checks a result requirement or discards the
result. It gives a controlled example for the counters. Its test constructs
semantic input through a host, so it cannot establish an Arx source annotation,
an open plugin ABI, or keyword/default support.
[PR test](https://github.com/arxlang/arx/blob/6748c6ea3f5a0edf596637ecf5d0e31711f9fa98/packages/arx/tests/python/test_function_values.py#L490-L649)

## 4. A type expression inside a class or function template

Start with the running example in which a function binds T and returns a
singleton tuple whose element has the type of its input. Identify the four
distinct operations: declare T, look it up in a type position, build a tuple
type, and construct a tuple value. Instantiate once with an integer and once
with a string. The type expression needs to be reusable even when a concrete
element type replaces T.
[Tuple fixture](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/test_tuples.x#L61-L79)

Repeat the exercise for a class field derived from a named schema entry, then
for a method result projected from an inherited field. In
`retries: @{FIELDS["retries"]}` the author can locate the binder, key and type
use. A runtime dictionary containing a retries value presents a different input.
Change the literal key to a runtime variable. Test a missing key and a class
where a local name shadows an outer binder. Substitute two distinct base
arguments in reverse order and observe an inherited member, since identical
arguments conceal swaps. Try a cyclic projection across two fields.

Draw two candidate boundaries: annotations consume a separately defined type
expression over bound names, or declarations and type expressions share more of
the grammar. For each, trace the exact same four steps and say how a reader
distinguishes a binding, a type reference, a descriptor value and an ordinary
value. Which mistakes can the parser locate? Which require a specialized
receiver or another module? The example establishes these requirements without
selecting brackets, a new grammar, or a new construct.
[Field](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/test_schema_frame.x#L75-L85)
·
[Inherited member](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/support/specializations.x)

### A worked substitution

Use the existing `Base` and `read_base` fixture. To read it on paper, write each
T with its declaration as a subscript. In the class, T determines the type of
the field `item` and the result of `get`. In the separate function, another T
connects the element type of its argument to its result. Each declaration has
its own T. The function's parameter type links the two at use.
[Fixture](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/support/specializations.x#L5-L49)

| Observation while tracing a concrete argument                                         | Information justified                                                                                                                                                                                                |
| ------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The function receives an instance whose base is specialized with `i32`.               | Match the base element against the function's type parameter. The resulting constraint gives that parameter the value `i32` as a **type**.                                                                           |
| The method reads the declared field of that specialized base.                         | Substitution makes the field and the method result `i32`. No runtime field-name lookup is needed for this example.                                                                                                   |
| The free function returns the method's result.                                        | The same return expression satisfies the function's instantiated result. Renaming the function's T to U should preserve every conclusion.                                                                            |
| Now select the field name from configuration, with two fields having different types. | The original derivation no longer identifies one particular field. Establish what preserves the selected name/type correspondence, what operation the caller needs next, and what should happen for an absent field. |

Ask when the configuration is bound. A build input known during specialization
and a file read at application startup can contain identical text and still
justify different guarantees. Change only the selected name: an existing field
of the wrong type and a missing field should remain distinguishable. In the last
row, an annotation demanding an integer and a value actually obtained from a
string field give a counterexample to any rule treating the demand itself as
proof. It leaves room to compare rejection, explicit evidence, tagged
alternatives or restricted use without selecting a grammar.

## 5. Data shape and argument forwarding

Vary rank independently from arity. Calling a function with two dimension
arguments and passing _one tuple_ of two dimensions are different interfaces. A
fixed-length tuple of two integers, an arbitrary-length sequence of integers,
and a family of types specialized by rank also give different information to
callers. Current Arx tuple returns have fixed positional types. Do not assume
syntax for an arbitrary-rank tuple or that a change to tensor is required. Ask
which consumer actually needs rank during analysis, which reads a shape at
execution, and how the caller would express unknown rank without expansion.
[Tuple PR](https://github.com/arxlang/arx/pull/311) ·
[Tensor declaration at the baseline](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/src/arx/stdlib/typing.xi)

For a forwarding decorator, compare “record a function and return the original
function” with “accept the caller's arguments and invoke a replacement.” The
latter needs rules for omitted defaults, reordered labels, duplicates,
evaluation once, and where defaults are evaluated. A tuple or map passed as one
value cannot by itself express that entire contract. Use two handlers with the
same parameter types but different default values. Arx has cases selecting
between defaults 10 and 20. Removal of template packs is a project direction to
analyze against these cases. The exercise requires neither keeping packs nor
redesigning tensor.
[Forwarding fixture](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/test_functions.x#L217-L286)

## 6. Runtime evidence can belong to one value

The dataframe fixture passes differently shaped frames through one function
annotated `dataframe`. It checks a schema before typed access, including a
wrong-schema error. Compare a known literal field in a specialized class with a
field inferred from the shape of one constructed frame. Move an instance through
an alias, return it from a function, replace it, and access the same field
again. Decide whether the original evidence is a property of a nominal type, of
this particular immutable snapshot, or of a previous check whose assumptions can
be invalidated. Repeat with an empty frame: absence of rows does not imply
absence of a declared schema.
[Schema fixture](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/packages/arx/tests/arx/test_schema_frame.x#L116-L143)
