"""The host controls routing and observations stay separate from advice."""
import json
import pytest

from prism import glue
from prism.spl_agent import SPLGuestToolbox


META = dict(family="panel", revision="r1", authority="meter")
PLAN = dict(META, questions=[dict(id="x", prompt="Is it open?",
                                    answers=dict(secret=True, other=False))])


def test_advice_is_separate_and_cached():
    packets = []
    def left(p):
        packets.append(p.copy())
        p["question"]["prompt"] = "mutated"
        return False
    def right(p):
        assert p["question"]["prompt"] == "Is it open?"
        return 0
    seat = glue.Seat("plan", PLAN, router=lambda p,n:list(n),
                     peers={"first":left,"second":right}, budget=3)
    advice = seat.consult(PLAN)
    assert advice["status"] == "disagreement" and advice["calls"] == 3
    assert advice["remaining"] == 0 and set(packets[0]) == {"ticket","question","method"}
    assert not any(k in json.dumps(packets) for k in ("secret","meter","evidence","alternatives"))
    advice["suggestions"].clear()
    again = seat.consult(PLAN)
    assert again["cached"] and not again["calls"] and len(again["suggestions"]) == 2
    assert len(glue.plan(PLAN)["survivors"]) == 2
    with pytest.raises(ValueError, match="match"):
        seat.consult(dict(PLAN,revision="r2"))
    q = glue.plan(PLAN)["next"]
    obs = dict(source="meter",scope=q["scope"],id="x",answer=True)
    assert seat.consult(dict(PLAN,evidence=[obs]))["status"] == "closed"


@pytest.mark.parametrize("selection,status", [
    ([], "silent"), (["anywhere"],"invalid_route"), (["p","p"],"invalid_route"),
    (["p","q"],"budget"), ("p","invalid_route")])
def test_reject_or_abstain_before_dispatch(selection,status):
    calls = []
    seat = glue.Seat("refine", META, router=lambda p,n:selection,
                     peers={"p":calls.append,"q":calls.append},budget=2)
    assert seat.consult(META)["status"] == status and not calls


def test_callback_errors_and_reentry():
    def nested(p):
        return seat.consult(PLAN)
    seat = glue.Seat("plan", PLAN, router=lambda p,n:list(n),
                     peers={"nested":nested, "good":lambda p:False})
    report = seat.consult(PLAN)
    assert report["status"] == "partial" and report["failed"] == ["nested"]
    assert report["suggestions"] == {"good":False}
    def fail(p,n):
        raise RuntimeError("private")
    seat = glue.Seat("plan", PLAN, router=fail, peers={"p":nested})
    assert seat.consult(PLAN)["status"] == "router_error"
    assert "private" not in str(seat.consult(PLAN))


def test_opt_in_guest_and_new_questions(tmp_path):
    req = dict(META, alphabet=["A","B"],depth=2)
    seat = glue.Seat("memory", req, router=lambda p,n:["local"],
                     peers={"local":lambda p:True},budget=2)
    data = dict(action="consult",request=req)
    empty = SPLGuestToolbox(tmp_path,tmp_path/"out")
    assert not empty.execute("prism_glue",data)["ok"]
    tb = SPLGuestToolbox(tmp_path,tmp_path/"out",glue_seat=seat)
    r = tb.execute("prism_glue",data)
    assert r["ok"] and r["advice"]["status"] == "advisory"
    assert not glue.memory(req)["observed"]
    req["evidence"] = [dict(glue.memory(req)["next"],answer=False)]
    assert seat.consult(req)["status"] == "budget"
    assert glue.memory(req)["observed"] == 1


def test_untrusted_replies_and_bounds():
    with pytest.raises(ValueError):
        glue.Seat("plan",PLAN,router=print, peers={"meter":print})
    for n in (False, 65, -1):
        with pytest.raises(ValueError):
            glue.Seat("plan",PLAN,router=print, peers={"p":print},budget=n)
    for value in ("yes", {"answer": True}, 1):
        seat = glue.Seat("refine",META,router=lambda p,n:["p"],peers={"p":lambda x:value})
        assert seat.consult(META)["status"] == "unavailable"
