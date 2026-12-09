# Contributing

ArxLang is developed as a five-package monorepo. Contributions should respect
the boundary between source frontends, AST modeling, semantic analysis, and
native runtime behavior.

## Package ownership

- `packages/arx`: Arx syntax, lexer, parser, CLI, projects, tests, and stdlib
- `packages/astx`: shared language-agnostic AST nodes
- `packages/irx`: semantics, LLVM lowering, diagnostics, and native runtime
- `packages/arxpy`: Python-facing compiler API
- `packages/arxjit`: Python decorator, extraction, validation, and future JIT

New language syntax belongs in a frontend. New reusable nodes belong in ASTx.
Semantic rules, LLVM lowering, and Arrow C++ integrations belong in IRx.

## Development setup

```bash
git clone https://github.com/arxlang/arx.git
cd arx
mamba env create --file conda/dev.yaml
conda activate arx
poetry install
```

Create a focused branch, make minimal changes, and add tests close to the
behavior being changed.

## Quality checks

Run package-specific checks while iterating:

```bash
makim arx.unittests
makim astx.unittests
makim irx.unittests
makim arxpy.unittests
makim arxjit.unittests
```

Before opening a pull request:

```bash
makim all.typecheck
makim all.lint
makim all.ci
makim docs.check
makim docs.build
```

Before pushing commits or opening a pull request, stage new files and run
`makim all.lint` at the repository root. Review any fixes made by hooks and
rerun the full command until it passes.

Native toolchain-dependent checks require Clang and, for Arrow features, a C++
compiler.

Runtime Typeguard instrumentation is off for normal CLI builds and Python API
usage. Repository pytest suites, `arx test`, local smoke-test tasks, and CI
enable it automatically; no environment setup is needed for those tests. For a
standalone debugging command, set `ARX_RUNTIME_TYPECHECK=1` before starting
Python or Arx (`0` disables it). The setting is read at import time, so changing
it cannot retrofit checks onto already imported code. This does not disable Arx
semantic analysis or native runtime safety checks.

## Documentation and examples

The site uses [DoukiMD](https://github.com/arxlang/doukimd), configured in
`doukimd.yaml`. `makim docs.build` builds guides, saved notebooks, and native
Python API references directly into `build/`; no API Markdown generator runs.
The named `api.sources` entries select each package's source folder. DoukiMD
reads declarations and Douki docstrings statically without importing packages.
Keep theme overrides in `docs/theme/`. `makim docs.preview` builds and serves
the site at `http://localhost:8000`. Rebuild after editing; preview does not
watch files. Saved notebook outputs are rendered without executing cells.

When upgrading an older checkout, remove its previously generated `docs/api/`
directory before building. Native API output now lives only under `build/`.

- Keep public types, defaults, validation, ownership, and failure contracts next
  to code, with focused tests. Do not duplicate signatures, method catalogs, or
  parameter tables in handwritten pages.
- Update short guides only for changed workflows, architecture, restrictions,
  migration decisions, or data-loss/resource-safety contracts. Put common and
  advanced API examples in the PR description or executable tests.
- Leave API output to DoukiMD and its configured sources. Keep source docstrings
  valid and exports resolvable; do not hand-edit generated pages.
- Every committed `.x` file begins with a valid Douki module docstring.
- Class, function, and method docstrings use Douki YAML inside triple backticks.
- Use quadruple Markdown fences around Arx examples containing docstrings.
- Keep the syntax manifest, lexer behavior, tests, and editor consumers aligned;
  update the short syntax guide when a workflow or restriction changes.
- Examples used as support evidence must execute in tests.
- State experimental limits explicitly; do not document planned behavior as
  implemented.

## Arx source

Follow the [Arx Code Style guide](arx/code-style.md) for source files, compiled
tests, and Arx examples.

## Python code

- Follow the Python requirements in package manifests and the
  [tested environment matrix](support-matrix.md#current-matrix).
- Ruff uses a 79-character line length.
- Package type checks run ty on source files and Ruff checks for missing
  argument and return annotations.
- Public and internal symbols follow the repository's Douki-style Python
  docstring convention.
- Prefer guard clauses and small focused helpers.
- Avoid unrelated formatting or refactoring churn.

## Configuration

Never use heredocs inside YAML-backed files such as `.makim.yaml` or GitHub
Actions workflows. Use direct commands or plain Python/xonsh statements.

## Pull requests

- Include focused tests, accurate source contracts, and necessary guide updates.
- Record intentional breaking changes in concise release notes rather than
  maintaining parallel deprecated API documentation.
- Report checks that could not run and why.
- Use a Conventional Commit title; releases use squash merge and
  semantic-release.
- Report bugs or start discussing an idea in the
  [Arx issue tracker](https://github.com/arxlang/arx/issues). For significant
  changes, follow the
  [Arx Enhancement Proposal workflow](arxeps/arxep-2021000-arxep-template.md).
