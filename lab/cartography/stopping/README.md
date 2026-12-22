# When can Prism stop searching and ask?

The [previous experiment](../questions/README.md) ranked missing observations after enumerating all possible guards in a finite grammar. Here the planner can pause during enumeration. It can recognize one specific reason for a search to stall. Two explanations fit every visible case and disagree about a single missing input. No repeated examination of those same observations can settle that disagreement.

## The decision

I supplied the stopping condition and the existing grammar. Prism decides when the condition holds and generates the input to ask about, using anonymous rows only. There is no timeout, study name or list of special values in the [planner](detect.py).

1. Build the grid of previously seen input levels. A complete grid needs no question.
2. Inspect one predicate at a time. Ignore predicates that reject a visible row or exclude nothing. Keep one vote per distinct set of excluded points.
3. Compare a viable predicate with the table of exactly the visible rows. If it admits just one extra input, ask for that input. If it matches the visible table exactly and there is only one gap, compare it with accepting the whole grid. A real predicate must have appeared before either interruption.
4. A recorded result restores the row. An exclusion stays excluded. An unspecified case stays open. If further ranking is necessary after an unhelpful reply, resume the iterator. The two-question budget is shared by both planners.
5. With no isolated disagreement, finish enumeration and use the previous voting rule. If no nontrivial guard fits, abstain.

The literal table describes one possible explanation of the missing rows. Its use here does not assume every missing row is prohibited. There may be other models and better questions. A single difference is the smallest possible nonempty disagreement on this grid.

In one echo trial, candidate 50 of 192 proposed `delay + speed > 3001/10`. Accepting all pairs agreed everywhere visible. Prism requested the result at delay 1/10 and speed 300. The withheld range of 15 refuted the guard. The other 142 candidates were never inspected for that decision. Across the 12 echo trials, inspections fell from 2,304 to 1,013.

## Measured work

The [runner](experiment.py) compared the same incremental implementation with interruption off and on. The exhaustive variant reproduced all 437 previous question sequences. Each batch starts with an empty cache. Within a batch equal input grids can reuse an already generated prefix, without sharing evidence, answers or decisions. The timing includes constructing grids, generating and checking predicates, ranking questions, and querying a local in-memory index. It excludes corpus preparation, offline auditing, fitting output formulas, generating reports and any external response time.

| Batch | Full search CPU | Interruptible CPU | Saved | Predicate inspections | Local lookups |
|---|---:|---:|---:|---:|---:|
| 36 false guards | 6.72 ms | 5.90 ms | 12.3% | 8,160 → 4,003 | 36 → 36 |
| 437 prior trials | 170.23 ms | 141.68 ms | 16.8% | 214,200 → 14,041 | 471 → 440 |
| 1,182 trials with controls | 381.85 ms | 354.95 ms | 7.0% | 522,636 → 322,477 | 471 → 440 |

CPU figures are medians of nine paired runs on this machine, alternating execution order. Savings are ratios of the medians. For the 437 trials the individual paired reductions ranged from 16.2% to 19.3%. Reusing a predicate still incurs an inspection but avoids evaluating its expression on each grid point. This explains why the 93.4% inspection reduction produced a smaller CPU saving.

One additional pair disabled reuse across the 437 trials. CPU time fell from 8.982 s to 0.406 s, a 95.5% saving in that configuration. The cached interruptible version was faster than both. These measurements establish no LLM token, GPU or financial savings. The timing batches overlap and should not be added together.

## Checks and limits

- The planner interrupted in 434 of the 437 prior trials. The three remaining searches reached the end of the grammar. All 36 false guards were refuted. All 110 original exclusions were preserved. The empty mixture remained unspecified.
- Of the 437 trials, 430 contained a deliberately withheld result. Both planners found all 430 within two lookups. The other seven were the original guarded studies. Only a recorded result can overturn an exclusion, so preservation depends on the quality of the answer source.
- When exactly one valid row was hidden among genuine exclusions, the first question found it in 370/370 trials versus 350/370 for exhaustive voting. Across 100 seeded shuffles of predicate order, first-question hits ranged from 352 to 370. All 100 reached 370 within two questions. The 370 trials overlap within six studies.
- The larger batch adds 13 complete layouts and 732 leave-one-out cases with no exact guard. Both planners stayed quiet on all 745. Those 732 hidden rows were never recovered by either planner. This experiment addresses guard disputes, and is not a general strategy for filling sparse tables.
- In [separate controls](controls.py), all 36 synthetic counterparts generated the same disputed input and retained the deliberate exclusion. With two valid rows hidden together across 192 further trials, only eight searches interrupted. Inspections fell from 73,344 to 72,314 (1.4%). Both planners found one valid row in 165 trials on the first question and in all 192 within two. They stopped after the first recovered row.
- This is a lab prototype for finite AC. The [trajectory watchdog](../../../prism/watchdog.py) and production compiler are unchanged. It cannot diagnose every form of wasted reasoning.

The [minimum question sets experiment](../question_sets/README.md) removes the two-question budget and asks Prism to resolve every gap without the omission count. It measures the cost of identifying the guard separately from the cost of retrieving every missing output.

## Reproduce

From the Prism root, run the experiment and tests. Omit `--cold` to skip the slower uncached comparison.

```sh
python3 -m lab.cartography.stopping.experiment --cold
python3 -m pytest -q lab/tests/test_stopping.py
```

Use the printed private directory as `RUN` for the next commands. To include synthetic counterparts, append a previous [questions run](../questions/README.md) directory to the controls command.

```sh
python3 -m lab.cartography.stopping.controls "$RUN"
python3 -m lab.cartography.stopping.report "$RUN"
```

Open `MAP.html` for the replay. The runner records revision, file hashes, input bindings, visible row hashes, ordered questions and shuffle seeds before scoring. `traces.json` contains actual query paths and work counters. `results.json` contains all timing samples, batch-specific counts and order checks. `controls.json` covers the separate challenges. Per-trial cache costs depend on preceding trials, so use the independently timed batches to compare workloads.
