# Generate contract tests and metests from a release

Run `prism snapshot` once against a Python source tree. Keep the resulting directory with the release. Replay it against another checkout without changing the application or installing Prism there.

```sh
python -m prism snapshot . --out ../release-checks
python -I -B ../release-checks/test_contracts.py --root .
```

This path reads source without importing the target. It generates a unit check for each declared function or method and a metest goal for entering that callable. It skips test paths and common dependency and build directories. A static run reports unobserved goals explicitly. New functions are allowed. Removed or changed signatures fail the frozen contract. The snapshot records source hashes for identification and stores no implementation bodies.

## Generate both from a normal run

Suppose `shop.py` defines `price(x, *, rate)` and calls `apply(x, rate)`. A trusted `checkout.py` imports `price` and calls `price(4, rate=3)`. It needs no assertions or instrumentation.

```sh
python -m prism snapshot . --out ../checkout-v1 --record checkout.py --capture shop.py::price
python -I -B ../checkout-v1/test_contracts.py --root . --exercise checkout.py \
  --require-goals --results ../checkout-observed.json
```

The bundle contains three files.

| File | Purpose |
|---|---|
| `snapshot.json` | Source identifiers, interface contracts, and input/output cases marked `recorded` or `supplied` |
| `test_contracts.py` | Standalone standard-library unittest runner and observer |
| `metests.json` | A dictionary keyed by goal in the original `metest.results()` format. Each record has `metest.goal`, `expect` and an initially empty `actual`. |

Recording keeps interfaces reached in the scenario plus any explicit acceptance targets. It can include calls made during imports. Repeat `--capture` to select more functions. Identical calls collapse into one example. Conflicting results for the same captured input abort generation.

If the recorded call returned 12, the runner generates a unit check for that call. During `--exercise`, it also watches for entries into `price` and `apply`, plus a return of 12 from `price` with the recorded inputs. Changing the calculation can fail a result check while reaching both functions. Inlining `apply` can preserve the result while missing a goal. Review whether that internal boundary is a release requirement before making it mandatory.

Entry goals use strings `"1"` and `"0"`. Return goals use JSON-encoded values. A missing observation stays blank. The results file is separate from the frozen goals. With `--require-goals`, missing or mismatched goals fail the run. A recorded bundle needs `--exercise` for independent evidence. Direct unit replays cannot satisfy its recorded goals. Without a recorded scenario, supplied cases can drive entry observations.

## Supply independent acceptance criteria

Pass `--cases cases.json` when generating the bundle. An example for the shop above is

```json
[
  {"goal": "four items at three each", "entry": "shop.py::price",
   "args": [4], "kwargs": {"rate": 3}, "expect": 12}
]
```

Paths are relative to the source root. Targets must be importable, unique, synchronous module functions. Use `sets` to name keyword arrays to convert to sets, or `select` to compare a list of result positions or keys. Results are compared as JSON, including numeric representation. A known bug can be recorded faithfully. Use an independent criterion to judge whether it should be preserved.

The [H-16 tables](../notes/16-acceptance.json) expand into 16 Prism checks or 32 billing-quantity checks with [one lab adapter](../lab/release_cases.py). From this repo, run

```sh
python -m lab.release_cases source_excerpt > ../excerpt-cases.json
python -m prism snapshot . --out ../excerpt-v1 --cases ../excerpt-cases.json
python -I -B ../excerpt-v1/test_contracts.py --root .
```

Change the table to `load_quantity` and point the snapshot and runner at a target billing checkout for the other experiment.

## Replay a scenario in Prism Viz

Generate the bundle with a snapshot runner that supports `--trace`. Exercise trusted code with a new output path.

```sh
python -I -B ../checkout-v1/test_contracts.py --root . --exercise checkout.py \
  --trace ../cell.json --results ../checkout-observed.json
```

Open `cell.json` in **Cell** in the Prism Viz web viewer. Drag to rotate. Click a lobe to follow its thread, then scrub the timeline to compare active calls. The core represents entry points. The terminal calls reach the membrane, where diamonds show entry metests. The inspector follows the observed call chain. A trace alone shows the observed hierarchy. To add the static file skeleton, use a version of Prism Viz with `--cell` and run `prism-viz . --cell ../cell.json --serve` against the exercised tree. The exporter verifies the traced files against their observed text hashes.

The trace contains relative callable names, source fingerprints, entry goals, thread numbers, parent indices and monotonic times. Captured argument and return values stay out of it. Use the separate results file for return goals. A trace holds up to 25,000 calls. Choose a smaller scenario if it exceeds that limit or the viewer's 16 MiB limit. Entry and exit times include profiling overhead, waiting and scheduling. Overlapping calls establish concurrency. CPU utilization and cross-thread causality require separate evidence.

## Boundaries

- Use a fresh output directory and results filename. Run with the same Python version when comparing signatures. Source input is UTF-8 Python up to 32 MiB per file. A directory scan excludes tests. A file scan uses its parent as the import root.
- Recording, exercising and replaying behavior execute code with the user's permissions. Use trusted code and synthetic data. A child process is not a sandbox. Captures preserve argument and return values, and signatures may include literal defaults. Keep bundles private when appropriate.
- During recording and exercise, the observer covers the calling thread and new workers started through Python's `threading` module. Join workers before the scenario ends. Existing workers, other processes and native functions are outside the trace. Generator and coroutine resumptions can produce separate intervals. A reached function may still raise an error. Only explicitly captured return goals check outcomes in context.
- Capture is for deterministic functions with plain JSON inputs and non-null JSON returns, including a top-level tuple of JSON values. Unsupported calls, generators and variadic functions supply no example. A requested entry with no replayable sample fails generation. The runner does not infer arbitrary local-variable assertions, business policy, side effects or completeness from source.
