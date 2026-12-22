# Can Prism find the missing guard?

**Yes, as a candidate.** The [previous experiment](../extensions/README.md) learned a pair of fractions from anonymous observations and lost the condition that their denominator must be positive. This run let Prism propose missing cases across all 22 studies. The shortest exact filter in optics, occupancy, draws and mixtures was `where x0 + x1 > 0`. No input coordinate or scientific rule was specified to the probe generator.

## What the search knew

The [runner](experiment.py) expands the existing AC to observations, replaces the field names and string values with opaque labels, and hands only these records to [the search](search.py). An explicit false result, an explicit null and an omitted output have different meanings. The 1,293 rows form 23 input layouts. Echo has separate layouts for distance and timing.

I supplied the following search operations. The original formulas, `where` clauses, ranges, law boundaries and study names are withheld from the search.

1. Recombine the levels observed for each field within one input layout. Locate combinations that have no row. Compare pairs of fields and try threshold comparisons on fields, sums and differences. Derive cut points from projections of the grid. Keep every single comparison that exactly separates present and absent rows. Rank by UTF-8 length, then spelling.
2. Fit output expressions separately using the [seven-construct arithmetic search](../seven/search.py) and Prism's algebraic fits. Record any fitted expressions that fail on proposed inputs. The search fits numeric input layouts only. Categorical layouts still receive the grid check.
3. Extend both ends of each varying numeric axis by one step. Estimate the step as the greatest common divisor of the observed spacings across numeric fields in that layout. Repeat from scratch after removing every row containing any numeric column's minimum. These heuristics can be sensitive to units and sampling.
4. To challenge competing guards, include midpoints and keep a nearby example for each distinct split of their votes. Freeze proposals, bindings, votes, source hashes and revision before [the audit](audit.py) inspects the original filters.

The arithmetic learner has general constants. Probe generation uses only input levels, spacings and midpoints. A shifted synthetic test recovers a threshold of eight. Removing the lowest levels leaves **no zero inputs** in any of the four ratio studies. In each one the search still proposes the pair `(0, 0)`, observes both fitted ratios failing and ranks the positive-total condition first on that extended grid.

## How much can the observations decide?

All three conditions agree on the original ratio grids. The search chose the following distinguishing totals on its own.

| Total | `> 0` | `!= 0` | `>= 1` | Withheld optics and occupancy filters |
|---|---|---|---|---|
| 0 | No | No | No | No |
| 1/2 | Yes | Yes | No | Yes |
| −1 | No | Yes | No | No |

Only the first candidate survives both challenges against the two written filters. The reference here evaluates the **predicate alone** outside its declared grid. These hypothetical inputs do not establish which measurements are physically possible. On the wider signed grid, successful division alone implies `!= 0`. Positivity is an additional requirement.

The draw study uses two laws. Together they exclude the empty draw on the original grid. The blend study never lists an empty mixture. Its total mass can still be computed there even though the fractions fail. The proposed guard would omit that output along with the two fractions. How to handle an empty mixture remains open.

## Other results

| Studies | What Prism proposed | Check |
|---|---|---|
| Phase, dial, rhythm | Starting position below cycle length | All 107 omitted combinations were explicitly filtered. Modular arithmetic still returned values for them. |
| Optics, occupancy, draw, blend | Positive total | Three filtered combinations and one unspecified mixture |
| Motion, pairs, pitch, atoms | 1,243 additional output values on 563 new and 74 partially specified inputs | All matched separate calculations by stepping time, enumerating edges, shifting octaves and counting atoms. |
| Centroid, flux | Check zero combined mass and zero distance | The learned fractions and brightness failed on extrapolated inputs. No acceptance policy was given for them. |

The seven proposed guarded files reproduce every requested output on their 394 observed rows. They preserve the combined finite tables. They can collapse several historical laws into one and cannot recover the original release order. The earlier [compression search](../extensions/grammar.py) rediscovered a three-line block combining the guard and two fractions. The seven-file archive shrank from 594 to 591 bytes including the dictionary on this run. The saving is small and sensitive to the encoding.

Of 674 gaps, 110 fell inside the original declared grids and were excluded by filters. The remaining 564 had no stated answer. Prism proposed guards covering all 110 filtered gaps plus the empty mixture. The other 563 gaps received independently checked predictions. This is agreement with alternate calculations for idealized models. It does not authorize expanding the original contracts.

**False positives matter.** Hiding one valid row at a time in complete grids, while preserving all input levels, produced a spurious exact guard in 36 of 768 trials. Missing data can look like deliberate exclusions. Keep the witness and candidate separate from the accepted criteria.

The [distinguishing questions experiment](../questions/README.md) replays the 36 false guards, tests the 110 original exclusions and measures which input Prism asks about first when several rows are missing.

## Reproduce

From the Prism root, run the following commands.

```sh
python3 -m lab.cartography.gaps.experiment
python3 -m pytest -q lab/tests/test_gaps.py
```

Open `MAP.html` in the new private directory for an interactive comparison. `FINDINGS.md` links to all seven proposed guarded studies and the four sets of checked additions. `tables.json`, `candidates.json` and `freeze.json` record the evidence before checking the originals. `results.json` includes the comparisons, alternatives and compression results. The source AC and production compiler remain unchanged.
