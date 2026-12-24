"""Finite question, measurement, provenance, CLI and SPL checks."""
import json
from itertools import product

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox

META = dict(family="receiver", revision="release-1", authority="lab")
HISTORY = """domain messages
law previous
    for a in [false,true]
    for b in [false,true]
    where a == b
    expect accept = a
"""


def test_discover_reopen_and_scope():
    req = glue.discover(HISTORY, **META)
    assert {q["id"] for q in req["questions"]} == {"q1","q2","q3","q4"}
    a = glue.plan(req)
    assert a["survivors"] == ["a","a and b","a or b","b"]
    assert a["fixed"] == ["q2", "q3"] and a["worst_case"] == 2
    assert "proposed" in a["next"]["prompt"]
    evidence = dict(id="q2", source="lab", scope=a["scope"], answer=True)
    b = glue.plan(dict(req, evidence=[evidence, evidence]))
    assert b["survivors"] == ["a or b","b"] and b["observed"] == ["q2"]
    assert b["next"]["id"] == "q3" and b["worst_case"] == 1
    c = glue.plan(dict(req, evidence=[evidence, dict(evidence, id="q3", answer=False)]))
    assert c["status"] == "agree_on_table" and c["next"] is None
    assert c["survivors"] == ["b"] and not c["fixed"]
    for change in [dict(revision="other"), dict(family="other"), dict(authority="other"),
                   dict(questions=[dict(req["questions"][0], prompt="other"), *req["questions"][1:]])]:
        other = glue.plan(dict(req, evidence=[evidence], **change))
        assert other["ignored"] == 1 and other["survivors"] == a["survivors"]
    suggestion = glue.plan(dict(req, suggestions=["q3"], evidence=[dict(evidence, source="peer")]))
    assert suggestion["next"]["id"] == "q3" and suggestion["scope"] == a["scope"]
    assert suggestion["ignored"] == 1 and suggestion["survivors"] == a["survivors"]
    assert glue.plan(dict(req, questions=req["questions"][::-1])) == a
    with pytest.raises(ValueError, match="contradictory"):
        glue.plan(dict(req, evidence=[evidence, dict(evidence, answer=False)]))
    with pytest.raises(ValueError, match="no compatible"):
        glue.plan(dict(req, evidence=[dict(evidence, answer=1)]))


def test_identical_hypotheses_leave_identity_open():
    req = glue.from_ac("domain x\nlaw y\ngiven x = 3\nexpect a = x\nexpect b = 3", **META)
    a = glue.plan(req)
    assert a["classes"] == [["a","b"]] and a["worst_case"] == 0
    assert not a["next"] and not a["observed"]
    req["questions"][0]["answers"] = {"a": 0, "b": False}
    assert glue.plan(req)["worst_case"] == 1
    for value in [2.0, [], None]:
        req["questions"][0]["answers"]["a"] = value
        with pytest.raises(ValueError):
            glue.plan(req)


def test_adaptive_tree_beats_fixed_batch():
    # The first question determines which of the other two matters.
    rows = [[0,0,0], [0,1,0], [1,0,0], [1,0,1]]
    qs = [dict(id=str(i), prompt=str(i), answers={str(j):r[i] for j,r in enumerate(rows)})
          for i in range(3)]
    a = glue.plan(dict(META, questions=qs))
    assert a["fixed"] == ["0","1","2"] and a["worst_case"] == 2
    assert a["next"]["id"] == "0"


def test_invalid_tables_and_unknown_hypothesis_family():
    req = glue.discover(HISTORY, **META)
    q = req["questions"][0]
    for invalid in [dict(req, questions=[]), dict(req, extra=1), dict(req, suggestions=["unknown"]),
                    dict(req, questions=[q,q]), dict(req, questions=[q]*17),
                    dict(req, questions=[q,dict(q,id="x",answers={"bad":0})])]:
        with pytest.raises(ValueError):
            glue.plan(invalid)
    with pytest.raises(ValueError, match="no projection"):
        glue.discover(HISTORY.replace("accept = a","accept = not a"), **META)
    with pytest.raises(ValueError):
        glue.discover(HISTORY.replace("accept = a","accept = 1"), **META)
    with pytest.raises(ValueError):
        glue.from_ac(HISTORY.replace("accept = a","accept = 1 / 3"), **META)


def test_witness_budget_and_indistinguishable_histories():
    for k in range(1,10):
        r = glue.witness(k)
        left, right = r["alternatives"]
        assert left["excluded"] and not right["excluded"]
        assert [left["additional"], right["additional"]] == [0,1]
        assert r["length"] == 2*k+1 and r["duration"] == k+1
    assert glue.window(3,2,[],1)["additional"] == 1
    assert glue.window(3,2)["additional"] == 2
    assert glue.window(5,6)["excluded"]
    assert glue.window(5,1,[4,2,2]) == glue.window(5,1,[2,4])
    assert glue.window(10**12,1)["plan"] == [dict(start=0,step=1,count=10**12)]
    assert glue.window(11,5,[3,7],2)["additional"] == 2
    assert glue.window(11,5,[3,7],3)["additional"] == 3
    assert glue.window(11,5,[3,7])["additional"] == 5
    for n,d,k in product(range(1,7),range(1,8),range(1,7)):
        r = glue.window(n,d,[],k)
        readings = [g["start"]+j*g["step"] for g in r["plan"] for j in range(g["count"])]
        assert len(set(readings)) == r["additional"]
        assert glue.window(n,d,readings,k)["excluded"]


@pytest.mark.parametrize("args", [(0,1),(1,True),(1,-3),(1,2,[False]),(1,2,[1]),(2,1,[],0),
                                  (5,1,[-1]),(4,3,[1.0]),(8_000_000,6_000_000,[],2)])
def test_window_rejects_invalid_or_unbudgeted(args):
    with pytest.raises(ValueError):
        glue.window(*args)


def test_cli_and_spl(tmp_path, capsys):
    src = tmp_path / "pair.ac"
    src.write_text(HISTORY, encoding="utf-8")
    assert main(["ac",str(src),"--discover","--family","receiver","--revision","release-1",
                 "--authority","lab"]) == 0
    text = capsys.readouterr().out
    src.write_text(text, encoding="utf-8")
    assert main(["plan",str(src)]) == 0
    cli = json.loads(capsys.readouterr().out)
    tb = SPLGuestToolbox(tmp_path, tmp_path / "out")
    assert any(s["name"]=="prism_glue" for s in tb.tool_specs())
    assert tb.execute("prism_glue", {"request":json.loads(text)}) == {"ok":True, "plan":cli}
    assert not tb.execute("prism_glue", {"request":{}})["ok"]
    assert main(["window","3","2","--zeros","1"]) == 0
    assert json.loads(capsys.readouterr().out)["additional"] == 1
    assert main(["witness"]) == 0
    assert json.loads(capsys.readouterr().out)["zeros"] == [1]
    for data in ('{"a":0,"a":1}', '{"a":NaN}', '{"a":1.2}'):
        src.write_text(data, encoding="utf-8")
        assert main(["plan",str(src)]) == 1
        assert capsys.readouterr().out == ""
