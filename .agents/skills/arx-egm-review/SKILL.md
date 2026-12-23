---
name: arx-egm-review
description:
  Automatically decide when to run Elephant-Goldfish Model (EGM) review while
  drafting or revising an ArxEP, roadmap or implementation plan, or starting a
  milestone. Check the design with a fresh reader before coding.
---

# Review an Arx design with Elephant-Goldfish

## Decide when to review

Check a draft before handoff and a plan before starting implementation or the
next milestone. For each affected decision use the first matching rule. Start
the selected review without waiting for the user to name EGM.

1. Honor an explicit request to run, repeat, narrow or skip review.
2. Skip purely editorial work, exploratory questions and code-only
   [PR reviews](../pr-review/SKILL.md).
3. Reuse completed reviews for sections whose decisions, relevant code and
   acceptance criteria still match. Carry open findings forward. Recheck changed
   assumptions and their dependents. A proposal review alone does not cover its
   implementation plan.
4. Review ArxEPs, roadmaps and multi-milestone plans by default. Review even a
   single-PR plan if it changes observable behavior, crosses a compiler stage or
   package boundary, or involves ownership, native ABI, data loss, migration or
   an unresolved design trade-off.
5. Skip routine local work with a settled contract. When the impact is unclear,
   review the uncertain part.

Correcting a typo in a roadmap needs no new review. Changing when a default
argument runs does, even if the edit is one line. Keep the usual tests, code
review and CI in either case.

## Start the review

Group the selected decisions into one focused review. Run the installed plugin
when the host permits invocation and fresh reviewers, the target is a readable
Markdown file and the task permits scratch reports. Some hosts require manual
invocation. Never install a plugin, change host settings or approve a checkpoint
automatically.

If EGM cannot run, say why. If the user requires the plugin itself, report the
blocker without substituting another review. Otherwise, for example when the
plan is in chat or an issue comment, use one fresh, read-only reviewer when
permitted. Pass only the plan or proposal, revision and necessary sources. Omit
the drafting conversation. Ask the reviewer to restate the decision, look for a
counterexample and identify a check that would expose it. Report this as an
independent Arx review once complete. Keep read-only work in chat.

If fresh context is unavailable, continue the normal Arx checks and disclose the
gap. Never count a self-review as independent.

## Manual setup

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

## Choose the plugin workflow

Start at the repository root with a saved Markdown file. Record its revision and
the code commit. Use a new ignored directory under `plans/egm/` for each run.
Confirm it stays inside the checkout and that the host can write reports there
and launch read-only reviewers without the parent conversation. A fresh
conversation can still share files and project instructions.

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

For substantive work, say what ran, what was reused or why review was skipped.
Include the scope, revision, report path if any and open findings. A skipped
stage, failed reviewer or unreadable input leaves that part unverified. A design
decision that blocks correct implementation still needs resolution even when
review tooling is unavailable.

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
