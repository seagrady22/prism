# What would count as a proof?

The target is [Mathlib's `RiemannHypothesis`](https://github.com/leanprover-community/mathlib4/blob/b19a33db3379b26e9dd8e640ee93c4f0548fca0a/Mathlib/NumberTheory/LSeries/RiemannZeta.lean#L188-L189). This reference fixes the meaning of the proposition independently of any candidate repository.

For every complex number *s*, if ζ(*s*) = 0, *s* is outside the negative even integers −2, −4, …, and *s* ≠ 1, then the real part of *s* equals exactly 1/2.

The [Lean contract](RiemannContract.lean) expresses the same requirement as the absence of a counterexample. Its only import is Mathlib's zeta module. The [AC table](riemann.ac) checks which of the 16 assignments of the four predicates would refute the statement. A proof must exclude the refuting assignment for every actual complex number. Checking any finite collection of zeros leaves that obligation open.

## Required mathematical result

Supply a closed proof that Lean checks against the independently fixed Mathlib proposition. A proof using a different formulation may include a checked implication from its result to this proposition. Every premise must be discharged. A theorem taking the hypothesis itself as an argument, a conditional reduction with an open premise, or a statement with an extra bound on the zeros does not meet the target.

In a separate checking file, import the candidate and check its exported declaration against the trusted target. For a declaration named `Candidate.result`, use the following check.

```lean
example : _root_.RiemannHypothesis := Candidate.result
#print axioms Candidate.result
```

The declaration name, intermediate lemmas and route through the argument are unrestricted. The type check and the axiom audit must cover the final composed proof, including any conversion lemmas. A name match alone is insufficient.

## Evidence for Prism's verdict

The [evidence policy](riemann_proof.ac) adds reproducibility checks. Independent replay is an extra assurance requirement chosen for this study. It is separate from the mathematical proposition.

| Field | A pass requires |
|---|---|
| `pinned` | The proof artifact, Lean version, dependencies and trusted Mathlib target are identified and consistent across all checks. |
| `target` | The final theorem checks against the independently supplied proposition with no open assumptions. |
| `kernel` | Lean's kernel accepts the proof and the required dependency closure. |
| `axioms` | Transitive dependencies use at most `propext`, `Classical.choice` and `Quot.sound`. A placeholder, an added conjecture or a compiler trust axiom fails this check. |
| `independent` | A separate proof checker accepts the same artifact against the same target. |

Record each result as `pass`, `fail` or `missing`. A failed check rejects the submitted evidence. Missing checks leave it unverified. All five must pass to accept it. Prism classifies these observations and does not authenticate a claim of success. See [Lean's proof validation guidance](https://lean-lang.org/doc/reference/latest/ValidatingProofs/).

For example, a successful build with no recorded axiom audit or independent replay remains unverified. A rejected proof attempt says nothing about whether the mathematical proposition is false.
