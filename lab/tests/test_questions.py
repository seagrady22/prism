"""Tests for blinded AC questions and local answer replay."""
from fractions import Fraction as F

import pytest

from prism import ac
from lab.cartography.questions import ask, experiment


def test_same_evidence_opposite_answers_and_unknown():
    rows = [dict(inputs={"x0": F(a), "x1": F(b)}, expected={"y0": F(a*b)})
            for a, b in [(0, 1), (1, 0), (1, 1)]]
    plan = ask.plan(rows, probe_model=True)
    assert plan == ask.plan(rows[::-1], probe_model=True)
    assert plan["questions"][0]["inputs"] == {"x0": 0, "x1": 0}
    assert plan["questions"][0]["linked"] == {"y0": 0}
    for answer in ("observed", "excluded", "unspecified"):
        result = ask.interview(plan, lambda _: answer, 1)
        assert result["refuted"] == (answer == "observed")
        assert bool(result["remaining"]) == (answer != "observed")
    with pytest.raises(ValueError):
        ask.interview(plan, lambda _: "absent", 1)
    with pytest.raises(ValueError):
        ask.interview(plan, lambda _: "observed", 0)


def test_budget_stops_after_the_first_witness_and_preserves_others():
    points = [{"x0": i} for i in range(3)]
    plan = {"questions": [dict(inputs=x) for x in points]}
    def oracle(x):
        assert x != points[2]
        return "excluded" if x == points[0] else "observed"
    first = ask.interview(plan, oracle, 1)
    assert not first["refuted"] and first["remaining"] == points
    again = ask.interview(plan, oracle, 3)
    assert len(again["log"]) == 2
    assert again["refuted"] and again["remaining"] == points[::2]


def test_boolean_cut_must_be_unanimous():
    rows = [dict(expected={"y0": F(i), "y1": i > 3}) for i in (1, 2, 5, 6)]
    tests = ask.links(rows, {"y0": "x1"})
    assert ask.complete({}, tests) == {}
    assert "y1" not in ask.complete({"y0": F(3)}, tests)
    assert ask.complete({"y0": F(7)}, tests)["y1"] is True
    assert ask.complete({"y0": F(1)}, tests)["y1"] is False


def test_full_benchmark(tmp_path):
    result = experiment.run(tmp_path)
    assert result["counts"] == {"control": 768, "original": 7, "mixed": 394}
    controls, original, mixed, unspecified = (result["summary"][k]["total"]
        for k in ("control", "original", "mixed", "mixed_unknown"))
    assert controls["trials"] == controls["refuted"] == controls["twins"] == 36
    assert controls["flags"] == controls["exact"] == 28
    assert controls["linked_flags"] == controls["linked_exact"] == 36
    assert original["refuted_by_two"] == original["lost_if_flagged"] == original["lost_if_linked"] == 0
    assert original["excluded"] == original["retained"] == 110
    assert original["unknown"] == 1 and original["lost_if_computable"] == 107
    assert mixed["trials"] == mixed["refuted_by_two"] == 370
    assert mixed["refuted"] == 350 and mixed["nearest"] == 70
    assert mixed["excluded"] == mixed["retained"]
    assert mixed["lookups"] == 390
    assert unspecified["unknown"] == unspecified["trials"] == 24
    assert len(list((tmp_path/"twins").glob("*.ac"))) == 36
    assert sum(len(ac.parse(f.read_text(encoding="utf8"))[1])
               for f in (tmp_path/"witnesses").glob("*.ac")) == 36
    for row in result["decisions"]:
        assert row["refuted_by_two"] == (row["rank"] in (1, 2))
        assert row["refuted"] == (row["rank"] == 1)
        assert row["retained"] == row["excluded"]
    experiment.verify(tmp_path)
    (tmp_path/"questions.json").write_text("[]", encoding="utf8")
    with pytest.raises(ValueError, match="changed after freeze"):
        experiment.verify(tmp_path)
