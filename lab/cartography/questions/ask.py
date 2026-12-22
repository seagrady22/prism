"""A question planner with access only to the visible, anonymous table."""
from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
import json
import zlib

from ..gaps import search


@lru_cache(maxsize=32)
def _space(levels):
    """Cache geometry by visible input levels only, never by answers or study."""
    axes = dict(levels)
    points = search.grid(axes)
    masks = {}
    for expr, votes in search.predicates(axes, points):
        rejects = frozenset(i for i, accepted in enumerate(votes) if not accepted)
        if not rejects:
            continue
        if rejects not in masks or (len(expr), expr) < (len(masks[rejects]), masks[rejects]):
            masks[rejects] = expr
    return points, masks


def size(item):
    return len(zlib.compress(json.dumps(item, separators=(",", ":")).encode(), 9))


def distance(point, visible):
    """Closest observed input under coordinate changes, then numeric distance."""
    return min((sum(x[k] != v for k, v in point.items()),
                sum(abs(x[k]-v) for k, v in point.items() if not isinstance(v, str)))
               for x in visible)


def links(rows, formulas):
    """Exploratory second pass. Look for Boolean cuts on fitted numeric outputs."""
    fields = sorted(set.intersection(*(set(r["expected"]) for r in rows)))
    cols = {k: [r["expected"][k] for r in rows] for k in fields}
    tests = {}
    for target, truth in cols.items():
        if target in formulas or not all(type(t) is bool for t in truth) or len(set(truth)) < 2:
            continue
        found = []
        for driver, values in cols.items():
            if driver not in formulas or not all(type(v) is Fraction for v in values):
                continue
            for bound in sorted(set(values)):
                for symbol, compare in search.TESTS.items():
                    if all(compare(x, bound) == y for x, y in zip(values, truth)):
                        found.append((driver, symbol, bound))
        if found:
            tests[target] = found
    return tests


def complete(predicted, tests):
    """Fill a field only when every fitted cut can vote and the votes agree."""
    out = dict(predicted)
    for target, rules in tests.items():
        if all(k in predicted for k, _, _ in rules):
            votes = {search.TESTS[s](predicted[k], b) for k, s, b in rules}
            if len(votes) == 1:
                out[target] = votes.pop()
    return out


def plan(rows, *, probe_model=False):
    axes = search.axes_of(rows)
    points, masks = _space(tuple((k, tuple(vs)) for k, vs in axes.items()))
    visible = [r["inputs"] for r in rows]
    known = {search.key(x) for x in visible}
    absent = frozenset(i for i, x in enumerate(points) if search.key(x) not in known)
    if not absent:
        return None

    # Compete the strict interpretation of absence with the entire grid and
    # every distinct single-comparison mask that preserves all visible rows.
    alternatives = {m: rule for m, rule in masks.items() if m < absent}
    alternatives[frozenset()] = "true"
    witnesses = []
    for i in sorted(absent):
        witnesses.append(dict(inputs=points[i], admits=sum(i not in m for m in alternatives),
                              distance=list(distance(points[i], visible))))
    # A conservative frequency score. Equivalent formulas get only one vote.
    witnesses.sort(key=lambda q: (-q["admits"], q["distance"], search.key(q["inputs"])))
    near = min(witnesses, key=lambda q: (q["distance"], search.key(q["inputs"])))
    guard = masks.get(absent)
    report = dict(visible=len(visible), guard=guard, holes=len(absent),
                  alternatives=list(alternatives.values()), questions=witnesses,
                  nearest=near["inputs"], costs=dict(indices=size(sorted(absent)),
                  predicate=size(guard) if guard else None))
    if probe_model:
        # Shadow test only. A computable output does not establish permission.
        formulas = search.fit(rows)
        outputs = {o for r in rows for o in r["expected"]}
        errors, preds = search.run_model(rows, formulas, points)
        predictions = {search.key(p["inputs"]): p["expected"] for p in preds}
        tests = links(rows, formulas)
        for w in witnesses:
            w["prediction"] = predictions.get(search.key(w["inputs"]), {})
            w["complete"] = w["prediction"].keys() == outputs
            w["linked"] = complete(w["prediction"], tests)
            w["linked_complete"] = w["linked"].keys() == outputs
        report["model"] = dict(formulas=formulas, faults=len(errors), outputs=sorted(outputs), links=tests)
    return report


def interview(plan, evidence, budget):
    """Follow the frozen order. Only an observed row can refute an exclusion."""
    if budget < 1:
        raise ValueError("need a positive budget")
    remaining = [q["inputs"] for q in plan["questions"]]
    log = []
    for point in remaining[:budget]:
        status = evidence(point)
        if status not in {"observed", "excluded", "unspecified"}:
            raise ValueError("unrecognized observation status")
        log.append(dict(inputs=point, response=status))
        if status == "observed":
            remaining.remove(point)
            break
    return dict(log=log, remaining=remaining, refuted=len(remaining) < len(plan["questions"]))
