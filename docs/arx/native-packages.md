# External Native Packages

Arx libraries can ship C ABI wrappers alongside their `.x` sources. The compiler
discovers them through normal project dependencies and links declared native
features from the reachable module graph. No Python plugins or shell build hooks
run during discovery. Source-only manifests are unchanged.

For example, an external rendering backend can receive numeric coordinates,
UTF-8 labels, and a filename and write JPEG itself. This adds no chart API or
JPEG codec to Arx and does not require binary Arx `File` support.

## Manifest and distribution

```toml
[project]
name = "demo-native"
version = "0.1.0"

[build]
package = "demo_native"
src_dir = "src"

[native]
version = 1

[native.features.backend]
libraries = ["m"]

[[native.features.backend.artifacts]]
kind = "c_source"
path = "native/shim.c"
include_dirs = ["native/include"]

[native.modules."demo_native.bridge"]
features = ["backend"]
```

This layout contains `.arxproject.toml`, `src/demo_native/__init__.x`,
`src/demo_native/bridge.xi`, `native/shim.c`, and `native/include/`. Include all
resources in the wheel/sdist, preserving manifest-relative paths. Consumers
declare the distribution in `project.dependencies`, install it externally, then
import its modules normally. Local development uses the same contract.

Version 1 supports `c_source`, `cxx_source`, `object`, and `static_library`.
Source compilation requires the appropriate toolchain; objects/archives must
match the target ABI. Optional system library names become individual `-l`
arguments. The compiler never installs missing headers/libraries or downloads
dependencies. Arbitrary shell hooks and compiler flags are not accepted.

Absolute/traversing paths, escaping symlinks, missing inputs, unknown fields,
unsupported versions/features, and invalid library names are errors. Modules
must belong to the package's actual origin. Local shadow modules cannot inherit
installed native capabilities, and features cannot override builtins.

Mappings bind the module's bodyless `fn` declarations to the selected native
feature. The declaration name must match the exported C symbol. A same-stem `.x`
file can supply ordinary Arx wrappers. The two files share one module, including
imports, type aliases, annotation contracts and class names. A contract in an
interface can define the type arguments of a class in its paired implementation.
Both files must come from the same package and directory. The package can also
use `__init__.xi` for its root. Existing `extern` declarations in `.x` continue
to work. Incompatible ABI/native requirements are rejected across modules.
Reachable extern declarations may activate features even if never called; this
is not call-site dead-code elimination. Unrelated installed packages add no
inputs.

## Migrating a standalone declaration

The next minor release (target 1.35.0) deprecates bodyless top-level `extern` in
`.x`. Move the signature from `extern vendor_call(x: i32) -> i32` in `bridge.x`
to `fn vendor_call(x: i32) -> i32` in `bridge.xi`. Keep any Arx wrappers in
`bridge.x`. Existing callers still import the same module. Preserve parameter
names, defaults and `private ::` where present.

For a package-owned shim, the manifest above maps `demo_native.bridge` to the
feature that provides its C implementation. A standalone declaration whose
symbol is already supplied by the platform linker also needs an explicit module
mapping. For example, for the C runtime's `atoi`:

````arx
```
title: Platform functions in src/demo_native/platform.xi
```
fn atoi(text: str) -> i32
````

```toml
[native]
version = 1

[native.features.platform]

[native.modules."demo_native.platform"]
features = ["platform"]
```

This feature uses the platform's existing link inputs. If an additional library
supplies the symbol, set `libraries` on that feature. A missing mapping is a
check error. A missing symbol is a link error. Bundled math and memory
interfaces use compiler-registered operations for their templates. Package C
functions require concrete signatures.

## C ABI and ownership

The first route uses existing scalar/string extern support. For example, an
external module might declare the following functions, implemented by its shim:

````arx
```
title: Example external native bridge
```
fn demo_create(size: i32) -> i64
fn demo_write(token: i64, filename: str) -> i32
fn demo_release(token: i64) -> i32
````

Use positive checked table tokens, with `0` indicating creation failure—not
pointers cast to integers. The external wrapper validates stale/forged tokens
and owns native allocations. A normal Arx class can keep a token in a private
scalar field and release it through `__del__`. Integer tokens themselves have no
static resource ownership or nominal type safety; class aliases retain their
ordinary shared identity and lexical cleanup.

Strings borrow NUL-terminated UTF-8 storage during the call. Copy retained text.
Embedded NUL is unsupported; known NUL-containing literal arguments are
rejected. Owned extern string returns still require an ownership ABI and remain
rejected. Return statuses and read output slots only after success. Translate
native exceptions/nonlocal jumps inside the wrapper, never across Arx frames.
Image dimensions, overflow, quality, and domain validation belong to the
external backend. No arbitrary fatal-error unwind is added.

`Compiler.check`, LLVM/object output, and executable compilation carry the same
capabilities in isolated registries. Object output may contain unresolved
externs; it is not a self-contained native distribution format. Direct pointer
APIs, callbacks, dynamic loading, and general foreign-object ownership are not
introduced by this metadata feature.

Native compilation is a trusted build operation, not a sandbox for malicious
dependencies. Compiler fixtures verify exact delivery of an existing JPEG and
arbitrary binary bytes; real rendering/encoding and image correctness must be
implemented and tested in the external library.

## Native handle classes

A package can publish a stateful class directly in its module’s `.xi` file.
Declare the constructor and methods with `self`. Use fixed-width integer inputs,
an integer or `none` method result, and `none` for the constructor.

````arx
```
title: Package-owned sample interface
```

import List from stdlib.typing

@[List]
class Samples:
  fn __init__(self, initial: element) -> none
  fn read(self) -> element
````

Set `native.version = 2` and map the module to its usual artifact feature. Each
supported specialization has one entry. Use an empty `arguments` list for a
plain class. The compiler checks method coverage and ABI compatibility during
semantic analysis. Version 1 continues to support free functions.

```toml
[native.modules."demo_native.samples"]
features = ["backend"]

[[native.classes."demo_native.samples.Samples"]]
arguments = ["i32"]
create = "sample_create"
release = "sample_release"
methods = { read = "sample_read" }
```

An application can write `sample: Samples[i32] = Samples(7)` and call
`sample.read()`. Aliases share an ordinary Arx class reference. The final
reference releases the native resource, including during exception cleanup.

| C export                                                     | Adapter contract                                                                                                                                       |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `int32_t sample_create(int32_t initial, int64_t *out_token)` | On success, write a positive table token and return zero. On failure, roll back partial work and leave the caller’s zero-initialized output untouched. |
| `int32_t sample_read(int64_t token, int32_t *out)`           | Validate the borrowed token. Write the result only on success. A method returning `none` omits this output parameter.                                  |
| `void sample_release(int64_t token)`                         | Dispose of the live entry without unwinding. The wrapper invokes this once after a successful construction.                                            |

A nonzero status raises `RuntimeError` with the operation and status before the
wrapper reads the output. A successful constructor that returns an invalid token
also raises. Keep allocations in the adapter and use generation-checked tokens
to reject stale entries. Synchronize lookup, mutation and release when threads
share a table.

C++ producers export the functions with `extern "C"` and translate exceptions to
status codes. Rust producers export `extern "C"` functions, prevent panic
unwinding, and ship a target-compatible static archive plus its required system
libraries. The fixture builds an archive with
`rustc --edition=2021 --crate-type=staticlib -C panic=abort meter.rs -o libmeter.a`.
The consuming package lists the archive as a `static_library` artifact.
