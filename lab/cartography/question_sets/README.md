# How many questions are enough?

Prism found a shortest fixed set of questions in **1,528 of 1,528 trials** without receiving the number of hidden valid rows. The adaptive planner used **4,056 questions** to identify the correct input domains across the trials. Checking every gap took **39,323**. Fetching all missing output records raised the adaptive total to **9,120**.

The result is exact within the finite guard vocabulary. With arbitrary exceptions, an unqueried point could always have a different answer.

## What Prism sees

The [previous stopping experiment](../stopping/README.md) usually needed one disputed point. With two valid rows hidden, it interrupted early only eight times in 192 trials. This experiment reproduces those 192 omissions and changes the goal to resolving the entire grid. No two-question limit is used.

The [harness](corpus.py) covers phase, dial, rhythm, draw, optics and occupancy. These are the six earlier studies with declared grids and intentional exclusions. There are six intact tables, 370 single omissions and 32 different samples per study at each of 2, 3, 4, 6, 8 and 10 omissions. Only samples preserving all input levels are used. Trial order is shuffled. The trials reuse studies and overlap, so their row counts are cumulative.

Only the remaining anonymous rows reach the [planner](plan.py). I supplied the earlier vocabulary, the search procedures and the costs to minimize. The possible rules are comparisons between fields, thresholds on fields, sums and differences, accepting every combination or accepting just the visible table. Rules contradicting visible inputs are discarded. Equivalent rules on the grid collapse into one candidate. The largest trial has 22 distinct candidates.

The original grid, study name, omitted row indices, answer source and number hidden stay with the harness. The runner records the revision, file hashes, bindings, evidence hashes, complete fixed sets and both branches of each adaptive tree before consulting the hidden answers. A question names one input. It returns an explicit exclusion or the actual output record. Only the admission bit affects the rule search.

## Three meanings of smallest

1. **Shortest fixed set.** Choose all questions before seeing answers. Every pair of candidates must disagree on a chosen point. Group equivalent questions, take the indispensable groups first and try the remaining subsets in order of increasing size. A separate exhaustive enumeration confirmed every minimum. The optimized search examined 5,209 subsets versus 140,544 in the reference enumeration. The tests also enumerate raw questions for every nonempty family on a three-point grid.
2. **Smallest worst-case question count.** For each possible next question, solve the two remaining candidate sets. Pick the question minimizing the larger remaining depth. This strategy can ask fewer questions when an answer eliminates several alternatives. It took the shortest possible path for the actual guard in 1,432 trials. The other 96 had shorter proofs in hindsight.
3. **Fewest lookups for full record recovery.** Every hidden output must be read directly once. First use answers already obtained, then fetch any additional rows the winning guard admits. The [post-run audit](checks.py) counts the mandatory output reads and exhaustively finds the fewest extra exclusion checks that still separate the answer from every rival. The adaptive strategy attained this lower bound in all 1,528 trials. That is a measured property of these cases.

Both strategies recovered every requested field and its type on all 6,706 withheld records across the trials. All 110 original exclusions remained excluded. No missing output was invented. An unavailable answer stops the run. Neither strategy can establish an unobserved input level, a hidden exception outside its candidate family or the physical validity of an example. A [negative control](../../tests/test_question_sets.py) demonstrates a missed exception.

## Questions and compute

The first three numeric columns give mean questions per trial to identify the guard. The last two columns give the fixed planner's CPU saving relative to checking every gap, with AC expressions evaluated on demand. The time to fetch additional output records is included only in the last column.

| Hidden rows | Every gap | Fixed minimum | Adaptive | CPU saved for guard | CPU saved for all records |
|---:|---:|---:|---:|---:|---:|
| 0 | 18.33 | 2.50 | 1.50 | 27.5% | 27.9% |
| 1 | 31.78 | 4.49 | 2.83 | 27.9% | 27.3% |
| 2 | 20.33 | 3.67 | 2.52 | 26.4% | 18.8% |
| 3 | 21.33 | 3.84 | 2.52 | 30.3% | 17.1% |
| 4 | 22.33 | 3.99 | 2.54 | 33.2% | 15.1% |
| 6 | 24.33 | 4.43 | 2.60 | 38.1% | 11.8% |
| 8 | 26.33 | 4.88 | 2.68 | 41.0% | 8.2% |
| 10 | 28.33 | 5.36 | 2.76 | 43.2% | 4.4% |

The one-row group weights studies by number of valid inputs. Compare the equally sampled groups from two through ten to see the scaling trend. Each group starts with prepared grid geometry and available candidate comparisons. CPU time includes plan construction and local answers. Each timing is the median of five runs with rotating method order. The on-demand evaluator uses Prism's restricted expressions, compiled once and checked point by point against the normal AC expansion. The indexed control reads previously computed answers.

In the separate combined batch starting with empty grid caches, the all-gap baseline used 378.42 ms of process CPU. The fixed planner used 328.35 ms to identify the guards, saving **13.2%**. Fetching every hidden output brought the total to 394.63 ms, costing **4.3% more** than the scan. The adaptive tree used 490.29 ms for the guards and 573.42 ms for all records. With indexed answers the scan took 172.91 ms and the fixed guard search took 274.52 ms. Reading stored records was cheaper than planning.

The [reuse experiment](reuse.py) caches plans by the pattern of candidate votes and rebinds the questions to the current grid. It never caches answers. Every translated plan matched its original. Across the combined batch with output recovery, reuse reduced adaptive time from 570.55 to 515.95 ms. At ten omissions the adaptive planner with reuse still cost 159.22 ms compared with 58.04 ms for the scan. Use the adaptive strategy when evidence is expensive. The fixed strategy is a useful option for repeated guard identification. These CPU timings do not measure inference tokens, remote calls or human time.

The [follow-up experiment](../balance/README.md) lets Prism choose between scanning, fixed questions and adaptive questions as evidence costs change. It also measures how many past checks are needed when more AC arrive.

## Reproduce

Run from the Prism root with Python 3.10 or later.

```sh
python3 -m lab.cartography.question_sets.experiment
python3 -m pytest -q lab/tests/test_question_sets.py
```

Use the newly printed private directory as `RUN`. The first command below adds a separate reuse benchmark. The replay also works without it.

```sh
python3 -m lab.cartography.question_sets.reuse "$RUN"
python3 -m lab.cartography.question_sets.report "$RUN"
```

Open `MAP.html` to inspect a trial for each study and omission count, and switch between questions and CPU. The underlying results are in `results.json`, `decisions.json` and `reuse.json`. The source criteria and production compiler are unchanged.
