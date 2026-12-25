# Prism 21g (0.21.0b6)

An open question can reach a receiving agent without an answer table. The optional Python function [glue.delegate](glue.md#delegate-a-measurement) checks whether a local tool fits the observations, profiles registered families and delegates a measurement by reference. The host controls data access, callbacks and verification. The new `ask` seat also works through the existing SPL consultation action.

## What the receiver knows

The receiver has an integer table, binary labels, a one-field threshold tool and a directory of opaque two-input instruments. We supplied this vocabulary, the public calibration grid, the search procedure and the family adapters. We withheld the task identity, working threshold, responsible family, field pair and evaluation labels. Each instrument has access to the same ordered revision. These are deterministic Python callbacks.

For two nonempty classes, let L₀, U₀ and L₁, U₁ be the minimum and maximum of a measurement in each class. A single cutoff in either direction fits exactly when U₀ < L₁ or U₁ < L₀. If the intervals overlap, adding more observations cannot restore separation. A failure on any subset therefore rules out the measurement on the entire table.

The default planner tries every local field until it finds a fit. If none fits, it visits families by name. Each returns its values on the public grid {0,…,7}². For each ordered field pair Glue checks the subset of records that falls on that grid. A failed test eliminates the pair. With no contradiction the receiver can request the full measurement and fit a cutoff on all observations. A missing profile cannot eliminate anything. The argument requires the profile and full job to implement the same deterministic function. This search returns the first fit. It offers no general optimality guarantee.

## Reproducible experiment

Twelve seeded assignments each cover two local tasks and six two-input relations across four fields. The family directory permutes sum, signed difference, minimum, maximum, absolute difference and product. Each task uses 2,048 training examples in the integer range 0 through 7 and 4,096 independently generated evaluations in the wider range −4 through 11. Samples may repeat. Multiple tasks use the same input matrices. No inference about the prevalence of these tasks in real systems follows from this constructed population.

* Local search alone covered 24 of 96 tasks. The planner asked no peer on these 24.
* On the other 72 it chose the intended family and field pair every time. It obtained 252 profiles and issued 72 full measurements. The 96 tasks gave 393,216 correct evaluations with no deferrals. The other complete strategies also answered all of them correctly.
* Full search ran 5,184 measurements. Serial search stopped after 2,478. Including profile work, the planner requested 163,584 individual values compared with 5,074,944 serially and 10,616,832 exhaustively.

## Compute including discovery

The timing panel uses 16 tasks, 2,048 training rows and 1,024 evaluations per task. Times are median process CPU over nine rotated trials after warmup. Each trial includes data generation, binding, local discovery, profiling where applicable, measurement, replay and scoring. Strategies with unresolved tasks skip their corresponding scoring work. The streaming comparator has all six operations installed locally and can abandon a calculation at the first contradiction.

| Procedure | Median ms | Peer calls including profiles | Deferred evaluations |
|---|---:|---:|---:|
| Single-field tool only | 69.7 | 0 | 12,288 |
| All full jobs | 325.4 | 864 | 0 |
| Serial until a fit | 203.9 | 408 | 0 |
| Profile then delegate | 109.8 | 54 | 0 |
| All tools installed with early exit | 97.9 | 0 | 0 |

On this machine profiling used 46.2% less CPU than serial search and 66.3% less than full search. It used 12.1% more than local streaming. These comparisons include the search itself. They exclude model inference, transport, service startup and provisioning the shared data. The public experiment uses no model. Timing varies by machine.

## Negative controls

A field that copied the answer during training produced 2,152 errors in 4,096 later decisions once the association disappeared. An unseen rule change produced 279 errors. With inputs outside the calibration grid profiling added one call and eliminated nothing. A contradictory example, unsupported parity rule, stale replies and zero budget each yielded no rule. A stale adapter can still consume its call budget. Keep candidate rules provisional and check fresh data before relying on them.

Download both scripts from the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b6) into one directory. Run with assertions enabled on Python 3.10 or later. Windows verification remains open.

```sh
python -m pip install "prism-tokens==0.21.0b6"
python verify-21g.py
python measure-21g.py
```
