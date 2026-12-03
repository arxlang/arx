# Public `.xi` interfaces and reusable annotation contracts

**Status.** Milestone 1 shipped in #287 at `7820187`. Milestone 2 implements
source-defined annotation contracts for ordinary classes. M3–M6 cover built-in
and native classes, structured slots and the `extern` migration. The tracking
issue is [#286](https://github.com/arxlang/arx/issues/286).

## What a package author should be able to do

1. Ship an interface with a normal package. A consumer imports a C-compatible
   function from that package and runs the same binary via the CLI or ArxPy.
2. Describe the structure of a type annotation in Arx source, import that
   description, and attach it to an Arx class or a native-backed class. `Any`
   accepts one complete type expression, including a nested type or a union. The
   owning class decides which resolved arguments it can implement.
3. Publish a stateful native class with an explicit construction, call and
   release contract. Its users write ordinary Arx constructors and method calls.
4. Use the same declaration mechanism for `list`, `set`, `tensor` and
   `dataframe`. Preserve existing runtime behavior and turn `set[i64 | none]`
   into one located semantic diagnostic.
5. Give authors a working migration from surface `extern` before deprecation.
   Preserve the underlying C calling convention, registered native features,
   trusted intrinsics, and source-level import names.

### Four names that play different roles

| Example                                    | Meaning                                                        | Who resolves it                                      |
| ------------------------------------------ | -------------------------------------------------------------- | ---------------------------------------------------- |
| `Any` in `type List[Any]`                  | One complete type argument                                     | The annotation-contract grammar                      |
| `List` in `class list[List]`               | The importable declaration describing the bracket structure    | IRx in the class's declaration scope                 |
| `list` in `list[i32]` and `list(range(4))` | The same public class in annotation and constructor positions  | Ordinary name lookup, then the appropriate operation |
| `irx_list_append`                          | A C ABI entry point used by the registered list implementation | The implementation binding and native linker         |

`type Alias = ...`, the expression `type(value)`, template declarations
`@<...>`, and class bases `(Base)` keep their own meanings. Brackets on a class
declaration select one definition, by contract name or by the name of a class
that provides it. Classes inherit the definition through their ordinary bases.
Brackets in an annotation supply that contract's arguments. Parentheses retain
their existing use for grouping and constructor calls. Multiline brackets admit
layout and a trailing comma.

These are excerpts from the proposed language. Each physical `.x` and `.xi`
source in executable fixtures starts with its own Douki module docstring.

```arx
# stdlib/typing.xi
type List[Any]
type Set[Any]
```

The proposed `builtins/collections.xi` will attach `List` to the lowercase
`list` class. For a complete milestone 2 program using the same contract on a
user-defined class, see the
[retry policy example](classes.md#reusable-annotation-contracts). The guide test
compiles and runs that example directly.

## Baseline and ownership

Paths below are relative to the repository. In the milestone descriptions,
**Arx**, **ASTx**, **IRx** and **ArxPy** paths are relative to
`packages/arx/src/arx/`, `packages/astx/src/astx/`, `packages/irx/src/irx/` and
`packages/arxpy/src/arxpy/` respectively. Names marked **new** are proposals.
Existing names identify implementation seams to change or reuse.

| Area                       | What the baseline actually does                                                                                                                                                                                                       | Consequence                                                                                                                 |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Module discovery           | Arx `main.py`, `FileImportResolver`, checks `.x` and `__init__.x` separately for local, installed and reserved modules. `package_index.py`, `builtins.py` and `native_packages.prepare_module` also assume `.x`.                      | Extending just the parser would miss wheel installs, origins and reserved-name checks.                                      |
| Parsing and representation | Arx `parser/core.py` collects class names ahead of parsing. `parser/types.py` builds concrete built-in types immediately. `set` omits union parsing where `list` enables it. Aliases currently live in parser state.                  | An imported contract cannot depend on parser preloading. Preserve unresolved references until IRx can see the module graph. |
| Semantics                  | IRx `analysis/module_interfaces.py` accepts host-owned `ParsedModule` objects. `CompilationSession` expands imports. `SemanticRegistry` resolves class/function identity, signatures and FFI consistency.                             | Attach metadata to the declaration in its owning module. IRx receives parsed input and does no filesystem probing.          |
| Native packages            | Arx `native_config.py` and `native_packages.py` already validate package origin and declare C/C++ sources, objects, archives and system libraries. `NativeBinding` identifies an actual `FunctionPrototype`.                          | Reuse the package linker. Introduce class-specific bindings only when a class needs one.                                    |
| Storage                    | IRx uses its own C list and set runtimes. Tensor and DataFrame use Arrow C++ through registered features. Ordinary classes have reference-counted identity.                                                                           | Keep these representations distinct. A common annotation grammar implies no shared storage or ownership model.              |
| Existing users             | The native fixture has a `.x` bridge and a class owning a checked token. `stdlib.arrow`, `csv`, `math`, `memory`, `parquet`, `socket` and `temporal` have top-level `extern` declarations. Some are trusted templates and intrinsics. | A simple C function demonstrates linking. It cannot establish parity for all uses of `extern`.                              |

## Contracts to settle before the first code PR

- **One logical module.** Within one selected package root, `m.xi` can stand
  alone or contribute declarations alongside `m.x`. A pair contributes disjoint
  declarations to one module. Duplicate definitions, including a native
  declaration and same-named `.x` body, are errors with both origins. The same
  rule applies to `m/__init__.{x,xi}`. A flat module and package directory
  competing in the same root remain ambiguous. Never assemble halves from
  different roots or distributions. Existing root precedence still applies.
- **Source authority.** `.xi` admits imports and declarations. It has no
  executable top-level statements, function bodies, storage initializers or
  entry point. The compiler reads it at compile time. Each file retains its
  source locations. Imports and declarations occupy one module namespace.
  Repeating the same import under the same name in both halves is harmless.
  Binding that name to different targets is a located conflict. Module
  initialization runs the `.x` body exactly once. Declaration-only modules have
  no initializer to run.
- **Native authority.** Package author, module origin and declaration identity
  select native bindings. A contract-only interface needs no native feature. A
  native callable needs a declared provider, including a project linking only
  system libraries. An untrusted package cannot acquire Arrow, memory or
  built-in class privileges by using a reserved name. An origin-less in-memory
  input can be parsed without acquiring filesystem capabilities.
- **Lookup and diagnostics.** A contract occupies a compile-time declaration
  slot. Its name is importable, supports aliases, and cannot be used as a
  constructor or ordinary value. Duplicate local names are rejected. Use an
  import alias to disambiguate. `[]` in an expression continues to mean the
  existing expression operation. Diagnose malformed syntax in Arx, invalid
  contract applications or operations in IRx, and missing linked symbols at link
  time. Preserve the user file and Unicode line/column in each phase.
- **Scope and order.** M1 is the first useful standalone delivery. M2–M6 are
  subsequent implementation PRs, with M6 deprecation/removal gated on parity.
  Each row below introduces its contract with an executable consumer. Rebase on
  the merged predecessor and carry its acceptance tests into later PRs.

| Milestone                           | Prerequisite                       | First producer and consumer                                                                    | Handoff that later PRs retain                                                            |
| ----------------------------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| M1. Package functions               | Current native packages            | Third-party `sensors.xi` → ordinary `.x` import → C ABI                                        | Physical sources, module pairing, origins, bodyless prototypes and feature binding       |
| M2. Reusable annotation contracts   | M1 resolution                      | Imported source contract → ordinary `.x` class with two concrete specializations               | Structured type application, declaration identity and normalized arguments               |
| M3. Built-in list and set           | M2                                 | Trusted `.xi` classes → existing collection analysis and native runtimes                       | Same class lookup and annotation binding for built-in and user classes                   |
| M4. Third-party native class        | M1–M3                              | Package class declaration and manifest → checked handle ABI                                    | Common registration by declaration plus explicit native representation                   |
| M5. Structured annotation arguments | M2 and M3                          | `Tensor` and `DataFrame` contracts → current Arrow types and a user class using the same shape | Source-defined argument shapes with use-site semantic checks                             |
| M6. Migrate surface `extern`        | M1, M4, M5 and migration inventory | Existing library and application declarations → `.xi`                                          | Stable public imports, trusted capabilities, compatibility decision and removal evidence |

### Shared interfaces and invariants

Most of the work extends existing functions. The following signatures pin the
new cross-package or cross-milestone boundaries. Types use the owning package's
names. All sequences of declarations, arguments or symbols preserve order.

| Introduced | Interface, owner and consumers                                                                                                                                                                        | Invariant                                                                                                                                                                                                                         |
| ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| M1         | Arx `module_sources.find_module_sources(root: Path, relative: Path, *, module_name=None) -> ModuleSources \| None` for resolution and native-origin verification                                      | `None` means no candidate in this root. An ambiguous candidate raises the existing import-resolution error. `ModuleSources` is immutable.                                                                                         |
| M1         | Arx `native_packages.prepare_module(module, key, origin, *, manifest=None, owner=None, package_name=None, source_root=None, sources: ModuleSources \| None = None) -> ParsedModule` for CLI and ArxPy | Retain existing arguments. If paired, verify **both** physical origins against the same package and expected logical path before binding any declaration.                                                                         |
| M1         | IRx `analyze_modules(root: ParsedModule, resolver: ImportResolver) -> CompilationSession` and `CompilationSession.register_module(parsed_module) -> ParsedModule`                                     | Keep public call shapes and one key per logical module. The registered AST nodes must be the same objects that own provider capabilities.                                                                                         |
| M2         | ASTx `AnnotationApply(target: AnnotationName, arguments: tuple[AnnotationArgument, ...], *, loc: SourceLocation)` from the Arx parser to IRx `resolve_annotation`                                     | Carries syntax and locations. Only the resolved type reaches lowering. A mixed union is still one argument. A delimiter comma starts another.                                                                                     |
| M2         | IRx `BoundAnnotation(contract_key, alternative_index, arguments)` from `bind_annotation` → user class specializer, built-in family or package-native specialization                                   | `contract_key` is `(module_key, declared_name)`. Per-slot values are immutable. Canonical specialization keys exclude source spelling, aliases and coordinates. Use-site validity is checked separately at each `AnnotationSite`. |
| M3         | IRx `ParsedModule.class_bindings` and `ClassImplementationBinding.declaration` shared by the M3 built-in, M4 package and M5 Arrow-backed providers                                                    | Only a member of the validated module can be registered. Each class has one representation provider. A user-defined `.x` class has no native binding.                                                                             |
| M4         | IRx `NativeClassSpecialization(arguments, create_symbol, release_symbol, method_symbols)` from the manifest adapter to semantic constructor/method/drop plans                                         | The symbol map is keyed by `.xi` method name. The manifest cannot override native widths, result ownership, status handling or compiler privileges.                                                                               |

Design choices needing review before their first implementation are the
same-stem pairing rule (M1), contextual construction of an ordinary Arx class
(M2), the checked-token ABI and explicit per-specialization mapping (M4), and
the repetition/alternative spelling for schema and shape contracts (M5). They
are proposals with worked consumers. A revision changes this table and the
dependent acceptance examples together.

## M1. Import and link a third-party `.xi` function

**Working example.** A package ships `acme/sensors.xi` with
`fn acme_sensor_count() -> i32` and a C header declaring
`int32_t acme_sensor_count(void)`. The version-1
`[native.modules."acme.sensors"]` mapping selects its feature. An application
can import and call the function using existing Arx syntax. The exported name
equals the native symbol in this slice. A mismatch in binary signatures cannot
generally be discovered by a linker. The native author owns the matching header
and target ABI.

1. **Source discovery.** Add Arx `module_sources.py` with the immutable
   `ModuleSources(implementation: Path | None, interface: Path | None)` and
   `find_module_sources(root: Path, relative: Path, *, module_name=None) -> ModuleSources | None`.
   Require one physical source at minimum, check flat-versus-package ambiguity
   at a single root, and retain both physical paths in a pair. Determine the
   physical source kind once via `SourceKind.IMPLEMENTATION` or `INTERFACE` (new
   enum in `parser/state.py`). For bundled `Traversable` resources use the same
   candidate-name policy without converting a resource to an OS path.
2. **All discovery paths.** Update Arx `main.py` in
   `FileImportResolver.resolve`, `_resolve_module_file`,
   `_resolve_installed_module_file`, `_resolve_stdlib_module_file`,
   `_shadowing_reserved_path`, `_load_builtin_module`, package-relative import
   handling, and `_module_name_from_source_root`. The private selectors return
   the source pair where the caller needs both. Keep `resolve`'s `ParsedModule`
   result. Update `package_index._has_arx_sources`,
   `builtins.list_builtin_modules`, `load_builtin_module` and its asset reader,
   and the origin check in `native_packages.prepare_module`. Preserve the exact
   declaring distribution, path containment, collision detection and per-session
   cache. Cache one logical module after both halves succeed. A failed load
   publishes neither.
3. **One parser.** Extend
   `ParserCore.parse(tokens, module_name="main", *, builtin_types=None, source_kind=SourceKind.IMPLEMENTATION) -> astx.Module`
   in Arx `parser/core.py` and its public forwarding override in
   `parser/__init__.py`. Preserve the existing types of its first three
   parameters and the wrapper's recursion and error-location handling. Add
   `DeclarationParserMixin.parse_interface_function( self, template_params: tuple[astx.TemplateParam, ...] = ()) -> astx.FunctionPrototype`
   in `parser/declarations.py` and the mixin contract in `parser/base.py`. Both
   it and `parse_extern` use the existing signature parser and prototype
   metadata. In M1 only non-template package functions have an ordinary foreign
   ABI. Give unsupported declarations a located error. M6 can enable trusted
   templates without replacing this signature.
4. **Merge and diagnose.** Arx host function **new**
   `parse_module_sources(sources: ModuleSources, module_name: str, *, builtin_types: dict[str, astx.DataType] | None = None) -> astx.Module`.
   Parse the two token streams separately. Keep `.x` statement order and include
   interface declarations in declaration collection before function-body
   analysis. Do not concatenate source text. Carry an optional physical
   `source_name` on `astx.base.SourceLocation(line, col, *, source_name=None)`
   and preserve it through Arx `lexer/core.py`, IRx `diagnostics.py`
   (`source_location_from_loc`, primary and related formatting) and ArxPy
   `diagnostics.py`/`compiler.py:compile_diagnostics`. Prefer the node's
   physical origin over the caller's root filename. Direct callers constructing
   `(line, col)` remain valid. Attach at token creation or source ingestion, not
   by searching text after an error. Tokenize each part once. In pairs collect
   shared import heads, class names and type-alias headers before parsing
   signatures. For an alias referenced from the other half, preserve the target
   and location in a new ASTx
   `TypeAliasDecl(name: str, target: DataType, *, loc: SourceLocation)` in
   `annotations.py` and resolve it in IRx before signature normalization. Emit
   it for aliases in both parts of a paired module. The M2 contract binder
   consumes that same resolved type. Resolve alias targets once with cycle
   detection. Keep source-only parsing on its existing fast path. Bind both
   halves using the same module scope. Reject conflicting import aliases and
   duplicate definitions at registration, regardless of file order.
5. **Compiler entry points.** Integrate physical-source selection in ArxPy
   `Compiler.parse_file`, `parse_string`, `program_context`, `check` and
   `compile`, and Arx `ArxMain` and `testing.py` import paths. Keep public
   method signatures unchanged. A string with a `.xi` filename selects the
   declaration grammar. Only an actual origin enables package registration.
   Permit checking an interface as a root, reject running it as a program.
   Project test discovery continues to select executable `.x` tests. Update
   package resources in `packages/arx/pyproject.toml`, wheel checks in
   `scripts/test_wheels.py`, and the syntax manifest's interface grammar.
6. **Binding and proof.** Reuse IRx `NativeBinding(declaration, features, ...)`,
   `ParsedModule`, `CompilationSession.register_native_capabilities`,
   `SemanticRegistry.normalize_function_signature`, `extern_abis_match` and
   `analysis.ffi.build_ffi_callable_info`. The IRx notion of a foreign prototype
   remains valid when the source uses `fn`. Check declaration identity and
   signature consistency while building the graph. LLVM emits one external
   declaration per compatible symbol. No package-specific Python import and no
   second linker. Native artifact collection follows the same reachability rules
   as today.

**Concrete M1 smoke test.** Put the declaration in `src/acme/sensors.xi`, a C
implementation returning `7` in `native/sensors.c`, and the feature and module
mapping in `.arxproject.toml`. In `main.x`, import
`acme_sensor_count from acme.sensors` and assert the result equals `7` inside
`fn main() -> i32`, then return zero. Run `arx run main.x` with the package
installed and verify exit zero. Remove the symbol from a copy of the artifact
and verify that checking still succeeds and executable linking reports the
missing symbol. Reuse the same package for the same-stem, missing-artifact, and
origin tests by changing only their inputs.

**Acceptance and files to extend.** In
`packages/arx/tests/python/test_native_packages.py`, use the existing native
fixture to check and compile an interface-only package, a same-stem `.x` plus
`.xi` package, and an installed distribution. Test duplicate names with both
filenames, `.x`/`.xi` from different origins, reserved shadows, malformed body,
missing export at link time, and incompatible declarations across modules. Use
`packages/arxpy/tests/test_compiler.py` for root and string API parity. Verify
LLVM, link and execute C and C++ adapters and a compatible archive. Preserve one
legacy fixture until M6. The package ABI and resolver are usable at the end of
M1 even if later milestones are postponed.

## M2. Attach a reusable contract to an ordinary Arx class

**Deliver together.** A package declares `type List[Any]`, another file imports
it, defines `class RetryPolicy[List]`, and an application constructs and uses
policies for two concrete result types. Use the same mechanism for a
user-authored two-slot declaration, e.g. `type Pair[key: Any, value: Any]`. This
tests ordered binding independently of built-in names. The slots describe the
annotation structure. Using a slot in a field or method additionally requires
the ordinary class implementation to support that concrete type.

1. **ASTx.** Extend M1's `annotations.py` with
   `AnnotationContractDecl(name, alternatives, *, loc)`,
   `AnnotationPattern(slots)`,
   `AnnotationSlot(name, kind, cardinality, *, loc)`,
   `AnnotationApply(target, arguments, *, loc)` and
   `AnnotationName(parts, *, loc)`. `parts` is a tuple of path segments.
   `alternatives` and `slots` are ordered tuples. `AnnotationApply` and
   `AnnotationName` are type-expression nodes compatible with the existing
   `astx.DataType` annotation fields. Preserve raw argument nodes and locations.
   In M2 each pattern has one or more required `Any` slots with optional,
   distinct labels and each argument is a type expression. Introduce additional
   slot kinds and argument node variants only with their first consumer in M5.
   Extend the exported ASTx `classes_ext.ClassDefStmt` with keyword-only
   `annotation_contract: AnnotationName | None = None`. Preserve `bases`,
   fields, methods and existing constructor defaults. Update ASTx `__init__.py`,
   structural representations, and `ASTKind` where a new node is introduced.
2. **Arx grammar.** Extend `parser/types.py` with
   `parse_annotation_contract(self) -> astx.AnnotationContractDecl` and
   `parse_annotation_arguments(self) -> tuple[astx.AnnotationArgument, ...]`.
   Define `AnnotationArgument` as the union of supported ASTx node types,
   initially `DataType`. Add variant types to this alias in M5. Keep the
   existing `parse_type` call signature and `TypeUseContext`. Each slot parses a
   complete type expression with union support. Validate allowed variants via
   typed ASTx nodes and fail-closed IRx visitors. Dispatch `type Name =` to the
   alias parser, `type Name[` to a contract, and `type(` to the existing
   expression path. Extend `parse_class_decl` before parsing its optional base
   list. Emit `AnnotationName` in a class annotation when a name may refer to a
   slot in its imported contract. This avoids reading another file from the
   parser. Preserve `@<T: ...>` on functions and methods.
3. **IRx declaration order.** In `analysis/api.py:analyze_modules`,
   `analysis/session.py`,
   `analysis/handlers/base.py:_predeclare_module_members`,
   `analysis/handlers/imports.py` and `analysis/registry.py`, collect names for
   the reachable graph before resolving contract uses in signatures, aliases,
   bases or fields. Split name registration from signature normalization
   wherever the current predeclaration normalizes too early. Use the same path
   for the single-module host. Add contract names to the existing export/import
   model. Support forward references, imported aliases and qualified names.
   Detect duplicate declarations, recursive resolution and a value where a
   contract is required at the use site. Include the declaration as related
   information. Never invent a value or layout for a failed binding.
4. **IRx semantic interfaces, new in `analysis/annotations.py`.** Keep
   `bind_annotation(contract: astx.AnnotationContractDecl, use: astx.AnnotationApply, context: SemanticContext) -> BoundAnnotation | None`
   and
   `resolve_annotation(use: astx.AnnotationApply, context: SemanticContext, *, site: AnnotationSite) -> astx.DataType | None`.
   `AnnotationSite` is an IRx enum derived from the owning declaration or
   expression, covering a field, local, parameter, return, type alias, template
   bound/argument and nested type. M2 uses it to validate fields. M5 consumes it
   for runtime layouts without exposing an Arx parser enum to IRx. `None` means
   a diagnostic was recorded. `BoundAnnotation` stores the resolved contract
   identity, matched alternative and ordered, named arguments. Keep source
   locations alongside arguments for errors, outside equality and cache keys.
   Resolve names in the correct declaring/use scopes. Compose nested
   applications once and attach the result to the declaration or use via the
   existing semantic sidecar. Use a typed fallback for unknown argument nodes.
5. **Real class specialization.** In `analysis/module_symbols.py`,
   `analysis/symbols.py`, `analysis/types.py`, `analysis/registry.py` and the
   class-layout and class-method handlers, key specializations by declaring
   module, class identity and canonical argument identities. The same class
   reached through an alias shares its specialization. Distinct classes using
   `List` retain distinct nominal types. Resolve slot occurrences throughout
   fields, constructor and method signatures and bodies before checking layout,
   defaults, borrow rules and lifetime. In Arx `parser/types.py` and
   `parser/declarations.py`, preserve an omitted field initializer (ASTx
   `Undefined`) until the concrete field type is known. Generate or reject the
   same default the concrete field would receive. Distinguish omission from an
   explicit `none`. Reuse `clone_type`, `same_type`, `is_assignable`,
   `substitute_type` and layout/dispatch generation where applicable. Generate
   distinct deterministic LLVM symbols for distinct layouts. Cache completed
   specializations per compilation session, guard in-progress recursion and
   discard incomplete ones on error. Never mutate a shared generic declaration
   while analyzing another specialization.
6. **Implementation consumers.** `analysis/handlers/_expressions/modules.py`
   (`resolve_call_class` and function-call visitor) and `class_lifecycle.py`
   propagate an expected specialized class through the annotated initializer.
   The checked constructor, member accesses and method calls carry concrete
   class metadata to `builder/lowering/classes.py`. Specialized fields follow
   the existing restrictions on class-owned storage. A given specialization can
   fail field layout even when its bracket shape was valid. Ship
   `stdlib/typing.xi` with importable `List` and `Set` plus the contract grammar
   in `lexer/syntax.json` in this milestone.

**Proof.** Extend `packages/astx/tests/test_classes.py`,
`packages/arx/tests/python/test_parser_classes.py`,
`packages/irx/tests/analysis/test_class_semantics.py` and compiled
`packages/arx/tests/arx/test_classes.x` at their respective boundaries. Check
two scalar specializations in one binary, cross-module aliasing, wrong arity, a
mistaken contract in a value position, nested and unparenthesized union
arguments, invalid field storage, unsupported unconstrained construction,
ordinary class bases and `type(value)`. Verify normalized signatures and
distinct LLVM layouts. M3 consumes the same binder, with an existing native
representation as the result.

**M2 implementation handoff.** Both the single-module and module-graph analyzers
use `prepare_annotations` in IRx `analysis/annotations.py` before ordinary
declaration and signature registration. The pass builds a per-compilation view,
preserves native declaration identity and copies each specialized class once.
The existing nominal class registry, field checks, method dispatch and LLVM
lowering consume the concrete classes. This keeps annotation lookup and slot
substitution in analysis and avoids a second specialization implementation in
lowering. `bind_annotation` and `resolve_annotation` retain the signatures
above. M3 can select a registered built-in provider after binding, at the same
point where M2 selects an ordinary source class.

The guide test exercises the imported one-slot contract. The compiled class
suite checks fields and methods across specializations of user-defined one- and
two-slot contracts. The cross-module translation test verifies LLVM layouts and
reuse through renamed and qualified imports. ASTx and IRx tests cover structure,
unsupported arguments and repeated compilation of the same source. Contract-only
packages require no native provider.

On Linux x86-64 with CPython 3.14.10 and developer runtime type checks disabled,
a fixture with 64 function signatures referring to two class types produced
exactly two layouts. Seven timed semantic analyses after two warm-ups, with a
freshly parsed module per run and parsing outside the timer, yielded the
following wall times.

| Implementation and annotation             |  Median |      Min–max |
| ----------------------------------------- | ------: | -----------: |
| M1 baseline, two explicit classes         | 33.3 ms | 29.2–36.0 ms |
| M2, the same two explicit classes         | 36.1 ms | 34.1–36.7 ms |
| M2, one contract class used at two widths | 36.6 ms | 35.1–41.8 ms |

**Class metadata and milestone handoff.** M1 already loads declaration-only
`.xi` modules and preserves their source locations. M2 owns both anonymous and
named positions and the class metadata they need. An ASTx `AnnotationSlot.name`
is optional. IRx stores the resolved declaration as `type_def` on the class's
visible binding and on each concrete `SemanticClass`. `BOUND_ANNOTATION` retains
the actual ordered arguments per specialization.

A class header may select a definition directly or through another class.
Parentheses alone confer base membership. If the selection is omitted, the first
base with a definition supplies it. Each other base that provides a definition
must accept the same argument structure. Labels belong to their declaring
contract. IRx specializes each base with the corresponding positional arguments
and preserves nominal inheritance and the usual constructor rules. A class's
default definition still requires concrete arguments at use sites.
`type List[element]` and an unparameterized `counts: list` are invalid.

M3 must reuse `type_def` when registering the actual lowercase native classes.
Verify both `class Derived[list](MyBaseList)` and `class Derived(list)` after
registration. The former selects the bracket definition only. The latter
inherits native collection behavior, so its allocation, layout, and release must
be validated against the existing runtime. M5 extends compatibility checks with
each structured constraint and alternative it introduces.

## M3. Move list and set annotation and constructor identity onto declarations

**Deliver together.** `class list[List]` and `class set[Set]` are declared in
bundled `builtins/collections.xi`. An annotation and a constructor resolve the
same class. Operations on each still use their existing runtime semantics.

1. **Class interfaces.** Introduce ASTx
   `ClassInterfaceDecl(name, *, methods, annotation_contract=None, loc)` in
   `classes_ext.py`, with `methods: tuple[astx.FunctionPrototype, ...]`. A
   method prototype carries receiver/visibility and location. Ordinary `.x`
   definitions keep `ClassDefStmt` and method bodies. Add Arx
   `parse_interface_class(self) -> astx.ClassInterfaceDecl` and
   `parse_interface_method(self) -> astx.FunctionPrototype` in
   `parser/declarations.py`. Reuse `parse_callable_signature(is_method=True)`
   and the M2 header parser. A missing body is legal in a `.xi` signature. An
   interface method is a class member. Its implementation binding determines the
   ABI independently of its spelling.
2. **Identify the implementation.** Introduce IRx `ClassImplementationBinding`
   with `declaration: astx.ClassInterfaceDecl`, and its first concrete form
   `BuiltinClassBinding(declaration, family)` in `native.py`. Initially the
   family is list or set. Add a trailing keyword field with default `()` on
   `ParsedModule`: `class_bindings: tuple[ClassImplementationBinding, ...]`.
   Validate actual membership by object identity, uniqueness, and trusted host
   origin in `analysis/module_interfaces.py` and
   `CompilationSession.register_native_capabilities`. Arx `builtins.py` and
   `main.py:inject_ambient_builtin_imports` provide the trusted declarations via
   the existing reserved-resource mechanism, respecting local bindings. A
   package manifest can only select its own package provider in M4.
3. **Normalize by resolved declaration.** Extend `resolve_annotation` by typed
   implementation binding. For a list, produce the canonical `astx.ListType`.
   For a set, `astx.RuntimeSetType`. Delegate admissible element domains to
   `builtins/collections/list.py:list_supports_owned_element` and
   `analysis/sets.py:supports_set_key` with the same contextual exceptions that
   existing list use sites require. Parse and bind `i64 | none` as one argument.
   Reject it for a set at that argument's span, once. Reuse the ordinary IRx
   diagnostic path for an invalid annotated declaration and suppress follow-on
   resolution and lowering errors from that declaration.
4. **Route existing operations and retire old paths here.** Arx
   `parser/types.py` drops the `set` and `list` spelling-specific grammar
   branches only after all migrated contexts produce typed applications. Keep
   the `sequence` behavior. Audit `parser/expressions.py:parse_postfix`,
   `parser/declarations.py` argument-binding helpers, private parser sets
   tracking list names, indexed and augmented stores, borrow operands and import
   aliases. Any operation that currently depends on an eagerly created
   `ListType` must reach IRx with enough syntax/receiver information to resolve
   it there. Reuse existing method/index nodes where they preserve that
   information. In the IRx function-call visitor route the resolved builtin
   class to `analysis/sequences.py:resolve_materialization` or
   `analysis/sets.py:resolve_set_constructor`. Remove only the list/set spelling
   cases from that fallback. `bytes` still has its own path. Keep all existing
   call shapes, argument evaluation order, errors, ownership and exception
   cleanup.
5. **Reconcile methods and intrinsic operations.** Inventory the currently
   supported list and set method/constructor forms against their IRx handlers
   and compiled tests. Declare the public signatures in `.xi` wherever the type
   language can express them. Bind context-sensitive constructors and overloaded
   operations to the qualified class's checked intrinsic operation in the
   provider. Preserve literal, operator, mutating borrow and iteration rules. A
   method table entry must identify its operation and supported call forms. A
   missing mapping or conflicting signature fails analysis. Do not promise a new
   method because it parses. Keep native list/set storage, C exports and
   copy/move rules intact.

**Proof.** Run existing `test_lists.x`, `test_sets.x`,
`packages/irx/tests/test_dynamic_list.py`, `test_set.py` and the existing list
ownership sanitizers. Exercise the existing `test_set_errors_and_growth` fixture
through `scripts/test_native_sanitizers.py` for the set path. Extend
`packages/arx/tests/python/test_builtins.py` and the nearest existing semantic
diagnostic test. Cover built-in constructor and typed literals, empty and nested
lists, move/copy, alias and exclusive-borrow conflicts, exceptional cleanup, set
relations, a user class sharing `List`, and the original `set[i64 | none]`
regression. Assert the phase, count and source span as well as failure. Compare
analysis time for repeated list annotations and native list operations against
the parent commit with the same toolchain and inputs. The generated list values
still use the same ABI.

## M4. Bind a third-party stateful class through a documented C ABI

**Author-facing example (proposed).** `acme/samples.xi` imports the same `List`
contract. Applications construct a specialization and use its declared method.

```arx
import List from stdlib.typing


class Samples[List]:
  fn __init__(self, initial: i32) -> none
  fn read(self) -> i32
```

```arx
import Samples from acme.samples


fn check_samples() -> i32:
  sample: Samples[i32] = Samples(7)
  alias: Samples[i32] = sample
  assert alias.read() == 7
  return 0
```

**Manifest contract (proposed version 2).** Keep the existing `native.features`
and `native.modules` tables and add a package-owned `native.classes` table. Here
the class's module maps to a feature containing the adapter. `arguments` lists
canonical annotation values in declaration order. An ordinary class uses an
empty list. Each supported specialization has one explicit record.

```toml
[native]
version = 2

[native.features.sensor]
[[native.features.sensor.artifacts]]
kind = "c_source"
path = "native/samples.c"

[native.modules."acme.samples"]
features = ["sensor"]

[[native.classes."acme.samples.Samples"]]
arguments = ["i32"]
create = "acme_samples_i32_create"
release = "acme_samples_release"
methods = { read = "acme_samples_i32_read" }
```

| Export for this example                                                | Success                                                                                    | Failure and ownership                                                                                               |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------- |
| `int32_t acme_samples_i32_create(int32_t initial, int64_t *out_token)` | Status zero publishes one positive, validated token owned by the Arx wrapper.              | Caller initializes the output to zero. Adapter cleans any partial allocation and leaves zero on failure.            |
| `int32_t acme_samples_i32_read(int64_t token, int32_t *out_value)`     | Status zero initializes the scalar result. `self` borrows the live token through the call. | A nonzero status becomes `RuntimeError` with the operation and status. Lowering never reads that output on failure. |
| `void acme_samples_release(int64_t token)`                             | Final Arx reference releases the token once.                                               | Release must complete without unwinding. The wrapper skips an uncommitted token.                                    |

1. **Manifest and typed records.** Extend Arx `schema/arxproject.json`,
   `native_config.py:NativeConfig.from_data`, `to_data`, `append_toml` and
   `native_packages.prepare_module`. Preserve version 1 and its existing
   constructor arguments. Add a class mapping with an empty default. Require
   version 2 for class tables. New
   `NativeClassConfig(arguments, create, release, methods)` stores immutable
   ordered argument strings, symbol names and the method-name mapping. Validate
   the owning module/class, supported scalar specialization keys, exact method
   coverage, duplicate keys, symbol spelling, signature conflicts and declared
   feature before linking. An interface containing only a native class is
   sufficient for its module mapping. Reuse existing artifact path containment
   and package identity checks.
2. **Semantic records.** Add
   `NativeHandleClassBinding(declaration, features, specializations)` alongside
   M3's `BuiltinClassBinding`. Both fit the existing
   `ParsedModule.class_bindings` field. Add typed
   `NativeClassSpecialization(arguments, create_symbol, release_symbol, method_symbols)`
   in IRx `native.py`. Normalize argument names to canonical types in the
   declaring module. Use `analysis/annotations.py` and
   `analysis/class_lifecycle.py` to check constructor arity, types, receiver
   borrowing, available specialization and native scalar ABI. The compiler
   derives native parameter/result types from the checked `.xi` signatures and
   the fixed role rules above. M4 accepts fixed-width integer inputs and results
   and `none` method results. A void-result method has status and no output
   parameter. Other native class signatures get a precise diagnostic.
3. **Ownership and lowering.** Represent a foreign instance as an ordinary
   refcounted Arx class owning one private token slot. Allocate the Arx owner
   before calling `create`. Publish only after a successful status and valid
   token. Reuse existing class pinning and class cleanup for aliasing,
   overwrites, returns and exceptions. On construction failure clean the partial
   wrapper. The final drop invokes `release` exactly once.
   `builder/lowering/classes.py:lower_class_construct` and `class_drop_function`
   consume constructor/drop metadata. In `builder/lowering/functions.py` route
   `lower_instance_method` using the resolved method plan. Typed records in
   `analysis/resolved_nodes.py` carry the chosen native symbol, ABI
   argument/result types, ownership and error behavior. No raw pointer is
   exposed to Arx source. A token denotes a validated table entry. Specify
   adapter synchronization if its token table is shared.
4. **Producer obligations.** The native author exports the specified C calling
   convention and exact-width types and supplies an artifact for the target. C++
   wraps its implementation behind C linkage and translates exceptions. Rust can
   expose the same ABI via exported C-convention functions, prevent panic
   unwinding across the boundary, and ship a target-compatible static library
   with its required system libraries. Neither a Cargo build step nor C++ object
   layout belongs in the compiler. Connecting to a standalone executable would
   require a process protocol outside this ABI.
5. **Acceptance.** Extend the existing native-package fixture, keeping its
   legacy code as a baseline. Test a plain class and `Samples[i32]`. Prove that
   an unregistered specialization fails before LLVM. Verify constructor failure
   after partial work, stale/invalid tokens, aliases, replacement, method
   failure, normal/exceptional exits and exactly-once release with native
   counters. Link C and C++ adapters and verify one Rust-produced archive in an
   environment with `rustc`, recording target and command. Compare CLI, ArxPy,
   object and executable builds from a clean package install. Inspect LLVM for
   status-before-output loads and run sanitizers. Reuse the M1 free-function
   tests and the M3 list ABI in the same checkout.

## M5. Declare the Tensor and DataFrame annotation shapes

**Proposed contract declarations in `stdlib/typing.xi`.** `Integer` denotes a
compile-time integer literal, `Field` an identifier and its complete type after
a colon, and `Ellipsis` the literal `...`. A trailing `+` on a slot kind in a
contract requires one or more entries. The bracket alternatives describe
distinct shapes. These spellings are contextual in a contract declaration.

```arx
type Tensor[item: Any, dims: Integer+] | [item: Any, shape: Ellipsis]
type DataFrame[columns: Field+] | [schema: Ellipsis]
```

Examples to preserve are `tensor[i32, 2, 3]`, `tensor[i32, ...]`,
`dataframe[id: i64, label: str | none]` and `dataframe[...]`. An application
class such as `class ReportSchema[DataFrame]` can consume the named-field form
without acquiring Arrow operations. Built-in lowercase `tensor` and `dataframe`
attach the two capitalized contracts through the same class header as `list`.

1. Extend ASTx `annotations.py` with located integer, named-field and ellipsis
   arguments, the three slot kinds and a repeated-tail cardinality. Argument
   order is significant, including column order. Keep the M2 constructors and
   binder entry points. In `parser/types.py:parse_annotation_arguments` parse a
   named field via `identifier :`, an integer with optional sign, an ellipsis as
   one token sequence, and all other type arguments recursively. No arbitrary
   expression executes in a contract. Put the new forms in `lexer/syntax.json`
   and exercise multiline brackets and optional trailing commas. Reject
   duplicate slot names, non-terminal repeats, duplicate or overlapping
   alternatives and alternatives whose common slots disagree in kind. Type
   member references must bind on every alternative where used.
2. Extend IRx `bind_annotation` to match ordered slot kinds, cardinalities and
   alternatives deterministically. Fail once at the first offending argument, or
   the closing bracket if an argument is missing. At declaration registration
   compute the distinguishable patterns once. Resolve element types, preserve
   paired field names and nullable members, enforce unique columns, and check
   dimensions in the existing supported range before any narrowing,
   multiplication or allocation. Retain use context for applying runtime-layout
   rules. A tensor's runtime shape remains parameter-only. A runtime-schema
   DataFrame keeps its currently supported locals, parameters and returns.
   Reject a mixture of static dimensions and ellipsis.
3. Register two more families in the M3 built-in provider. Normalize to the
   existing ASTx `TensorType`, `DataFrameType` and their layout/schema metadata.
   Move any still parser-owned validity logic from Arx `tensor.py`,
   `dataframe.py` and `parser/types.py` to the existing IRx collection family
   owners where needed. Reuse IRx `builtins/collections/tensor.py` and
   `dataframe.py`. Keep the dependency directed from Arx to IRx. Preserve the
   eager parser's currently consumed tensor/column metadata through checked
   nodes for bindings, indexing, member access, constructors and operators.
   Update Arx `parser/expressions.py` and the IRx collection-access analysis in
   the same PR. Lowering consumes that metadata and the existing Arrow ABI.
   Delete the migrated tensor and dataframe annotation parser branches here.
4. Extend `packages/arx/tests/python/test_tensor.py`, `test_dataframe.py`,
   `test_nullable_series.py` and compiled `test_tensor.x` at the appropriate
   layer. Cover zero and negative dimensions, overflow, duplicate field, valid
   nullable column, invalid union, wrong argument kind, unsupported dtype,
   static vs. runtime layout, alias/shadow, and a user class with the same
   shape. Compare generated LLVM and run Arrow execution/interchange on
   representative inputs. Confirm requested native features match the old path.
   The original list, set and class fixtures must still pass.

**Other annotation families.** `Pair[key: Any, value: Any]` from M2 already
demonstrates the structure a map can use. `arrow_map` is an Arrow column type.
Introducing a general owning map would be a separate language feature. Track the
public spelling of every built-in and standard-library type toward a shipped
`.xi` declaration, including scalar types and aliases currently recognized by
the parser. Keep their representations and operations with the compiler or
runtime that implements them. Inventory the remaining `sequence`, `series`,
`nullable`, `weak`, `range`, Arrow decimal, time/unit and nested column
constructors when planning their migration. Record each current arity, context,
representation and owner. A new slot kind, such as a string-literal unit,
belongs in the PR that first uses it. Existing behavior for those unmigrated
families must continue to work inside a migrated annotation.

## M6. Migrate native declarations and deprecate surface `extern`

**Direction.** `.xi` is the intended source replacement for a bodyless,
top-level native declaration in `.x`. C linkage, LLVM external declarations, IRx
FFI validation and host-provided intrinsics remain necessary. At this baseline
an `extern` class-method modifier parses but
`DeclarationClassMethodVisitorMixin._normalize_class_method_signature` rejects
it. There is no working external class-method ABI to preserve. Use M4 as the
migration target for supported foreign methods. Retain ordinary abstract method
declarations and their existing behavior.

| User to migrate                              | Source and owner                                                                                         | Parity required                                                                                                                                                                                |
| -------------------------------------------- | -------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Third-party C functions and system libraries | User `.x` declarations, native fixture `bridge.x`, Arx `native_packages.py`                              | Same exported symbol, calling convention, argument names/defaults, visibility, supported ABI types, and linked result. Document a minimal module/manifest for a former standalone declaration. |
| Ordinary private bridges                     | `stdlib/socket.x`, `temporal.x`, Arx `bindings/stdlib/socket.py`, `temporal.py`                          | Same public `.x` wrappers, imports, provider, platform library selection and errors.                                                                                                           |
| Arrow operations and handles                 | `stdlib/arrow.x`, `csv.x`, `parquet.x`, Arx `bindings/stdlib/arrow.py`                                   | Same opaque handles, table-I/O operation identity, dynamic schema, ABI status/out and cleanup, with existing package-origin protections.                                                       |
| Trusted template declarations                | `stdlib/math.x`, `memory.x`, Arx `bindings/stdlib/arrow.py`, `memory.py`                                 | `@<...>` signatures including union bounds, private bound names, `copy`, `downgrade`, `upgrade`, `sqrt` and `exp`. user-authored `.xi` cannot register those privileges.                       |
| ASTx and other IRx hosts                     | `astx.FunctionPrototype`, IRx `analysis/registry.py`, `analysis/ffi.py`, `builder/lowering/functions.py` | The existing programmatic foreign prototype and its checked lowering remain available to non-Arx frontends.                                                                                    |

1. Regenerate the inventory on the merged base using
   `rg -n '\bextern\b' packages/arx examples docs/arx` and inspect generated
   fixtures and ASTx-only tests separately. Record any new use in the parity
   table. Port bodyless declarations while retaining public module names and
   `.x` wrappers via M1's paired-module model. Trusted bindings are attached to
   the actual parsed `.xi` prototype. The package feature config cannot request
   intrinsic privileges. Preserve user-visible calling and fallback behavior,
   lazy declarations and feature activation. For mixed modules with module-local
   type aliases used by both halves, resolve those aliases in the combined
   module scope before signature checking.
2. Update `bindings/stdlib/{arrow,memory,socket,temporal}.py`, bundled assets
   and wheel expectations atomically with the migrated declarations. Use the
   existing `parse_interface_function` template parameter and the existing
   semantic specialization path. Ordinary packages continue to reject an
   unimplementable polymorphic C function. Retain the legacy parser entry point
   throughout the migration. Both spellings feed identical IRx signatures. Check
   any directly linked/platform-provided symbols against a real migrated
   project. Document any manifest step the author must take.
3. **Deprecation gate.** Prove every supported row with an installed-wheel
   consumer, existing compiler/binding tests, generated LLVM or compiled
   execution as appropriate. Verify equivalent diagnostics for unsafe
   signatures. Ensure package-private names and trusted-only operations do not
   become public by moving files. Update `docs/arx/native-packages.md`,
   `functions.md`, `classes.md`, `syntax.md` and release notes with one
   before/after migration, `extern vendor_call(x: i32) -> i32` in `.x` →
   `fn vendor_call(x: i32) -> i32` in `.xi`. Identify the release introducing
   deprecation. Keep the default diagnostic output for valid programs stable
   unless a separate warning policy is adopted. Deprecation here is documented.
4. **Removal is a later release decision.** Once a release owner chooses the
   removal release and all parity rows pass, remove only the Arx `extern`
   token/grammar, modifier entries, `parse_extern` and their frontend-only
   tests. Update `lexer/{syntax.json,core.py}`, parser mixin declarations,
   templates, modifier handling, reference syntax and editor consumers in the
   same removal change. Keep ABI tests for non-Arx AST producers and the private
   C/C++ linkage in runtime headers. If a parity row is blocked, record its
   failing fixture and retain working syntax for that case. Do not announce
   removal or issue deprecation notices in M1.

## Cross-milestone verification and handoff

| When                                   | Checks to run on the implementation branch                                                                                                                                                        | Evidence to carry forward                                                                                          |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Every milestone                        | Target the earliest failing layer. Run strict type checks, Ruff, Douki and affected package CI. Use `makim arx.check-syntax` for syntax, and `makim arx.test-compiled` for user-visible behavior. | Baseline SHA, exact command, observed result, unsupported cases, and changed signatures.                           |
| M1 and M6                              | `pytest packages/arx/tests/python/test_native_packages.py packages/arxpy/tests/test_compiler.py`, `makim all.wheel-smoke` and `makim docs.build` for affected guides.                             | Installed package contains actual `.xi` files. CLI and ArxPy resolve the same origins and link the same providers. |
| M2 and M3                              | ASTx round-trip/structure, IRx declaration and semantic tests, `test_codegen_ast_output.py`, existing compiled class/list/set suites.                                                             | Canonical identities, located failures, verified LLVM and unchanged ownership behavior.                            |
| M4 and M5                              | Package fixture link/run, class lifecycle, `makim irx.test-sanitizers`, tensor/DataFrame/interchange tests where applicable.                                                                      | Native release counts, failure outputs, specialization keys and stable ABI. Arrow remains behind opaque handles.   |
| Before releasing cross-package changes | `makim all.ci`, wheel smoke and documentation checks on the rebased tree. Track editor association for `.xi` and syntax schema changes in the editor's owning repository.                         | Correct published resources and lockstep versions. External editor work is reported separately if outstanding.     |

Use Python 3.14 for local Python checks. At this baseline the Arx package
manifest specifies Python 3.11+ and the CI package matrix starts at 3.11. Keep
source compatible with the project's requested 3.10–3.14 range where relevant
and report 3.10 as unverified unless there is independent coverage. This plan
does not change packaging policy or add a CI matrix entry.

For M1, measure cold/warm import of a fixed graph with `.x` alone and with
paired interfaces, including file reads and parse counts. For M2/M3/M5, time
checking repeated applications with many uses of a few distinct types. Compare
wall time and specialization counts to the same fixture on the parent where it
is expressible. For M4, compare with the existing hand-written token wrapper
using the same native library and call sequence. Record compiler/toolchain,
target, sample counts and spread. Investigate repeated parsing, analysis or
allocation before merging and report an unavailable measurement explicitly.

**Handoff between PRs.** Update this plan at the accepted milestone with the
merged SHA, shipped signatures, tests and measurements. Record any variance next
to the interface that changed and amend all dependent milestones in that same
PR. If a representation must change, identify its callers, migrate them
together, and show why the previous acceptance examples still work. The first
implementation PR includes this plan and the contributor-workflow update.
