# Can Prism distinguish a missing example from an exclusion?

The [previous run](../gaps/README.md) hid one accepted row at a time from complete grids. Of 768 trials that preserved every input level, 36 produced an exact but false guard. Replaying those trials, Prism chose the missing row in each and recovered all 36 with one lookup apiece. It preserved all 110 genuine exclusions in the original studies. The empty mixture remains unspecified.

The planner receives anonymous visible records only. I supplied the competing explanations, ranking rule and question budget. The answers come from local AC held back from the planner. The experiment leaves the original source and the production compiler unchanged.

## How Prism asks

1. Rebuild each finite grid from the remaining input levels. Consider the possibility that every absent row was intentionally excluded.
2. Compare that with every simpler alternative available here. These include accepting everything and each single comparison of fields or cuts on fields, sums and differences that accepts every visible row and some missing rows. Count identical acceptance patterns once.
3. Ask about the absent input admitted by the most distinct alternative patterns. Ties favor fewer changed fields, then shorter numerical distance to an observation, then input order. These votes are a ranking heuristic. Numerical distance can depend on units.
4. Freeze the ordered questions, model predictions, source hashes and bindings before checking any answers. An accepted row refutes a guard that excludes it. Restore that row only. Explicitly filtered points stay excluded. Points outside all declared grids stay unresolved.
5. Audit all rows against the original AC and verify the recovered values and types. The 110 exclusions were checked individually after the experiment. The planner did not need to ask 110 separate questions to preserve them.

### Why echo raised twelve alarms

[Echo](../extensions/samples/echo.ac) models reflected sound. Its distance law has three speeds and four delays. These twelve pairs have twelve distinct numerical sums. After hiding one pair, a search over anonymous numbers can exclude exactly that pair with a threshold or inequality on the sum. The physical units of speed and time make this sum meaningless. The learner never received units.

For example, at speed 330 and delay 1/10, the proposed guard excluded the sum 3301/10. The recovered range was 33/2. The same expression `speed * delay / 2` predicted all twelve results. Storing the missing index took 11–12 compressed bytes, versus 23–28 for the guard. The separate timing law had no such false guard.

This illustrates the [rabbit-hole hypothesis](../../../docs/hypotheses-ledger.md#h-01--rabbit-holes-are-unbounded-assumptions-without-requirements). A search for a reason to forbid each pair could continue indefinitely. One counterexample ends it. The experiment measures guard refutations and makes no claim about agent trajectory alarms.

## A harder test of question selection

A single missing point leaves no choice of input. To measure ranking, hide one valid input among the genuinely excluded ones, independently for every valid row in each affected study. These are 370 overlapping trials across six studies.

| Study | Trials | Nearest first | Prism first | Within two |
|---|---:|---:|---:|---:|
| Phase | 147 | 5 | 147 | 147 |
| Dial | 90 | 20 | 90 | 90 |
| Rhythm | 70 | 45 | 70 | 70 |
| Draw | 24 | 0 | 21 | 24 |
| Optics | 24 | 0 | 21 | 24 |
| Occupancy | 15 | 0 | 1 | 15 |
| **Total** | **370** | **70** | **350** | **370** |

The first question found the valid input in 94.6% of trials. The two-question replay took 390 lookups and recovered every hidden row. All twenty first misses occurred in studies with exactly two missing points. In those trials the second question exhausted the available choices. Occupancy was weakest. The 24 extra mixture trials have an unspecified point and are scored separately.

## How far can a prediction go?

A separate calculation flagged a guard for review if all missing outputs were predictable and storing the missing grid indices cost less than storing the predicate. Both alternatives use compact JSON and zlib level 9 with shared axes. The comparison covers the exclusion description only. Accepting every computable case would have lost 107 genuine cycle exclusions.

| Stage | False guards flagged | Original exclusions flagged |
|---|---:|---:|
| Original arithmetic model plus compressed cost | 28/36 | 0/110 |
| Exploratory output comparisons plus compressed cost | 36/36 | 0/110 |

The first fit recovered 12 echo and 16 work rows. I added the second stage after seeing eight incomplete brightness predictions. Prism tries every observed threshold on each predicted numeric output to recover a missing Boolean. It abstains if exact fits disagree. All eight fits found both `brightness > 2/9` and `brightness >= 1/4`. They agreed on the missing examples. This is an exploratory replay on the same data.

For every false guard the runner also builds a synthetic AC file that explicitly imposes that guard. Replaying those 36 files gives exactly the same visible tables, questions and predictions as before. Each predicted result remains arithmetically plausible. The answer to whether a result is required reverses in all 36 cases. This is why only a recorded counterexample may retire a guard in this experiment.

The [early stopping experiment](../stopping/README.md) lets Prism ask during the search as soon as two explanations disagree on exactly one input. It measures CPU time, candidate inspections and questions against exhaustive voting.

## Reproduce

```sh
python3 -m lab.cartography.questions.experiment
python3 -m pytest -q lab/tests/test_questions.py
```

Open `MAP.html` in the printed private directory to compare the two answers for each query. `FINDINGS.md` lists all 36 original questions, the recovered rows and the twenty follow-ups. The frozen `questions.json` and `freeze.json` precede the audit in `results.json`. The `witnesses/` directory contains recovered AC. The `twins/` directory contains synthetic negative controls.
