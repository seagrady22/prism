"""Behavioral discovery, evidence boundaries and open peer questions."""
from itertools import product

import pytest

from prism import glue
from prism.spl_agent import SPLGuestToolbox


def example(offset=0):
    rows = [list(r) for r in product(range(offset, offset+4), repeat=3)]
    return dict(family="home", authority="host", revision="batch-1",
                fields=["x","y","z"], rows=rows, labels=[x-z >= 1 for x,y,z in rows])


def instrument(req, op, seen):
    def peer(p):
        seen.append(p)
        if p["kind"] == "profile":
            assert set(p) == {"kind", "axis", "ticket"}
            values = [op(a,b) for a in p["axis"] for b in p["axis"]]
        else:
            assert set(p) == {"kind", "ticket", "revision", "count", "fields"}
            assert p["revision"] == req["revision"] and p["count"] == len(req["rows"])
            i,j = map(req["fields"].index, p["fields"])
            values = [op(r[i],r[j]) for r in req["rows"]]
        return dict(ticket=p["ticket"],values=values)
    return peer


def test_local_and_insufficient_never_call():
    req, log = example(), []
    peer = instrument(req, min, log)
    for y in (True, False):
        a = glue.delegate(dict(req,labels=[(r[1]<2)==y for r in req["rows"]]),peers={"p":peer})
        assert a["status"] == "local" and a["rule"]["fields"] == ["y"]
        assert a["rule"]["operator"] == ("<" if y else ">=")
        assert a["calls"] == 0
        b = glue.delegate(dict(req,labels=[y]*64),peers={"p":peer})
        assert b["status"] == "insufficient" and not b["rule"]
    assert log == []


def test_reference_and_replay():
    req, log = example(), []
    peers = {"b":instrument(req, lambda x,y:x-y, log), "a":instrument(req, max, log)}
    r = glue.delegate(req,peers=peers)
    assert r["rule"] == dict(source="b",fields=["x","z"],operator=">=",threshold=1)
    assert r["local_rejected"] == req["fields"] and r["status"] == "delegated"
    assert r["measurements"] == 1 and r["profiles"] == 2 and r["eliminated"] == 7
    assert [p["kind"] for p in log] == ["profile","profile","measure"]
    for strategy, jobs in (("all",12),("serial",8)):
        s = glue.delegate(req,peers=peers,strategy=strategy)
        assert s["rule"] == r["rule"] and s["measurements"] == jobs and not s["profiles"]


def test_weak_coverage_and_budget():
    req, log = example(10), []
    peers = {"a":instrument(req,lambda x,y:x-y,log)}
    r = glue.delegate(req,peers=peers)
    assert r["eliminated"] == 0 and r["measurements"] == 2 and r["status"] == "delegated"
    for budget in (0,1,2):
        out = glue.delegate(dict(req,budget=budget),peers=peers)
        assert out["status"] == "budget" and out["calls"] == budget and not out["remaining"]


def test_stale_and_malformed_responses_or_unavailable():
    req = example()
    def fail(p):
        raise LookupError()
    for peer in (fail, lambda p:None, lambda p:dict(ticket=p["ticket"],values=[False]*64),
                 lambda p:dict(ticket="old", values=list(range(64))),
                 lambda p:dict(ticket=p["ticket"],values=[0])):
        r = glue.delegate(req,peers={"external":peer})
        assert not r["rule"] and r["status"] == "unknown" and r["failed"] == r["calls"] == 7
    assert glue.delegate(req)["status"] == "unknown"


def test_failed_probe_does_not_exclude_and_good_probe_is_not_evidence():
    req = example()
    actual = instrument(req,lambda x,y:x-y,[])
    def unavailable(packet):
        return actual(packet) if packet["kind"] == "measure" else None
    r = glue.delegate(req,peers={"external":unavailable})
    assert r["failed"] == 1 and r["status"] == "delegated"
    def misleading(packet):
        if packet["kind"] == "profile":
            return actual(packet)
        return dict(ticket=packet["ticket"],values=[0]*packet["count"])
    r = glue.delegate(req,peers={"external":misleading})
    assert r["measurements"] > 0 and r["status"] == "unknown"


def test_contradiction():
    req = example()
    req["rows"].append(req["rows"][0])
    req["labels"].append(not req["labels"][0])
    r = glue.delegate(req,peers={"external":instrument(req,lambda x,y:x-y,[])})
    assert r["status"] == "unknown" and r["measurements"] == 0


@pytest.mark.parametrize("change", [dict(fields=["a","b","a"]),dict(fields=[]),dict(rows=[]),
    dict(rows=[[1,2,True]]),dict(rows=[[1,2,1<<64]]),dict(labels=[1]*64),dict(labels=[]),
    dict(budget=False),dict(budget=249),dict(extra="no"),dict(revision=None)])
def test_bounds(change):
    with pytest.raises(ValueError):
        glue.delegate(dict(example(),**change))


def test_peer_bounds():
    for peers in ({"host":min},{"home":min},{"p":None},{str(i):min for i in range(9)}):
        with pytest.raises(ValueError):
            glue.delegate(example(),peers=peers)
    with pytest.raises(ValueError):
        glue.delegate(example(),strategy="unsupported")


def test_open_seat_with_guest(tmp_path):
    req = dict(family="user",authority="review",revision="1",id="q",prompt="What changed?")
    messages = []
    def agent(packet):
        messages.append(packet)
        return "unknown"
    seat = glue.Seat("ask",req,router=lambda p,n:list(n),peers={"receiver":agent},budget=2)
    guest = SPLGuestToolbox(tmp_path,tmp_path/"out",glue_seat=seat)
    args = dict(action="consult",request=req)
    advice = guest.execute("prism_glue",args)["advice"]
    assert advice["status"] == "advisory" and advice["suggestions"] == {"receiver":"unknown"}
    assert seat.consult(req)["calls"] == 0 and len(messages) == 1
    assert messages[0]["question"] == dict(id="q",prompt="What changed?")
    assert set(messages[0]) == {"ticket","method","question"}
    for edit in (dict(id="other"),dict(prompt="Else?"),dict(answers={}),dict(revision="2")):
        with pytest.raises(ValueError):
            seat.consult(dict(req,**edit))
