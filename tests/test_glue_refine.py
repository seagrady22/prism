"""Public synthetic acceptance tests for measurement refinement."""
from collections import Counter
import json

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def request():
    return dict(family="sorter", authority="station", revision="r1", evidence=[])


def answer(req, count, expected=lambda x, y: x != y):
    for _ in range(count):
        q = glue.refine(req)["next"]
        assert q and "changed" not in q
        req["evidence"].append(dict(q, changed=expected(q["left"], q["right"])))
    return glue.refine(req)


def test_discover_order_and_distinguish_evidence():
    req = request()
    step = answer(req, 2)
    assert step["status"] == "ask" and step["tested"] == 120
    assert len(step["classes"]) == 8 and sum(map(len, step["classes"])) == 37
    a, b = step["witness"]
    assert a["changed"] != b["changed"]
    assert all(Counter(a[k]) == Counter(b[k]) for k in ("left", "right"))
    case = dict(left=list("xyx"), right=list("xxy"))
    assert glue.refine(dict(req, case=case))["prediction"] == dict(basis="unknown", changed=None)
    report = answer(req, 4)
    assert report["status"] == "agree_on_probes" and report["next"] is None
    group, = report["classes"]
    assert len(group) == 6
    assert dict(count="token,state", update="state + one") in group
    assert glue.refine(dict(req, case=case))["prediction"] == dict(basis="hypothesis", changed=True)
    case = dict(left=list("xyx"), right=list("xyx"))
    assert glue.refine(dict(req, case=case))["prediction"] == dict(basis="hypothesis", changed=False)
    observed = {k: a[k] for k in ("left", "right")}
    assert glue.refine(dict(req, case=observed))["prediction"] == dict(basis="observed", changed=a["changed"])


def test_controls_no_witness_and_unsupported():
    req = request()
    result = answer(req, 2, lambda x, y: Counter(x) != Counter(y))
    assert result["status"] == "no_witness" and result["next"] is None
    assert result["witness"] is None and result["tested"] == 0
    req = request()
    result = answer(req, 2, lambda x, y: x == y)
    assert result["status"] == "unsupported" and result["next"] is None
    assert not result["classes"]


def test_replay_boundaries_and_source_isolation():
    req = request()
    answer(req, 2)
    a, b = req["evidence"]
    req["evidence"].extend([a, dict(b, source="other", changed=not b["changed"])])
    r = glue.refine(req)
    assert r["observed"] == 2 and r["ignored"] == 1
    for variation in [dict(family="other"), dict(authority="other"),
                      dict(revision="r2"), dict(alphabet=["C", "D"])]:
        s = glue.refine(dict(req, **variation))
        assert not s["observed"] and s["ignored"] == 4 and s["scope"] != r["scope"]
    req["evidence"].append(dict(a, changed=not a["changed"]))
    with pytest.raises(ValueError, match="contradictory"):
        glue.refine(req)


def test_no_forced_question_beyond_evidence_budget():
    req = request()
    q = glue.refine(req)["next"]
    req["evidence"] = [dict(q, left=[str(v)], right=[str(v)], changed=False) for v in range(128)]
    r = glue.refine(req)
    assert r["status"] == "evidence_limit" and r["next"] is None
    req["evidence"].append(req["evidence"][0])
    with pytest.raises(ValueError):
        glue.refine(req)


@pytest.mark.parametrize("bad", [
    dict(extra=True), dict(revision=""), dict(alphabet=["x","x"]), dict(alphabet=[1,2]),
    dict(case={}), dict(case=dict(left=[],right=["a"])), dict(evidence={}),
    dict(case=dict(left=["a"],right=["b"]*33)), dict(case=dict(left=["a"],right=[True])),
    dict(evidence=[dict(scope="old",source="station",left=["x"],right=["y"],changed=1)]),
])
def test_invalid_streams(bad):
    with pytest.raises(ValueError):
        glue.refine(dict(request(), **bad))


def test_interfaces_match(tmp_path, capsys):
    req = dict(request(), alphabet=["sun", "moon"])
    result = answer(req, 2)
    path = tmp_path / "case.json"
    path.write_text(json.dumps(req), encoding="utf-8")
    assert main(["refine", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == result
    tb = SPLGuestToolbox(tmp_path, tmp_path / "out")
    assert tb.execute("prism_glue", dict(action="refine", request=req)) == dict(ok=True, refinement=result)
    assert not tb.execute("prism_glue", dict(action="other", request=req))["ok"]
    path.write_text('{"family": "x", "family": "y"}', encoding="utf-8")
    assert main(["refine", str(path)]) == 1
    assert "duplicate" in capsys.readouterr().err
