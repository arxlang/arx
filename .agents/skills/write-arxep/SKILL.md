---
name: write-arxep
description:
  Draft, revise or review an Arx Enhancement Proposal before a significant
  language, library or process change. Use for ArxEP numbering, design evidence,
  alternatives, compatibility and unresolved review decisions.
---

# Write an Arx Enhancement Proposal

Start from the [submission workflow](../../../docs/arxeps/workflow.md),
[index](../../../docs/arxeps/index.md) and
[template](../../../docs/arxeps/template.md) at the chosen upstream revision.
The workflow owns numbering, status and acceptance. The template owns the
document structure.

1. Identify the decision and its audience. Find the current declaration, caller,
   test or process that exhibits the problem. Record its revision. For a
   language change, consult the
   [language design workflow](../language-design/SKILL.md). For a type
   guarantee, use the
   [type-system investigation](../investigate-type-systems/SKILL.md).
2. Check the index and assigned numbers in open upstream PRs. Start with `NNNN`
   until a core developer assigns a number. Apply an explicit assignment when
   available. If two proposals claim it, surface the conflict. An assigned
   proposal has the same four digits in the filename, heading, index and
   [sidebar](../../../doukimd.yaml). Keep the recorded status in sync.
3. Copy the template. Identify the champion and actual discussion links. Teach
   the change with one ordinary use and a near miss. For example, show which
   handler a router accepts, then change only its return type and say when the
   author learns of the mismatch. Label future syntax; verify current claims
   against the repository. For a process change, trace a contributor through the
   equivalent decision.
4. Compare the same caller under today's behavior and the strongest alternative.
   State the tradeoff, its owner and what evidence could reverse the choice.
   Separate decisions needed for acceptance from future work. An engineering
   task list belongs in a later plan. Consult relevant external proposals for
   precedents and explain where their assumptions differ.
5. Once the draft explains the decision and alternatives, apply the
   [Elephant-Goldfish review rules](../arx-egm-review/SKILL.md) automatically.
   Compare the fresh reader's account with the intended behavior and flag
   discrepancies before seeking a decision.
6. Trace each example from its declaration to the observable result. Check the
   near miss, compatibility costs, links and numbering. From the repository root
   run `makim docs.check` and `makim docs.build`; open the generated proposal
   from its index or sidebar. Apply the repository pre-push gate when
   publishing. Report any checks that could not run.

Leave a new proposal in Draft. Record an actual review or acceptance decision
only when it has occurred under the workflow. A request to draft a proposal
authorizes writing it; opening a PR, starting the final call and changing
implementation each require an appropriate request.
