"""Reproduce the finite Glue study with the locally installed Prism beta."""
from collections import Counter
from itertools import combinations, product
from pathlib import Path
import json
import sys

if not __debug__:
    raise SystemExit('Verification requires assertions. Remove -O or PYTHONOPTIMIZE.')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from induce import fit, predict
from prism.glue import from_ac, plan, window, witness


def mask_oracle(n, k):
    # The mask bits represent UNOBSERVED positions. Compute feasible worlds
    # directly. Subset maxima propagate each feasible world's cardinality.
    masks = range(1 << n)
    feasible = [m for m in masks if (m & ~(m << 1)).bit_count() <= k]
    cap = [0] * len(masks)
    for m in feasible:
        cap[m] = m.bit_count()
    for i in range(n):
        bit = 1 << i
        for m in masks:
            if m & bit:
                cap[m] = max(cap[m], cap[m ^ bit])
    if n <= 7:
        for m in masks:
            worlds = (w for w in masks if (w & m) == w)
            weights = [w.bit_count() for w in worlds
                       if len(bin(w)[2:].replace('0', ' ').split()) <= k]
            assert cap[m] == max(weights)
    return cap


def verify_windows(model):
    evaluate = predict(model)
    totals, panel, split = Counter(), Counter(), {}
    for n in range(1, 13):
        masks = range(1 << n)
        zeros = [[i for i in range(n) if not (m >> i & 1)] for m in masks]
        remove = [[m ^ (1 << i) for i in range(n) if m >> i & 1] for m in masks]
        prices, caps = {}, {}
        for k in range(1, n + 1):
            caps[k] = cap = mask_oracle(n, k)
            for d in range(1, n + 2):
                q = prices[k, d] = [0] * len(masks)
                for m in masks:
                    if cap[m] >= d:
                        q[m] = 1 + min(q[child] for child in remove[m])
                    r = window(n, d, zeros[m], k)
                    assert r['capacity'] == cap[m] and r['additional'] == q[m], (n,k,d,m)
                    assert r['excluded'] == (q[m] == 0)
                    left = m
                    for run in r['plan']:
                        for j in range(run['count']):
                            i = run['start'] + run['step'] * j
                            assert 0 <= i < n and left >> i & 1
                            left ^= 1 << i
                    assert cap[left] < d and m.bit_count() - left.bit_count() == q[m]
                    if q[m]:
                        assert 0 < len(r['witness']) <= k
                        w = 0
                        for a,b in r['witness']:
                            assert 0 <= a < b <= n
                            w |= ((1 << (b-a)) - 1) << a
                        assert w & m == w and w.bit_count() == d
                    else:
                        assert not r['witness']
                    totals['window_cases'] += 1
                    if 1 < k < n:
                        totals['interior_cases'] += 1
                        totals['interior_positive_budgets'] += bool(q[m])
                        totals['interior_nontrivial'] += bool(q[m]) and k < d
        for m in masks:
            for d in range(1, n+2):
                p, u = prices[1, d][m], prices[n, d][m]
                assert p <= u
                if n >= 8:
                    learned = evaluate([-1, *zeros[m], n], d)
                    assert learned == (caps[1][m], p, caps[n][m], u)
                    panel['cases'] += 1
                    panel['stop_changed'] += (p == 0 < u)
                    panel['cost_changed'] += (p != u)
                    if caps[1][m] == caps[n][m]:
                        panel['single_or_empty'] += 1
                        panel['single_cost_changed'] += (p != u)
                for k in range(1, min(6, n)):
                    if not prices[k, d][m] and prices[k+1, d][m]:
                        split.setdefault(k, (n, zeros[m], d))
    for k in range(1, 6):
        r = witness(k)
        assert split[k] == (r['length'], r['zeros'], r['duration'])
    return dict(totals=totals, endpoints=panel, shortest=split)


def fixed(rows):
    for size in range(5):
        for qs in combinations(range(4), size):
            if len({tuple(row[i] for i in qs) for row in rows}) == len(rows):
                return size
    raise AssertionError()


def adaptive(rows):
    # Independent feasibility test by depth. Try every possible decision tree root.
    def possible(active, depth):
        if len(active) <= 1:
            return True
        if depth == 0:
            return False
        return any(all(possible([r for r in active if r[i] == b], depth - 1)
                       for b in (0, 1)) for i in range(4))
    return next(d for d in range(5) if possible(rows, d))


def tables():
    tally = Counter()
    for rows in combinations(product((0, 1), repeat=4), 4):
        questions = [dict(id=str(i), prompt=str(i), answers={str(j):r[i] for j,r in enumerate(rows)})
                     for i in range(4)]
        req = dict(family='synthetic', revision='1', authority='judge', questions=questions)
        a = plan(req)
        f, h = fixed(rows), adaptive(rows)
        assert len(a['fixed']) == f and a['worst_case'] == h
        assert len({tuple(r[int(q)] for q in a['fixed']) for r in rows}) == 4
        paths = []
        for j, row in enumerate(rows):
            evidence = []
            while True:
                response = plan(dict(req, evidence=evidence))
                if not response['next']:
                    assert response['survivors'] == [str(j)]
                    break
                q = response['next']['id']
                evidence.append(dict(id=q, source='judge', scope=response['scope'], answer=row[int(q)]))
                assert len(evidence) <= h
            paths.append(len(evidence))
        assert max(paths) == h
        tally[f'fixed_{f}_adaptive_{h}'] += 1
    return tally


def sensors():
    text = Path(__file__).with_name('sensors.ac').read_text()
    r = from_ac(text, family='left', revision='1', authority='bench')
    a, b = plan(r), plan(dict(r, family='right'))
    assert a['scope'] != b['scope']
    x = dict(id='q2', scope=a['scope'], source='bench', answer=True)
    left = plan(dict(r, evidence=[x, x]))
    right = plan(dict(r, family='right', evidence=[x]))
    assert left['survivors'] == ['either', 'second']
    assert right['survivors'] == b['survivors'] and right['ignored'] == 1
    assert a['fixed'] == ['q2','q3']
    return dict(minimum=a['fixed'], left=left['survivors'], right=right['survivors'])


if __name__ == '__main__':
    model = fit()
    report = dict(learned=model, windows=verify_windows(model), tables=tables(), sensors=sensors())
    print(json.dumps(report, sort_keys=True, indent=2))
