# Arx Capability Matrix

This is the compact end-to-end support boundary, not a method catalog or a
stability promise. Tokenization or an ASTx node alone does not establish Arx
support. Package APIs and syntax may change before Arx 2.0 with coordinated
caller updates and concise migration notes.

| Area                                                                     | Supported boundary                                                                                                                                 | Important limits                                                                                                                            |
| ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| [Functions](functions.md) and [types](datatypes.md)                      | Name-first variables, parameter binding modifiers, initializer inference, named calls, bounded templates                                           | No parameter/return inference, first-class function values, closures, argument unpacking, or runtime tagged unions                          |
| [Numeric safety](specification.md#fixed-width-integer-overflow)          | Lossless promotion, checked arithmetic/casts, scalar compound assignment, explicit wrapping                                                        | 8–64-bit integers; no bigint fallback; typed recoverable dynamic failures                                                                   |
| [Sets](collections.md#sets)                                              | Typed integer, Boolean, and string sets with membership, iteration, algebra, predicates, and mutation                                              | Owned locals and results, with shared and exclusive call borrows                                                                            |
| [Control flow](control-flow.md)                                          | `if`/`elif`/`else`, `while`, count loops, lazy-range/scalar-list `for ... in`, `break`/`continue`, `try`/`except`/`else`/`finally`, checked `with` | No Arx general generators or context-exit suppression; see the [exception boundary](../support-matrix.md#exception-capability-boundary)     |
| [Modules](modules.md) and [projects](projects.md)                        | One entry graph; local, relative, namespace, stdlib and installed imports                                                                          | Cycles fail; no multiple direct CLI entries or executable module-level initialization                                                       |
| [Classes](classes.md) and [files](file-io.md)                            | Strong and weak references, lifecycle and copy hooks, string/File/class fields, and read-only borrows of const scalar fields                       | No owning list/Arrow fields, class containers, cycles, general foreign object ABI, or fatal cross-frame unwinding                           |
| [Lists](collections.md#lists) and [text](built-in-types.md#parsing-text) | Owned lists with independent cloning, whole-list call borrows, local and call-scoped element borrows, and Unicode text parsing                     | No negative text indices/bounds, non-unit text steps, embedded NUL, or owning generator captures                                            |
| [Tensors](collections.md#tensors)                                        | Readonly fixed-shape numeric values; runtime-shaped parameters with checked rank-one indexing                                                      | No general runtime shape calculus or runtime-shaped returns                                                                                 |
| [DataFrames and Series](collections.md#dataframes-and-series)            | Static/rich schemas, runtime-schema locals/returns, exact checked casts, numeric/Boolean nullable expressions                                      | No unchecked runtime column access; rich storage does not imply rich scalar arithmetic                                                      |
| [CSV](csv.md), [Parquet](parquet.md), [Arrow IPC](../apache-arrow.md)    | Eager chunked frames, explicit streams, snapshots, C Data/C Stream interchange                                                                     | Native toolchain required; format restrictions apply; TCP is blocking/POSIX without TLS/Flight                                              |
| [Native packages](native-packages.md)                                    | Declarative registered C ABI dependencies                                                                                                          | No raw-pointer source API, callbacks, plugins, or stable general FFI ABI                                                                    |
| [CLI](compiler-cli.md) and [tests](testing.md)                           | Inspect, compile, run, and isolated compiled tests; structured diagnostics                                                                         | Host toolchain controls linking; no interactive shell                                                                                       |
| [Docstrings](docstrings.md) and [lexical syntax](syntax.md)              | Douki validation, UTF-8 source limits, Unicode locations                                                                                           | Docstrings are omitted from AST/IR; `then` and operator declarations remain reserved; readonly/immutable/comptime modifiers are unsupported |

[ArxPy](../arxpy/index.md) provides Python parse/check/compile/run workflows.
[ArxJIT](../arxjit/index.md) still executes Python fallback, not native
dispatch.

A support claim needs aligned frontend, ASTx, semantics, lowering/runtime,
exports, and positive/negative tests. Unsupported input must fail at the
earliest responsible boundary. Keep [preview safety contracts](specification.md)
and necessary workflow guidance synchronized; adding an API does not require
another handwritten reference page.
