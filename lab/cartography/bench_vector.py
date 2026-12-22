"""Compare one release test to individual checks in a fresh, trusted release tree.

The private study copies this file, release_vector.py, and Prism's existing
_snapshot_runner.py outside the tree. Never execute on unreviewed code.
"""
from __future__ import annotations

import importlib
import json
from pathlib import Path
from statistics import median
import sys
import time
import unittest


def split_outputs(rows):
    """Control experiment. Ask for each of the two output fields in a separate call."""
    for row in rows:
        assert len(row["expect"]) == 2
        for i, value in enumerate(row["expect"]):
            key = row["select"][i] if "select" in row else i
            yield row | {"goal": f"{row['goal']}/{i}", "select": [key], "expect": [value]}


def time_suites(suites, rounds, repeat):
    """Interleave warm runs. Suite construction, dispatch and failure handling are timed."""
    times = {name: [] for name in suites}
    keys = list(suites)
    for run in range(-2, rounds):
        start = run % len(keys)
        for name in keys[start:] + keys[:start]:
            call = suites[name]
            then = time.perf_counter_ns()
            for _ in range(repeat):
                call()
            elapsed = (time.perf_counter_ns() - then) / repeat / 1e6
            if run >= 0:
                times[name].append(elapsed)
    return {key: {"median_ms": median(series), "samples_ms": series} for key, series in times.items()}


def run(root, rows, runner, vector, rounds=21, repeat=3):
    targets = {}
    for entry in dict.fromkeys(r["entry"] for r in rows):
        path, symbol = entry.split("::")
        module = importlib.import_module(".".join(Path(path).with_suffix("").parts))
        if Path(module.__file__).resolve() != runner.locate(root, path):
            raise ValueError("Unexpected import")
        targets[entry] = getattr(module, symbol)

    class Single(unittest.TestCase):
        def runTest(self):
            for row in rows:
                with self.subTest(goal=row["goal"]):
                    runner.check_case(root, row)

    def snapshot():
        return runner.suite(root, {"contracts": {}, "cases": rows}, {}).run(unittest.TestResult())

    def combined():
        return Single().run(unittest.TestResult())

    def planned():
        return vector.prepare(rows, targets, pure=targets)

    singles = vector.prepare(rows, targets)
    release = planned()
    split = list(split_outputs(rows))
    twice = vector.prepare(split, targets)
    once = vector.prepare(split, targets, pure=targets)

    def individual():
        result = unittest.TestResult()
        for item in singles:
            vector.ReleaseCase([item]).run(result)
        return result

    def batch(plan):
        return vector.ReleaseCase(plan).run(unittest.TestResult())

    observations = vector.observe(release)
    if vector.observe(singles) != observations:
        raise AssertionError("Sharing changed the output")
    if vector.observe(list(reversed(singles))) != observations:
        raise AssertionError("Order dependence detected")
    if vector.observe(twice) != vector.observe(once):
        raise AssertionError("Sharing changed an output field")
    if any(row["status"] == "error" for row in observations.values()):
        raise AssertionError("Unobserved result in trusted study")
    failed = {goal for goal, outcome in observations.items() if outcome["status"] == "fail"}
    expected_split = {f"{g}/{i}" for g, outcome in observations.items()
                      for i, (x, y) in enumerate(zip(json.loads(outcome["actual"]),
                                                   json.loads(outcome["expected"]), strict=True))
                      if vector.wire(x) != vector.wire(y)}
    if {k for k, v in vector.observe(once).items() if v["status"] != "pass"} != expected_split:
        raise AssertionError("Splitting changed the failed fields")

    # Resolve individual failures by test order, independently of diagnostic text.
    suite = runner.suite(root, {"contracts": {}, "cases": rows}, {})
    goals = {case: row["goal"] for case, row in zip(suite, rows, strict=True)}
    original = suite.run(unittest.TestResult())
    merged = combined()
    if (original.errors or merged.errors or original.testsRun != len(rows) or merged.testsRun != 1
            or {goals[t] for t, _ in original.failures} != failed
            or {t.params["goal"] for t, _ in merged.failures} != failed):
        raise AssertionError("Mismatch with snapshot checks")
    if len(individual().failures) != len(failed) or len(batch(release).failures) != bool(failed):
        raise AssertionError("Unexpected unittest result")

    times = time_suites({
        "snapshot": snapshot, "snapshot_subtests": combined,
        "bound_individual": individual, "bound_batch": lambda: batch(release),
        "batch_with_plan": lambda: batch(planned()),
        "split_twice": lambda: batch(twice), "split_once": lambda: batch(once),
    }, rounds, repeat)
    return {"goals": len(rows), "original_calls": len(singles), "shared_calls": len(release),
            "split_calls": len(twice), "shared_split_calls": len(once),
            "failed_goals": sorted(failed), "failed_fields": sorted(expected_split),
            "observations": observations, "timings": times, "repeat": repeat, "rounds": rounds}


if __name__ == "__main__":
    root = Path.cwd().resolve()
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(root)]
    import _snapshot_runner
    import release_vector

    print(json.dumps(run(root, json.load(sys.stdin), _snapshot_runner, release_vector), allow_nan=False))
