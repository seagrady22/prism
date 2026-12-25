# Prism 21h (0.21.0b7)

This opt-in beta adds [recursive discovery](glue.md#discover-missing-combinations-recursively) to Glue. It can propose joint acceptance criteria while every supplied leaf prediction agrees with its own observations. A candidate describes a gap in the available evidence. Whether a real system should prohibit that combination remains a separate decision.

## Discovery rule

Let E be a set of aligned events. A literal assigns zero or one to a single leaf. For a consistent set P of literals, let S(P) be the events satisfying all of P, with S(∅) = E. Emit a candidate exactly when

```text
S(P) = ∅    and    S(P without l) ≠ ∅ for every l in P.
```

Every proper subset then has a witness by monotonicity. The rule supplies no preferred output, connective or parity operator. Minimality means minimal under deletion of literals. It does not imply a smallest logical description.

A binary tree passes supported partial assignments and their exact event masks upward. The mask of a joined assignment is the intersection of its child masks. A minimal absence lying across two children must have support on both sides, since either side is a proper subset. Every such pair is available at its lowest common ancestor. The test above is therefore complete for this finite search. A flat enumeration of projected raw rows provides an independent check. The tree affects where a candidate appears and how much work can be reused.

For the rotation strategy a perspective is a partial assignment. The planner chooses the child with fewer one-literal deletions to query and indexes the other child's views by event. It skips pairs with overlapping support and pairs that remain absent after a deletion on the query side. The remaining pairs face the opposite deletion checks. The indexed and direct methods have identical acceptance conditions. This is a supplied search strategy. It does not learn a geometric angle.

## Three checks

**Challenge a local generalization.** In the first context the gate always followed the switch. In a second context the gate inverted it. All individual sensor scores were perfect. Combining the records refuted both apparent two-field exclusions and identified four three-field gaps involving context. An unrelated fourth leaf was absent from every minimal gap.

**Depth.** Synthetic worlds allowed either even or odd parity. Each world provided every permitted row once. Leaf predictions came from thresholding separate signed amplitudes generated from the same latent bits. At four leaves all 14 nonempty proper projections had full support. Eight missing combinations appeared only at level two in each world. At eight leaves all 254 proper projections had full support. Each world exposed 128 missing combinations only at level three. The recovered supports matched the generators on all 544 possible case and world pairs. These exhaustive reconstructions use complete positive support. Predictive accuracy on unseen samples remains unmeasured.

Every marginal count is identical in the two opposing worlds at each width. A parent receiving just local scores or counts cannot distinguish them. Exact alignment preserves the information the join needs. Scrambling one column and its predictions left every local score perfect and produced 124 wrong joint decisions out of 256. A single genuinely forbidden event and a single unsampled event can also produce identical gaps. All 255 nonempty three-leaf support tables agreed with the independent reference.

**Compute.** Each series contains a cold start, an exact repeat, a single-leaf update, a repeat, another single-leaf update, an all-leaf update and a final repeat. Eight leaves use 128 events and twelve use 256. The latter starts with a sample of a much larger support. Its many candidate gaps measure the cost of searching sparse data. They have no independent policy validation.

| Median process CPU over seven snapshots | Eight leaves | Twelve leaves |
|---|---:|---:|
| Recompute by scanning | 7.854 ms | 780.381 ms |
| Memoization alone | 5.595 ms | 500.524 ms |
| Indexed rotation alone | 15.553 ms | 324.559 ms |
| Both | 9.428 ms | 237.135 ms |

The combined method saved 69.6% at twelve leaves and cost 20.0% more at eight. Summing only the cold and changed steps of the same runs gave 57.6% savings at twelve and a 77.5% cost increase at eight. The eight-leaf memoized scan saved 28.8% overall. Indexing fewer candidate pairs does not necessarily save CPU. Timings are for these data and this machine.

Nine rotated trials followed warmup. Each starts a new session and includes validation, local scoring, mask construction, discovery, direction selection, indexing, cache handling, checking old gaps and producing reports. The inputs are prebuilt. Timing excludes fixture generation, independent assertions, JSON serialization and network or model activity. Every candidate, refutation and leaf error count matched across all four methods. Assignment growth is exponential. Use this implementation on bounded panels.

## Reproduce

Download the two scripts from the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b7). Run with assertions enabled on Python 3.10 or later. No external service or new runtime dependency is required. Windows qualification remains open.

```sh
python -m pip install "prism-tokens==0.21.0b7"
python verify-21h.py
python measure-21h.py
```
