"""Check exactness, blindness to the target, and full-record recovery."""
from fractions import Fraction as F
from functools import lru_cache
from itertools import combinations
import json

import pytest

from lab.cartography.question_sets import checks, corpus, experiment as exp, plan


def raw_minimum(p):
    points = list(plan.bits(p.gaps))
    for k in range(len(points)+1):
        for subset in combinations(points, k):
            if len({m & sum(subset) for m in p.candidates}) == len(p.candidates):
                return k


def raw_depth(p):
    @lru_cache(None)
    def search(candidates):
        if len(candidates) == 1:
            return 0
        scores = []
        for bit in plan.bits(p.gaps):
            a = tuple(m for m in candidates if m & bit)
            b = tuple(m for m in candidates if not m & bit)
            if a and b:
                scores.append(1 + max(search(a), search(b)))
        return min(scores)
    return search(p.candidates)


def test_uncompressed_enumeration_all_families_on_three_points():
    for n in range(1, 9):
        for hypotheses in combinations(range(8), n):
            p = plan.Problem([1, 2, 4], 7, hypotheses)
            fixed = plan.minimum(p)
            tree = plan.adaptive(p)
            assert fixed["ask"].bit_count() == raw_minimum(p)
            assert tree["depth"] == raw_depth(p)
            for truth in hypotheses:
                for policy in (fixed, tree):
                    result = plan.resolve(p, policy, lambda x: None if truth & x else {"value": x},
                                          payloads=True)
                    assert result["excluded"] == truth
                    assert result["fetched"].bit_count() >= checks.certificate(p, truth, True)
                    assert result["questions"].bit_count() >= checks.certificate(p, truth, False)


def test_same_visible_rows_different_hidden_counts():
    rows = [dict(inputs={"x0":F(i), "x1":F(j)}, expected={"y0": False})
            for i in range(3) for j in range(3) if i<=j]
    s = plan.Planner()
    s.prepare(rows, scan=True)
    p = s.prepare(rows)
    assert p == s.prepare(rows[::-1])
    tree = plan.adaptive(p)
    sizes = set()
    for candidate in p.candidates:
        def oracle(x):
            return None if candidate & (1 << p.points.index(x)) else {"y0": None}
        r = plan.resolve(p, tree, oracle, payloads=True)
        assert r["excluded"] == candidate
        sizes.add(len(r["values"]))
    assert len(sizes) >= 3


def test_unknown_and_contradictory_evidence():
    p = plan.Problem([1, 2], 3, (0, 3))
    policy = plan.minimum(p)
    assert policy["ask"].bit_count() == 1
    with pytest.raises(ValueError, match="unavailable"):
        plan.resolve(p, policy, lambda x: "unknown")
    with pytest.raises(ValueError, match="contradicted"):
        plan.resolve(p, policy, lambda x: {"y":True} if x==1 else None, payloads=True)
    # A real admission at an unasked input can also be invisible outside the family.
    missing = plan.resolve(p, policy, lambda x: None if x==1 else {"y":True}, payloads=True)
    assert missing["excluded"] == 3 and missing["fetched"] == 1


def test_frozen_benchmark_all_depths(tmp_path):
    trials, names = corpus.trials()
    exp.freeze(tmp_path, trials, names)
    exp.verify(tmp_path)
    tables = exp.evidence()
    checks.evaluators(tables, names)
    saved = json.loads((tmp_path/"plans.json").read_bytes())
    scored = exp.audit(trials, tables, saved)
    assert len(scored) == 1528
    assert sum(r["hidden"] for r in scored) == 6706
    assert sum(r["excluded"] for r in scored if not r["hidden"]) == 110
    assert all(r["adaptive_records"] == r["best_records"] for r in scored)
    assert sum(r["adaptive"] == r["best_policy"] for r in scored) == 1432
    assert sum(r["gaps"] for r in scored) == 39323
    assert sum(r["fixed"] for r in scored) == 6700
    assert sum(r["adaptive"] for r in scored) == 4056
    assert sum(r["adaptive_records"] for r in scored) == 9120
    (tmp_path/"plans.json").write_text("[]", encoding="utf8")
    with pytest.raises(ValueError, match="plan changed"):
        exp.verify(tmp_path)


def test_cache_translates_vote_signatures_without_sharing_answers():
    from lab.cartography.question_sets.reuse import Reuse
    cache = Reuse()
    for shift in (0, 3):
        p = plan.Problem([], 7 << shift, tuple(k << shift for k in [0, 2, 4, 7]))
        assert cache.policy(p, "minimum")["ask"] == plan.minimum(p)["ask"]
        assert cache.policy(p, "adaptive")["tree"] == plan.adaptive(p)["tree"]
    assert cache.hits == 2
