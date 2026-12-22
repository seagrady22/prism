"""Discovery sees only anonymous scalar tables. No source, labels or oracle."""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from itertools import combinations, pairwise, product
from math import gcd, lcm, prod
import operator

from prism.ac import compiler, syntax
from ..seven import search as seven

TESTS = {"<": operator.lt, ">": operator.gt, "==": operator.eq,
         "!=": operator.ne, "<=": operator.le, ">=": operator.ge}


def layouts(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(sorted(row["inputs"]))].append(row)
    return list(groups.values())


def axes_of(rows):
    return {k: sorted({r["inputs"][k] for r in rows}) for k in sorted(rows[0]["inputs"])}


def numeric(axis):
    return all(type(v) is Fraction for v in axis)


def grid(axes):
    if prod(map(len, axes.values())) > syntax.MAX_CASES:
        raise ValueError("exploratory grid too large")
    return [dict(zip(axes, point)) for point in product(*axes.values())]


def pad(axes, interpolate=False):
    """One lattice step in either direction, estimated from observed spacings."""
    spaces = [b-a for vs in axes.values() if numeric(vs) for a, b in pairwise(vs)]
    if not spaces:
        return axes
    scale = lcm(*(s.denominator for s in spaces))
    step = Fraction(gcd(*(int(s*scale) for s in spaces)), scale)
    result = {}
    for k, vs in axes.items():
        if not numeric(vs) or len(vs) < 2:
            result[k] = vs
            continue
        mids = [(a+b)/2 for a, b in pairwise(vs)] if interpolate else []
        result[k] = sorted([vs[0]-step, *vs, *mids, vs[-1]+step])
    return result


def predicates(axes, points):
    """Generate comparisons of fields and threshold cuts on affine projections."""
    cols = {k: tuple(x[k] for x in points) for k, vs in axes.items() if numeric(vs)}
    features = dict(cols)
    for a, b in combinations(cols, 2):
        for sign, op in TESTS.items():
            yield f"{a} {sign} {b}", tuple(map(op, cols[a], cols[b]))
        for symbol, op in (("+", operator.add), ("-", operator.sub)):
            features[f"{a} {symbol} {b}"] = tuple(map(op, cols[a], cols[b]))
    for name, values in features.items():
        for bound in sorted(set(values)):
            for sign, op in TESTS.items():
                yield f"{name} {sign} {bound}", tuple(op(v, bound) for v in values)


def key(x):
    return tuple(sorted(x.items()))


def masks(axes, points, present):
    """Return every exact single predicate and a leave-one-out control."""
    target = tuple(key(p) in present for p in points)
    exact, false_gaps = [], set()
    full = all(target)
    # On a complete product, omitting a row preserves all levels iff no
    # individual level occurs only once. Scan once for every such singleton.
    stable = all(len(points) > len(v) for v in axes.values())
    for expr, result in predicates(axes, points):
        if full:
            if stable and result.count(False) == 1:
                false_gaps.add(result.index(False))
        elif result == target:
            exact.append(expr)
    return sorted(exact, key=lambda s: (len(s.encode()), s)), dict(
        held_out=len(points) if full and stable else 0, spurious=len(false_gaps))


def challenges(axes, rules):
    """Select a small set of probes preserving every observable split of the votes."""
    if len(rules) < 2:
        return []
    tests = [syntax._expr(expr) for expr in rules]
    splits = {}
    for x in grid(pad(axes, interpolate=True)):
        votes = tuple(syntax._value(t, x) for t in tests)
        if len(set(votes)) < 2:
            continue
        # Prefer changing fewer dimensions and remaining near observed input levels.
        distances = [min(abs(x[k]-v) for v in vs) for k, vs in axes.items() if numeric(vs)]
        cost = (sum(bool(d) for d in distances), sum(distances), key(x))
        if votes not in splits or cost < splits[votes][0]:
            splits[votes] = cost, x
    return [dict(inputs=x, votes=list(votes))
            for votes, (_, x) in sorted(splits.items(), key=lambda item: item[1][0])]


def fit(rows):
    """Reuse the seven-construct learner. Fit incomplete numeric columns separately."""
    axes = axes_of(rows)
    if any(not numeric(vs) for vs in axes.values()):
        return {}
    outputs = sorted({k for r in rows for k in r["expected"]})
    complete = all(sorted(r["expected"]) == outputs for r in rows)
    rules = seven.fit(rows)["groups"][0]["rules"] if complete else {}
    for k in outputs:
        cases = [(r["inputs"], r["expected"][k]) for r in rows if k in r["expected"]]
        if rules.get(k) or not all(type(y) is Fraction for _, y in cases):
            continue
        # Decisions can memorize a sparse grid. Keep only algebraic fits here.
        try:
            rule = compiler.induce(cases)
        except ValueError:
            continue
        if rule["form"] != "decision":
            rules[k] = compiler.formula(rule)
    return {k: expr for k, expr in rules.items() if expr is not None}


def run_model(rows, rules, points):
    compiled = {k: syntax._expr(expr) for k, expr in rules.items()}
    observed = {key(r["inputs"]): r["expected"] for r in rows}
    errors, missing = [], []
    for x in points:
        seen = observed.get(key(x), {})
        failed, guesses = [], {}
        for name, tree in compiled.items():
            try:
                value = syntax._value(tree, x)
            except ZeroDivisionError:
                if name in seen:
                    raise ValueError("undefined on training data")
                failed.append(name)
                continue
            if name in seen:
                if type(value) is not type(seen[name]) or value != seen[name]:
                    raise ValueError("fit changed an observed output")
            else:
                guesses[name] = value
        if failed:
            errors.append(dict(inputs=x, fields=failed))
        if guesses:
            missing.append(dict(inputs=x, expected=guesses))
    return errors, missing


def trial(rows):
    axes = axes_of(rows)
    points = grid(axes)
    present = {key(r["inputs"]) for r in rows}
    holes = [x for x in points if key(x) not in present]
    guards, control = masks(axes, points, present)
    rules = fit(rows)
    errors, missing = run_model(rows, rules, points)
    extended = pad(axes)
    padded = grid(extended)
    outer = [x for x in padded if any(x[k] not in vs for k, vs in axes.items())]
    outside, _ = run_model(rows, rules, outer)
    # A different question from observed support. Which points allow the fitted
    # expressions to evaluate? A match here alone cannot define an input contract.
    failed = {key(r["inputs"]) for r in errors+outside}
    safe = []
    if failed:
        computable = {key(x) for x in padded} - failed
        safe, _ = masks(extended, padded, computable)
    return dict(axes=axes, seen=len(rows), holes=holes, guards=guards, controls=control,
                challenges=challenges(axes, guards), formulas=rules,
                undefined=errors, additional=missing, outside=outside, extrapolated=len(outer),
                arithmetic_guards=safe)


def trim(rows):
    """Harder control. Withhold all rows on the lower faces before fitting or probing."""
    axes = axes_of(rows)
    return [r for r in rows if all(r["inputs"][k] != vs[0] for k, vs in axes.items()
                                   if numeric(vs) and len(vs) > 1)]


def discover(rows):
    reports = []
    for group in layouts(rows):
        report = trial(group)
        interior = trim(group)
        if interior and len(interior) < len(group):
            reduced = trial(interior)
            report["trimmed"] = {k: reduced[k] for k in
                                 ("seen", "axes", "formulas", "outside", "extrapolated",
                                  "arithmetic_guards")}
        reports.append(report)
    return reports
