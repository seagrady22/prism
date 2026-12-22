"""Controls for deriving a contract from AC and relating it to an existing API."""
import pytest

from lab.cartography.criteria import contract, forecast
from lab.cartography.infer_bindings import assignments, infer, match_tests, retrieve


def test_criteria_do_not_force_a_unique_explanation():
    cases = [({"p": 2, "q": 2}, [2]), ({"p": 4, "q": 4}, [4])]
    assert contract(cases)["keys"] == [["p"], ["q"]]
    assert forecast(cases, [{"p": 3, "q": 3}, {"p": 3, "q": 7}]) == [[3], None]
    cases.append(({"p": 2, "q": 4}, [2]))
    evidence = contract(cases)
    assert evidence["keys"] == [["p"]]
    assert evidence["witnesses"] == {"p": [1, 2]}


def test_hidden_context_requires_extra_state_under_determinism():
    cases = [({"p": 2}, [2, "a"]), ({"p": 2}, [2, "b"])]
    hidden = contract(cases)
    assert hidden["keys"] == []
    assert hidden["conflicts"] == [[0, 1]]
    assert hidden["min_states"] == 2
    projected = contract([(x, y[:1]) for x, y in cases])
    assert projected["keys"] == [[]]
    assert forecast(cases, [{"p": 2}]) == [None]


def test_absence_null_bool_and_numeric_remain_distinguishable():
    cases = [({}, [1]), ({"v": None}, [2]), ({"v": False}, [3]), ({"v": 0}, [4])]
    c = contract(cases)
    assert c["inputs"] == {"v": ["absent", "bool", "null", "number"]}
    assert c["keys"] == [["v"]]
    assert forecast(cases, [{}, {"v": None}, {"v": False}, {"v": 0}]) == [[1], [2], [3], [4]]
    assert contract([({}, [1]), ({}, [1.0])])["conflicts"] == []
    with pytest.raises(ValueError):
        contract([])
    with pytest.raises(ValueError):
        contract([({}, [None]), ({}, [None, 1])])


def test_conditional_copy_strict_boundary_and_unknown_categories():
    cases = [({"a": a, "b": b, "kind": "u"}, [a, "in"] if a <= b else [None, "out"])
             for b in (2, 5) for a in (1, b, b + 1)]
    assert forecast(cases, [{"a": 9, "b": 9, "kind": "u"}, {"a": 10, "b": 9, "kind": "u"},
                            {"a": 9, "b": 9, "kind": "v"}]) == [[9, "in"], [None, "out"], None]


def test_boolean_constant_is_never_assigned_a_value():
    schema = {"index": ["number"], "speed": ["number"]}
    slots = [("u", "*", True), ("v", "*", True), ("mode", "bool", True)]
    cases = [({"index": i, "speed": 2 * i}, "", [2 * i, "u"]) for i in (1, 2)]
    r = infer(schema, slots, cases)
    assert r["shape"]["ties"] == r["names"]["ties"] == 2
    assert r["with_outputs"]["consensus"] == {"speed": "u", "index": "v"}
    assert r["with_outputs"]["extra"] == ["mode"]
    assert r["with_outputs"]["options"][0]["constant"] == "mode"
    assert infer(schema, slots, cases[:1])["with_outputs"]["ties"] == 2
    assert infer(schema, slots[:-1], cases) is None


def test_optional_slots_ties_and_renaming():
    slots = [("a", "number|null", False), ("b", "number", True)]
    assert list(assignments([["number"]], slots)) == [(1,)]
    assert list(assignments([["null"]], slots)) == []
    assert list(assignments([["number"], ["number"]], slots)) == [(0, 1), (1, 0)]
    apis = [{"name": name, "slots": slots, "return": "str"} for name in ["say", "tell"]]
    assert retrieve(apis, [[0, [1, 0]]], "other", ["a", "b"]) == [None]
    assert retrieve(apis, [[0, [0, 1]]], "say", ["a", "b"]) == [0]
    queries = [["x", "say_something", "something", ["number"], "str"],
               ["y", "tell", "", ["number", "number"], "str"]]
    result = match_tests(apis, [0, 1], queries)
    assert result["x"]["shape"] == result["x"]["redacted"] == [None, None]
    assert result["x"]["title"] == [0, ["b"]]
    assert result["y"]["title"] == [1, None]
