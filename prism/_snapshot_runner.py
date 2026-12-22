"""Portable unittest runner copied into each Prism snapshot. Standard library only."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import inspect
import json
import os
from pathlib import Path
import runpy
import sys
import threading
import time
import unittest

HERE = Path(__file__).resolve().parent


def declarations(tree, prefix=""):
    """Match declarations by qualified name and occurrence, independent of line edits."""
    counts = {}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        name = prefix + node.name
        counts[name] = counts.get(name, 0) + 1
        if counts[name] > 1:
            name += f"#{counts[name]}"
        if isinstance(node, ast.ClassDef):
            yield from declarations(node, name + ".")
            continue
        line = min([node.lineno] + [d.lineno for d in node.decorator_list])
        signature = "".join(f"@{ast.unparse(d)} " for d in node.decorator_list)
        if isinstance(node, ast.AsyncFunctionDef):
            signature += "async "
        signature += f"def {node.name}({ast.unparse(node.args)})"
        if node.returns:
            signature += " -> " + ast.unparse(node.returns)
        yield name, line, signature


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as target:
        json.dump(data, target, ensure_ascii=False, indent=2, allow_nan=False)
        target.write("\n")


def locate(root, rel):
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing source in target tree: {rel}")
    return path


def current(root, files, digests=None):
    signatures, locations = {}, {}
    for rel in files:
        path = locate(root, rel)
        source = path.read_text(encoding="utf-8-sig")
        if digests is not None:
            digests[rel] = hashlib.sha256(source.encode()).hexdigest()
        tree = ast.parse(source, filename=rel)
        for name, first, signature in declarations(tree):
            key = f"{rel}::{name}"
            signatures[key] = signature
            locations[(str(path), first)] = key
    return signatures, locations


def json_value(value):
    """Record only plain JSON data. Never call application serializers or repr()."""
    if value is None or type(value) in (bool, str, int, float):
        return value
    if type(value) is list:
        return [json_value(v) for v in value]
    if type(value) is dict and all(type(k) is str for k in value):
        return {k: json_value(v) for k, v in value.items()}
    raise TypeError("Not plain JSON")


def call_id(entry, args, kwargs):
    return json.dumps([entry, args, kwargs], sort_keys=True, allow_nan=False)


class Timeline:
    """Timed entry goals only. Never serialize arguments, return data or thread names."""

    def __init__(self, entries):
        self.entries = entries
        self.calls = []
        self.local = threading.local()
        self.lanes = 0
        self.lock = threading.Lock()
        self.origin = time.perf_counter_ns()
        self.overflow = False

    def enter(self, frame, key):
        if key not in self.entries:
            return
        with self.lock:
            if len(self.calls) >= 25000:
                self.overflow = True
                return
            if not hasattr(self.local, "stack"):
                self.local.lane = self.lanes
                self.local.stack = []
                self.lanes += 1
            stack = self.local.stack
            parent = stack[-1][1] if stack else None
            stack.append((id(frame), len(self.calls)))
            self.calls.append(dict(entry=key, lane=self.local.lane, parent=parent,
                                   start=(time.perf_counter_ns() - self.origin) // 1000, end=None))

    def leave(self, frame):
        stack = getattr(self.local, "stack", None)
        if stack and stack[-1][0] == id(frame):
            self.calls[stack.pop()[1]]["end"] = (time.perf_counter_ns() - self.origin) // 1000

    def export(self, snapshot, goals, digests):
        if self.overflow:
            raise ValueError("Trace exceeds 25,000 calls. Use a shorter scenario.")
        if any(c["end"] is None for c in self.calls):
            raise ValueError("Unfinished trace. Join all worker threads in the scenario.")
        paths = sorted({key.split("::", 1)[0] for key in self.entries})
        return dict(schema="prism-cell/1", source_sha256=snapshot["source_sha256"],
                    observed_files={path: digests[path] for path in paths},
                    goals={key: goals[key] for key in self.entries}, calls=self.calls)


class Observer:
    """Observe entries without requiring application-written success flags."""

    def __init__(self, locations, capture=(), timeline=None):
        self.locations = locations
        self.capture = set(capture)
        self.hits = set()
        self.pending = {}
        self.samples = {}
        self.conflicts = set()
        self.paths = {}
        self.timeline = timeline
        self.sample_lock = threading.Lock()
        self.closed = False

    def __call__(self, frame, event, result):
        if self.closed:
            return
        if event == "return" and self.timeline:
            self.timeline.leave(frame)
        if event == "return" and id(frame) in self.pending:
            key, args, kwargs = self.pending.pop(id(frame))
            # A profile return with None also occurs on exceptional exit.
            if result is not None:
                try:
                    output = json_value(list(result) if type(result) is tuple else result)
                    json.dumps(output, allow_nan=False)
                except (TypeError, ValueError, RecursionError):
                    return
                inputs = call_id(key, args, kwargs)
                with self.sample_lock:
                    previous = self.samples.get(inputs)
                    if previous is None:
                        self.samples[inputs] = dict(entry=key, args=args, kwargs=kwargs, expect=output,
                                                     origin="recorded")
                    elif json.dumps(previous["expect"], sort_keys=True) != json.dumps(output, sort_keys=True):
                        self.conflicts.add(key)
            return
        if event != "call":
            return
        code = frame.f_code
        filename = code.co_filename
        if filename not in self.paths:
            self.paths[filename] = os.path.realpath(filename)
        key = self.locations.get((self.paths[filename], code.co_firstlineno))
        if key is None or key.split("::", 1)[1].rsplit(".", 1)[-1].split("#")[0] != code.co_name:
            return
        self.hits.add(key)
        if self.timeline:
            self.timeline.enter(frame, key)
        if key not in self.capture:
            return
        unsupported = (inspect.CO_VARARGS | inspect.CO_VARKEYWORDS | inspect.CO_GENERATOR |
                       inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR)
        if code.co_flags & unsupported:
            return
        n = code.co_argcount
        try:
            args = [json_value(frame.f_locals[k]) for k in code.co_varnames[:n]]
            kwargs = {k: json_value(frame.f_locals[k])
                      for k in code.co_varnames[n:n + code.co_kwonlyargcount]}
            json.dumps([args, kwargs], allow_nan=False)
        except (KeyError, TypeError, ValueError, RecursionError):
            return
        self.pending[id(frame)] = key, args, kwargs


def exercise(path, observer):
    previous = sys.getprofile()
    previous_workers = threading.getprofile()
    argv = sys.argv
    sys.argv = [str(path)]
    try:
        threading.setprofile(observer)
        sys.setprofile(observer)
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exc:
        if exc.code not in (None, 0):
            raise RuntimeError(f"Workload exited with {exc.code}") from exc
    finally:
        sys.setprofile(previous)
        threading.setprofile(previous_workers)
        observer.closed = True
        sys.argv = argv


def check_case(root, row):
    rel, name = row["entry"].split("::", 1)
    module = Path(rel).with_suffix("").parts
    if module[-1] == "__init__":
        module = module[:-1]
    obj = importlib.import_module(".".join(module))
    if Path(obj.__file__).resolve() != locate(root, rel):
        raise ImportError(f"Loaded {obj.__file__} instead of {rel}")
    fn = getattr(obj, name)
    kwargs = row.get("kwargs", {}).copy()
    for key in row.get("sets", []):
        kwargs[key] = set(kwargs[key])
    result = fn(*row.get("args", []), **kwargs)
    if "select" in row:
        result = [result[i] for i in row["select"]]
    # A JSON array can describe a tuple result. Keep booleans distinct from numbers.
    actual = json.dumps(result, sort_keys=True, allow_nan=False)
    expected = json.dumps(row["expect"], sort_keys=True, allow_nan=False)
    unittest.TestCase().assertEqual(actual, expected, row["goal"])


def suite(root, snapshot, signatures):
    tests = unittest.TestSuite()
    check = unittest.TestCase()
    for key, expected in snapshot["contracts"].items():
        def contract(key=key, expected=expected):
            check.assertEqual(signatures.get(key), expected, key)
        tests.addTest(unittest.FunctionTestCase(contract, description=key))
    for row in snapshot["cases"]:
        def behavior(row=row):
            check_case(root, row)
        tests.addTest(unittest.FunctionTestCase(behavior, description=row["goal"]))
    return tests


def load_tests(loader, tests, pattern):
    root = Path.cwd().resolve()
    snapshot = read_json(HERE / "snapshot.json")
    signatures, _ = current(root, snapshot["files"])
    return suite(root, snapshot, signatures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Target code root")
    parser.add_argument("--exercise", type=Path, help="Run a trusted Python scenario to observe metests")
    parser.add_argument("--results", type=Path, help="New file for observed metest records")
    parser.add_argument("--trace", type=Path, help="Write timed entry metests for Prism Viz Cell")
    parser.add_argument("--require-goals", action="store_true", help="Fail for any unreached goal")
    parser.add_argument("--record", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--capture", action="append", default=[], help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve()
    snapshot = read_json(HERE / "snapshot.json")
    goals = read_json(HERE / "metests.json")
    digests = {} if args.trace else None
    signatures, locations = current(root, snapshot["files"], digests)
    sys.path.insert(0, str(root))
    recorded = {row["goal"]: row for row in snapshot["cases"] if row["origin"] == "recorded"}
    timeline = None
    if args.trace:
        if not args.exercise:
            parser.error("--trace requires --exercise")
        args.trace = args.trace.resolve()
        timeline = Timeline([key for key in goals if key in snapshot["contracts"]])
    observer = Observer(locations, set(args.capture) | {r["entry"] for r in recorded.values()}, timeline)
    if args.results:
        args.results = args.results.resolve()
    if args.exercise:
        args.exercise = args.exercise.resolve()
    os.chdir(root)
    if args.exercise:
        exercise(args.exercise, observer)
    if args.record:
        if observer.conflicts:
            parser.error(f"Same inputs returned different results for {sorted(observer.conflicts)}")
        cases = [observer.samples[k] for k in sorted(observer.samples)]
        for number, case in enumerate(cases, 1):
            case["goal"] = f"recorded:{case['entry']}:{number}"
        missing = set(args.capture) - {case["entry"] for case in cases}
        if missing:
            parser.error(f"No replayable sample for {sorted(missing)}")
        hits = sorted(observer.hits.intersection(goals))
        if not hits:
            parser.error("Scenario reached no snapshot goals")
        write_json(args.record, {"hits": hits, "cases": cases})
        return 0
    tests = suite(root, snapshot, signatures)
    previous = sys.getprofile()
    # A captured unit case invoking itself is not an independent integration run.
    trace_cases = not args.exercise and snapshot["cases"] and not snapshot.get("recorded")
    if trace_cases:
        sys.setprofile(observer)
    try:
        result = unittest.TextTestRunner().run(tests)
    finally:
        sys.setprofile(previous)
    observed = bool(args.exercise or trace_cases)
    hits = 0
    for key, record in goals.items():
        goal = record["metest"]
        if key in recorded:
            case = recorded[key]
            sample = observer.samples.get(call_id(case["entry"], case["args"], case["kwargs"]))
            if sample:
                goal["actual"] = json.dumps(sample["expect"], sort_keys=True)
            if case["entry"] in observer.conflicts:
                goal["actual"] = "<inconsistent observations>"
        else:
            goal["actual"] = ("1" if key in observer.hits else "0") if observed else ""
        hits += goal["actual"] == goal["expect"]
    if args.results:
        write_json(args.results, goals)
    if timeline:
        write_json(args.trace, timeline.export(snapshot, goals, digests))
    print(f"Metest: {hits}/{len(goals)} goals met" if observed
          else f"Metest: {len(goals)} goals unobserved (supply --exercise)")
    if args.require_goals and (not observed or hits != len(goals)):
        for key, item in goals.items():
            if item["metest"]["actual"] != item["metest"]["expect"]:
                print(f"Unmet goal: {key}", file=sys.stderr)
        return 1
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
