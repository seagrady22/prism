# When should Prism switch question strategies?

On six earlier studies with cheap stored answers, checking every missing combination won. With AC evaluated on demand, a fixed question list won. When the price of answering changed during a run, Prism could learn when to change methods. The most useful signal was how much CPU the last answers took.

## Measured process CPU

Each row is a separate stream with a fresh policy and empty grid caches. The columns give median milliseconds over ten repeats, rotating method order. The last two columns compare spaced retries with checking every gap and with the fastest of the three single methods for that whole row. A negative saving means extra CPU.

| Evidence | Goal | Scan | Fixed | Adaptive | Periodic | Spaced | Saved vs scan | Saved vs best single |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Six studies, stored | Guard | 174.8 | 234.5 | 414.7 | 201.6 | 192.9 | -10.3% | -10.3% |
| Six studies, stored | All outputs | 175.8 | 243.9 | 421.4 | 203.5 | 193.4 | -10.1% | -10.1% |
| Six studies, evaluated | Guard | 382.4 | 292.4 | 450.8 | 321.5 | 315.0 | 17.6% | -7.7% |
| Six studies, evaluated | All outputs | 383.6 | 360.6 | 538.2 | 385.3 | 381.1 | 0.6% | -5.7% |
| Four stages | Guard | 282.6 | 163.8 | 175.0 | 148.6 | 142.1 | 49.7% | 13.2% |
| Four stages | All outputs | 283.0 | 185.7 | 196.4 | 168.0 | 160.7 | 43.2% | 13.5% |
| Six stages | Guard | 889.0 | 293.3 | 290.5 | 295.9 | 276.5 | 68.9% | 4.8% |
| Six stages | All outputs | 889.5 | 366.4 | 364.0 | 365.2 | 347.6 | 60.9% | 4.5% |
| Shuffled | Guard | 2242.9 | 561.5 | 527.9 | 568.2 | 529.2 | 76.4% | -0.2% |
| Shuffled | All outputs | 2238.9 | 776.4 | 742.2 | 787.2 | 741.5 | 66.9% | 0.1% |

These local measurements charge the cost of learning, including bad choices and probing alternatives. They exclude constructing the test data, preparing the answer sources, independent correctness checks and the separate witness reduction study below. No model tokens, network time or human review time are measured. The small difference against scanning for the original output recovery task was within run variation.

## What the selector learned

A gap is an input combination absent from the visible table. The **scan** reads them all. A **fixed list** identifies the right rule with the smallest preselected set that distinguishes every pair of candidates. An **adaptive tree** chooses its next question from the answers so far, minimizing the worst-case number of questions. To recover outputs, every method also reads any missing valid records it did not already get. The [previous experiment](../question_sets/README.md) defines the candidate family and checks the two planners independently.

I supplied those methods, the learning procedure and its settings. [Prism](policy.py) learns which method is cheap from the recurring CPU time of the method it actually used. It sees anonymous rows and the requested goal. It can count the gaps, but it has no hidden-valid count, study name, phase label, price schedule, future data or scores for the two alternatives. The benchmark runner uses those only for construction, comparison and auditing.

1. Use a separate history for each goal and each power-of-two range of gap counts. Try each method once. Pick the cheapest estimated cost, weighting a new measurement by one quarter. A stale retry replaces its old estimate.
2. The **periodic** control revisits a method after 24 missed choices in its context. The **spaced** policy doubles the interval when that retry still loses, up to 384. When time per lookup falls below half the preceding value for the same active method, it reopens the alternatives. This signal includes the cost of following a plan and collecting values. It can be noisy.
3. Keep at most 32 histories and eight grid geometries. No previous values are cached by the selector. The predictor excludes one-time grid and predicate compilation. The full timer includes both. All methods share the same grid code and both planners use the same bit masks. The tests check the candidate sets against the original implementation for every trial.

The [stream generator](stream.py) replays 1,528 trials across phase, dial, rhythm, draw, optics and occupancy, first with stored answers and separately with the AC evaluator. A second, synthetic source can keep producing releases indefinitely. Each has a new amplitude, a fixed 189-point input grid, and one to ten hidden valid rows. Its instrument alternates between level minus amplitude and level plus amplitude. For levels below a limit, the two outputs are mean minus baseline and mean square. An independent formula gives the reference values. An answer either comes from a table or requires processing the trace. There are no simulated delays.

The synthetic runs use blocks of 128 releases. Zero represents an indexed answer. The other numbers are samples processed per lookup.

| Schedule | Samples per lookup in chronological order |
|---|---|
| Four stages | 0, 32, 1024, 0 |
| Six stages | 2048, 0, 128, 2048, 128, 0 |
| Shuffled | 256, 0, 4096, 64, 512, 512, 256, 4096, 0, 64 |

