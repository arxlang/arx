# ArxEP-0002 native experiments

[M0 of #323](https://github.com/arxlang/arx/issues/323#issuecomment-7717592713)
uses the
[code and workflow at 20e3121](https://github.com/arxlang/arx/tree/20e3121d8546369ff32676fbfaf2ae8a2507fae9),
including the work completed in #297. The author accepted the
[proposal](../../../../../docs/arxeps/arxep-0002-templates-and-type-annotations.md)
for implementation in [PR #325](https://github.com/arxlang/arx/pull/325). The
`![` spelling remains in the design pending a
[syntax review](../../../../../docs/arxeps/arxep-0002-templates-and-type-annotations.md#future-work).

Run `pytest packages/arx/tests/python/test_arxep_0002.py` with Clang on PATH.
Each program uses the existing compiler, verifies LLVM and executes a linked
binary. The fixture classes implement a closed set of cases. They have no
special meaning in Arx.

## What each layer established

- **Arx lexer** Tokens retain the line and column of both characters in `![`.
  The test recognizer uses them to reject a gap, including a comment.
- **Parser and ASTx** Current headers, value slots, class applications, captured
  signatures and indexed calls reach ASTx. The fragment probe distinguishes
  headers, nested types, optional labels, negation, comparisons and indexing
  without symbol lookup. The shipping parser rejects `fn first![T]` and the
  standalone type `Any`.
- **IRx analysis** S010 rejects the cross-width alias before a write, a
  mismatched peer and the whole union as one bound member. The unrestricted
  version accepts that union. Capturing `base.read` as an attribute fails with
  S006. The existing `test_callable_conversion_diagnostics` rejects a borrowed
  list parameter in an indirect conversion.
- **LLVM** The fixtures use specialization, virtual methods, checked projections
  and the registered class and list lifetimes. A class drop previously called
  ordinary list destruction on inherited callable storage. It now calls
  `irx_list_callable_destroy` with `irx_class_release` and records the first
  error while cleanup continues.
- **Native** A recovered alias reads 31 after its creator exits. Direct and
  forwarded calls agree on 10, 20, 5 and 47. The hash table resolves colliding
  keys, keeps a selected target alive during replacement and releases every
  receiver even when one finalizer raises.

## Decisions for the next consumers

The C numbers refer to the
[issue's proposed interfaces](https://github.com/arxlang/arx/issues/323#issuecomment-7717592713).
Only the class cleanup change ships outside the experiments. No new public
signature or binary layout is frozen here.

- **C1–C3, M1.** Use ASTx `TemplateParam` for ordered fixed slots. Share IRx
  binding and substitution between classes and functions. IRx should key each
  specialization by canonical declaration and ordered bindings.
  `Window[i32, 4]`, `Window[i32, 2]` and `Other` have the same payload shape.
  Sharing code by layout must preserve separate logical identities. In
  `ownership.x`, `Window.width()` reads the binding without a width field.
- **C4–C5, M2.** Resolve conversion after substitution. Use one owned payload
  with a descriptor for logical identity, active member, projections and
  destruction. Retain that descriptor before widening. `convert` uses overloads
  to model this decision. Both `Number` variants store an i64 equal to 7. Only
  the narrow variant permits i32 recovery, while a concrete i64 permits numeric
  conversion. An untagged scalar is sufficient only when member identity is
  unobservable. Today a union of `list[i16]` and `list[i32]` gets S010 (no
  lossless scalar storage). Keep that diagnostic until M2 can retain the precise
  list owner and tag. This is an implementation gap, with no proposed language
  restriction. `create() -> Erased` transfers ownership once. Rejecting a wrong
  result frees the temporary without re-entry. `NoValue` models retained `none`.
- **C6, M3.** Use static bindings for constant-only uses. Use stable runtime
  evidence for equality guards before entry. `extent` compares immutable tuple
  elements, rejecting equal-volume shapes with unequal inner axes. Runtime
  evidence cannot supply a static specialization. Constructor path analysis and
  field immutability through aliases remain M3 work.
- **C7–C9, M4.** Extend the existing `pack_callable(signature, code, receiver)`
  aggregate. Its three pointers store code, retained receiver and signature
  marker. In M4 let the third slot point to a per-target descriptor containing
  the signature key, selected defaults and checked adapter. A signature alone
  cannot choose between defaults of 10 and 20. Bind the selected interface's
  labels and defaults before virtual dispatch. `forward_read` adapts a base
  receiver explicitly. Selecting the override's defaults would supply 8 instead
  of 4. In `forwarding.x`, the trace digits are callee, positional, keyword,
  default and body in that order. A duplicate stops at 123. Check the result
  after one invocation. Reject unsupported loan modes at conversion until
  cleanup is proved.
- **C10, M5.** Ordinary dictionary subscripting in
  `analysis/handlers/_expressions/literals.py` requires a literal.
  `Registry.put(str, Candidate) -> none` and `Registry.lookup(str) -> Handler`
  use a sparse linear-probe index and dense insertion-ordered keys and targets.
  Retain this separation to preserve key order during rehashing. Resolve
  collisions by key equality. `Candidate.checked()` is a closed projection for
  this test. Production insertion must check the retained signature before
  publishing. Retain the result before evaluating arguments and share mutation
  through aliases. The compiler enforces `Handler` on the projected value. This
  bounded table reserves a vacant slot. Growth, allocation rollback, mutation
  during iteration and dictionary loans need independent proof before
  generalizing it.
- **C11, M6.** Expand ordinary operands into the C8 binding order and invoke
  through C9. The existing captured packs handle static forwarding. `bind`
  exercises one runtime label against an occupied positional slot. Neither
  adapter is a general spread implementation.

## Cost baseline

We used Linux x86-64, Python 3.14.11, Clang 14 and `arxpy.Compiler` with runtime
type instrumentation off. In a warm process with cached native artifacts, each
program constructed eight `Width` instances and checked `read() -> i64` against
the bound literal. The table gives medians of three builds from parsing through
linking. LLVM verification was separate.

| Literal bindings | Emitted read methods | LLVM bytes | Executable bytes | Build ms |
| ---------------- | -------------------: | ---------: | ---------------: | -------: |
| Eight uses of 1  |                    1 |     182937 |            46832 |      279 |
| 1 through 8      |                    8 |     197168 |            50416 |      287 |

Execution timings include process startup. After one warm-up per binary, we took
medians over eleven interleaved runs. Each run checks the result after 131072
iterations. Compilation is excluded.

| Native caller                                                                                              |               Wall ms |
| ---------------------------------------------------------------------------------------------------------- | --------------------: |
| Increment a scalar directly / via a typed function value                                                   |           2.10 / 5.77 |
| Call a counter object / its bound handler / return the handler through an identity function before calling | 18.78 / 16.39 / 28.05 |
| Look up and call a bound handler cycling over 64 prebuilt `/api/users/` keys in 128 slots                  |                321.19 |
| Defaulted search directly / through `invoke` / through `invoke(choose(...))`                               |  3.46 / 11.45 / 29.02 |

The counter object already dispatches virtually. The identity call includes
retains, drops and call overhead. The registry includes string traversal and
probing. These short, noisy process timings cannot isolate a single retain,
predict a production ABI or estimate growth and large-map costs. Preserve the
direct path and measure again at the first production consumer.

## Migration inventory

The baseline contains 95 tracked `.x` and 12 `.xi` files. A scan for headers,
interpolation, explicit calls, applied types and unions identified 43 source and
five interface candidates. Include the three new fixtures at cutover. Ordinary
indexing and Arrow type strings must stay unchanged.

- **M1 then M7** Normalize fixed slots once in ASTx `templates.py`,
  `annotations.py` and `types/generic.py`. M7 switches parser producers to
  scoped names, outer `![`, ordinary nested brackets and explicit specialized
  calls. Retire legacy normalization after the host tests pass.
- **M3** Replace `support/owned_collections.x` Volume and `test_classes.x`
  Rectangle packs with fixed ranks or stable runtime shapes. Preserve rank zero,
  zero extent, overflow and negative checks in both lifecycle suites. Runtime
  shapes lose arbitrary-rank static identity. Keep exact and rank-independent
  tensor bindings on the registered builtin family in `builtin_classes.py` and
  `annotations.native_collection_type`.
- **M4–M6** M4 owns callable stores and checked invocation. M5 supplies runtime
  map operations. M6 replaces captured signatures in `test_functions.x`,
  `test_classes.x`, `test_templates.x` and `forwarding.x` with ordinary rest and
  spread. Keep their order, lifetime and error checks.
- **M7 pack retirement** Replace field packs in `support/specializations.x`,
  `test_schema_frame.x` and `test_templates.x` with explicit fields or schema
  data. Audit ASTx `AnnotationSpread`, `CallableType` pack fields, IRx
  `parameter_capture.py`, annotation expansion, invalidation and function
  lowering against `test_callables.py` and `test_annotation_contracts.py` before
  removing unused routes.
- **M7 examples and stdlib** Migrate
  `examples/{dataframe,http-items,irx-feature-proposal,numeric-sequences,templates,tensor,type-aliases}.x`,
  Arrow `parquet_nullable` and `series_operations`, the Beijing blog's
  `annual-peaks` and `summary`, and stdlib `{http,json,math,toml,yaml}.x`. Use
  explicit type contexts for annotations, casts, calls and union aliases.
  Preserve schema data.
- **M7 compiled tests** Migrate
  `tests/arx/support/{owned_collections,schema_frame,specializations,tuple_results}.x`
  and `test_*.x` for class_lifecycle, classes, collection_inheritance,
  control_flow, file, functions, generators, iteration, json, lists, math,
  nullable_series, schema_frame, sets, templates, tensor, text, toml, toml_file,
  tuples and yaml. Carry these three experiments into the corresponding
  production callers before removing adapters.
- **M7 embedded Arx and parser expectations** Under `packages/arx/tests/python`,
  update embedded sources in `test_*.py` for app_paths, builtins,
  class_lifecycle, codegen_ast_output, codegen_exceptions, codegen_file_object,
  column_operations, data_file_followup, dataframe, function_values,
  keyword_calls, module_initialization, native_packages, nullable_series,
  numeric_checked, open_builtin, stdlib, tensor and testing. Update lexer,
  parser, branches, classes, templates and fuzz cases plus inline AST and
  diagnostic expectations. Replace this recognizer with parser assertions.
- **M7 hosts and installation** Exercise IRx direct ASTx construction, ArxPy
  `test_compiler.py` and ArxJIT source, validation, reconciliation and lowering
  separately. Change `builtins/collections.xi`,
  `stdlib/{typing,math,memory}.xi`, native `samples.xi` and `consumer.x`, pure
  package `kernels.x` and `scripts/test_wheels.py` together. Verify
  `packages/arx/pyproject.toml` package data, provider pairing, exports and
  linked installed consumers. Keep `.xi` discovery.
- **M7 tools** Sync `lexer/syntax.json`, syntax, functions, classes, datatypes,
  collections, modules, native package and style guides, support matrix and
  breaking-change notes. Coordinate
  [vscode-arx](https://github.com/arxlang/vscode-arx) manifest and generated
  TextMate grammar separately.
