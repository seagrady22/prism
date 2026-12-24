"""Conditional coverage, not proof of a universal exclusion."""
from itertools import product
import json

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def matrix(rows):
    leaves = []
    for i, col in enumerate(zip(*rows)):
        text = "".join(map(str, col))
        leaves.append(dict(name=str(i), observed=text, predicted=text))
    return dict(family="group", revision="1", leaves=leaves,
                events=["e"+str(i) for i in range(len(rows))])


def brute(rows):
    n = len(rows[0])
    def seen(p):
        return any(all(row[i] == y for i, y in p) for row in rows)
    result = set()
    for values in product((0,1,None), repeat=n):
        p = [(i,y) for i,y in enumerate(values) if y is not None]
        if not seen(p) and all(seen(p[:j]+p[j+1:]) for j in range(len(p))):
            result.add(tuple(p))
    return result


def test_all_three_leaf_supports():
    cube = list(product(range(2),repeat=3))
    for case in range(1,256):
        rows = [r for i,r in enumerate(cube) if case & (1<<i)]
        req = matrix(rows)
        report = glue.recursive(req)
        result = [tuple((int(i),v) for i,v in g["values"].items()) for g in report["candidates"]]
        assert len(set(result)) == len(result)
        assert set(result) == brute(rows)
        assert glue.RecursiveGlue(rotate=False).observe(req)["candidates"] == report["candidates"]


@pytest.mark.parametrize("n,level", [(4,2),(8,3)])
def test_only_at_root(n,level):
    rows = [w for w in product((0,1),repeat=n) if sum(w)%2==1]
    req = matrix(rows)
    report = glue.recursive(req)
    assert not any(report["errors"].values())
    assert len(report["candidates"]) == 1<<(n-1)
    for item in report["candidates"]:
        assert item["level"] == level and len(item["values"]) == n
        assert sum(item["values"].values()) % 2 == 0
    assert glue.recursive(matrix(list(product((0,1),repeat=n))))["candidates"] == []


def test_partial_join_crosses_siblings_and_ignores_noise():
    req = matrix([(a,a^b,b,z) for a,b,z in product(range(2),repeat=3)])
    r = glue.recursive(req)
    assert len(r["candidates"]) == 4
    assert all(g["level"]==2 and set(g["values"])=={"0","1","2"} for g in r["candidates"])


def test_cache_and_retractions():
    req = matrix([(a,a,b,b) for a,b in product((0,1),repeat=2)])
    session = glue.RecursiveGlue()
    r = session.observe(req)
    assert r["work"]["built"] == 7
    r["candidates"][0]["values"].clear()
    r = session.observe(req)
    assert r["work"]["reused"] == 7 and not r["work"]["built"]
    assert r["candidates"] == glue.recursive(req)["candidates"]
    req["leaves"][0]["predicted"] = "1000"
    assert session.observe(req)["errors"]["0"] == 3
    req["leaves"][0].update(observed="1000",predicted="1000")
    r = session.observe(req)
    assert r["work"]["built"] == 3 and r["work"]["reused"] == 4
    assert r["candidates"] == glue.recursive(req)["candidates"]
    assert any(g["event"] == "e0" and g["values"] == {"0":1,"1":0} for g in r["refuted"])
    assert not any(r["errors"].values())
    assert session.observe(dict(req, events=req["events"][::-1]))["work"]["reused"] == 0
    for changes in (dict(family="elsewhere"),dict(revision="2"),dict(leaves=req["leaves"][::-1])):
        session.observe(req)
        changed = session.observe(dict(req, **changes))
        assert not changed["refuted"] and not changed["work"]["reused"]
    session.clear()
    assert session.observe(req)["work"]["built"] == 7


def test_new_event_and_revision():
    session = glue.RecursiveGlue()
    first = matrix([(0,0),(1,1)])
    second = matrix([(0,0),(1,1),(0,1)])
    session.observe(first)
    r = session.observe(second)
    assert r["refuted"] == [dict(event="e2",values={"0":0,"1":1})]
    assert r["work"]["built"] == 3
    session.observe(first)
    assert not session.observe(dict(second,revision="2"))["refuted"]


@pytest.mark.parametrize("edit", [dict(leaves=[]),dict(events=[]),dict(events=["e","e"]),
    dict(events=["e"]),dict(leaves=[None,None]),dict(revision=0),dict(extra=True),
    dict(leaves=matrix([(0,0)])["leaves"]*2),dict(events=[str(i) for i in range(4097)])])
def test_invalid_inputs(edit):
    with pytest.raises(ValueError):
        glue.recursive(dict(matrix([(1,0),(0,1)]), **edit))


def test_reject_nonbinary_without_cache_changes():
    history = matrix([(0,0),(1,1)])
    study = glue.RecursiveGlue()
    study.observe(history)
    history["leaves"][0]["observed"] = "x1"
    with pytest.raises(ValueError):
        study.observe(history)
    history["leaves"][0]["observed"] = "01"
    assert study.observe(history)["work"]["reused"] == 3
    with pytest.raises(ValueError):
        glue.RecursiveGlue(rotate=0)


def test_cli_and_spl(tmp_path,capsys):
    req = matrix([(0,0),(0,1),(1,1)])
    f = tmp_path/"r.json"
    f.write_text(json.dumps(req),encoding="utf-8")
    assert main(["recursive", str(f)]) == 0
    assert json.loads(capsys.readouterr().out) == glue.recursive(req)
    guest = SPLGuestToolbox(tmp_path,tmp_path/"out")
    assert guest.execute("prism_glue",dict(action="recursive",request=req)) == dict(
        ok=True, recursive=glue.recursive(req))
