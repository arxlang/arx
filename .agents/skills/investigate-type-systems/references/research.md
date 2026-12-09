# Reading guide and Arx evidence

Look up one question at a time. Use a paper for the definition of a property, a
language specification for that language's rules, and a pinned implementation or
executable case for what Arx does. Read comparison skills as leads.
Independently verify technical claims. Sources below were consulted on
2026-12-09.

## Where to begin

1. **What can the compiler know?** Work through a name in a nested scope, first
   as a token, then as a binding and finally as a typed use. Cornell shows how
   semantic analysis annotates a parsed tree for later phases. Siek's
   incremental compiler text shows how to relate individual language features to
   passes.
   [Cornell CS 4120, Semantic Analysis and Symbol Tables](https://www.cs.cornell.edu/courses/cs4120/2023sp/notes/semantic/)
   ·
   [Jeremy Siek, Essentials of Compilation](https://mitpress.mit.edu/9780262048248/essentials-of-compilation/)
2. **What is a type promise?** PLFA's worked reductions and proofs give precise
   meanings to progress and preservation. Software Foundations' Subtyping
   chapter adds the function-domain and result rules. Try a function accepting a
   wider input, then reverse the substitution. Both books prove results for
   specific calculi. Record the assumptions needed to transfer an insight.
   [Programming Language Foundations in Agda, Properties](https://plfa.github.io/Properties/)
   ·
   [Software Foundations, Subtyping](https://softwarefoundations.cis.upenn.edu/plf-current/Sub.html)
3. **What can an annotation contribute?** Use the bidirectional typing survey to
   distinguish checking against an expected type from synthesizing a type. Use
   the gradual typing criteria paper when a proposal allows annotations to
   become more or less precise. A gradual guarantee compares programs at
   different precisions and requires a stated semantics. A deferred arity check
   alone establishes little about that property.
   [Dunfield and Krishnaswami, Bidirectional Typing](https://arxiv.org/abs/1908.05839)
   ·
   [Siek et al., Refined Criteria for Gradual Typing](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.SNAPL.2015.274)
4. **What must survive translation?** CompCert's manual states a
   compiler-correctness result in terms of observable behavior and defines its
   scope. LLVM's reference specifies the obligations of an indirect native call,
   including matching calling conventions. Compare these two levels using a
   program with a side effect followed by a failure.
   [CompCert, semantic preservation](https://compcert.org/man/manual001.html) ·
   [LLVM Language Reference, Calling Conventions](https://llvm.org/docs/LangRef.html#calling-conventions)

## Language precedents to compare on the same caller

| Source                                                                                                                                                                               | Useful comparison                                                                                                                                                           | Where the analogy ends                                                                                                                                               |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Python typing specification, Callables](https://typing.python.org/en/latest/spec/callables.html) and [Type system concepts](https://typing.python.org/en/latest/spec/concepts.html) | Parameters, requiredness, assignability and an unknown input list with a named return. Compare a receiver expecting a keyword and one accepting only a positional argument. | Python type hints and its runtime call mechanism have distinct responsibilities. A type hint does not supply an Arx native guard.                                    |
| [Python PEP 695](https://peps.python.org/pep-0695/)                                                                                                                                  | A class, function or alias can bind type parameters. Examine their lexical scope and what the same name refers to inside a nested declaration.                              | Python has its own evaluation and runtime visibility rules. A similar-looking annotation establishes no shared ABI.                                                  |
| [Rust Reference, generic parameters](https://doc.rust-lang.org/reference/items/generics.html)                                                                                        | Compare a type argument with a const argument controlling an array length. Ask what kind of argument each declaration admits and at which stage it is known.                | Rust's const restrictions, ownership and trait system reflect Rust's language model. A tuple of values does not acquire compile-time identity merely by resemblance. |
| [TypeScript Handbook, narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html)                                                                                      | Study how a discriminant can connect a tag to a payload in a closed union. Compare a known key with a runtime key.                                                          | A discriminated union keeps an association that a plain mutable dictionary can lose. A TypeScript narrowing rule does not determine Arx's runtime representation.    |

## Existing agent skills inspected

- Arx's
  [compiler-design](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/.agents/skills/compiler-design/SKILL.md)
  covers parser, AST, semantic analysis, LLVM and linked execution. Its
  [language-design](https://github.com/arxlang/arx/blob/23205134c140372c25725a1e3aa444a1bae70790/.agents/skills/language-design/SKILL.md)
  covers ordinary source use, ergonomics and diagnostics. Delegate
  implementation evidence to those workflows when implementation is in scope.
- The external
  [cc-polymath type-systems skill](https://github.com/rand/cc-polymath/blob/baa2df114416570f5e0e2961143d20e3716a2fc8/skills/plt/type-systems.md)
  and its
  [discovery skill](https://github.com/rand/cc-polymath/blob/baa2df114416570f5e0e2961143d20e3716a2fc8/skills/discover-systems-theory/SKILL.md)
  cover type judgments, inference, polymorphism, subtyping and soundness. Useful
  for terminology and examples. Neither a third-party skill nor a repository
  workflow decides what guarantees an Arx user needs.

## What the last ten Arx PRs actually show

Snapshot by creation time, all states, taken 2026-12-09. Workflow and
merged-code baseline
[arxlang/arx at 2320513](https://github.com/arxlang/arx/tree/23205134c140372c25725a1e3aa444a1bae70790).
See also [issue 297](https://github.com/arxlang/arx/issues/297) for intent.
Re-resolve upstream and the relevant PR heads before reusing status. The
observations use PR metadata and changed-file lists across the sample, plus
source and fixtures for the design cases. These are design signals, not ten
defect diagnoses or fresh CI results.

| PR and status at inspection                                     | Evidence                                                                                                                                   | Question for a later investigation                                                                                                      |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------- |
| [313](https://github.com/arxlang/arx/pull/313), open draft      | IRx host test selects functions with different results and distinguishes a result requirement from discard.                                | What can a source caller express? What evidence must exist before a checked native invocation?                                          |
| [312](https://github.com/arxlang/arx/pull/312), merged          | Explicit template references, named field projection, and receiver-dependent member types.                                                 | Can the reader locate the declaration, category and scope of an occurrence? Can a compiler diagnose a missing or cyclic field?          |
| [311](https://github.com/arxlang/arx/pull/311), merged          | Fixed-length tuple returns, precise positional reads and cleanup of partially constructed aggregates.                                      | Which information belongs to one aggregate value and which belongs to an argument list?                                                 |
| [310](https://github.com/arxlang/arx/pull/310), closed unmerged | Proposed reusable template contracts in ordinary source. At the pinned baseline the tensor declaration can be found in `stdlib/typing.xi`. | Can reusable constraints be named and imported without implying common storage, runtime behavior or merged syntax?                      |
| [309](https://github.com/arxlang/arx/pull/309), merged          | Parameter-list capture and forwarding preserve modes, labels and the selected function's defaults.                                         | Which property does a wrapper need to preserve when it exchanges an input function for another?                                         |
| [308](https://github.com/arxlang/arx/pull/308), merged          | Direct calls on instances and function-value tests for callable objects, including overload selection.                                     | What evidence selects an overloaded method when a function is stored? What keeps the eventual receiver alive?                           |
| [307](https://github.com/arxlang/arx/pull/307), open            | Native socket timeout narrowing and endpoint checks.                                                                                       | A boundary example of a valid source integer exceeding a native representation. It supplies no evidence for changing annotation syntax. |
| [306](https://github.com/arxlang/arx/pull/306), open            | Guard against overflow in a native buffer retain operation.                                                                                | Which lifetime or overflow failures remain possible even with a well-typed caller? This is an adjacent runtime case.                    |
| [303](https://github.com/arxlang/arx/pull/303), merged          | Frame schema belongs to a constructed value. A checked constructor recovers evidence after a bare dataframe interface.                     | Does a declaration describe every instance or a property checked for this instance?                                                     |
| [302](https://github.com/arxlang/arx/pull/302), merged          | Compile-time field projection and ordered read-only schema metadata, with distinct outcomes for missing keys.                              | When is a key part of a type expression, and when is it ordinary data used at runtime?                                                  |

One pattern across the source cases is **loss of information at an interface**.
Storing a callback can hide its inputs. Returning a bare dataframe can hide its
shape. A function template can preserve an input/result relationship across such
an interface. It remains open which relationships Arx should preserve
automatically, which the author must express, and which can be recovered by a
check. The sample illustrates that question and does not establish that all
compiler problems share one cause.
