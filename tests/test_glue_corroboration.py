"""Witness corroboration under shared origins and incomplete observation."""
import json
from itertools import product

import pytest

from prism import glue
from prism.glue.cli import main
from prism.spl_agent import SPLGuestToolbox


def case(**kwargs):
    req = dict(family="sensor", revision="a", question="first reading", faults=1,
               history={"a": "100", "b": "100", "c": "010", "d": "001"})
    return {**req, **kwargs}


def replies(req, **answers):
    scope = glue.corroborate(req)["scope"]
    return [dict(source=k, answer=v, scope=scope, question=req["question"]) for k, v in answers.items()]


def test_same_answers_are_not_proof_of_origin():
    req = case()
    a = glue.corroborate(req)
    assert a["worst_case"] == 3 and ["a", "b"] not in a["groups"]
    assert ["a", "b"] not in a["separated"] and ["b", "d"] in a["separated"]
    two = glue.corroborate(dict(req, evidence=replies(req, a=1, b=1)))
    assert two["status"] == "ask" and two["answer"] is None
    r = glue.corroborate(dict(req, evidence=replies(req, a=1, b=1, c=0, d=0)))
    assert r["rejected"] == ["a", "b"] and r["certificate"] == ["c", "d"]
    # Compatible histories can come from different origins.
    r = glue.corroborate(dict(req, evidence=replies(req, a=1, b=0, c=0)))
    assert r["status"] == "resolved" and r["answer"] == 0


def test_exclusive_evidence_and_inconsistent_telemetry():
    req = case(exclusive=[0, 1, 2])
    r = glue.corroborate(dict(req, evidence=replies(req, b=1, c=0, d=0)))
    assert r["answer"] == 0 and r["rejected"] == ["a", "b"]
    assert r["groups"] == [["a", "b"], ["c"], ["d"]]
    r = glue.corroborate(dict(req, evidence=replies(req, a=1, b=0)))
    assert r["status"] == "conflict" and r["answer"] is r["next"] is None
    chain = case(history={"a": "1??", "b": "?1?", "c": "11?"}, exclusive=[0, 1])
    assert glue.corroborate(chain)["groups"] == [["a", "b", "c"]]
    chain["history"].update(a="1?0", b="?11")
    with pytest.raises(ValueError):
        glue.corroborate(chain)


def test_equal_or_missing_history_must_abstain():
    for bits in ("", "000", "???"):
        r = glue.corroborate(case(history=dict.fromkeys("abcdefghi", bits)))
        assert r["status"] == "unknown" and r["answer"] is r["next"] is None
    req = case(history={"a": "0?", "b": "?1"})
    assert glue.corroborate(req)["status"] == "unknown"
    req = case(history={"a": "0", "b": "1"})
    assert glue.corroborate(req)["worst_case"] == 2
    assert glue.corroborate(dict(req, evidence=replies(req, a=1, b=0)))["status"] == "unknown"


def test_disagreement_on_both_sides_and_zero_bound():
    req = case(history=dict(a="00", b="01", c="10", d="11"))
    r = glue.corroborate(dict(req, evidence=replies(req, a=0, b=0, c=1, d=1)))
    assert r["status"] == "conflict" and r["certificate"] == []
    none = case(faults=0)
    assert glue.corroborate(none)["worst_case"] == 1
    assert glue.corroborate(dict(none, evidence=replies(none, a=1)))["answer"] == 1


def test_odd_cycle_needs_more_than_pairwise_counting():
    # One distinct historical event per edge, with only its endpoints seen.
    cycle = dict(a="0???1", b="10???", c="?10??", d="??10?", e="???10")
    req = case(history=cycle, faults=2)
    assert glue.corroborate(req)["worst_case"] == 5
    r = glue.corroborate(dict(req, evidence=replies(req, **dict.fromkeys(cycle, 1))))
    assert r["certificate"] == list(cycle) and r["answer"] == 1
    # With one faulty origin the same cycle guarantees an answer even
    # though no three witnesses are pairwise separated.
    req = case(history=cycle)
    # Ask adjacent witnesses. On a split, query the opposite vertex,
    # then its neighbor adjacent to the other side of the split.
    assert glue.corroborate(req)["worst_case"] == 4
    for bits in product((0, 1), repeat=5):
        evidence = []
        labels = dict(zip(cycle, bits))
        while (q := glue.corroborate(dict(req, evidence=evidence))["next"]):
            assert len(evidence) < 4
            evidence.append(dict(q, answer=labels[q["source"]]))
        r = glue.corroborate(dict(req, evidence=evidence))
        full = glue.corroborate(dict(req, evidence=replies(req, **labels)))
        if full["status"] != "conflict":
            assert r["answer"] == full["answer"] and r["answer"] is not None


def test_scope_and_duplicates():
    req = case()
    row, = replies(req, a=1)
    for edit in [dict(revision="b"), dict(question="next"), dict(family="other"),
                 dict(exclusive=[1]), dict(history={"a": "0"}), dict(faults=0)]:
        assert glue.corroborate(case(**edit, evidence=[row]))["ignored"] == 1
    for edit in [dict(question="other"), dict(source="elsewhere"), dict(scope="other")]:
        assert glue.corroborate(case(evidence=[dict(row, **edit)]))["ignored"] == 1
    assert glue.corroborate(case(evidence=[row, row]))["worst_case"] == 2
    assert glue.corroborate(case(evidence=[row, dict(row, answer=0)]))["status"] == "conflict"
    with pytest.raises(ValueError):
        glue.corroborate(case(evidence=[dict(row, answer=True)]))


@pytest.mark.parametrize("edit", [
    dict(faults=True), dict(faults=5), dict(faults=-1), dict(exclusive=[0, 0]),
    dict(exclusive=[3]), dict(exclusive=[False]), dict(exclusive=None), dict(history={}),
    dict(history=dict.fromkeys("0123456789", "0")), dict(history={"": "0"}),
    dict(history={"a": "01", "b": "1"}), dict(history={"a": "X"}),
    dict(history={"a": "0"*4097}), dict(evidence=None), dict(source_map={})])
def test_validation(edit):
    with pytest.raises(ValueError):
        glue.corroborate(case(**edit))


def test_cli_and_spl(tmp_path, capsys):
    req = case()
    f = tmp_path/"witnesses.json"
    f.write_text(json.dumps(req), encoding="utf-8")
    assert main(["corroborate", str(f)]) == 0
    assert json.loads(capsys.readouterr().out) == glue.corroborate(req)
    guest = SPLGuestToolbox(tmp_path, tmp_path/"out")
    assert guest.execute("prism_glue", dict(action="corroborate", request=req)) == dict(
        ok=True, corroboration=glue.corroborate(req))
