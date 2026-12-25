"""Alignment must preserve local errors or explicitly decline the request."""
import json
from copy import deepcopy
from random import Random

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def panel(*columns):
    return dict(family="sensor", revision="A", events=list(map(str, range(len(columns[0])))),
                leaves=[dict(name=str(j), observed=s, predicted=s) for j, s in enumerate(columns)])


def problem():
    return dict(mode="coverage", panel=panel("0011", "0101", "0011"), authority="clock")


def test_ask_even_with_cheaper_repair_and_opposite_possible_worlds():
    req = problem()
    result = glue.align(req)
    assert result["status"] == "ask" and result["panel"] is None
    # Two identical streams. The design cannot say which one was reordered.
    assert len(result["hypotheses"]) == 4
    for flip in (0, 1):
        for suspect in (0, 2):
            truth = ["0011", "0101", "0011"]
            truth[suspect] = ("0110", "1001")[flip]
            evidence = []
            for _ in range(4):
                r = glue.align(dict(req, evidence=evidence))
                if r["status"] == "resolved":
                    break
                q = r["next"]
                value = int(truth[int(q["leaf"])][int(q["event"])])
                evidence.append(dict(q, answer=value))
            assert r["panel"] == panel(*truth)
    # The intact table itself is a possible observation after a silent reorder.
    r = glue.align(dict(req, panel=panel("0011", "0101", "0110")))
    assert r["status"] == "ask" and len(r["hypotheses"]) == 4
    assert sorted(h["edits"] for h in r["hypotheses"]) == [0, 4, 4, 4]


def test_scope_source_and_contradiction():
    req = problem()
    q = glue.align(req)["next"]
    row = dict(q, answer=0)
    for other in [dict(req, authority="x"), dict(req, panel=dict(req["panel"], revision="b")),
                  dict(req, panel=panel("1100", "0101", "0011"))]:
        r = glue.align(dict(other, evidence=[row]))
        assert r["ignored"] == 1 and r["panel"] is None
    r = glue.align(dict(req, evidence=[row, dict(row, answer=1)]))
    assert r["status"] == "conflict" and r["panel"] is None
    for patch in [dict(answer=True), dict(answer="1"), dict(leaf="x"), dict(event="x")]:
        with pytest.raises(ValueError):
            glue.align(dict(req, evidence=[dict(row, **patch)]))


def test_incompatible_and_bad_inputs():
    for p in [panel("00", "00"), panel("01", "01", "01"), panel("0011", "0101", "0001")]:
        r = glue.align(dict(problem(), panel=p))
        assert r["status"] == "incompatible" and r["panel"] is None
    req = problem()
    req["panel"]["leaves"][1]["predicted"] = "0000"
    for request in [req, {}, dict(problem(), mode="guess"), dict(problem(), suspect=1),
                    dict(problem(), evidence=None), dict(problem(), authority="")]:
        with pytest.raises(ValueError):
            glue.align(request)
    with pytest.raises(ValueError):
        glue.RecursiveGlue(rotate="always")


def field(a, b):
    return {"0": list(a), "1": list(b)}


def test_composite_key_reorders_predictions_without_changing_errors():
    p = panel("1100", "1100")
    p["leaves"][1]["predicted"] = "0100"
    req = dict(mode="markers", panel=p, markers=dict(day=field("aabb", "abab"),
               slot=field("0101", "1100"), copy=field("0101", "1100")))
    before = deepcopy(req)
    r = glue.align(req)
    assert r["status"] == "resolved" and r["keys"] == {"1": [["copy", "day"]]}
    assert r["panel"]["leaves"][1] == dict(name="1", observed="0101", predicted="0001")
    assert glue.recursive(p)["errors"] == glue.recursive(r["panel"])["errors"]
    r["panel"]["events"].clear()
    assert req == before


def test_markers_disagree_even_if_readings_indistinguishable():
    req = dict(mode="markers", panel=panel("01", "00"))
    a = field("01", "01")
    for markers in [dict(a=field("00", "00")), dict(a=field("01", "02")),
                    dict(a=field("01", "00"))]:
        assert glue.align(dict(req, markers=markers))["status"] == "unmatched"
    r = glue.align(dict(req, markers=dict(a=a, b=field("ab", "ba"))))
    assert r["status"] == "ambiguous" and r["panel"] is None
    for markers in [{}, dict(a=a, b=a, c=a, d=a, e=a), dict(a=field("1", "00")),
                    dict(a={"0": ["0", "1"]}), dict(a=field("01", ["", 1]))]:
        with pytest.raises(ValueError):
            glue.align(dict(req, markers=markers))


@pytest.mark.parametrize("n,count", [(4, 8), (10, 64)])
def test_auto_exact_reuse_and_invalidation(n, count):
    rng = Random(833)
    p = panel(*["".join(rng.choices("01", k=count)) for _ in range(n)])
    auto = glue.RecursiveGlue(rotate="auto")
    direct = glue.RecursiveGlue(rotate=False, memoize=False)

    def compare():
        a, b = auto.observe(p), direct.observe(p)
        effort = a.pop("work")
        b.pop("work")
        assert a == b and effort["built"]+effort["reused"] == 2*n-1
        return effort

    first = compare()
    assert first["scans"] > 0 and (first["indexes"] > 0) == (n == 10)
    p["leaves"][0]["predicted"] = "1"*count
    assert compare()["built"] == 0
    p["leaves"][0]["observed"] = "0"*count
    assert 0 < compare()["built"] < 2*n-1
    p["events"].reverse()
    assert compare()["reused"] == 0
    p["revision"] = "B"
    assert compare()["reused"] == 0


def test_cli_and_guest(tmp_path, capsys):
    req = problem()
    f = tmp_path/"panel.json"
    f.write_text(json.dumps(req), encoding="utf-8")
    assert main(["align", str(f)]) == 0
    assert json.loads(capsys.readouterr().out) == glue.align(req)
    toolbox = SPLGuestToolbox(tmp_path, tmp_path/"out")
    assert toolbox.execute("prism_glue", dict(action="align", request=req)) == dict(
        ok=True, alignment=glue.align(req))
