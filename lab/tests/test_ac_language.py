"""Regression tests for finite AC syntax and cumulative inference."""
from fractions import Fraction
import hashlib
from itertools import product
import json

import pytest

import prism.ac
from lab.cartography import ac, ac_releases as releases, ac_science as science, behavior
from lab.cartography.ac_continue import continue_from


def test_domain_and_rules_preserve_exact_quantities():
    doc = """domain sample
law first
    for x in [1, 2, 3, 4]
    where x > 1
    expect y = x / 3
law also_observe
    given x = 2
    expect fraction = "1"
"""
    name, laws = ac.parse(doc)
    _, cases = ac.combine(laws)
    assert name == "sample" and len(cases) == 3
    assert cases[0][1] == {"y": Fraction(2, 3), "fraction": "1"}
    versions = releases.series(doc)["versions"]
    assert versions[0]["scores"][1] == [0, 1]
    result = releases.decode(json.dumps(versions, default=releases.serial))
    assert result == versions
    assert releases.evaluate(result[1]["program"], {"x": 11})["y"] == Fraction(11, 3)


@pytest.mark.parametrize("bad", [
    "expect x = open('wrong')", "expect y = (1).__class__", "expect z = [1][0]",
    "expect answer = 1 / 0", "expect missing = input", "for x in []\nexpect x = x",
    "given x = true\nwhere x == 1\nexpect v = 1", "expect a = 1.5",
    "where 1\nexpect v = 1", "given x = 1\ngiven x = 2\nexpect y = x",
    "where false\nexpect v = 1", "expect y = false * 8",
    "for x in [1]\nexpect v = __import__('sys')",
])
def test_bad_or_executable_expressions_fail(bad):
    with pytest.raises(ValueError, match=r"trial\.test"):
        ac.parse(f"domain trial\nlaw test\n{bad}")


def test_defaults_extend_older_cases_and_conflicts_have_witnesses():
    text = """domain trial
law old
    given a = 1
    expect output = "no"
law new
    given b = false
    default b = false
    given a = 1
    expect output = "yes"
"""
    with pytest.raises(ValueError, match="old and new disagree"):
        releases.series(text)
    ok = text.replace("given b = false", "given b = true")
    model = releases.series(ok)["versions"][-1]["program"]
    assert releases.evaluate(model, {"a": 1}) == {"output": "no"}
    assert releases.evaluate(model, {"a": 1, "b": True}) == {"output": "yes"}


def test_decision_emits_null_and_class_separately():
    result = releases.series((science.LAWS / "reading.ac").read_text())
    a, b, c = result["versions"]
    assert a["program"]["inputs"] == b["program"]["inputs"] == ["reading"]
    assert c["program"]["inputs"] == ["cap", "reading"]
    assert releases.evaluate(c["program"], {"reading": 31, "cap": 30}) == {
        "amount": None, "basis": "outlier"}
    assert releases.evaluate(c["program"], {"reading": 30, "cap": 30}) == {
        "amount": 30, "basis": "measured"}


def test_actual_rule_changes_and_redundant_laws(tmp_path):
    scores = science.run(tmp_path)
    assert sum(v[-1]["total"] for v in scores.values()) == 268
    assert all(v[-1]["total"] == v[-1]["hits"] for v in scores.values())
    tables = (tmp_path / "science-observations.json").read_bytes()
    freeze = json.loads((tmp_path / "science-freeze.json").read_text())
    assert freeze["observations"] == hashlib.sha256(tables).hexdigest()
    assert set(releases.decode(tables)) == set(scores)
    compiled = releases.decode((tmp_path / "science-programs.json").read_text())
    motion = compiled["motion"]["versions"]
    assert "time" not in motion[1]["program"]["inputs"]
    assert "time" in motion[2]["program"]["inputs"]
    assert motion[4]["changes"] == ["confirmed"]
    assert motion[5]["changes"] == ["output +final_velocity"]
    assert compiled["pitch"]["versions"][1]["rules"]["pitch_class"] == "step % 12"
    for record in compiled.values():
        for version in record["versions"]:
            assert all(a == b for a, b in version["scores"][:version["index"]])


@pytest.mark.parametrize("source", sorted(science.LAWS.glob("*.ac")), ids=lambda p: p.stem)
def test_current_contract_is_independent_of_release_and_example_order(source):
    _, laws = ac.parse(source.read_text(encoding="utf8"))
    shuffled = [ac.Law(l.name, l.defaults, l.cases[::-1], l.line) for l in laws[::-1]]
    assert prism.ac.observations(laws) == prism.ac.observations(shuffled)
    model = prism.ac.compile_release(laws)
    assert model == prism.ac.compile_release(shuffled)
    _, cases = ac.combine(laws)
    assert prism.ac.score(model, cases) == [len(cases), len(cases)]


def test_unknown_is_separate_from_null_and_collisions_are_not_overwritten():
    single = behavior.synthesize([({"a": 1}, None)])
    assert behavior.execute(single, {"a": 1}) == {"result": None}
    assert "unknown" in behavior.execute(single, {"a": 2})
    assert not behavior.same([1], [True])
    assert behavior.same([1], [1.0])
    rows = [({"a": False}, "A"), ({"a": False}, "B"), ({"a": True}, "C")]
    model = behavior.synthesize(rows)
    assert behavior.execute(model, {"a": True}) == {"result": "C"}
    assert "unknown" in behavior.execute(model, {"a": False})


def test_anonymous_records_can_infer_numeric_cast_and_bind_outputs():
    data = [({"x": str(i), "unused": False}, [i, "number"]) for i in (1, 2, 3)]
    learned = behavior.synthesize(data)
    assert learned["fields"] == ["x"]
    assert behavior.execute(learned, {"x": "17.5"}) == {"result": [17.5, "number"]}
    assert "unknown" in behavior.execute(learned, {})


def test_new_observation_can_force_a_field_without_changing_an_amount():
    text = """domain weight
law initial
    for x in [10, 15/2, 13]
    given mode = false
    expect value = x
    expect source = "local"
law equal_value
    for mode in [false, true]
    given x = 10
    expect value = 10
law different_source
    for mode in [false, true]
    given x = 10
    expect source = "remote" if mode else "local"
"""
    a, b, c = continue_from(text, 1)["versions"]
    assert a["program"] == b["program"]
    assert c["decisions"]["value"] == {"status": "preserved"}
    assert c["decisions"]["source"]["input"]["mode"] is True
    assert c["program"]["bindings"] == {"source": ["mode"], "value": ["x"]}
    assert releases.evaluate(c["program"], {"mode": True, "x": 10})["source"] == "remote"
    with pytest.raises(ValueError):
        ac.parse(text.replace('if mode else "local"', "if true else unsafe()"))


def test_riemann_logic_and_evidence_are_independent():
    def program(file):
        source = (science.LAWS / file).read_text()
        return releases.series(source)["versions"][-1]["program"]

    logic = program("riemann.ac")
    for zero, trivial, one, line in product((True, False), repeat=4):
        row = dict(zero=zero, trivial=trivial, at_one=one, on_line=line)
        assert releases.evaluate(logic, row)["refuter"] is (zero and not (trivial or one or line))
    policy = program("riemann_proof.ac")
    keys = ("pinned", "target", "kernel", "axioms", "independent")
    for values in product(("pass", "fail", "missing"), repeat=5):
        verdict = releases.evaluate(policy, dict(zip(keys, values)))["verdict"]
        assert verdict == ("reject" if "fail" in values else
                           "unverified" if "missing" in values else "accept")
