"""Infer constant exceptions to a numeric rule learned for another output.

Only observed rows and fitted polynomials enter this search. A feature can be
one input or the other rule's value. A guard removes a tail of observations
with a single answer. Both the order of the guards and their limits matter.
"""
from fractions import Fraction


def _tails(rows, features, exceptions, used_sides=frozenset()):
    for value in sorted(exceptions):
        # A cutoff may never discard even one contrary observation.
        keep = [x for x, y in rows if y != value]
        if not keep:
            continue
        for key in features:
            low = min(x[key] for x in keep)
            high = max(x[key] for x in keep)
            below = set() if (key, "low") in used_sides else {x[key] for x, _ in rows if x[key] < low}
            above = set() if (key, "high") in used_sides else {x[key] for x, _ in rows if x[key] > high}
            # One distinct example may be a point exception, even if other
            # input columns repeat it many times. Do not promote it to a tail.
            if len(below) + len(above) < 2:
                continue
            if below or above:
                retained = [
                    (x, y) for x, y in rows
                    if (not below or x[key] >= low) and (not above or x[key] <= high)
                ]
                yield retained, dict(field=key, low=low if below else None,
                                     high=high if above else None, value=value)


def infer(examples, polynomial, predict):
    """Bound the search and keep the original decision tree on ambiguity."""
    keys = sorted({k for x, _ in examples for k in x})
    if not 1 <= len(keys) <= 6 or not all(
        type(y) is Fraction and all(type(x.get(k)) is Fraction for k in keys)
        for x, y in examples
    ):
        return None
    # None is an internal feature identifier. AC field names are strings.
    rows = [(dict(x) | {None: predict(polynomial, x)}, y) for x, y in examples]
    # Maximal coverage at the first split can hide a shorter explanation.
    # Try each feature at most once per path. A bounded search that runs
    # out of work budget or finds genuinely conflicting equal-length guards
    # falls back to the ordinary fit.
    best = None
    ambiguous = False
    budget = 96

    # Decoupled feature grid (including outside-frontier values): separates correlated or
    # unvaried columns so equal-length guards on different features (including `field=None`)
    # are tested for genuine semantic disagreement before acceptance.
    sample_vals = {k: sorted({x[k] for x, _ in examples}) for k in keys}
    probe_vals = {
        k: sorted({
            vals[0] - Fraction(1),
            vals[0],
            vals[len(vals) // 2],
            vals[-1],
            vals[-1] + Fraction(1),
        })
        for k, vals in sample_vals.items()
    }

    def _guards_disagree(path_a, path_b):
        rule_a = dict(guards=path_a)
        rule_b = dict(guards=path_b)
        # Polynomial-value guards (`field is None`) depend on every polynomial input key!
        if any(g["field"] is None for g in (*path_a, *path_b)):
            used = list(keys)
        else:
            used = sorted({g["field"] for g in (*path_a, *path_b)})
        if not used:
            return False
        base_pt = {k: probe_vals[k][len(probe_vals[k]) // 2] for k in keys}
        points = [base_pt]
        for u in used:
            for val in probe_vals[u]:
                points.append(base_pt | {u: val})
        if len(used) >= 2:
            for i in range(len(used)):
                for j in range(i + 1, len(used)):
                    ui, uj = used[i], used[j]
                    for vi in (probe_vals[ui][0], probe_vals[ui][-1]):
                        for vj in (probe_vals[uj][0], probe_vals[uj][-1]):
                            points.append(base_pt | {ui: vi, uj: vj})
        for pt in points:
            pred = predict(polynomial, pt)
            if apply(rule_a, pt, pred) != apply(rule_b, pt, pred):
                return True
        return False

    def visit(active, features, path, used_sides):
        nonlocal best, ambiguous, budget
        if budget <= 0:
            return
        budget -= 1
        exceptions = {y for x, y in active if x[None] != y}
        if not exceptions:
            if path and len({y for _, y in active}) >= 3:
                if best is None or len(path) < len(best):
                    best = path
                    ambiguous = False
                elif len(path) == len(best) and path != best and _guards_disagree(best, path):
                    ambiguous = True
            return
        if len(exceptions) > 4 or (best and len(path) + 1 > len(best)):
            return
        for retained, guard in _tails(active, features, exceptions, used_sides):
            next_used = set(used_sides)
            if guard["low"] is not None:
                next_used.add((guard["field"], "low"))
            if guard["high"] is not None:
                next_used.add((guard["field"], "high"))
            visit(retained, features, path + [guard], frozenset(next_used))
            if budget <= 0:
                return

    visit(rows, [*keys, None], [], frozenset())
    if best and budget and not ambiguous:
        rule = dict(form="guarded", terms=polynomial["terms"], guards=best)
        return _snap_continuous_knees(rule, examples, keys, predict)
    return None


def apply(rule, x, prediction):
    for guard in rule["guards"]:
        value = prediction if guard["field"] is None else x[guard["field"]]
        if ((guard["low"] is not None and value < guard["low"]) or
                (guard["high"] is not None and value > guard["high"])):
            return guard["value"]
    return prediction


def expression(rule, polynomial):
    result = polynomial
    for guard in reversed(rule["guards"]):
        subject = guard["field"] or f"({polynomial})"
        tests = []
        if guard["low"] is not None:
            tests.append(f'{subject} < {guard["low"]}')
        if guard["high"] is not None:
            tests.append(f'{subject} > {guard["high"]}')
        result = f'({guard["value"]} if {" or ".join(tests)} else {result})'
    return result


def _snap_continuous_knees(rule, examples, keys, predict):
    """Snap self-guarded cutoffs to exact continuous algebraic intersections `a*x* + b = v`.

    When a linear regime `a*x_k + b` meets a constant plateau `v` inside the verified gap
    between interior and clamped observations, snapping the threshold to `x* = (v - b) / a`
    recovers the exact continuous knee (e.g., `margin = 45/2`, `x = ±5`, `length = 5`)
    instead of an arbitrary observed sample boundary.
    """
    tmap = {}
    for entry in rule.get("terms") or ():
        if not isinstance(entry, (list, tuple)) or len(entry) != 2 or not isinstance(entry[1], (list, tuple)):
            return rule
        tmap[tuple(entry[1])] = Fraction(entry[0])
    new_guards = []
    changed = False
    for g in rule["guards"]:
        gf = g["field"]
        # Resolve target axis for explicit-field guard or 1D strictly-linear expression guard
        axis = gf if isinstance(gf, str) else (keys[0] if len(keys) == 1 else None)
        is_strictly_univariate_linear = (
            axis is not None
            and not any(mon not in ((), (axis,)) and c != 0 for mon, c in tmap.items())
            and tmap.get((axis,), Fraction(0)) != 0
        )
        # Prediction-value guard (`field is None`) on multi-var or nonlinear polynomials:
        # exact continuous intersection of `prediction` with plateau `v` is `prediction == v`.
        if gf is None and not is_strictly_univariate_linear:
            v_star = g["value"]
            preds = [(predict(rule, x), y) for x, y in examples]
            below_p = [p for p, _ in preds if p < v_star]
            above_p = [p for p, _ in preds if p > v_star]
            below_clamped = below_p and all(y == v_star for p, y in preds if p < v_star)
            above_clamped = above_p and all(y == v_star for p, y in preds if p > v_star)
            snapped = dict(g, field=None, low=None, high=None)
            if below_clamped and not above_clamped:
                snapped["low"] = v_star
                new_guards.append(snapped)
                changed = True
            elif above_clamped and not below_clamped:
                snapped["high"] = v_star
                new_guards.append(snapped)
                changed = True
            else:
                new_guards.append(g)
            continue
        if not is_strictly_univariate_linear:
            new_guards.append(g)
            continue
        slope = tmap.get((axis,), Fraction(0))
        intercept = tmap.get((), Fraction(0))
        x_star = (g["value"] - intercept) / slope
        vals = sorted({x[axis] for x, _ in examples})
        snapped = dict(g, field=axis, low=None, high=None)
        # Determine which side of x_star holds the clamped plateau (low vs high)
        below_vals = [v for v in vals if v < x_star]
        above_vals = [v for v in vals if v > x_star]
        below_clamped = below_vals and all(
            y == g["value"] for x, y in examples if x[axis] < x_star
        )
        above_clamped = above_vals and all(
            y == g["value"] for x, y in examples if x[axis] > x_star
        )
        if below_clamped and not above_clamped:
            snapped["low"] = x_star
            new_guards.append(snapped)
            changed = True
        elif above_clamped and not below_clamped:
            snapped["high"] = x_star
            new_guards.append(snapped)
            changed = True
        else:
            new_guards.append(g)

    if not changed:
        return rule
    cand = dict(rule, guards=new_guards)
    if all(apply(cand, x, predict(cand, x)) == y for x, y in examples):
        return cand
    return rule


def infer_self(examples, fit_linear, predict):
    """Discover a self-guarded piecewise linear/clamped rule without a companion output.

    Peels up to 2 constant saturation tails (e.g., ReLU floor, ceiling cap, or
    double-clamped limiter), fits a strictly overdetermined full-rank linear interior,
    and delegates back to ``infer`` so decoupled-grid ambiguity checks still apply.
    """
    keys = sorted({k for x, _ in examples for k in x})
    if not 1 <= len(keys) <= 4 or len(examples) < 6 or not all(
        type(y) is Fraction and all(type(x.get(k)) is Fraction for k in keys)
        for x, y in examples
    ):
        return None

    counts = {}
    for _, y in examples:
        counts[y] = counts.get(y, 0) + 1
    repeated = sorted(v for v, c in counts.items() if c >= 2)
    if not repeated or len(repeated) > 64:
        return None
    first_tails = list(_tails(examples, keys, repeated))
    tail_values = sorted({g["value"] for _, g in first_tails})
    if not tail_values or len(tail_values) > 4:
        return None

    candidates = []
    seen_terms = set()

    def _try_interior(active):
        if len(active) < len(keys) + 2 or len({y for _, y in active}) < 3:
            return
        poly = fit_linear(active, keys)
        if poly is None or poly["rank"] != poly["basis_size"]:
            return
        sig = tuple((c, tuple(t)) for c, t in poly["terms"])
        if sig in seen_terms:
            return
        seen_terms.add(sig)
        guarded = infer(examples, poly, predict)
        if guarded is not None:
            candidates.append(guarded)

    # Peel 1 tail (floor or ceiling clamp) and up to 2 tails (double-sided clamp, including same axis)
    for ret1, g1 in first_tails:
        _try_interior(ret1)
        used1 = set()
        if g1["low"] is not None:
            used1.add((g1["field"], "low"))
        if g1["high"] is not None:
            used1.add((g1["field"], "high"))
        rem_plateaus = [v for v in repeated if v != g1["value"]]
        for ret2, _ in _tails(ret1, keys, rem_plateaus, frozenset(used1)):
            _try_interior(ret2)

    if not candidates:
        return None
    # Pick shortest guard path; fail closed if two distinct minimal candidates disagree.
    candidates.sort(key=lambda r: (len(r["guards"]), len(r["terms"])))
    best = candidates[0]
    best_len = len(best["guards"])
    tied = [c for c in candidates[1:] if len(c["guards"]) == best_len]
    if tied:
        probe_pts = [x for x, _ in examples]
        per_key = {}
        for k in keys:
            vals = sorted({x[k] for x, _ in examples})
            extra = sorted({vals[0] - Fraction(1), vals[0], vals[len(vals) // 2], vals[-1], vals[-1] + Fraction(1)})
            per_key[k] = extra
            for v in extra:
                probe_pts.append(examples[0][0] | {k: v})
        if len(keys) >= 2:
            for i in range(len(keys)):
                for j in range(i + 1, len(keys)):
                    ki, kj = keys[i], keys[j]
                    for vi in (per_key[ki][0], per_key[ki][-1]):
                        for vj in (per_key[kj][0], per_key[kj][-1]):
                            probe_pts.append(examples[0][0] | {ki: vi, kj: vj})
        for other in tied:
            for pt in probe_pts:
                if apply(best, pt, predict(best, pt)) != apply(other, pt, predict(other, pt)):
                    return None
    return _snap_continuous_knees(best, examples, keys, predict)

