---
name: arx-stdlib
description:
  Design, implement, change, and review bundled Arx standard-library modules.
  Use for stdlib APIs, text and data formats, platform adapters, shared
  primitives, and installed-wheel verification.
---

# Develop the Arx standard library

Apply the standard-library policy in [AGENTS.md](../../../AGENTS.md). Use
[api-design](../api-design/SKILL.md) for public API decisions and
[testing-standards](../testing-standards/SKILL.md) to select focused coverage.

## Establish the contract

1. Read the closest module, its callers, and its executable tests. For work
   within an agreed plan, check the remaining steps before choosing the API or
   representation.
2. Write a small Arx example using the intended `stdlib` import. Define input
   types, ownership of returned values and streams, and the errors callers can
   handle. For an existing API, check current callers and documented behavior
   before changing either.
3. For format support, name the accepted input, encoding, and round-trip
   behavior. Decide how malformed input, overflow, and unsupported variants
   fail. Test the relevant edge cases for the format, such as duplicate keys,
   escapes, nesting, or precision. Set limits only when the implementation or
   public contract needs them.

## Choose the implementation boundary

Start with a `.x` implementation. Search nearby stdlib modules, builtin types,
text operations, and existing semantic and compiled tests for reusable
capabilities. Check linked execution of any language feature the design relies
on. When a feature is missing, identify the smallest reusable operation with a
clear contract of its own and exercise it independently.

| Need                                                                   | Where the work belongs                                                                                                                                                                |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Portable parsing, escaping, validation, serialization, or an algorithm | Implement it in Arx using existing types, builtins, and modules where possible.                                                                                                       |
| A reusable operation missing from Arx                                  | Define a typed operation that makes sense without the calling format or module. Prefer an Arx implementation. Use the existing checked runtime if the primitive requires native code. |
| An OS interface or essential native interoperability                   | Reuse the registered capability where it fits. Keep any added boundary narrow and keep the portable behavior in Arx.                                                                  |

Before adding an `extern`, record the exact capability that needs native code,
the existing entry points considered, and who owns the inputs and outputs.
Follow [native-runtime-design](../native-runtime-design/SKILL.md) for feature
registration, checked status, lifetime, cleanup, and linking. For a reusable
compiler primitive, follow [implement-feature](../implement-feature/SKILL.md)
for the affected compiler stages.

## Wire the module and check cost

- Put bundled source under `packages/arx/src/arx/stdlib/` and start every `.x`
  file with a Douki module docstring. Verify the requested public import
  resolves through the bundled source loader in `packages/arx/src/arx/main.py`.
- Put any required Python stdlib bindings under
  `packages/arx/src/arx/bindings/stdlib/`. Use the runtime owner's existing
  source location for native artifacts. For changes to packaged assets, check
  the manifests and the asset audit in `scripts/test_wheels.py`.
- Check which runtime features the normal entry point activates. A text-only
  operation can share a module with a file wrapper. Test that using the text
  entry point links independently of platform-specific file code.
- Inspect repeated passes, copies, allocations, and lookup complexity. When the
  change can materially affect performance, compare the same workload and input
  against the baseline. Record the measurement and any material trade-off, or
  explain what prevented measurement.

## Verify the caller experience

- Start with a compiled test under `packages/arx/tests/arx/`, run with
  `arx test <path-to-test.x>`. Exercise the public import, the normal result,
  and the relevant failure path. Where behavior spans layers, test a changed
  primitive at its own boundary and one representative use through the module.
- For changes to imports, exports, packaged source, or native dependencies,
  exercise a consumer against installed wheels. Use the existing
  `makim all.wheel-smoke` task and the applicable CI jobs. Verify the file or
  system path on the platforms that support it.
- Run local Python checks on the latest supported version. Report local,
  installed-wheel, and platform CI results according to the checks actually
  completed. Record any unsupported cases that affect callers.

## Worked example — JSON

Use `packages/arx/src/arx/stdlib/json.x` to trace the path from
`json.loads(source)` to a typed value. Arx owns JSON grammar, nesting, escape
rules, object lookup, and serialization. Shared text operations handle Unicode
code points and decimal conversion. The file wrappers use the existing Arx text
file API. A TOML or YAML parser can reuse the text operations and implement its
own format rules in its module. See `packages/arx/tests/arx/test_json.x` for
in-memory behavior and `packages/arx/tests/arx/test_json_file.x` for the file
boundary.
