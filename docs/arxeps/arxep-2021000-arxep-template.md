# ArxEP 2021000 — Arx Enhancement Proposal Template

- **Author** Ivan Ogasawara
- **Status** Accepted
- **Type** Informational
- **Created** 2021-01-27
- **Resolution** None recorded

The [original proposal][original] used “ArxEP 1” in its heading and 2021000 in
the index and filename. This edition uses the indexed number and describes how
to follow the process in the Arx repository.

## When to write a proposal

Use an ArxEP when contributors need to reach a decision about a significant
change or preserve its rationale. Describe the problem from the perspective of
the people affected, the alternatives, and how the change could be introduced.
Document shipped behavior in the relevant user guide.

| Type            | Use it for                                                                                                   |
| --------------- | ------------------------------------------------------------------------------------------------------------ |
| Standards Track | A new feature or significant change to Arx.                                                                  |
| Informational   | A design explanation or guidance that readers may choose to follow.                                          |
| Process         | A change to how the project works that requires community consensus, including changes to the ArxEP process. |

## Draft and review

1. An idea can start informally in [GitHub Discussions][discussions] or an [Arx
   issue][issues]. Once it needs a formal proposal, a champion writes the
   document, leads the discussion and seeks agreement among the people affected.
2. In a fork of `arxlang/arx`, copy `docs/arxeps/template.md` to
   `docs/arxeps/arxep-YYYYXXX-short-title.md`. Use the year and leave `XXX` in
   place until a core developer assigns the three-digit sequence. Set the status
   to **Draft** and open a pull request against `arxlang/arx:main`.
3. A core developer assigns the next available number in increasing order once
   the proposal is in scope. Replace the placeholder in the title and filename,
   add the proposal to the [index](index.md) and the ArxEPs sidebar in
   `doukimd.yaml`, and keep the assigned number regardless of the outcome.
4. Review the proposal on its pull request. Link the PR, related issues and
   other discussion threads in the document's **Discussions** section. Record
   the reasons for revisions and the alternatives considered. The participants
   decide whether they need a prototype to evaluate the proposal.

## Call for acceptance

When the participants appear to agree, open a topic in [Arx GitHub
Discussions][discussions] titled `Proposal to accept ArxEP <number> — <title>`.
Link the version under review, summarize how significant objections were
resolved, and give a closing date at least **seven days** after the
announcement. Link the topic from the proposal's **Discussions** section. Anyone
may announce the call, and the comment period can be extended.

If a substantive objection remains, keep the proposal in **Draft**, address the
objection, and make a fresh call when consensus returns. If the period finishes
without substantive objections, post the outcome in the Discussion topic, set
the status to **Accepted**, and link that topic from **Resolution**. The project
follows [consensus-based governance](../governance.md).

## Record the outcome

| Status     | Meaning                                                                   |
| ---------- | ------------------------------------------------------------------------- |
| Draft      | The proposal is under review, usually in an open pull request.            |
| Accepted   | The proposal has completed the final call and reached consensus.          |
| Final      | The accepted reference implementation has been completed and merged.      |
| Deferred   | The author or a core developer has paused a stalled proposal.             |
| Rejected   | The community decided against the proposal.                               |
| Withdrawn  | The author stopped pursuing the proposal.                                 |
| Superseded | A later proposal replaces this one. Link its number.                      |
| Active     | An ongoing Process proposal guides the project without a completion date. |

When the proposal leaves Draft, update its header and index entry and merge the
document, including a deferred or rejected proposal. Record the decision link
for Accepted, Rejected and Withdrawn proposals. Later revisions, including a
restart after deferral, use a new pull request. Keep the original decision and
its rationale available to readers.

## Origins and license

The process draws on [SymPEPs](https://github.com/sympy/SymPEPs),
[Python PEPs](https://peps.python.org/), [NumPy NEPs](https://numpy.org/neps/)
and [Matplotlib MEPs](https://matplotlib.org/stable/devel/MEP/index.html). The
original process document carries the [BSD 3-Clause License](LICENSE.txt).

[original]:
  https://github.com/arxlang/arxeps/blob/23229e49168bd4d3aa040c28e9671e5a3d4dd895/arxeps/arxep-2021000-arxep-template.md
[issues]: https://github.com/arxlang/arx/issues
[discussions]: https://github.com/arxlang/arx/discussions
