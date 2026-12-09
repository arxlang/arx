# Concepts for investigating a type rule

Read the section that explains a disagreement. Use the notation as scratch
vocabulary for a design conversation. Translate the conclusion back into a
user's program. The examples below describe possible language models.

## From source text to meaning

**Grammar and binding.** A grammar describes which arrangements of tokens are
legal. Name resolution establishes which declaration an occurrence denotes. A
successful parse of a field projection says nothing about whether that field
exists. Take one identifier that a method parameter, an imported alias and a
class template can all spell the same way. For each occurrence record its
syntactic role, namespace, owner and span. If two grammatical parses are
possible, display both. If the parse is unique but two bindings remain possible,
examine scoping or explicit references.

**Static and dynamic semantics.** Static semantics describes well-formed
programs and the operations their types justify. Dynamic semantics describes
what evaluation does, including exceptions, order and observable effects. For a
call, trace evaluation of the callee, evaluation of each argument, argument
binding, a possible guard, target entry, and return or exception. Mark what may
already have happened when each failure occurs. “Before the handler runs” can
still be _after_ an argument expression performed I/O. A defined runtime type
error is one possible language behavior. A native indirect call with an
incompatible calling convention can violate the compiler contract entirely.

**Elaboration and translation.** A source expression can elaborate into an
internal operation with implicit evidence, such as a resolved field or a checked
call. Note what evidence is produced, what consumes it and how long it is valid.
To test preservation of meaning across translation, compare selected outcomes,
ordering and effects against a small source model. The LLVM verifier answers a
narrower question about IR well-formedness. A module can verify while calling
the wrong method or releasing the wrong result.

## Five questions hidden inside “what is its type?”

| Question                                          | Small experiment                                                                                                                                                                                                                    |
| ------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Is this a well-formed **type expression**?        | Substitute a runtime integer where an element type is required. Can the diagnostic name the expected category?                                                                                                                      |
| Are these types **equal**?                        | Compare an alias with its expansion, two same-named classes in separate modules, then two specializations differing only in one constant. State whether identity is nominal, structural or definitionally equal for this construct. |
| Can a value of S be **used as T**?                | Call a function accepting a base class with a derived value. Decide whether exact identity, subtyping or an explicit conversion explains the result. Test the reverse.                                                              |
| Is there enough evidence to **check or infer** T? | Compare a call whose result has an explicitly typed destination to the same call in an inferred local. Identify which information comes from the callee and which from context.                                                     |
| How is a value **represented and checked**?       | Compare two unrelated types with identical native layouts. Where does the evidence come from that distinguishes them at a checked boundary?                                                                                         |

**A useful notation.** Read `Γ ⊢ e : T` as “in the declarations and assumptions
Γ, expression e has type T.” In a bidirectional account `e ⇒ T` synthesizes a
type and `e ⇐ T` checks against an expectation. For example, a call through a
function already promising an integer may synthesize that integer type. For a
callback with hidden result, a typed destination supplies a demand. It still
needs independent evidence from the selected target or result. State whether
that evidence is checked at registration, before target entry, after return, or
unavailable. The annotation alone supplies no proof. With multiple candidate
results, “ask for an annotation,” “infer a common type” and “defer a check” have
different consequences. Test an empty literal or an unannotated local before
choosing.

**Subtyping and variance.** In a model with ordinary substitutable functions, a
replacement may accept a broader domain and return a narrower result. If a
caller may supply any Animal and expects an Animal, a handler accepting any
Animal and returning a Dog can meet that obligation. One accepting only Dogs
cannot handle a Cat. Parameter names, required versus optional inputs, calling
modes, ownership and observable effects can restrict substitution further. Exact
matching is also a design option. Try the analogous _mutable_ container
assignment: a writer through the broader view could insert a Cat into storage
another reader believes contains only Dogs. Read-only views and mutable ones can
therefore justify different rules.

**Uncertainty has several meanings.** A top type allows the operations common to
all values. An inference variable is a temporary unknown the solver should
resolve. A closed union records alternatives. An existential package hides a
particular type and supplies selected operations or witnesses. A dynamic value
can support checks that discover information at execution. These impose
different obligations. In particular, a union of handlers `(A → R) | (B → S)`
does not in general accept any member of `A | B` blindly. For a call without
narrowing, the supplied argument must work for every possible handler. If a key
determines which handler it is, ask how the checker could retain that
relationship. Never infer a runtime tagging scheme from the word “unknown.”

## Abstraction and phase

**Binders and kinds.** A binder introduces a name. A _kind_ describes what can
be used to form a type, for example an ordinary type or a constructor taking one
type. Some languages additionally permit compile-time constants as parameters.
Keep a ledger of category, scope, constraints, and time of availability. A type,
a value describing that type, and an instance with that type have different
permitted operations even when they print alike. A runtime length can be
ordinary shape data. Making it a specialization argument raises additional
questions about evaluation, equality, caching and generated code size.

**Parameterization and substitution.** A generic identity function must preserve
the relationship between its input and output across instantiations. Two
independent unknown slots lose that relationship. Substitute distinct types
through fields, parameters, returns and bases. Rename the binder and repeat to
catch accidental capture. Contrast universally quantified behavior (“works for
each allowed T”) with hiding a particular T (“this value has some T”). Record
whether a generic body is checked once under constraints, checked on
specialization, or both. Test an unused specialization and the first use that
requires an unsupported operation.

**Inference and termination.** Inference discovers omitted information subject
to constraints. Write down what generates each constraint and how ambiguity is
reported. Use an empty collection, a type parameter that appears only in the
result, and conflicting repeated occurrences. Try a cyclic alias, recursive
field projection or expanding specialization. Distinguish a finite recursive
type from an endlessly expanding alias. Check that lookup and diagnostics
terminate with the source location of the cycle. Annotations, bounds, occurs
checks or restricted evaluation are options whose usefulness depends on the
rule.

**Precision and soundness.** In a small model, progress and preservation ask
whether closed well-typed programs can take a step or reach an allowed outcome,
and whether a step preserves the promised typing relation. Define allowed
exceptions, foreign assumptions and divergence for the fragment being discussed.
A function may raise a domain error while fulfilling its result contract on
every normal return. If considering gradual typing, compare two programs
differing only in annotation precision and state which changes in acceptance,
effects, or runtime errors are permitted. An isolated runtime guard establishes
neither a gradual guarantee nor a proof of soundness.

## Comparisons worth trying

| Design choice                                                                                                                   | Observable cost to compare                                                                                               |
| ------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| Specialize code for each concrete argument, pass a shared runtime descriptor, or use a mixture                                  | Compile time and code size, native layout, number of indirect calls, and identity across modules                         |
| Retain a parameter list, capture it symbolically, normalize handlers through wrappers, or check at invocation                   | What the API author must spell, what the registry can validate once, and what fails only when a rarely used entry runs   |
| Infer a result union, accept an explicitly shared result, narrow a checked value, or expose only invocation with result discard | Which expressions use the return safely, where clients must branch, and whether later writes invalidate an earlier claim |
| Put a projection in the type language, expose an ordinary value operation, or support both at distinct stages                   | Which names are available, whether the operation can fail, and what source location explains misuse                      |

A finite collection of tests can refute a rule or establish behavior for
measured cases. Describe a proof, property-based test, compiler check and
execution test separately. Pick the least costly evidence that could actually
distinguish the two explanations.
