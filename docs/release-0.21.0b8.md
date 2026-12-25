# Prism 21i (0.21.0b8)

## Can locally perfect sensors discover their own alignment?

**One verified bit was necessary and sufficient in the original example under the stated design.** In [21h](release-0.21.0b7.md) a silent reorder kept all 1,024 local predictions correct while spoiling 124 of 256 joint decisions. In this beta [Glue](glue.md#align-streams-before-combining-them) identified the suspect stream and a distinguishing question. The correct answer repaired all 124 decisions and preserved the other 132. A wrong answer made all 256 wrong.

This is a finite reconstruction study. The release provides the search rules, a design assumption or candidate event markers, and access to an independent measurement in the first experiment. Glue chooses which stream and cell to check, or which markers to combine. It does not learn those assumptions or establish the trustworthiness of an instrument.

## Reconstructing values from a coverage constraint

The evaluator enumerates all eight-bit words of even parity in lexicographic order. It shuffles the last column together with its predictions using Python's Random(721), as in 21h. The alignment function receives the resulting panel, a source label and the following experimental design. It receives no index of the altered stream, seed, polarity, original values or mapping.

* At most one stream was permuted, preserving the counts of both symbols. Its local predictions and readings travel together. All predictions agree with their own readings.
* For n streams and 2^(n−1) events, every projection onto n−1 streams of the intended panel contains every binary word of that length exactly once.

For each possible suspect j, remove column j. Reject the choice if the remaining rows do not form the full cube. Write f(x) for the bit required at the removed column for vertex x. Two neighboring vertices differ only at coordinate k. If f agreed on these vertices, removing k would produce a duplicate row. Therefore f must switch on every edge. Conversely, switching on each edge gives distinct projected rows after deleting any coordinate. The cube is connected and bipartite. Fixing f at the origin determines it everywhere. The two choices are complementary. This strong coverage prior already fixes the form of the relationship up to orientation.

Glue propagates both choices, rejects count mismatches, and deduplicates identical value tables across choices of j. For a surviving set H and cell c, let H(c,b) contain the tables assigning b to c. Glue asks for a cell maximizing

```text
min(|H(c,0)|, |H(c,1)|).
```

This maximizes worst-case elimination on the next question. It does not guarantee the smallest decision tree in general. The response is scoped to this panel, source and design version.

**Result.** Only v7 admitted a repair. Two tables survived, changing 62 and 66 cells respectively. Either could have produced the identical input. With no external observation any deterministic choice must fail on one of these worlds. Glue requested v7 at e0. The independent synthetic instrument returned 0, selecting the 62-cell repair. Each wrong cell had removed one allowed word and admitted one forbidden word, hence 124 wrong decisions. The evaluator checked all 256 words against the original generator. Each restored string still permits (64!)² permutations of individual records with identical readings. No claim of recovering those identities follows.

**Controls.** We repeated the experiment on 64 random event orders with the suspect position cycling across all eight leaves. For each scrambled input we also considered a second truth that complemented just the hidden stream. The two truths share exactly the same input and have opposite joint rules. The smallest edit count won 57 times, lost 57 and tied 14 times. One requested reading restored the exact value table in all 128 worlds. These paired controls demonstrate ambiguity by construction. They do not estimate its frequency in field data. Contradictory answers blocked repair, a stale reading left the question open, and an incomplete panel failed the design check. Assumptions can be wrong even when these checks pass.

## Reconstructing event order from candidate markers

A separate trial added information absent in 21h. The first stream defined the event order. Each remaining stream was independently shuffled. For each stream Glue tried subsets of four candidate fields, including two individually repeating components of an event key, a redundant copy and an irrelevant constant. A subset is valid when its tuples are unique and have the same set of values in both streams. A superset of a valid subset must induce the same permutation or fail. Glue retains distinct permutations and abstains unless exactly one survives per stream.

Glue discovered the two-field key for all seven streams, reordered their predictions and observations together, reproduced the reference panel and recovered 256 of 256 decisions without a question. Duplicate-only markers and a damaged key left a stream unmatched. Conflicting bijections produced ambiguity. A wrong but consistent marker can still mislead the algorithm.

## When to reuse, scan or rotate

The new Python option `RecursiveGlue(rotate="auto")` uses exact cache equality and a supplied cost model. Scoped cache entries survive only for the same family, revision, ordered leaf names and ordered event IDs. Glue compares observation masks for the subtree, scores predictions afresh, and rebuilds changed paths. The memoized session keeps one tree. It does not learn an eviction policy.

For each rebuilt join, let L and R denote the supported nonempty views of the two children and M(v) their event masks. The proxy costs are

```text
scan  = |L| × |R|
index = 4 × (sum over L of popcount(M(v)) + sum over R of popcount(M(v))).
```

Rotate to the event index only when the second estimate is smaller. The factor four approximates negation, intersection, removal and union at each set bit. Actual costs also involve mask widths, dictionary operations, repeated coverage queries and early exits. The proxy was fixed before measurement. This is an estimated choice among equivalent joins. No model was trained on elapsed times. The earlier crossover at widths eight and twelve was already known.

### Process CPU including discovery

These synthetic sequences start cold, repeat, change one leaf, repeat, change one leaf, change all leaves and repeat. Event orders are scrambled anew on every frame except in the reference stream. The marker search runs even on repeats. The first column below receives aligned inputs for free and scans from scratch. All remaining columns include discovery, with two repeating marker components and one constant. The last three also enable memoization.

| Leaves × events | Prealigned scan | Discover + scan | Memoized scan | Always index | Auto | Saved vs discover + scan |
|---|---:|---:|---:|---:|---:|---:|
| 8 × 128 | 7.840 | 12.364 | 10.079 | 13.725 | 10.013 | 19.0% |
| 10 × 64 | 89.507 | 92.560 | 59.512 | 29.134 | 27.835 | 69.9% |
| 10 × 256 | 71.095 | 82.328 | 60.110 | 64.471 | 59.809 | 27.4% |
| 12 × 256 | 785.987 | 798.859 | 516.308 | 252.482 | 241.595 | 69.8% |

All times are median milliseconds for the complete seven-frame sequence, over nine trials following warmup on macOS ARM64 with CPython 3.13.15. The order of strategies rotates each trial. Savings equal one minus the ratio of medians. For example, twelve-leaf scans with discovery ranged from 786.67 to 802.79 ms and auto from 239.27 to 244.44 ms. Timing variation is machine and workload dependent. Differences below one percent warrant caution.

| Leaves × events | Auto setup and alignment (ms) | Nodes reused / built | Scans / indexed joins | Savings omitting repeats vs discover + scan | Savings vs prealigned scan, all frames |
|---|---:|---:|---:|---:|---:|
| 8 × 128 | 4.417 | 67 / 38 | 20 / 0 | 1.8% | −27.7% |
| 10 × 64 | 3.053 | 87 / 46 | 20 / 4 | 58.3% | 68.9% |
| 10 × 256 | 10.876 | 86 / 47 | 25 / 0 | 1.1% | 15.9% |
| 12 × 256 | 13.272 | 107 / 54 | 24 / 4 | 58.8% | 69.3% |

At the same width of ten, Glue chose different joins as the number of events changed. The large savings on sparse panels persisted even when repeat frames were excluded. For dense panels most savings came from repeats. At eight leaves, even auto cost 27.7% more than a full scan given free alignment.

**One-time cost of the original repair.** The markerless trial used a separate clock. A single prealigned scan took 0.811 ms. Discovering the ambiguity, fetching a simulated answer, rechecking and scanning took 1.679 ms. With auto and a new cache it took 1.686 ms. There was no compute saving on this one repair. The gain was correctness.

All strategies reproduced the aligned reference for every candidate, refutation, event witness and leaf error count. The timers include session construction, validation, alignment where specified, view construction, join choice, reuse, previous-claim checks and report assembly. They exclude fixture generation, independent assertions, serialization, external instrument latency and model calls. These are local CPU measurements. No inference tokens or energy were measured.

## Reproduce

Download both attached scripts from the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b8). They print the control results, work counters and raw timing samples. Run with assertions enabled. The beta has no new runtime dependency. Windows qualification remains open.

```sh
python -m pip install "prism-tokens==0.21.0b8"
python verify-21i.py
python measure-21i.py
```
