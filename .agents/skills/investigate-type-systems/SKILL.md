---
name: investigate-type-systems
description:
  Investigate compiler and type-system design before choosing syntax or planning
  implementation. Use for type annotations, class and function templates, type
  expressions, callable contracts, heterogeneous registries, inference, and
  static versus runtime checks. Ground Arx work in real callers and compare
  language precedents with counterexamples.
---

# Investigate a compiler or type-system design

Help the author explain what a program may rely on, what evidence justifies that
reliance, and what happens when the evidence is missing. Adjust the depth to the
cost of a mistake. For a terminology question, one example and one source may
suffice. For a design affecting existing programs, use the investigations below
that can discriminate between realistic options.

## Start from the user and the baseline

Use the [contributor guide](../../../AGENTS.md) to locate the applicable
workflows. Consult [language design](../language-design/SKILL.md) for source
usage and [compiler design](../compiler-design/SKILL.md) when tracing a rule
through the compiler.

1. State the operation the user wants to perform in one sentence. For example,
   “Look up an endpoint and write its response” or “Reuse a class's element type
   in a method return.” Name the reader of the declaration and the consumer of
   the result.
2. Separate current behavior, required behavior, preferences, disputed
   assumptions, and illustrative spellings. Mark a proposal even when its syntax
   looks familiar. If the request is to define the problem, finish with open
   questions and distinguishing examples. Leave language selection and
   implementation planning for a design request.
3. Resolve the requested code and workflow revisions. For Arx, read upstream
   `AGENTS.md` at the workflow commit and use its topic index. Check an ordinary
   source caller, its declarations and executable fixtures. Inspect a PR's base
   and head separately when using it as evidence. If source is unavailable,
   describe which claim is unverified and use a thought experiment, labeled as
   such. Keep a PR description's intent distinct from observed behavior.
4. Ask the author to resolve a preference only when two plausible outcomes
   materially change what their program can do. Continue examining independent
   cases and explain the decision in the user's vocabulary.

## Make a map of the information

For the disputed expression, trace **declaration → specialization or
registration → storage → lookup → use**. Shorten the trace when fewer stages
apply. At each point write who knows the fact, what it describes, what can
invalidate it, and whether the information is still available to the next
consumer.

| Inspect                    | Questions to ask                                                                                                                                                                           |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Type expression            | What does this expression denote? Which operations does the resulting type allow? Is its identity structural, nominal, or value-indexed?                                                   |
| Template                   | Which names are introduced? Are their arguments types, compile-time values, or a sequence of either? Where do scope, substitution and bounds apply? Try it on a class and a free function. |
| Annotation and inference   | Which facts are declared and which can be inferred? Where does expected-type information enter? What happens without an expected type? Could a reader tell which binding was used?         |
| Value and runtime evidence | What does this instance, key lookup or selected callee reveal? How is the evidence obtained and retained? Does mutation, aliasing or a module boundary invalidate it?                      |
| Native behavior            | Which semantic fact authorizes the call, conversion or projection? Who owns the result? What can fail before execution, after side effects, during return, or during cleanup?              |

Keep an unknown, an empty collection, an omitted argument, a no-value return and
a discarded result distinct. If the model collapses two of them, exhibit the
program that makes this safe. For foundational vocabulary and examples of
inference, variance and substitution, read
[Foundations](references/foundations.md).

## Find the smallest observable disagreement

- Trace one ordinary caller and one that stresses its weakest assumption. Keep
  the caller constant across alternatives and vary one fact at a time. A mixed
  callback registry and a homogeneous HTTP handler table both perform lookup,
  but their consumers may need different guarantees.
- Include a success, a near miss, and the observable difference. Choose a
  diagnostic span, a target-entry count, a returned type or an effect in program
  order. State what would falsify each explanation. A language allowing explicit
  runtime failure can still reject a statically known mismatch or preserve a
  statically known result.
- Compare existing behavior with the simplest plausible alternative. Include the
  cost to the library author, the caller and the compiler implementer. Give each
  alternative its strongest example. Reconsider a new annotation if an existing
  contract already expresses the needed relation.
- Distinguish the behavior a construct must express from its spelling. A pair of
  examples differing only in punctuation cannot establish a semantic
  requirement. Compare a type expression containing a bound name with the same
  expression using a concrete type. Compare an ordinary tuple argument with
  multiple arguments. Evaluate any proposal about packs separately from the
  needs of these callers.
- Select from the [Arx casebook](references/arx-casebook.md) for six worked
  investigations. Use the
  [reading guide and PR evidence](references/research.md) to choose a primary
  source and identify where a comparison stops applying.

## Match evidence to the claim

For an Arx compiler claim, locate the earliest stage able to decide it. The
lexer and parser establish form, binding and semantic analysis establish
meaning, and IRx lowering consumes that meaning. Verify that the needed facts
reach the native call. For an indirect call, include a mismatched target with an
observable body. For a generic class, inspect a specialized member after
substituting two distinct types. For separate compilation, compare two modules
defining the same spelling and a shared type imported by both. If syntax is
deliberately undecided, use labeled pseudocode or a small mathematical model.

A source trace, a type judgment, a test read from the repository, a test run in
this investigation, a verified IR module and a linked execution support
different conclusions. Record which you have. When running a check is in scope,
use the nearest existing fixture and repository-supported toolchain. A source
diagnostic should identify the failed obligation, expected and available facts,
and a trustworthy location. A runtime failure should identify the operation and
clarify which effects could already have happened. Only propose measurements or
proof work that would change a decision.

## Deliver the problem brief

Write a concise brief the author can challenge. Include the user need, one
verified baseline, the smallest differentiating example, and the decisions still
open. For consequential choices, attach a compact table with the facts
available, permissible outcomes, who bears the cost, and how to distinguish
them. Indicate which evidence could change the analysis and what to measure if
performance is a deciding factor.

In problem-definition mode, stop once the alternatives and uncertainties can be
tested. Do not turn an illustration into a chosen type syntax, an implementation
milestone or an instruction to change a pull request. When the author later
requests a design, use the same cases to explain a recommendation and what would
reverse it.
