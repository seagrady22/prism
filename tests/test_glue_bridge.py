"""Optimize decision questions while keeping measurements distinct from peer advice."""
from itertools import product
import json

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def sample():
    return dict(family="local", authority="host", revision="1",
                goals=dict(a=False, b=True, c=True), questions=[
                    dict(id="detail", source="extras", prompt="Extra?",
                         answers=dict(a=0,b=0,c=1)),
                    dict(id="switch", source="meter", prompt="On?",
                         answers=dict(a=False,b=True,c=True))])


def observed(req, answer):
    q = glue.bridge(req)["next"]
    return {k:q[k] for k in ("source","scope","id")} | dict(answer=answer)


def test_skip_unneeded_detail_and_bind_scope():
    req = sample()
    r = glue.bridge(req)
    assert r["fixed"] == ["switch"] and r["worst_case"] == 1
    assert r["next"]["source"] == "meter" and not r["conflicts"]
    row = observed(req, True)
    assert glue.bridge(dict(req, questions=req["questions"][::-1])) == r
    done = glue.bridge(dict(req, evidence=[row,row]))
    assert done["outcome"] is True and done["status"] == "resolved"
    assert done["survivors"] == ["b", "c"] and done["worst_case"] == 0
    assert done["next"] is None and not done["fixed"]
    for change in (dict(revision="2"), dict(goals=dict(a=False,b=True,c=1)),
                   dict(questions=[req["questions"][0],dict(req["questions"][1],source="m")])):
        assert glue.bridge({**req, **change, "evidence":[row]})["ignored"] == 1
    assert glue.bridge(dict(req, evidence=[dict(row,source="extras")]))["ignored"] == 1
    with pytest.raises(ValueError, match="contradictory"):
        glue.bridge(dict(req, evidence=[row,dict(row,answer=False)]))
    with pytest.raises(ValueError, match="compatible"):
        glue.bridge(dict(req, evidence=[dict(row,answer=1)]))


def test_unknown_and_partially_resolvable_classes():
    req = sample()
    req["questions"].pop()
    r = glue.bridge(req)
    assert r["conflicts"] == [["a","b"]] and r["worst_case"] == 1
    assert glue.bridge(dict(req,evidence=[observed(req,1)]))["outcome"] is True
    u = glue.bridge(dict(req,evidence=[observed(req,0)]))
    assert u["status"] == "unknown" and u["outcome"] is None and u["next"] is None
    assert glue.bridge(dict(req, questions=[]))["status"] == "unknown"
    assert glue.bridge(dict(req, questions=[],goals=dict(a=1,b=True)))["status"] == "unknown"
    req["goals"] = dict(a="ok",b="ok",c="ok")
    assert glue.bridge(req)["worst_case"] == 0


def test_adaptive_and_fixed():
    cases = {str(i):i for i in range(8)}
    req = dict(sample(), goals=cases, questions=[
        dict(id=str(n),prompt=str(n),source="meter",answers={k:v>=n for k,v in cases.items()})
        for n in range(1,8)])
    r = glue.bridge(req)
    assert len(r["fixed"]) == 7 and r["worst_case"] == 3
    assert r["next"]["id"] == "4"
    for key, expected in cases.items():
        run = dict(req,evidence=[])
        for _ in range(3):
            n = glue.bridge(run)["next"]["id"]
            run["evidence"].append(observed(run,expected >= int(n)))
        assert glue.bridge(run)["outcome"] == expected


def test_seat_routes_only_to_source_without_disclosing_candidates(tmp_path):
    req, seen = sample(), []
    def agent(packet):
        seen.append(packet)
        return "unverified"
    peers = {"meter":agent,"extras":agent}
    seat = glue.Seat.for_bridge(req, peers=peers, budget=2)
    guest = SPLGuestToolbox(tmp_path,tmp_path/"out",glue_seat=seat)
    out = guest.execute("prism_glue",dict(action="consult",request=req))["advice"]
    assert out["suggestions"] == {"meter":"unverified"} and out["calls"] == 2
    assert seen[0]["question"] == dict(id="switch",source="meter",prompt="On?")
    assert set(seen[0]) == {"method","ticket","question"}
    assert seat.consult(req)["calls"] == 0 and glue.bridge(req)["status"] == "ask"
    wrong = glue.Seat("bridge",req,router=lambda p,n:["extras"],peers=peers)
    assert wrong.consult(req)["status"] == "invalid_route"
    assert glue.Seat.for_bridge(req,peers={"extras":agent}).consult(req)["status"] == "silent"
    assert seat.consult(dict(req,evidence=[observed(req,False)]))["status"] == "closed"
    assert len(seen) == 1


def simple():
    req = dict(family="local",revision="r",authority="bench",depth=5,alphabet=list("ab"))
    scope = glue.memory(req)["scope"]
    req["evidence"] = [dict(scope=scope,source="bench",word=list(w),answer=w[-1]=="a")
                       for n in range(1,6) for w in product("ab",repeat=n)]
    return glue.adapt(dict(target=req))


def test_horizon_generates_positive_questions():
    report = simple()
    req = glue.horizon(report,through=8,sources={"one":[6,8],"two":[7]})
    assert [json.loads(q["prompt"]) for q in req["questions"]] == [["a"]*i for i in (6,7,8)]
    r = glue.bridge(req)
    assert r["worst_case"] == 2 and r["next"]["source"] == "two"
    assert glue.bridge(glue.horizon(report,through=8,sources={}))["status"] == "unknown"
    for change in (dict(through=21),dict(through=True),dict(through=16),
                   dict(sources={"a":[5]}),dict(sources={"target":[6]})):
        with pytest.raises(ValueError):
            glue.horizon(report, **{"through":8,"sources":{},**change})
    with pytest.raises(ValueError, match="defined"):
        glue.horizon(dict(report,status="unresolved"),through=6,sources={})


@pytest.mark.parametrize("change", [dict(questions=[None]),dict(goals={}),dict(goals={"a":[]}),
    dict(evidence=[{}]),dict(extra=0),dict(questions=sample()["questions"]*2),
    dict(questions=[dict(sample()["questions"][0], source="host")]),
    dict(goals=dict(a=1)),dict(questions=[None]*17),dict(goals={str(i):i for i in range(17)})])
def test_bounds(change):
    with pytest.raises(ValueError):
        glue.bridge(dict(sample(), **change))


def test_cli_guest(tmp_path,capsys):
    req = sample()
    path = tmp_path/"q.json"
    path.write_text(json.dumps(req),encoding="utf-8")
    assert main(["bridge",str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == glue.bridge(req)
    guest = SPLGuestToolbox(tmp_path,tmp_path/"out")
    assert guest.execute("prism_glue",dict(action="bridge",request=req)) == dict(
        ok=True, bridge=glue.bridge(req))
