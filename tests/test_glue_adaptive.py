"""Replay before transfer. Peer suggestions are never labels."""
from itertools import product
import json

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def history(name="local", alphabet="AB|", depth=5, fn=None):
    req = dict(family=name, alphabet=list(alphabet), revision="1", depth=depth,
               authority="bench", evidence=[])
    scope = glue.memory(req)["scope"]
    for n in range(1, depth+1):
        for w in product(alphabet, repeat=n):
            if fn is None:
                sides = "".join(w).split("|")
                y = len(sides) == 2 and bool(sides[0]) and sides[0] == sides[1]
            else:
                y = fn(w)
            req["evidence"].append(dict(source="bench", scope=scope, word=list(w), answer=y))
    return req


def donor():
    def opposite(w):
        parts = "".join(w).split("r")
        return len(parts) != 2 or not parts[0] or parts[0] != parts[1]
    return glue.experience(history("peer", "rxy", fn=opposite))


def test_replacement_and_scope():
    d = donor()
    assert set(d) == {"family", "width", "methods", "profile"}
    assert d["methods"] == ["fifo"]
    req = history()
    req["evidence"].reverse()
    req["evidence"].append(dict(req["evidence"][0], source="peer", answer=True))
    seen = []
    def peer(packet):
        seen.append(packet)
        return "fifo"
    r = glue.adapt(dict(target=req, families=[d], cases=[list("ABB|ABB"), list("ABB|BBA")]),
                   advisers={"peer": peer})
    assert r["status"] == "replaced" and r["counterexample"]
    assert r["rules"][0]["marker"] == "|" and r["tested"] == ["fifo"]
    assert r["calls"] == 2 and r["consulted"] == ["peer"]
    assert len(seen) == 1 and set(seen[0]) == {"method", "ticket", "question"}
    assert set(seen[0]["question"]) == {"id", "prompt"}
    assert r["predictions"] == [dict(basis="hypothesis", answer=y) for y in (True, False)]
    for e in req["evidence"]:
        if e["source"] == "bench":
            assert glue.forecast(r, e["word"]) == dict(basis="observed", answer=e["answer"])


@pytest.mark.parametrize("fn", [
    lambda w: w[-1] == "A", lambda w: w.count("A") % 2 == 1,
    lambda w: w[-2:] == ("A", "B"), lambda w: w.count("A") % 3 == 0])
def test_preserve_finite(fn):
    target = history(alphabet="AB", depth=7, fn=fn)
    r = glue.adapt(dict(target=target, families=[glue.experience(history("peer", "AB", 5, fn))]))
    assert r["status"] == "retained" and not r["calls"] and not r["tested"]
    for w in product("AB", repeat=9):
        assert glue.forecast(r, list(w)) == dict(basis="hypothesis", answer=fn(w))


@pytest.mark.parametrize("answer", ["lifo", "invented", False, ""])
def test_local_fallback(answer):
    r = glue.adapt(dict(target=history(), families=[donor()]), advisers={"peer": lambda p: answer})
    assert r["status"] == "replaced" and len(r["tested"]) == 7
    assert glue.forecast(r, list("AAB|AAB"))["answer"] is True


def test_budget_and_unavailable_rules():
    for budget in (0, 1):
        r = glue.adapt(dict(target=history(), families=[donor()], budget=budget))
        assert r["calls"] == 0 and r["status"] == "replaced"
    r = glue.adapt(dict(target=history(fn=lambda w: len(w) == 5)))
    assert r["status"] == "unresolved"
    assert glue.forecast(r, list("AAAAA")) == dict(basis="observed", answer=True)
    assert glue.forecast(r, list("AAAAAA")) == dict(basis="unknown", answer=None)


def test_bounds_and_incomplete():
    req, d = history(), donor()
    for change in (dict(target=dict(req, revision="new")), dict(target=history(depth=2)),
                   dict(families=[d,d]), dict(families=[dict(d, family="local")]),
                   dict(families=[dict(d, methods=["bad"])]), dict(budget=True), dict(budget=10),
                   dict(families=[dict(d, profile=[[10,11]]*3)]), dict(cases=[["?"]]),
                   dict(cases=[["A"]*257]), dict(cases=[[]]), dict(labels=[])):
        with pytest.raises(ValueError):
            glue.adapt({"target": req, **change})


def test_cli_and_guest(tmp_path, capsys):
    guest = SPLGuestToolbox(tmp_path, tmp_path/"out")
    for action, key, request, fn in [
        ("experience", "experience", history(), glue.experience),
        ("adapt", "adaptation", dict(target=history(), families=[donor()]), glue.adapt),
    ]:
        path = tmp_path / "req.json"
        path.write_text(json.dumps(request), encoding="utf-8")
        assert main([action, str(path)]) == 0
        assert json.loads(capsys.readouterr().out) == fn(request)
        assert guest.execute("prism_glue", dict(action=action, request=request)) == {
            "ok": True, key: fn(request)}
