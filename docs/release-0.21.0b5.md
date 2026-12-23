# Prism 21f (0.21.0b5)

This opt-in beta adds [decision planning across families](glue.md#ask-another-family-for-one-observation). Use `glue.bridge` to plan, `glue.Seat.for_bridge` for an optional advisory callback and `glue.horizon` to generate a finite experiment from an existing adaptive forecast. The CLI and SPL guest support `bridge`. No network, model or additional runtime dependency is required.

## A finite decision problem

Let H contain all supplied explanations compatible with the local history. Let g(h) be the desired outcome, and a(q,h) the predicted reading of instrument q. Treat a question as one unit of cost. For any two explanations with identical vectors of all available readings, every adaptive transcript is identical. This follows by induction since the next choice depends only on the preceding transcript. If their goals differ, no available observation can settle that decision.

Partition H by the full reading vector. Give each class the common goal of its members, or the label unknown if their goals differ. The task is to return that label. A fixed batch must distinguish every pair of classes with unequal labels. Glue tries subsets by cardinality. For an adaptive policy on remaining classes S, the worst-case cost is

```text
D(S) = 0                                      if all remaining labels agree
D(S) = 1 + min_q max_v D({h in S | a(q,h)=v}) otherwise
```

Use only splitting questions and nonempty answer branches. Each branch strictly shrinks S. Every policy must start with some q, and attaching optimal subtrees attains the bound. Memoization reuses solved subsets. The minimum is relative to these candidates, available observations and costs. Unknown is an explicit result. A bad measurement or missing hypothesis can invalidate a resolved answer.

## Checks against independent examples

For three candidates, two Boolean measurements and a Boolean goal, the verifier enumerates all 512 tables. A direct calculation checks whether the achievable label is constant, depends on either single column or needs both. Fixed and adaptive minima matched in all tables. There were 152 zero-question, 312 one-question and 48 two-question tables. Zero includes unavoidable uncertainty.

For eight ordered levels and seven threshold questions, a fixed plan needs all seven. The adaptive tree uses three per level, attaining the binary lower bound. Asking only whether the level is at least four takes one question. Two independent bits held by different families require both observations to determine their parity.

## Reopening the 21e failure

Two worlds agree on all 3,279 words through length seven. Both accept equal nonempty sequences on opposite sides of a delimiter. In one world matches continue. In the other, they expire. The [previous beta](release-0.21.0b4.md) extrapolated through the change.

We supplied the assumption that a positive prediction can expire after a length cutoff, the alphabet, observation history and the lengths each instrument could measure. Glue fit the local forecast, enumerated all 26,244 words of lengths eight and nine and generated the question `AAAA|AAAA`. The family covering length eight had no useful measurement. A single observation from the other family distinguished the worlds. Zero questions cannot do this because the local inputs are identical. The synthetic host explicitly admitted the designated instrument reading. An advisory model reply alone has no such effect.

| Length-nine evaluation | Correct | Wrong | Deferred |
|---|---:|---:|---:|
| Matches continue | 19,683 | 0 | 0 |
| Matches expire | 19,683 | 0 | 0 |
| No measuring family | 19,667 | 0 | 16 |
| Only length eight available | 19,667 | 0 | 16 |
| Hidden first-letter exception | 19,675 | 8 | 0 |
| Host trusts an incorrect reading | 19,667 | 16 | 0 |

The two intended worlds have 39,366 decisions together. Two are the queried records. The remaining 39,364 include 30 other positive forecasts whose validity transfers from the measured cases. In the expiration world one observation corrected itself and 15 other mistakes. A rule that accepts longer matches only when they begin with A breaks this transfer.

## Cost of finding the question

Median process CPU for both intended worlds over nine rotated trials after warmup, including local acquisition, fitting, discovery, consultation and scoring. The peer in this benchmark is an inexpensive local function. Bridge includes seat dispatch, cached replay and stale-source checks.

| Procedure | Instrument readings | Errors | CPU in ms |
|---|---:|---:|---:|
| Local 21e only | 0 | 16 | 122.4 |
| Read every future record | 52,488 | 0 | 137.9 |
| Read each positive forecast | 32 | 0 | 225.0 |
| Ask for a separating observation | 2 | 0 | 224.7 |

The planner saved 93.75% of readings against the positive-only baseline. The CPU cost was essentially unchanged and exhaustive access to this cheap oracle ran faster. A separate machine or a costly instrument can change the tradeoff. There is no general CPU savings claim.

Download both scripts from the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b5) into one directory. Run in a clean environment with assertions enabled. The numerical counts are deterministic. Timings vary. Windows validation remains open.

```sh
python -m pip install "prism-tokens==0.21.0b5"
python verify-21f.py
python measure-21f.py
```
