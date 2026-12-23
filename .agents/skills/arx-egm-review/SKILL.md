---
name: arx-egm-review
description:
  Use only when the user requests Elephant-Goldfish Model (EGM) review of an
  ArxEP or implementation plan. Check what a fresh reader can infer before
  coding and verify findings against Arx.
---

# Review an Arx design with Elephant-Goldfish

The author knows the discussion. A fresh reviewer should be able to explain the
decision from the document alone. Use the installed EGM plugin for this optional
check. Keep ordinary planning, [PR review](../pr-review/SKILL.md) and CI
independent of it.

## Set up once

Contributors can install the full [plugin][egm] locally. Copying just the skills
omits reviewer instructions and standards. For Codex CLI, these commands pin the
marketplace to the v0.2.0 release commit.

```sh
codex plugin marketplace add google/elephant-goldfish-model --ref 95a088f4348798a1e0053d026d27d9b4b81ec613
codex plugin add egm@egm
codex plugin list --marketplace egm
```

Start a fresh session. Read the selected skill and host guide from the installed
bundle and check that its reviewers and standards are readable. Use the names
shown by the skill picker. Codex may show `egm-review` as `egm:egm-review`.
Change host settings only with explicit permission.

## Choose the review

Start at the repository root with a saved Markdown file. Record its revision and
the code commit. Use a new ignored directory under `plans/egm/` for each run.
Confirm it stays inside the checkout and that the host can write reports there
and launch read-only reviewers without the parent conversation. If a
prerequisite is missing, report it and stop the EGM step. Never label a
self-review as independent. A fresh conversation can still share files and
project instructions.

**ArxEP.** Select the installed `egm-review` skill. For example, to review the
proposal without requiring an implementation plan, supply this prompt.

```text
TargetFile: docs/arxeps/arxep-0002-templates-and-type-annotations.md
Step: feature_spec
GoldfishContext: []
EGM artifact directory: plans/egm/arxep-0002-run-1
Write only the reports in that directory. Leave the proposal unchanged.
```

Keep the comprehension reviewer on the document alone. Compare its paraphrase
with the intended contract. Can it distinguish proposed behavior from what
authors can run today? Other stages can include linked local files. Check their
scope and obtain approval before including external material.

**Implementation plan.** Use `egm-review` with `Step: implementation` for a
section such as `## Detailed Implementation Plan`. Supply the relevant source,
callers and tests in `GoldfishContext`. Check the detected range. EGM can skip
readiness when it finds no recognized heading.

For milestone headings, use `egm-review-loop` with an explicit scope. This
example checks one part of the historical interface plan. Confirm the scope with
the user before dispatch.

```text
TargetFile: docs/arx/xi-implementation-plan.md
SemanticTarget: M1, items 1 and 2 on source discovery
Reviewers: [implementation_readiness, codebase_details]
Standards:
  implementation_readiness: implementation-readiness-standard
  codebase_details: implementation-readiness-standard
GoldfishContext:
  - packages/arx/src/arx/module_sources.py
  - packages/arx/src/arx/main.py
  - packages/arx/tests/python/test_app_paths.py
EGM artifact directory: plans/egm/xi-m1-run-1
Write only the reports in that directory. Leave the plan unchanged.
```

## Return findings to the author

Respect the plugin's checkpoints. Report the target revision, report path,
completed and missing reviewers and any unverified claims. A skipped stage,
failed reviewer or unreadable input leaves that part unverified.

Verify each material finding against the caller. For M1, the optional
`module_name` on `find_module_sources` preserves the planned two-argument call.
Caching a failed import would break a retry. Check that a corrected interface
loads after the first parse fails.

```sh
pytest -q packages/arx/tests/python/test_app_paths.py::test_interface_package_ambiguity_and_cache
```

Give the affected section, a failing case and the check that would expose it.
Separate template preferences from defects. Keep scratch reports out of commits.
Review grants no authority to apply fixes, post to GitHub or
[accept an ArxEP](../../../docs/arxeps/workflow.md).

[egm]:
  https://github.com/google/elephant-goldfish-model/blob/95a088f4348798a1e0053d026d27d9b4b81ec613/docs/harnesses.md#install
