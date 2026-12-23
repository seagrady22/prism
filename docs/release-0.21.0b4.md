# Prism 21e (0.21.0b4)

This opt-in beta adds [adaptive memory](glue.md#challenge-a-memory-strategy) to Glue. A failed prediction can trigger a question to a related family. A transferred suggestion must pass local replay. The new Python functions are `experience`, `adapt` and `forecast`. The CLI and SPL guest also support the first two actions. Everything runs offline with the Python standard library.

## What was measured

For a token alphabet Σ, observe the Boolean outcome on every nonempty word through length seven. Fit [21d's machine](release-0.21.0b3.md) through length five and score lengths six and seven. A single error opens the search. Each proposed delimiter and comparison induces a function φ from records to categories. Glue fits a local table g on lengths one through five, rejecting inconsistent labels. It admits a proposal only when g(φ(w)) is defined and correct for every later observed w. All forecasts outside the experiment remain provisional.

The protocol supplied the split, trigger, profile distance and seven comparisons. Related synthetic families used the same underlying relations with different symbols, a different delimiter and opposite answers. They supplied 2,541 observations across seven profiles. These were deterministic callbacks. No language model was evaluated. The longer equality failure was known from 21d. The study tests selection within a designed vocabulary.

## Results

All 23,969 target observations replayed correctly. The holdout enumerated all length-nine words for each of eleven tasks. Four binary controls tested the current token, parity, a suffix and counting A modulo three. Seven three-token tasks required one delimiter with nonempty segments.

| Task | Length-nine decisions | 21d errors | 21e errors | Action |
|---|---:|---:|---:|---|
| Four controls | 2,048 | 0 | 0 | Retained |
| Equal length | 19,683 | 256 | 0 | Replaced |
| Same distinct tokens | 19,683 | 0 | 0 | Replaced |
| Same multiplicities | 19,683 | 70 | 0 | Replaced |
| Same order | 19,683 | 16 | 0 | Replaced |
| Reverse order | 19,683 | 16 | 0 | Replaced |
| First token | 19,683 | 0 | 0 | Retained |
| Last token | 19,683 | 0 | 0 | Retained |

This recovered 358 errors in 139,829 decisions, with zero new errors or deferrals on these tasks. The distinct-token task triggered a search even though the full 21d machine would have succeeded at length nine. A separate balanced sample of 896 generated trials through length 31 had 256 baseline errors and zero after adaptation. These trials can repeat or overlap the census.

Local search achieved the same answers. Consulting the closest families reduced target methods tried from 35 to 5 and callbacks from 40 to 10 compared with asking all seven peers after each failure. The counts include router calls. Intentionally recommending reversal for equality triggered local fallback and recovered all 16 matches.

In nine rotated trials after warmup, median process CPU for collection, discovery and 128 probes per task was 136.7 ms for routed search with profile creation, 138.4 ms for full consultation and 126.1 ms for local search. Reusing profiles took 126.0 ms for routing. The original finite learner took 85.5 ms and made 256 probe errors. These timings describe one machine. There is no demonstrated CPU advantage over local search. Calls are local invocations, with no inference cost assumed.

## Two counterexamples

* Rotate the left side by one token before comparison. No supplied rule survived. Glue deferred all 19,683 length-nine decisions, including 19,667 that 21d got right.
* Accept matching segments only through length seven. This policy agrees with unlimited equality on every available observation. Glue extrapolated and made 16 false positives where 21d made none. Any decision procedure given the same evidence must return the same distribution of outputs under both policies. A longer measurement or an external constraint is required to distinguish them.

Download both scripts from the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b4) into one directory. Run in a clean environment on Python 3.10 or later with assertions enabled. Timings will vary. Windows qualification remains open.

```sh
python -m pip install "prism-tokens==0.21.0b4"
python verify-21e.py
python measure-21e.py
```
