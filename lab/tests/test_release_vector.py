"""Behavior and accounting for the local single-case experiment."""
import json
import unittest

import pytest

from lab.cartography import release_vector as vector
from lab.cartography.history import cases
from lab.cartography.release_layouts import indexed_map, measure, modules, payload


def row(goal, expected, **kw):
    return dict(entry="math.py::pair", goal=goal, expect=expected, **kw)


def run(rows, fn, *, share=False):
    functions = {"math.py::pair": fn}
    return vector.observe(vector.prepare(rows, functions, pure=functions if share else ()))


def test_mixed_binding_roundtrip_and_index():
    rows = cases() + [
        row("positional", 42, args=[2, 3]), row("empty", False), row("kw", [], kwargs={}),
        row("both", ["ok"], args=[None], kwargs={"y": 4, "x": [2]}, select=[0]),
    ]
    groups = json.loads(json.dumps(vector.pack(rows)))
    decoded = list(vector.unpack(groups))
    assert vector.contract_id(decoded) == vector.contract_id(rows)
    assert list(decoded[-1]["kwargs"]) == ["y", "x"]
    locations = vector.index(groups)
    for item in rows:
        assert vector.lookup(groups, locations[item["goal"]]) == item
    with pytest.raises(ValueError):
        vector.index(groups + groups)


def test_sharing_is_explicit_and_scoped_to_one_run():
    rows = [row("first", [17.5], select=[0]), row("source", ["measured"], select=[1])]
    calls = []

    def pair():
        calls.append(1)
        return 17.5, "measured"

    baseline = run(rows, pair)
    assert len(calls) == 2
    shared = vector.prepare(rows, {"math.py::pair": pair}, pure={"math.py::pair"})
    assert len(shared) == 1
    assert vector.observe(shared) == vector.observe(shared) == baseline
    assert len(calls) == 4
    assert run(rows, pair, share=True) == baseline


def test_shared_projections_preserve_conflicts_exceptions_and_following_goals():
    def pair(x):
        if x == 0:
            raise ArithmeticError
        return x, True

    rows = [
        row("zero", [], args=[0]), row("also zero", None, args=[0]),
        row("bad key", [], args=[1], select=[3]), row("bool", [1], args=[1], select=[1]),
        row("float", [1.0], args=[1], select=[0]), row("ok", [1], args=[1], select=[0]),
        row("later", [2, True], args=[2]),
    ]
    functions = {"math.py::pair": pair}
    test = vector.ReleaseCase(vector.prepare(rows, functions, pure=functions))
    result = test.run(unittest.TestResult())
    assert result.testsRun == len(result.failures) == 1
    assert "also zero" in result.failures[0][1] and "bad key" in result.failures[0][1]
    assert test.observations == run(rows, pair)
    assert [r["status"] for r in test.observations.values()] == ["error"]*3 + ["fail"]*2 + ["pass"]*2
    assert test.observations["bad key"]["error"] == "IndexError"
    partial = {k: v for k, v in test.observations.items() if k != "bool"}
    encoded = vector.compact_results(rows, partial)
    assert encoded["states"] == "EEE?F.."
    assert vector.restore_results(rows, json.loads(json.dumps(encoded))) == partial
    with pytest.raises(ValueError, match="order"):
        vector.restore_results(rows[::-1], encoded)
    for update in ({"states": "EEE?F."}, {"states": "EEE?F.@"}, {"deltas": []},
                   {"deltas": encoded["deltas"] + ["extra"]}):
        with pytest.raises(ValueError):
            vector.restore_results(rows, encoded | update)


def test_keyword_order_types_sets_and_mutable_inputs():
    def consume(**kw):
        items = kw["items"]
        items.clear()
        return [type(items).__name__, list(kw)]

    kwargs = {"items": [1], "x": 4}
    rows = [row("list", ["list", ["items", "x"]], kwargs=kwargs),
            row("set", ["set", ["items", "x"]], kwargs=kwargs, sets=["items"]),
            row("reverse", ["list", ["x", "items"]], kwargs={"x": 4, "items": [1]})]
    assert all(x["status"] == "pass" for x in run(rows, consume, share=True).values())
    assert kwargs["items"] == [1]
    types = [row(str(v), type(v).__name__, args=[v]) for v in (1, 1.0, True)]
    assert all(x["status"] == "pass" for x in run(types, lambda v: type(v).__name__, share=True).values())


def test_stateful_calls_need_separate_execution():
    rows = [row("first", 1), row("again", 2)]
    assert run(rows, iter([1, 2]).__next__)["again"]["status"] == "pass"
    assert run(rows, iter([1, 2]).__next__, share=True)["again"]["status"] == "fail"
    with pytest.raises(ValueError, match="distinct"):
        run(rows + rows, lambda: 0)
    with pytest.raises(ValueError, match="Empty"):
        run([], lambda: 0)


def test_visible_index_and_lossless_sizes():
    rows = cases()
    table = dict(modules(rows))["table"]
    compile(table, "test_release.py", "exec")
    _, skeleton = measure(table, rows)
    view = indexed_map(skeleton, vector.pack(rows))
    assert all(json.dumps(r["goal"]) in view for r in rows)
    totals = payload(rows)
    assert totals["array"]["bytes"] > totals["table"]["bytes"]