The four-stage pilot exposed delayed recovery when prices fell. The six-stage run then exposed expensive periodic retries. Both informed the policy design. The shuffled schedule uses a third omission seed and new trace lengths to check the revised policy. These are controlled changes on a single synthetic instrument. They cannot establish how frequently the same changes occur in real projects.

With all outputs required in the six-stage stream, Prism scanned on **96.2%** of stored-answer trials, chose fixed questions on **69.6%** of 128-sample trials and chose adaptive questions on **67.5%** of 2,048-sample trials. The first time the price jumped from 128 to 2,048 samples, the median run took 22 trials to use adaptive questions at least six times in a moving window of eight. The transition back to stored answers took eight trials by that measure. This is a retrospective measure of switching speed. The selector never sees the phase boundaries.

The spaced selector beat the fastest single method in all ten repeats for both goals on the four- and six-stage schedules. It lost all ten on the original stored and evaluated streams. In the shuffled guard task it won only four of ten against always asking adaptively. Even a few full scans in the expensive stages can offset many good choices elsewhere. The two retry variants also differ in how they detect falling costs, so this comparison measures both changes together.

The [runner](experiment.py) freezes the source revision, input criteria, source hashes, bindings, seeds and schedules before measuring. It hashes visible trials and checks the full excluded set and every returned field, type and value outside the timer. All original exclusions and the 6,706 hidden records across overlapping trials were recovered in the full-output runs. Each single method and selector also passed the synthetic checks.

## Minimizing over an open stream

There is no final shortest question list when a future rule can distinguish two inputs that agree today. We can minimize two different things as we go.

* **Cost of the next decision.** Learn from the cost actually paid. At any stopping point compare cumulative CPU with what each single policy cost on the same prefix. The selector has bounded history and needs no final release count. It is a heuristic with no guarantee of winning on every stream.
* **Number of checks needed to preserve today's answer.** For a fixed set of candidate guards, associate each incoming answer with the rivals it rules out. Keep one example per distinct set of rivals. An example ruling out a superset can replace a weaker example at equal cost. Keep incomparable alternatives in reserve. After each change, find the smallest subset that rules out exactly the same candidates as all observations so far.

The [second experiment](frontier.py) processes the actual gap answers one at a time within each of the 1,528 trials. It checks the surviving rules after every answer and compares each final minimum with a separate exhaustive certificate. Totals are cumulative over overlapping trials.

| What is retained | Count |
|---|---:|
| Original gap observations available for replay | 39,323 |
| Examples kept as alternatives, including the active ones | 6,670 |
| Checks needed in the active set | 3,942 |
| Largest pool of alternatives in a single trial | 11 |

That is **90.0% fewer active guard checks** after seeing the evidence. It is a reduction in repeat checks, separate from the measured CPU savings. These checks preserve which rules remain possible. They do not reconstruct output values or distinguish two already-rejected rules from each other. The minimum can shrink when one new example replaces several old ones. That happened in a constructed test and in none of these 1,528 trials.

**Why keep the original AC?** In each of the 1,462 trials with an unused point, the audit introduced a rival that disagreed with the true guard only there. The old minimum could never detect it. Replaying the evidence against the enlarged family exposed it in every case. Changing the vocabulary requires replay, and a new independent distinction can force the active set to grow. If the raw evidence is unavailable, the distinction stays unresolved until checked again.

Exact cover can become expensive as independent distinctions multiply. This small experiment makes no fixed memory claim for an expanding language. The selector bounds only its own history. It defaults to scanning the visible grid when the caller cannot guarantee the guard belongs to the candidate family, and falls back on large search problems. Entirely unseen input levels remain outside the grid. Unknown replies cannot count as exclusions. No rule here certifies arbitrary future behavior.

## Reproduce locally

Run from the Prism root with Python 3.10 or later. Set `RUN` to the new private directory printed by the first command.

```sh
python3 -m lab.cartography.balance.experiment
python3 -m lab.cartography.balance.frontier "$RUN"
python3 -m lab.cartography.balance.report "$RUN"
python3 -m pytest -q lab/tests/test_balance.py lab/tests/test_question_sets.py
```

Open `MAP.html` in that directory. Change the answer source, goal, retry policy and repeat. Select a bar to inspect the decisions in a block. Each stream's JSON file records the CPU time, queries and action sequence for every repeat. `S`, `F` and `A` indicate scan, fixed and adaptive. `witnesses.json` records the active points and added exceptions as grid bit masks. The lab leaves the production AC compiler and submission settings unchanged.
