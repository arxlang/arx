---
name: implementation-planning
description:
  Plan Arx features and refactors. Use for implementation plans, roadmaps,
  milestone breakdowns and revisions that need concrete edits, dependencies and
  acceptance checks.
---

# Plan a reviewable Arx change

Apply [minimal-change](../minimal-change/SKILL.md). Planning alone is read-only.
Return the plan in the conversation unless the user requests another
destination.

## Start with the caller

1. Show a real user input and expected result. Change one detail to expose a
   failure or boundary. For a refactor, name the behavior that must survive.
2. Cite the code and workflow revisions. Read the applicable proposal, prior
   decisions and remaining milestones. Trace the caller through the owning code
   and tests. Separate verified support, proposed behavior and unknowns. Plan
   only the gap. If nothing is missing, show the evidence and stop.
3. Challenge the decision most likely to cause rework. Try a second caller that
   would distinguish the proposed design from the simplest alternative. Explain
   the trade-off and recommend one. Run the smallest feasible probe early. If
   blocked, give the possible outcomes and what each would change. Ask about
   material unresolved choices and state reversible assumptions.
4. Pair each acceptance criterion with a check and the assertion that would fail
   if the contract broke. Reuse existing tests or specify the smallest missing
   case. Use [testing-standards](../testing-standards/SKILL.md) to cover the
   responsible layer and a real downstream caller. Distinguish planned checks,
   observed results and checks blocked by missing access or tools.

## Choose the scope

- **Small fix.** A paragraph covering the cause, edit and regression check
  usually suffices.
- **One PR.** Give the goal, baseline, acceptance checks, ordered edits and
  exclusions. Name the affected paths and symbols. Target one week by default,
  up to two for a broader request. Choose the first useful end-to-end result if
  the whole change is larger. Mark later work as follow-up unless requested. Do
  not invent estimates.
- **Roadmap.** Cover the full requested outcome and respect the user's PR
  boundaries. Show what each milestone delivers, what it needs and how to verify
  it. Add the file and symbol detail below for an implementation plan.

## Build a multi-milestone plan

Follow the
[repository workflow](../../../AGENTS.md#milestone-implementation-workflow).
Work backward from the final caller, then present the work in dependency order.

1. **Map dependencies.** Give milestones stable IDs. For each dependency, name
   the result the next step consumes. Show which work can proceed independently,
   which decisions block it and where branches rejoin. Use a diagram only if it
   clarifies the order. Break cycles by moving a shared interface into the first
   PR that uses it or splitting the dependent behavior.
2. **Define shared interfaces once.** Record the owning path, symbol, signature
   with defaults and return, producer, first caller and later consumers. Mark
   proposed symbols explicitly. Specify identity, errors, ownership and lifetime
   where they cross boundaries. Reference this entry from each milestone.
3. **Assign migrations.** Give each replacement or deletion one owner and a
   check that permits retirement. Account for downstream callers, fixtures,
   examples, manifests, packaging and tools. When two milestones touch the same
   symbol, explain what each contributes. Defer helpers and parameters until
   their first use. Name the PR that switches public behavior and check what
   existing callers will see after each merge.

Use this outline for each implementation milestone. Omit empty items.

- **Outcome and prerequisites.** Name the observable result, required decisions
  and predecessor outputs. Say which cases remain unsupported.
- **Ordered edits.** Map each affected path to the classes, functions and
  methods to add, change, move or remove. Include files without symbols. Group
  edits by behavior across the necessary stages. Leave function bodies for
  implementation.
- **Verification and handoff.** Give the exact test or command, expected result
  or diagnostic, earlier cases to rerun and contract the next milestone may rely
  on. Parser success alone cannot establish executable support.

## Example of a shared contract

When refactoring keyword binding, sorting expressions by parameter before
evaluating them can reorder side effects even if the return value is correct.

In `packages/irx/src/irx/`, trace `analysis/validation.py::validate_call`
through `ResolvedCallArguments` in `analysis/resolved_nodes.py` to
`FunctionVisitorMixin.lower_bound_call_arguments` in
`builder/lowering/functions.py`. Preserve source evaluation order independently
of parameter positions.

```bash
pytest -q packages/arx/tests/python/test_keyword_calls.py \
  -k 'keyword_metadata_preserves_source_order or invalid_keywords_fail_semantically'
```

For `f(c=9, a=2)`, the metadata test expects evaluations `[9, 2]`, slots
`(2, 0)` and a default at slot 1. Supplying `a` twice must fail analysis. The
metadata test also verifies LLVM IR. To catch reordered side effects, run
`test_keyword_and_default_evaluation_order` in the same file. It must print 9,
2, 3 for the first call, with the default evaluated last.

Now check an indirect call. In `analysis/validation.py`,
`validate_indirect_call` defers omitted defaults to the target. Run
`arx test packages/arx/tests/arx/test_functions.x -k test_captured_parameters`.
The two targets share a call shape but must return 10 and 20 respectively.
Storing the first default on the shared signature would break the second call.

## Review the sequence

Walk the plan forward. Each step must be verifiable using only its prerequisites
and its own changes. Check that every acceptance case has an owner and that the
integrated result proves the original workflow. Keep unresolved decisions beside
the first step they block.

Before handing off the plan, apply the
[Elephant-Goldfish review rules](../arx-egm-review/SKILL.md) automatically,
including for plans in chat or issue comments. Trace each confirmed gap to the
first affected milestone and its acceptance check.

When resuming, compare merged signatures and tests with the plan. If they
differ, explain why and reconcile the affected callers, checks and remaining
milestones before relying on the change. Stop when the requested outcome is
covered.
