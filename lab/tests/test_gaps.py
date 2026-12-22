"""Anonymous guard search, independent checks and frozen local artifacts."""
from fractions import Fraction as F
from itertools import product
import json

import pytest

from prism import ac
from lab.cartography.gaps import audit, experiment, search


def test_threshold_is_derived_from_the_data_even_away_from_zero():
    # Irregular levels, a missing corner, and no zero values.
    axes = {"x0": list(map(F, [3, 5, 8])), "x1": list(map(F, [5, 7, 10]))}
    grid = search.grid(axes)
    guards, _ = search.masks(axes, grid, {search.key(x) for x in grid[1:]})
    assert guards[0] == "x0 + x1 > 8"
    assert "x0 + x1 != 8" in guards
    assert "x0 + x1 >= 10" in guards
    assert search.masks(axes, grid, {search.key(x) for x in grid})[0] == []


def test_anonymous_blind_recovery_and_ambiguity():
    rows = [dict(inputs={"x0": a, "x1": b}, expected={"y0": a/(a+b)})
            for a, b in product(map(F, range(5)), repeat=2) if a+b]
    assert search.discover(rows) == search.discover(rows[::-1])
    result, = search.discover(rows)
    assert result["guards"] == ["x0 + x1 > 0", "x0 + x1 != 0", "x0 + x1 >= 1"]
    assert result["arithmetic_guards"] == ["x0 + x1 != 0"]
    assert result["trimmed"]["arithmetic_guards"] == result["guards"]
    assert all(min(vs) > 0 for vs in result["trimmed"]["axes"].values())
    assert result["trimmed"]["outside"] == result["undefined"]
    assert {tuple(q["votes"]) for q in result["challenges"]} == {
        (True, True, False), (False, True, False)}
    for predicate in result["guards"]:
        keys = {"x0": "x0", "x1": "x1"}
        check = audit.compare_guards(result, keys, {}, predicate)
        assert check["consistent"] == [predicate]


def test_filtered_unknown_false_and_null_are_distinct():
    source = """domain trial
law shown
    for a in [1, 2]
    for b in [2, 3]
    where a < b
    expect result = null
    expect active = false
"""
    rows, _, _ = experiment.anonymize(ac.parse(source)[1])
    assert len(rows) == 3
    t, = search.discover(rows)
    assert t["guards"][0] == "x0 < x1"
    assert len(t["holes"]) == 1
    assert t["formulas"] == {"y0": "false", "y1": "null"}
    assert len(audit.opportunities(source)) == 4
    assert audit.common_guard(source) == "a < b"
    assert audit.common_guard(source+"law other\n    given a = 3\n    expect result = null") is None


def test_fit_and_probes_do_not_see_field_names_or_formulas():
    a = """domain demo
law a
    for first in [0, 1, 2]
    for second in [0, 1, 2]
    where first + second > 0
    expect amount = first / (first + second)
"""
    b = a.replace("first", "left").replace("second", "right").replace("> 0", "!= 0")
    b = b.replace("domain demo", "domain other").replace("amount", "out")
    inputs = [experiment.anonymize(ac.parse(source)[1])[0] for source in (a, b)]
    assert inputs[0] == inputs[1]
    assert search.discover(inputs[0]) == search.discover(inputs[1])


def test_layout_isolation_and_exact_rational_steps():
    axes = {"x0": [F(2, 3), F(4, 3)], "x1": [F(1), F(2)], "x2": ["l", "r"]}
    padded = search.pad(axes)
    assert padded["x0"] == [F(1, 3), F(2, 3), F(4, 3), F(5, 3)]
    assert padded["x2"] == axes["x2"]
    assert search.pad({"x": [F(5)]}) == {"x": [F(5)]}
    with pytest.raises(ValueError, match="too large"):
        search.grid({"x": range(200), "y": range(200)})
    rows = [dict(inputs={name: F(i)}, expected={"y": F(i)}) for i, name in enumerate(["a","b"])]
    assert len(search.layouts(rows)) == 2


def test_all_studies_end_to_end(tmp_path):
    result = experiment.run(tmp_path)
    cases = {r["study"]: r for r in result["cases"]}
    totals = result["totals"]
    assert (totals["studies"], totals["layouts"], totals["observed"]) == (22, 23, 1293)
    assert (totals["gaps"], totals["filtered"], totals["explained"]) == (674, 110, 111)
    assert (totals["new_rows"], totals["partial_rows"], totals["fields"]) == (563, 74, 1243)
    assert totals["failed"] == 0
    assert totals["guarded"] == 7 and totals["replayed"] == 394
    assert totals["undefined"] == totals["rediscovered"] == 4
    assert totals["held_out"] == 768 and totals["spurious"] == 36
    for name in ("optics", "occupancy"):
        comparison = cases[name]["comparison"]
        assert comparison["consistent"] == comparison["candidates"][:1]
    assert cases["draw"]["filtered"] == 1 and cases["blend"]["filtered"] == 0
    assert cases["draw"]["comparison"]["common_reference"] is None
    assert cases["flux"]["arithmetic"][0] == "distance > 0"
    assert cases["centroid"]["arithmetic"][0] == "left + right > 0"
    assert len(list((tmp_path/"proposed").glob("*.ac"))) == 7
    assert len(list((tmp_path/"completions").glob("*.ac"))) == 4
    assert result["compression"]["bytes"] <= result["compression"]["raw"]
    html = (tmp_path/"MAP.html").read_text(encoding="utf8")
    panels = json.loads(html.split("const panels=", 1)[1].split(";\n", 1)[0])
    assert len(panels) == 7
    optics = next(p for p in panels if p["study"] == "optics")
    for g in optics["grids"]:
        assert g["states"][g["b"].index("0")][g["a"].index("0")] == "undefined"
    assert optics["grids"][-1]["states"][0][0] == "unseen"  # A negative nonzero total.
    assert optics["reduced"] == optics["candidates"]
    assert optics["arithmetic"] == ["reflected + transmitted != 0"]
    experiment.verify_freeze(tmp_path)
    (tmp_path/"candidates.json").write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="changed after freeze"):
        experiment.verify_freeze(tmp_path)
