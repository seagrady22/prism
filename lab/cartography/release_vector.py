"""Private experiment. Keep every goal and observable inside one release-level test.

Accept trusted, pre-bound callables. No imports based on the supplied case data.
Only explicitly named pure entry points may share an invocation within one run.
"""
from __future__ import annotations

import hashlib
import json
import unittest


def wire(value):
    """Match snapshot comparison, preserving the distinction between 1, 1.0 and true."""
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def pack(rows):
    """Factor adjacent identical bindings into a header plus a table of row values."""
    groups = []
    for row in rows:
        kw = row.get("kwargs", {})
        fixed = {k: v for k, v in row.items() if k not in ("goal", "kwargs", "args", "expect")}
        header = [fixed, list(kw) if "kwargs" in row else None, "args" in row]
        if not groups or wire(groups[-1][0]) != wire(header):
            groups.append([header, []])
        values = [row["goal"], row["expect"]]
        if "args" in row:
            values.append(row["args"])
        groups[-1][1].append(values + list(kw.values()))
    return groups


def unpack(groups):
    for (fixed, keys, positional), values in groups:
        for goal, expected, *args in values:
            row = dict(fixed, goal=goal, expect=expected)
            if positional:
                row["args"] = args.pop(0)
            if keys is not None:
                row["kwargs"] = dict(zip(keys, args, strict=True))
            elif args:
                raise ValueError("Unexpected arguments in release table")
            yield row


def index(groups):
    """Keep goals addressable even when Prism only shows the test signature."""
    locations = {}
    for group, (_, rows) in enumerate(groups):
        for offset, row in enumerate(rows):
            if row[0] in locations:
                raise ValueError("Repeated goal")
            locations[row[0]] = group, offset
    return locations


def lookup(groups, location):
    group, offset = location
    header, values = groups[group]
    return next(unpack([(header, [values[offset]])]))


def contract_id(rows):
    # Preserve argument order in the contract, even for functions that inspect kwargs.
    ordered = [dict(sorted(row.items())) for row in rows]
    return hashlib.sha256(json.dumps(ordered, allow_nan=False, separators=(",", ":")).encode()).hexdigest()


def compact_results(rows, observations):
    """A pass means exact JSON equality. Store only deviations and an explicit status per goal."""
    states, deltas = [], []
    goals = {row["goal"] for row in rows}
    if not rows or len(goals) != len(rows) or not observations.keys() <= goals:
        raise ValueError("Missing, duplicate or unknown goal")
    for row in rows:
        result = observations.get(row["goal"])
        if result is None:
            states.append("?")
            continue
        if result["expected"] != wire(row["expect"]):
            raise ValueError("Unexpected contract")
        if result["status"] == "error":
            states.append("E")
            deltas.append(result["error"])
        else:
            match = result["actual"] == result["expected"]
            if result["status"] != ("pass" if match else "fail"):
                raise ValueError("Status disagrees with observation")
            states.append("." if match else "F")
            if not match:
                deltas.append(result["actual"])
    return {"contract": contract_id(rows), "states": "".join(states), "deltas": deltas}


def restore_results(rows, record):
    """Reconstitute even the successful values without storing them a second time."""
    if record["contract"] != contract_id(rows):
        raise ValueError("Different release contract or goal order")
    values, results = iter(record["deltas"]), {}
    for row, state in zip(rows, record["states"], strict=True):
        if state == "?":
            continue
        expected = wire(row["expect"])
        if state == ".":
            result = {"status": "pass", "actual": expected}
        elif state in ("F", "E"):
            value = next(values, None)
            if not isinstance(value, str) or (state == "F" and value == expected):
                raise ValueError("Missing or inconsistent deviation")
            result = ({"status": "fail", "actual": value} if state == "F"
                      else {"status": "error", "error": value})
        else:
            raise ValueError("Unknown status")
        results[row["goal"]] = dict(result, expected=expected)
    if list(values):
        raise ValueError("Extra deviations")
    return results


def prepare(rows, targets, *, pure=()):
    """Freeze call arguments and output projections. A plan holds no execution results."""
    pure = set(pure)
    plan, seen, goals = [], {}, set()
    for row in rows:
        entry, goal = row["entry"], row["goal"]
        if not isinstance(goal, str) or not goal or goal in goals:
            raise ValueError("Expected distinct named goals")
        goals.add(goal)
        # Keyword iteration order can itself be observable. Preserve it in the key.
        arguments = json.dumps([row.get("args", []), row.get("kwargs", {}), row.get("sets", [])],
                               allow_nan=False, separators=(",", ":"))
        key = (entry, arguments)
        if entry not in pure or key not in seen:
            group = (targets[entry], arguments, [])
            plan.append(group)
            if entry in pure:
                seen[key] = group
        else:
            group = seen[key]
        select = tuple(row["select"]) if "select" in row else None
        group[2].append((goal, select, wire(row["expect"])))
    if not plan:
        raise ValueError("Empty release")
    return plan


def observe(plan):
    """Materialize all observations, including errors. A failure cannot hide the next goal."""
    results = {}
    for target, arguments, projections in plan:
        try:
            args, kwargs, sets = json.loads(arguments)
            for key in sets:
                kwargs[key] = set(kwargs[key])
            output = target(*args, **kwargs)
        except Exception as exc:
            for goal, _, expected in projections:
                results[goal] = {"status": "error", "expected": expected, "error": type(exc).__name__}
            continue
        for goal, select, expected in projections:
            try:
                value = output if select is None else [output[key] for key in select]
                actual = wire(value)
            except Exception as exc:
                results[goal] = {"status": "error", "expected": expected, "error": type(exc).__name__}
            else:
                results[goal] = {"status": "pass" if actual == expected else "fail",
                                 "expected": expected, "actual": actual}
    return results


class ReleaseCase(unittest.TestCase):
    """One collected test with a full result vector and individually addressable failures."""

    def __init__(self, plan):
        super().__init__()
        self.plan = plan

    def runTest(self):
        self.observations = observe(self.plan)
        bad = {k: v for k, v in self.observations.items() if v["status"] != "pass"}
        if bad:
            self.fail("\n".join(f"{goal} {wire(detail)}" for goal, detail in bad.items()))
