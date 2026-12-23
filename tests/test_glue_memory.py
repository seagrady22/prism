"""Finite input/output experiments and checks of identifiability."""
from itertools import product
import json

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def base(depth=4):
    return dict(family="valve", revision="v1", authority="bench", alphabet=["a","b"],
                depth=depth, evidence=[])


def experiment(fn, depth=4):
    req = base(depth)
    scope = glue.memory(req)["scope"]
    for n in range(1, depth+1):
        for w in product(req["alphabet"], repeat=n):
            req["evidence"].append(dict(scope=scope, source="bench", word=list(w), answer=fn(w)))
    return req


def evaluate(report, word):
    m = report["machine"]
    i = m["initial"]
    for token in word:
        edge = m["states"][i]["edges"][report["alphabet"].index(token)]
        i = edge["to"]
    return edge["emit"]


@pytest.mark.parametrize("fn,states", [
    (lambda w: w[-1] == "a", 1),
    (lambda w: w.count("a") % 2 == 1, 2),
    (lambda w: w[-2:] == ("a", "b"), 2),
    (lambda w: len(w) % 3 == 0, 3),
])
def test_minimum_and_replay(fn, states):
    req = experiment(fn)
    r = glue.memory(req)
    assert r["minimum_states"] == states and r["minimum_bits"] == (states-1).bit_length()
    assert r["requires_memory"] == (states > 1)
    assert r["status"] == "complete" and r["next"] is None
    for row in req["evidence"]:
        assert evaluate(r, row["word"]) == row["answer"]
    req["evidence"].reverse()
    assert glue.memory(req) == r


def test_early_witness_without_claiming_minimum():
    req = base()
    for word,answer in [(["b"],False),(["a","b"],True)]:
        req["evidence"].append(dict(scope=glue.memory(req)["scope"],source="bench",
                                    word=word,answer=answer))
    r = glue.memory(req)
    assert r["witness"] == dict(histories=[[],["a"]],token="b",answers=[False,True])
    assert r["requires_memory"] and r["machine"] is None and r["minimum_states"] is None
    assert r["next"]["word"] == ["a"]
    req["evidence"].pop()
    assert glue.memory(req)["requires_memory"] is None


def test_scoping_and_duplicates():
    req = base()
    row = dict(glue.memory(req)["next"],answer=False)
    req["evidence"] = [row, row.copy(), dict(row,source="other",answer=True)]
    assert glue.memory(req)["observed"] == 1
    for change in (dict(revision="v2"),dict(authority="other"),dict(family="elsewhere"),
                   dict(alphabet=["b","a"]),dict(depth=5)):
        assert glue.memory(dict(req, **change))["ignored"] == 3
    req["evidence"].append(dict(row,answer=True))
    with pytest.raises(ValueError, match="contradictory"):
        glue.memory(req)


@pytest.mark.parametrize("bad", [dict(depth=True),dict(depth=12),dict(depth=13),
    dict(depth=0),dict(alphabet=[]),dict(alphabet=["b","b"]),dict(alphabet=[False]),
    dict(evidence=[None]),dict(evidence=[dict(scope="v",source="b",word=[],answer=False)]),
    dict(evidence=[dict(scope="v",source="b",word=["a"],answer=1)]),dict(unexpected=0)])
def test_bounds(bad):
    with pytest.raises(ValueError):
        glue.memory(dict(base(),**bad))


def test_single_symbol_and_cli(tmp_path, capsys):
    req = dict(base(12),alphabet=["tick"])
    for i in range(12):
        req["evidence"].append(dict(glue.memory(req)["next"],answer=i%2==0))
    r = glue.memory(req)
    assert r["minimum_states"] == 2
    path = tmp_path / "memory.json"
    path.write_text(json.dumps(req),encoding="utf-8")
    assert main(["memory",str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == r
    t = SPLGuestToolbox(tmp_path, tmp_path/"out")
    assert t.execute("prism_glue", dict(action="memory",request=req)) == dict(ok=True,memory=r)
