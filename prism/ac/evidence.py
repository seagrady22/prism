"""Report which returned fields are supported by the supplied AC examples, and probe empty space."""
from collections.abc import Mapping
from fractions import Fraction
from itertools import combinations, combinations_with_replacement
import math

from . import behavior
from .compiler import _format_terms, _polynomial, _record, _term, evaluate, formula
from .learning import _row, _same
from .syntax import _identity, combine


def assess(program, inputs, laws):
    """Check an exact typed input against the supplied laws, field by field.

    A verified field agrees with a declared observation. This says nothing
    about unobserved inputs or the correctness of the observation itself.
    """
    defaults, examples = combine(laws)
    if _identity(defaults) != _identity(program["defaults"]):
        raise ValueError("program and laws disagree on defaults")
    if isinstance(inputs, Mapping) and any(isinstance(v, float) for v in inputs.values()):
        raise ValueError("use an exact Fraction or integer instead of a float for AC evidence")
    raw = _row(inputs)
    key = _identity({**defaults, **raw})
    known = next((y for x, y in examples if _identity(x) == key), {})
    actual = evaluate(program, raw)
    for k, expected in known.items():
        if not _same(actual, k, expected):
            raise ValueError(f"program does not satisfy the supplied observation for {k}")
    return {
        "verified": {k: v for k, v in actual.items() if k in known},
        "predicted": {k: v for k, v in actual.items() if k not in known},
        "unknown": sorted(program["outputs"].keys() - actual.keys()),
    }


def _numeric_neighbors(values):
    """Return deterministic exact-rational empty-space values around observed numeric points."""
    uniq = sorted({v for v in values if type(v) is Fraction})
    if not uniq:
        return []
    seen = set(uniq)
    out = []

    def _add(val, kind):
        if val not in seen:
            seen.add(val)
            out.append((val, kind))

    # 1. Interior integer / midpoint gaps between observed points
    for a, b in zip(uniq, uniq[1:]):
        diff = b - a
        if diff > 1:
            _add(a + Fraction(1), "interior_gap")
        elif diff > 0:
            _add((a + b) / 2, "interior_midpoint")
    # 2. Zero origin if not yet observed
    if Fraction(0) not in seen:
        _add(Fraction(0), "origin_gap")
    # 3. Outer frontier steps just outside the observed hull (always step below 0 -> -1 too!)
    _add(uniq[-1] + Fraction(1), "frontier_high")
    _add(uniq[0] - Fraction(1), "frontier_low")
    return out


def _polynomial_nullspace(xs, keys, basis_size):
    """Return exact Fraction ghost polynomials g(x) vanishing on every observed row in ``xs``.

    Each returned ghost is a list of ``(Fraction, tuple_of_keys)`` terms that evaluates
    to 0 on all verified rows ``xs`` yet is non-zero in unmeasured empty space.
    """
    deg = next((d for d in (1, 2, 3) if math.comb(len(keys) + d, d) == basis_size), None)
    if deg is None or len(keys) > 6:
        return []
    terms = [t for d in range(deg + 1) for t in combinations_with_replacement(keys, d)]
    ncols = len(terms)
    pivots = {}
    for x in xs:
        if not all(type(x.get(k)) is Fraction for k in keys):
            return []
        vec = [_term(x, t) for t in terms]
        for j, piv in sorted(pivots.items()):
            if vec[j]:
                f = vec[j]
                vec = [a - f * b for a, b in zip(vec, piv)]
        j = next((i for i, v in enumerate(vec) if v), None)
        if j is not None:
            inv = Fraction(1, 1) / vec[j]
            pivots[j] = [v * inv for v in vec]
            for pj in list(pivots):
                if pj != j and pivots[pj][j]:
                    f = pivots[pj][j]
                    pivots[pj] = [a - f * b for a, b in zip(pivots[pj], pivots[j])]
    free = [j for j in range(ncols) if j not in pivots]
    ghosts = []
    for fcol in free:
        sol = [Fraction(0)] * ncols
        sol[fcol] = Fraction(1)
        for pj, prow in pivots.items():
            sol[pj] = -prow[fcol]
        ghosts.append([(c, t) for c, t in zip(sol, terms) if c])
    return ghosts


def _exact_rational_sqrt(q: Fraction):
    """Return exact Fraction sqrt(q) if q >= 0 is a rational square, else None."""
    if q < 0:
        return None
    if q == 0:
        return Fraction(0)
    sn = math.isqrt(q.numerator)
    sd = math.isqrt(q.denominator)
    if sn * sn == q.numerator and sd * sd == q.denominator:
        return Fraction(sn, sd)
    return None


def _solve_rational_pole_axis(den_terms, anchor_row, axis):
    """Solve denominator Q(anchor with x[axis] = t) == 0 for exact rational roots t (deg <= 2)."""
    a = Fraction(0)
    b = Fraction(0)
    c = Fraction(0)
    for coeff_s, tkeys in den_terms:
        coeff = Fraction(coeff_s)
        deg_ax = 0
        other_prod = Fraction(1)
        for tk in tkeys:
            if tk == axis:
                deg_ax += 1
            else:
                v = anchor_row.get(tk)
                if type(v) is not Fraction:
                    return []
                other_prod *= v
        if deg_ax == 0:
            c += coeff * other_prod
        elif deg_ax == 1:
            b += coeff * other_prod
        elif deg_ax == 2:
            a += coeff * other_prod
        else:
            return []
    if a == 0:
        if b == 0:
            return []
        return [-c / b]
    disc = b * b - 4 * a * c
    sq = _exact_rational_sqrt(disc)
    if sq is None:
        return []
    r1 = (-b - sq) / (2 * a)
    r2 = (-b + sq) / (2 * a)
    return [r1] if r1 == r2 else [r1, r2]


def _active_rule(rule, full_row):
    """Resolve the active leaf rule executed for ``full_row`` through any ``select`` wrappers."""
    cur = rule
    while isinstance(cur, dict) and cur.get("form") == "select":
        choice = behavior.execute(cur["selector"], _record(full_row)).get("result")
        if choice not in ("previous", "revised"):
            return None
        cur = cur.get(choice)
    return cur


def _leaf_rules(rule):
    """Yield underlying symbolic leaf rules, unwrapping any nested ``select`` rules."""
    if not isinstance(rule, dict):
        return
    if rule.get("form") == "select":
        yield from _leaf_rules(rule.get("previous"))
        yield from _leaf_rules(rule.get("revised"))
    else:
        yield rule


def probe_empty_space(program, laws, *, prior=None, limit=8, max_candidates=256):
    """Synthesize minimal unobserved inputs in the empty space around verified AC examples.

    Imagines the space *between* and *just outside* verified observations (1-feature
    Cartesian swaps, interior gaps, and hull frontier steps) to surface:
      1. Exact distinguishing probes where ``prior`` and ``program`` disagree (if ``prior`` is given),
      2. Uncovered ``unknown`` holes where ``program`` cannot yet emit an output, and
      3. Closest unseen ``predicted`` probes outside the verified support.

    Pure exact-rational (Fraction / AC scalar), deterministic, bounded, zero side effects.
    """
    if limit < 1:
        raise ValueError("limit must be positive")
    defaults, examples = combine(laws)
    if _identity(defaults) != _identity(program["defaults"]):
        raise ValueError("program and laws disagree on defaults")
    if not examples:
        return []

    verified_keys = {_identity(x) for x, _ in examples}
    fields = sorted({k for x, _ in examples for k in x})
    observed_by_field = {k: [] for k in fields}
    for x, _ in examples:
        for k in fields:
            if k in x and x[k] not in observed_by_field[k]:
                observed_by_field[k].append(x[k])

    # Track observed output sign bounds (non-negative / non-positive) to flag empty-space regime flips
    out_sign_bounds = {}
    for k in program["outputs"]:
        vals = [y[k] for _, y in examples if k in y and type(y[k]) is Fraction]
        if len(vals) >= 2:
            out_sign_bounds[k] = (min(vals), max(vals))

    # Compute exact nullspace ghost polynomials per active underdetermined polynomial leaf
    # (routing examples through any `select` selector so sibling branches never cross-contaminate).
    nullspace_ghosts = {}
    for out_name, top_rule in sorted(program["outputs"].items()):
        by_leaf = {}
        for x, y in examples:
            if out_name not in y:
                continue
            leaf = _active_rule(top_rule, x)
            if isinstance(leaf, dict) and leaf.get("form") == "polynomial" and leaf.get("rank", 0) < leaf.get("basis_size", 0):
                by_leaf.setdefault(id(leaf), (leaf, []))[1].append(x)
        leaf_map = {}
        for lid, (leaf, xs) in by_leaf.items():
            pkeys = sorted({k for x in xs for k in x})
            gs = _polynomial_nullspace(xs, pkeys, leaf["basis_size"])
            if gs:
                leaf_map[lid] = (pkeys, gs)
        if leaf_map:
            nullspace_ghosts[out_name] = (top_rule, leaf_map)

    candidates = []
    seen_cand = set(verified_keys)

    def _register(row, kind, anchor_idx):
        if len(candidates) >= max_candidates:
            return
        full = {**defaults, **row}
        ident = _identity(full)
        if ident in seen_cand:
            return
        seen_cand.add(ident)
        candidates.append((row, kind, anchor_idx))

    # Stage 0: Exact guard-knee & piecewise algebraic-hinge probes (including inside learned `select` rules)
    for out_name, top_rule in sorted(program["outputs"].items()):
        for rule in _leaf_rules(top_rule):
            if rule.get("form") == "piecewise":
                pf = rule.get("field")
                if isinstance(pf, str) and pf in observed_by_field:
                    anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and pf in x), None)
                    if anchor is not None:
                        _register({**examples[anchor][0], pf: Fraction(rule["threshold"])}, "hinge_knee", anchor)
                        if "high_threshold" in rule:
                            _register({**examples[anchor][0], pf: Fraction(rule["high_threshold"])}, "hinge_knee", anchor)
                continue
            if rule.get("form") == "minmax":
                # Exact crease hyperplane L_left(x) - L_right(x) = 0 -> find an UNSEEN empty-space point on the crease
                diff = {}
                for c, t in rule.get("left") or []:
                    key = t[0] if len(t) == 1 else None
                    diff[key] = diff.get(key, Fraction(0)) + Fraction(c)
                for c, t in rule.get("right") or []:
                    key = t[0] if len(t) == 1 else None
                    diff[key] = diff.get(key, Fraction(0)) - Fraction(c)
                ax_terms = sorted((k, v) for k, v in diff.items() if k is not None and v != 0)
                if ax_terms and all(k in observed_by_field for k, _ in ax_terms):
                    c0 = diff.get(None, Fraction(0))
                    k_solve, c_solve = ax_terms[0]
                    placed = False
                    # 1. Try existing anchors along each crease variable until one lands in empty space
                    for k_try, c_try in ax_terms:
                        for idx, (ex_x, ex_y) in enumerate(examples):
                            if out_name not in ex_y or not all(type(ex_x.get(k)) is Fraction for k, _ in ax_terms):
                                continue
                            rest_sum = c0 + sum((c * ex_x[k] for k, c in ax_terms if k != k_try), Fraction(0))
                            x_star = -rest_sum / c_try
                            cand = {**ex_x, k_try: x_star}
                            if _identity({**defaults, **cand}) not in seen_cand:
                                _register(cand, "hinge_knee", idx)
                                placed = True
                                break
                        if placed:
                            break
                    # 2. If the entire verified grid covers single-axis cuts (e.g. diagonal spot == strike),
                    #    step one secondary axis past its frontier and solve onto the unseen crease extension
                    if not placed and len(ax_terms) >= 2:
                        k_sec = ax_terms[1][0]
                        anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and all(type(x.get(k)) is Fraction for k, _ in ax_terms)), None)
                        if anchor is not None:
                            sec_vals = [v for v in observed_by_field[k_sec] if type(v) is Fraction]
                            base = {**examples[anchor][0], k_sec: max(sec_vals) + Fraction(1)}
                            rest_sum = c0 + sum((c * base[k] for k, c in ax_terms if k != k_solve), Fraction(0))
                            base[k_solve] = -rest_sum / c_solve
                            _register(base, "hinge_knee", anchor)
                continue
            if rule.get("form") == "predicate":
                op = rule.get("op")
                if op == "interval":
                    pf = rule.get("field")
                    if isinstance(pf, str) and pf in observed_by_field:
                        lo = Fraction(rule["low"])
                        hi = Fraction(rule["high"])
                        vals = sorted({x[pf] for x, y in examples if out_name in y and type(x.get(pf)) is Fraction})
                        below = [v for v in vals if v < lo]
                        above = [v for v in vals if v > hi]
                        if below:
                            anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and x.get(pf) == lo), None)
                            if anchor is not None:
                                probe_v = (lo - Fraction(1)) if (lo - below[-1]) > 1 else (below[-1] + lo) / 2
                                _register({**examples[anchor][0], pf: probe_v}, "interval_wall", anchor)
                        if above:
                            anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and x.get(pf) == hi), None)
                            if anchor is not None:
                                probe_v = (hi + Fraction(1)) if (above[0] - hi) > 1 else (hi + above[0]) / 2
                                _register({**examples[anchor][0], pf: probe_v}, "interval_wall", anchor)
                elif op in ("ge", "le"):
                    pf = rule.get("field")
                    if isinstance(pf, str) and pf in observed_by_field:
                        thr = Fraction(rule["threshold"])
                        vals = sorted({x[pf] for x, y in examples if out_name in y and type(x.get(pf)) is Fraction})
                        anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and x.get(pf) == thr), None)
                        if anchor is not None:
                            if op == "ge":
                                below = [v for v in vals if v < thr]
                                if below:
                                    _register({**examples[anchor][0], pf: (below[-1] + thr) / 2}, "threshold_gap", anchor)
                            else:
                                above = [v for v in vals if v > thr]
                                if above:
                                    _register({**examples[anchor][0], pf: (thr + above[0]) / 2}, "threshold_gap", anchor)
                elif op in ("eq_zero", "ne_zero", "le_zero", "lt_zero"):
                    vterms = [(Fraction(c), t[0]) for c, t in (rule.get("terms") or []) if len(t) == 1 and Fraction(c) != 0]
                    want = (op in ("eq_zero", "le_zero"))
                    if len(vterms) >= 2 and all(k in observed_by_field for _, k in vterms):
                        if op in ("le_zero", "lt_zero"):
                            on_plane = [
                                (i, x) for i, (x, y) in enumerate(examples)
                                if out_name in y and all(type(x.get(k)) is Fraction for _, k in vterms)
                                and _polynomial(rule, x) == 0
                            ]
                        else:
                            on_plane = [
                                (i, x) for i, (x, y) in enumerate(examples)
                                if out_name in y and y[out_name] is want and all(type(x.get(k)) is Fraction for _, k in vterms)
                            ]
                        if on_plane:
                            (ca, ka), (cb, kb) = vterms[0], vterms[1]
                            da_f, db_f = cb, -ca
                            lcm_d = math.lcm(da_f.denominator, db_f.denominator)
                            da_i, db_i = int(da_f * lcm_d), int(db_f * lcm_d)
                            g_d = math.gcd(abs(da_i), abs(db_i)) or 1
                            da_i, db_i = da_i // g_d, db_i // g_d
                            if da_i < 0:
                                da_i, db_i = -da_i, -db_i
                            anchor_i, anchor_x = max(on_plane, key=lambda item: item[1][ka])
                            _register(
                                {**anchor_x, ka: anchor_x[ka] + Fraction(da_i), kb: anchor_x[kb] + Fraction(db_i)},
                                "hyperplane_witness",
                                anchor_i,
                            )
                        elif op in ("le_zero", "lt_zero"):
                            # No verified lattice point lies on the boundary c0 + sum c_k*x_k == 0
                            # (e.g., Nyquist 2*f_sig < f_s on odd f_s): solve directly onto the unseen rational plane.
                            near_rows = [
                                (i, x, abs(_polynomial(rule, x)))
                                for i, (x, y) in enumerate(examples)
                                if out_name in y and all(type(x.get(k)) is Fraction for _, k in vterms)
                            ]
                            if near_rows:
                                anchor_i, anchor_x, _ = min(near_rows, key=lambda item: (item[2], item[0]))
                                c0 = sum((Fraction(c) for c, t in (rule.get("terms") or []) if not t), Fraction(0))
                                ca, ka = vterms[0]
                                rest = c0 + sum((c * anchor_x[k] for c, k in vterms[1:]), Fraction(0))
                                _register({**anchor_x, ka: -rest / ca}, "hyperplane_witness", anchor_i)
                elif op in ("abs_le", "abs_lt"):
                    lk, rk, radk = rule.get("left"), rule.get("right"), rule.get("radius")
                    if isinstance(lk, str) and isinstance(radk, str) and lk in observed_by_field and radk in observed_by_field:
                        if isinstance(rk, str) and rk in observed_by_field:
                            true_rows = [
                                (i, x) for i, (x, y) in enumerate(examples)
                                if out_name in y and y[out_name] is True
                                and all(type(x.get(k)) is Fraction for k in (lk, rk, radk))
                            ]
                            if true_rows:
                                anchor_i, anchor_x = max(
                                    true_rows,
                                    key=lambda item: (abs(item[1][lk] - item[1][rk]) - item[1][radk], item[1][lk]),
                                )
                                max_l = max(v for v in observed_by_field[lk] if type(v) is Fraction)
                                shift = max_l - anchor_x[lk] + Fraction(1)
                                _register(
                                    {**anchor_x, lk: anchor_x[lk] + shift, rk: anchor_x[rk] + shift},
                                    "tolerance_wall",
                                    anchor_i,
                                )
                                _register(
                                    {**anchor_x, lk: anchor_x[rk] + anchor_x[radk] + Fraction(1, 2)},
                                    "tolerance_wall",
                                    anchor_i,
                                )
                        elif rk is None:
                            true_rows = [
                                (i, x) for i, (x, y) in enumerate(examples)
                                if out_name in y and y[out_name] is True
                                and all(type(x.get(k)) is Fraction for k in (lk, radk))
                            ]
                            if true_rows:
                                anchor_i, anchor_x = max(
                                    true_rows,
                                    key=lambda item: (abs(item[1][lk]) - item[1][radk], item[1][radk]),
                                )
                                max_rad = max(v for v in observed_by_field[radk] if type(v) is Fraction)
                                _register(
                                    {**anchor_x, radk: max_rad + Fraction(1), lk: max_rad + Fraction(1)},
                                    "tolerance_wall",
                                    anchor_i,
                                )
                                _register(
                                    {**anchor_x, lk: anchor_x[radk] + Fraction(1, 2)},
                                    "tolerance_wall",
                                    anchor_i,
                                )
                elif op in ("bool_and", "bool_or"):
                    lits = rule.get("literals") or []
                    lkeys = [k for k, _ in lits]
                    if len(lits) >= 2 and all(k in observed_by_field for k in lkeys):
                        target_y = (op == "bool_and")
                        anchor = next(
                            (i for i, (x, y) in enumerate(examples)
                             if out_name in y and y[out_name] is target_y and all(type(x.get(k)) is bool for k in lkeys)),
                            None,
                        )
                        if anchor is None:
                            anchor = next(
                                (i for i, (x, y) in enumerate(examples)
                                 if out_name in y and all(type(x.get(k)) is bool for k in lkeys)),
                                None,
                            )
                        if anchor is not None:
                            base = dict(examples[anchor][0])
                            for k, pol in lits:
                                base[k] = pol if op == "bool_and" else (not pol)
                            emitted = 0
                            for r in range(2, len(lits) + 1):
                                for flip_sub in combinations(lits, r):
                                    cand = dict(base)
                                    for k, pol in flip_sub:
                                        cand[k] = (not pol) if op == "bool_and" else pol
                                    if _identity({**defaults, **cand}) not in seen_cand:
                                        _register(cand, "compound_fault", anchor)
                                        emitted += 1
                                        if emitted >= 2:
                                            break
                                if emitted >= 2:
                                    break
                continue
            if rule.get("form") == "rational":
                den = rule.get("denominator") or []
                d_keys = sorted({tk for _, tkeys in den for tk in tkeys})
                if d_keys and all(dk in observed_by_field for dk in d_keys):
                    for ax in d_keys:
                        emitted_for_ax = 0
                        for idx, (ex_x, ex_y) in enumerate(examples):
                            if out_name not in ex_y or not all(type(ex_x.get(dk)) is Fraction for dk in d_keys):
                                continue
                            roots = _solve_rational_pole_axis(den, ex_x, ax)
                            if not roots:
                                continue
                            for rt in roots:
                                _register({**ex_x, ax: rt}, "rational_pole", idx)
                            emitted_for_ax += 1
                            if emitted_for_ax >= 2:
                                break
                continue
            if rule.get("form") in ("mod_affine", "div_affine"):
                mf = rule.get("modulus_field")
                if isinstance(mf, str) and mf in observed_by_field:
                    anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and mf in x), None)
                    if anchor is not None:
                        _register({**examples[anchor][0], mf: Fraction(0)}, "mod_pole", anchor)
                continue
            if rule.get("form") != "guarded":
                continue
            for g in rule.get("guards") or []:
                gf = g.get("field")
                if isinstance(gf, str) and gf in observed_by_field:
                    vals = sorted({x[gf] for x, y in examples if out_name in y and type(x.get(gf)) is Fraction})
                    val_set = set(vals)
                    fallback = next((i for i, (x, y) in enumerate(examples) if out_name in y and gf in x), None)
                    if fallback is None:
                        continue
                    if g.get("high") is not None:
                        hi = g["high"]
                        anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and x.get(gf) == hi), fallback)
                        if hi not in val_set:
                            _register({**examples[anchor][0], gf: hi}, "guard_knee", anchor)
                        else:
                            above = [v for v in vals if v > hi]
                            if above:
                                mid = (hi + above[0]) / 2
                                _register({**examples[anchor][0], gf: mid}, "guard_knee", anchor)
                    if g.get("low") is not None:
                        lo = g["low"]
                        anchor = next((i for i, (x, y) in enumerate(examples) if out_name in y and x.get(gf) == lo), fallback)
                        if lo not in val_set:
                            _register({**examples[anchor][0], gf: lo}, "guard_knee", anchor)
                        else:
                            below = [v for v in vals if v < lo]
                            if below:
                                mid = (below[-1] + lo) / 2
                                _register({**examples[anchor][0], gf: mid}, "guard_knee", anchor)
                elif gf is None:
                    # Multi-variable linear expression guard (`L(x) < lo` or `L(x) > hi`):
                    # solve `L(anchor with x[ka] = t) == bound` directly onto an unseen crease point.
                    lin_coeffs = {}
                    lin_c0 = Fraction(0)
                    is_linear = True
                    for c_s, tkeys in rule.get("terms") or ():
                        if len(tkeys) == 0:
                            lin_c0 += Fraction(c_s)
                        elif len(tkeys) == 1:
                            lin_coeffs[tkeys[0]] = lin_coeffs.get(tkeys[0], Fraction(0)) + Fraction(c_s)
                        else:
                            is_linear = False
                            break
                    lin_axes = [k for k, cv in sorted(lin_coeffs.items()) if cv != 0]
                    emitted_exact = False
                    if is_linear and len(lin_axes) >= 2 and all(k in observed_by_field for k in lin_axes):
                        ka, kb = lin_axes[0], lin_axes[1]
                        ca = lin_coeffs[ka]
                        anchor = next(
                            (i for i, (x, y) in enumerate(examples)
                             if out_name in y and all(type(x.get(k)) is Fraction for k in lin_axes)),
                            None,
                        )
                        if anchor is not None:
                            ax_row = examples[anchor][0]
                            max_kb = max(v for v in observed_by_field[kb] if type(v) is Fraction)
                            for bound in (g.get("low"), g.get("high")):
                                if bound is None:
                                    continue
                                cand_base = {**ax_row, kb: max_kb + Fraction(1)}
                                rest = lin_c0 + sum(
                                    (lin_coeffs[k] * cand_base[k] for k in lin_axes if k != ka),
                                    Fraction(0),
                                )
                                cand = {**cand_base, ka: (bound - rest) / ca}
                                if _identity({**defaults, **cand}) not in seen_cand:
                                    _register(cand, "guard_knee", anchor)
                                    emitted_exact = True
                    if not emitted_exact:
                        # Fallback for nonlinear polynomial-value guards: bisect adjacent transitions
                        gval = g.get("value")
                        by_axis = {}
                        for idx, (x, y) in enumerate(examples):
                            if out_name not in y:
                                continue
                            for k0 in fields:
                                if type(x.get(k0)) is not Fraction:
                                    continue
                                rest_key = (k0, tuple((k, x[k]) for k in fields if k != k0 and k in x))
                                by_axis.setdefault(rest_key, []).append((idx, x, y[out_name]))
                        for (k0, _), group in by_axis.items():
                            if len(group) < 2:
                                continue
                            group.sort(key=lambda item: item[1][k0])
                            for (i1, x1, y1), (_, x2, y2) in zip(group, group[1:]):
                                if (y1 == gval) != (y2 == gval):
                                    mid = (x1[k0] + x2[k0]) / 2
                                    _register({**x1, k0: mid}, "guard_knee", i1)

    # Round-robin across input schemas so one large multi-variable law (e.g. 81-row KCL grid)
    # can never exhaust max_candidates before smaller sibling laws get Stage 1/2 probes.
    schema_groups = []
    schema_pos = {}
    for idx, (x, y) in enumerate(examples):
        skey = tuple(sorted(x.keys()))
        if skey not in schema_pos:
            schema_pos[skey] = len(schema_groups)
            schema_groups.append([])
        schema_groups[schema_pos[skey]].append((idx, x))
    interleaved = []
    max_g = max((len(g) for g in schema_groups), default=0)
    for pos in range(max_g):
        for g in schema_groups:
            if pos < len(g):
                interleaved.append(g[pos])

    # Stage 1: 1-coordinate Cartesian swaps between verified observations (unseen combinations)
    for idx, x in interleaved:
        for k in fields:
            if k not in x:
                continue
            for val in observed_by_field[k]:
                if val != x[k]:
                    _register({**x, k: val}, "cartesian_swap", idx)

    # Stage 2: Interior gaps & hull frontier steps along each numeric axis
    for idx, x in interleaved:
        for k in fields:
            if k not in x or type(x[k]) is not Fraction:
                continue
            for val, kind in _numeric_neighbors(observed_by_field[k]):
                _register({**x, k: val}, kind, idx)

    scored = []
    kind_rank = {
        "hinge_knee": 0,
        "guard_knee": 0,
        "interval_wall": 0,
        "rational_pole": 0,
        "mod_pole": 0,
        "hyperplane_witness": 1,
        "tolerance_wall": 1,
        "compound_fault": 1,
        "origin_gap": 2,
        "cartesian_swap": 3,
        "interior_gap": 4,
        "frontier_high": 5,
        "frontier_low": 6,
        "threshold_gap": 6,
        "interior_midpoint": 7,
    }
    for row, kind, anchor_idx in candidates:
        rep = assess(program, row, laws)
        prior_out = evaluate(prior, row) if prior is not None else None
        divergent = {}
        if prior_out is not None:
            all_keys = sorted(set(program["outputs"]) | set(prior["outputs"]))
            for k in all_keys:
                cur_has = k in rep["predicted"] or k in rep["verified"]
                cur_val = rep["verified"].get(k, rep["predicted"].get(k))
                pri_has = k in prior_out
                pri_val = prior_out.get(k)
                if cur_has != pri_has or (cur_has and not _same(prior_out, k, cur_val)):
                    divergent[k] = {"prior": pri_val if pri_has else None, "current": cur_val if cur_has else None}

        # Separate true in-domain rule holes (all required bindings present, yet output unknown)
        # from schema-inapplicable outputs in multi-law domains (like echo.ac).
        provided = set(defaults) | set(row)
        bindings = program.get("bindings") or {}
        unknown_holes = [
            k for k in rep["unknown"]
            if set(bindings.get(k) or ()).issubset(provided)
        ]

        # Flag pure algebraic sign inversions (e.g., all verified y >= 0, yet predicted y < 0:
        # hyperbolic geometry (4,5) -> vertices=-10, or valence overflow H4O -> dbe=-1!)
        sign_inversions = []
        for k, pred_v in sorted(rep["predicted"].items()):
            if type(pred_v) is not Fraction or k not in out_sign_bounds:
                continue
            lo_y, hi_y = out_sign_bounds[k]
            if (lo_y >= 0 and pred_v < 0) or (hi_y <= 0 and pred_v > 0):
                sign_inversions.append(k)

        # Flag empty-space probes that strictly raise polynomial rank by killing a nullspace ghost g(x) != 0
        # on the exact leaf rule active at `full_row`.
        full_row = {**defaults, **row}
        rank_raisers = []
        for out_k, (top_rule, leaf_map) in nullspace_ghosts.items():
            active = _active_rule(top_rule, full_row)
            entry_g = leaf_map.get(id(active)) if active is not None else None
            if entry_g is None:
                continue
            pkeys, ghosts = entry_g
            if all(type(full_row.get(pk)) is Fraction for pk in pkeys):
                if any(sum((c * _term(full_row, t) for c, t in g), Fraction(0)) != 0 for g in ghosts):
                    rank_raisers.append(out_k)

        # Priority: (0) distinguishing vs prior, (1) true unknown holes (poles),
        # (2) behavioral regime transitions (non-smooth guard/hinge kinks & sign inversions),
        # (3) nullspace rank-raising ghost-killers, (4) smooth empty-space extrapolation
        is_kink = kind in ("guard_knee", "hinge_knee")
        tier = (
            0 if divergent
            else (1 if unknown_holes
                  else (2 if (is_kink or sign_inversions)
                        else (3 if rank_raisers else 4)))
        )
        priority = (
            tier,
            kind_rank.get(kind, 9),
            anchor_idx,
            _identity(row),
        )
        entry = {
            "inputs": row,
            "kind": kind,
            "predicted": rep["predicted"],
            "unknown": rep["unknown"],
            "unknown_holes": unknown_holes,
            "sign_inversions": sign_inversions,
            "rank_raisers": rank_raisers,
        }
        if prior is not None:
            entry["distinguishes"] = bool(divergent)
            entry["divergent"] = divergent
        scored.append((priority, entry))

    scored.sort(key=lambda item: item[0])
    # Diversify top-limit probes across distinct structural anomaly signatures
    # (1st witness of every distinct pole / knee / sign-flip / rank-raiser / distinguishing class first,
    # then backfill in exact priority order) so one repeated pole never hides other boundaries.
    picked = []
    overflow = []
    seen_sigs = set()
    for _, entry in scored:
        if entry["kind"] in ("guard_knee", "hinge_knee", "interval_wall", "threshold_gap", "hyperplane_witness", "tolerance_wall"):
            sig = (entry["kind"], _identity(entry["inputs"]))
        elif entry["unknown_holes"]:
            sig = (
                "pole",
                _identity(entry["inputs"]) if len(entry["inputs"]) == 1 else tuple(sorted(entry["inputs"].keys())),
                tuple(entry["unknown_holes"]),
                tuple(entry["sign_inversions"]),
                bool(entry.get("distinguishes")),
            )
        else:
            sig = (
                entry["kind"],
                tuple(sorted(entry["inputs"].keys())),
                tuple(entry["unknown_holes"]),
                tuple(entry["sign_inversions"]),
                tuple(entry["rank_raisers"]),
                bool(entry.get("distinguishes")),
            )
        if sig not in seen_sigs:
            seen_sigs.add(sig)
            picked.append(entry)
            if len(picked) >= limit:
                return picked
        else:
            overflow.append(entry)
    return (picked + overflow)[:limit]


def _tree_stats(node):
    """Return (total_nodes, test_nodes, equality_tests) for a behavior decision tree."""
    if not isinstance(node, dict):
        return 1, 0, 0
    if "test" not in node:
        return 1, 0, 0
    test = node.get("test") or []
    is_eq = 1 if (isinstance(test, list) and test and test[0] == "equals") else 0
    total = 1
    tests = 1
    eqs = is_eq
    for br in node.get("branches") or []:
        t, ts, e = _tree_stats(br)
        total += t
        tests += ts
        eqs += e
    return total, tests, eqs


def _rule_stats(rule):
    """Return exact structural complexity stats for one compiled AC output rule."""
    form = rule.get("form")
    if form == "polynomial":
        terms = max(1, len(rule.get("terms") or []))
        return {
            "form": form,
            "nodes": terms,
            "decision_tests": 0,
            "equality_tests": 0,
            "full_rank": bool(rule.get("rank") == rule.get("basis_size")),
        }
    if form == "guarded":
        terms = max(1, len(rule.get("terms") or []))
        n_guards = len(rule.get("guards") or [])
        return {
            "form": form,
            "nodes": terms + n_guards,
            "decision_tests": n_guards,
            "equality_tests": 0,
            "full_rank": bool(rule.get("rank") == rule.get("basis_size")),
        }
    if form == "rational":
        nodes = max(1, len(rule.get("numerator") or [])) + max(1, len(rule.get("denominator") or []))
        return {"form": form, "nodes": nodes, "decision_tests": 0, "equality_tests": 0, "full_rank": True}
    if form in ("mod_affine", "div_affine"):
        nodes = max(1, len(rule.get("terms") or [])) + 1
        return {"form": form, "nodes": nodes, "decision_tests": 0, "equality_tests": 0, "full_rank": True}
    if form in ("piecewise", "minmax"):
        if form == "piecewise" and "mid" in rule:
            nodes = max(1, len(rule.get("left") or [])) + max(1, len(rule.get("mid") or [])) + max(1, len(rule.get("right") or [])) + 2
            return {"form": form, "nodes": nodes, "decision_tests": 2, "equality_tests": 0, "full_rank": True}
        nodes = max(1, len(rule.get("left") or [])) + max(1, len(rule.get("right") or [])) + 1
        return {"form": form, "nodes": nodes, "decision_tests": 1, "equality_tests": 0, "full_rank": True}
    if form == "predicate":
        if rule.get("op") in ("bool_and", "bool_or"):
            n_lit = max(1, len(rule.get("literals") or []))
            return {"form": form, "nodes": n_lit, "decision_tests": n_lit, "equality_tests": 0, "full_rank": True}
        if rule.get("op") in ("eq_zero", "ne_zero", "le_zero", "lt_zero"):
            return {"form": form, "nodes": max(1, len(rule.get("terms") or [])), "decision_tests": 1, "equality_tests": 0, "full_rank": True}
        if rule.get("op") == "interval":
            return {"form": form, "nodes": 3, "decision_tests": 2, "equality_tests": 0, "full_rank": True}
        if rule.get("op") in ("ge", "le"):
            return {"form": form, "nodes": 2, "decision_tests": 1, "equality_tests": 0, "full_rank": True}
        return {"form": form, "nodes": 3, "decision_tests": 1, "equality_tests": 0, "full_rank": True}
    if form == "dispatch":
        nodes = max(1, len(rule.get("cases") or []))
        return {"form": form, "nodes": nodes, "decision_tests": len(rule.get("cat_keys") or []), "equality_tests": 0, "full_rank": True}
    if form in ("remainder", "quotient"):
        nodes = 3 if rule.get("offset", 0) else 2
        return {"form": form, "nodes": nodes, "decision_tests": 0, "equality_tests": 0, "full_rank": True}
    if form == "decision":
        tree = (rule.get("program") or {}).get("tree")
        total, tests, eqs = _tree_stats(tree)
        return {"form": form, "nodes": total, "decision_tests": tests, "equality_tests": eqs, "full_rank": True}
    if form == "select":
        st_t, st_ts, st_eq = _tree_stats((rule.get("selector") or {}).get("tree"))
        prev = _rule_stats(rule["previous"])
        rev = _rule_stats(rule["revised"])
        return {
            "form": form,
            "nodes": st_t + prev["nodes"] + rev["nodes"],
            "decision_tests": st_ts + prev["decision_tests"] + rev["decision_tests"],
            "equality_tests": st_eq + prev["equality_tests"] + rev["equality_tests"],
            "full_rank": bool(prev["full_rank"] and rev["full_rank"]),
        }
    return {"form": str(form), "nodes": 1, "decision_tests": 0, "equality_tests": 0, "full_rank": False}


def rule_compression(program, laws):
    """Measure exact MDL/compression ratio (verified_records / rule_nodes) per output.

    Mechanically separates true compressing laws (O(1) formula or invariant leaf across
    many observations) from memorizing lookup chains (O(N) equality branches growing with
    each new example) and underdetermined fits (rank < basis_size).
    """
    _, examples = combine(laws)
    counts = {k: 0 for k in program["outputs"]}
    for _, y in examples:
        for k in y:
            if k in counts:
                counts[k] += 1

    outputs = {}
    for k, rule in sorted(program["outputs"].items()):
        rec = counts.get(k, 0)
        st = _rule_stats(rule)
        nodes = max(1, st["nodes"])
        ratio = round(rec / nodes, 2)
        if rec <= 1 or (st["form"] == "polynomial" and not st["full_rank"]):
            posture = "UNDERDETERMINED"
        elif st["form"] in ("decision", "select") and st["equality_tests"] >= max(3, rec // 3):
            posture = "MEMORIZING_CHAIN"
        elif st["form"] in ("polynomial", "guarded", "rational", "mod_affine", "div_affine", "piecewise", "minmax", "predicate", "dispatch", "remainder", "quotient") or (
            st["decision_tests"] == 0 and rec >= 2
        ) or ratio >= 2.0:
            posture = "COMPRESSING_LAW"
        else:
            posture = "BOUNDARY_RULE"
        outputs[k] = {
            "form": st["form"],
            "records": rec,
            "nodes": nodes,
            "decision_tests": st["decision_tests"],
            "equality_tests": st["equality_tests"],
            "full_rank": st["full_rank"],
            "compression_ratio": ratio,
            "posture": posture,
        }
    return {
        "total_records": len(examples),
        "outputs": outputs,
        "memorizing_outputs": [k for k, v in outputs.items() if v["posture"] == "MEMORIZING_CHAIN"],
        "underdetermined_outputs": [k for k, v in outputs.items() if v["posture"] == "UNDERDETERMINED"],
    }


def output_invariants(program, laws, *, empty_limit=24):
    """Discover exact affine conservation laws across co-occurring numeric outputs.

    Uses exact ``Fraction`` RREF over ``[1, y_1, ..., y_m]`` for each over-determined
    output schema (``len(rows) >= len(varying) + 2``), keeps only multi-output
    identities (``>= 2`` non-zero output coefficients), and filters out grid
    coincidences by verifying every candidate invariant against ``probe_empty_space``.
    """
    _, examples = combine(laws)
    by_schema = {}
    by_bool_schema = {}
    for x, y in examples:
        nkeys = tuple(sorted(k for k, v in y.items() if type(v) is Fraction))
        if len(nkeys) >= 2:
            by_schema.setdefault(nkeys, []).append((x, y))
        bkeys = tuple(sorted(k for k, v in y.items() if type(v) is bool))
        if len(bkeys) >= 2:
            by_bool_schema.setdefault(bkeys, []).append((x, y))
    if not by_schema and not by_bool_schema:
        return []

    probes = probe_empty_space(program, laws, limit=empty_limit)
    schema_probe_cache = {}

    def _probes_for_outputs(target_outs):
        matched = [
            pr for pr in probes
            if all(k in (pr.get("predicted") or {}) for k in target_outs)
        ]
        if len(matched) >= 6:
            return matched
        law_idxs = tuple(
            i for i, law in enumerate(laws)
            if any(any(k in y for k in target_outs) for _, y in law.cases)
        )
        if not law_idxs:
            return matched
        if law_idxs not in schema_probe_cache:
            sub_laws = [laws[i] for i in law_idxs]
            schema_probe_cache[law_idxs] = probe_empty_space(program, sub_laws, limit=max(12, empty_limit // 2))
        seen_id = {_identity(pr["inputs"]) for pr in matched}
        out_p = list(matched)
        for pr in schema_probe_cache[law_idxs]:
            ident = _identity(pr["inputs"])
            if ident not in seen_id and all(k in (pr.get("predicted") or {}) for k in target_outs):
                seen_id.add(ident)
                out_p.append(pr)
        return out_p

    invariants = []
    seen_eqs = set()

    for nkeys, rows in sorted(by_schema.items()):
        varying = [k for k in nkeys if len({y[k] for _, y in rows}) >= 2]
        if len(varying) < 2 or len(rows) < len(varying) + 2:
            continue
        ncols = 1 + len(varying)
        pivots = {}
        for _, y in rows:
            vec = [Fraction(1)] + [y[k] for k in varying]
            for j, piv in sorted(pivots.items()):
                if vec[j]:
                    f = vec[j]
                    vec = [a - f * b for a, b in zip(vec, piv)]
            j = next((i for i, v in enumerate(vec) if v), None)
            if j is not None:
                inv = Fraction(1, 1) / vec[j]
                pivots[j] = [v * inv for v in vec]
                for pj in list(pivots):
                    if pj != j and pivots[pj][j]:
                        f = pivots[pj][j]
                        pivots[pj] = [a - f * b for a, b in zip(pivots[pj], pivots[j])]
        free = [j for j in range(ncols) if j not in pivots]
        raw_basis = []
        for fcol in free:
            sol = [Fraction(0)] * ncols
            sol[fcol] = Fraction(1)
            for pj, prow in pivots.items():
                sol[pj] = -prow[fcol]
            if sum(1 for c in sol[1:] if c != 0) < 2:
                continue
            lcm = 1
            for v in sol:
                lcm = math.lcm(lcm, v.denominator)
            ints = [int(v * lcm) for v in sol]
            g = 0
            for iv in ints:
                g = math.gcd(g, abs(iv))
            if g > 1:
                ints = [iv // g for iv in ints]
            raw_basis.append(ints)

        # Invertible minimal-L1 basis reduction over Q so multi-D conservation spaces
        # surface canonical laws directly (e.g. `geno_aa_dom + geno_aa_rec + geno_het = 1`).
        if len(raw_basis) >= 2:
            def _prim(v):
                gv = 0
                for iv in v:
                    gv = math.gcd(gv, abs(iv))
                return [iv // gv for iv in v] if gv > 1 else list(v)

            def _vec_score(v):
                return (sum(abs(iv) for iv in v), sum(1 for iv in v[1:] if iv != 0), max(abs(iv) for iv in v))

            for _ in range(4 * len(raw_basis)):
                improved = False
                for i in range(len(raw_basis)):
                    si = _vec_score(raw_basis[i])
                    for j in range(len(raw_basis)):
                        if i == j:
                            continue
                        for mult in (-2, -1, 1, 2):
                            cand = _prim([a + mult * b for a, b in zip(raw_basis[i], raw_basis[j])])
                            if sum(1 for iv in cand[1:] if iv != 0) < 2:
                                continue
                            sc = _vec_score(cand)
                            if sc < si:
                                raw_basis[i] = cand
                                si = sc
                                improved = True
                if 3 <= len(raw_basis) <= 8:
                    nb = len(raw_basis)
                    for i in range(nb):
                        si = _vec_score(raw_basis[i])
                        for j in range(nb):
                            if j == i:
                                continue
                            for k in range(j + 1, nb):
                                if k == i:
                                    continue
                                for mj in (-1, 1):
                                    for mk in (-1, 1):
                                        cand = _prim([
                                            a + mj * b + mk * c
                                            for a, b, c in zip(raw_basis[i], raw_basis[j], raw_basis[k])
                                        ])
                                        if sum(1 for iv in cand[1:] if iv != 0) < 2:
                                            continue
                                        sc = _vec_score(cand)
                                        if sc < si:
                                            raw_basis[i] = cand
                                            si = sc
                                            improved = True
                if not improved:
                    break

        outs_map = program.get("outputs") or {}
        rows_all_int = all(
            v.denominator == 1 for x, _ in rows for v in x.values() if type(v) is Fraction
        )
        discrete_forms = {"quotient", "remainder", "div_affine", "mod_affine"}

        for ints in raw_basis:
            # Canonical sign: RHS >= 0 when non-zero, otherwise first non-zero output coeff > 0
            if ints[0] > 0:
                ints = [-iv for iv in ints]
            elif ints[0] == 0:
                first_nz = next((iv for iv in ints[1:] if iv != 0), 0)
                if first_nz < 0:
                    ints = [-iv for iv in ints]
            rhs = -ints[0]
            terms = [(ints[i + 1], varying[i]) for i in range(len(varying)) if ints[i + 1] != 0]
            if not all(sum(c * y[k] for c, k in terms) == rhs for _, y in rows):
                continue

            empty_checked = 0
            falsified = False
            int_empty_checked = 0
            falsified_int = False
            for pr in _probes_for_outputs([k for _, k in terms]):
                pred = pr.get("predicted") or {}
                pinp = {**(program.get("defaults") or {}), **(pr.get("inputs") or {})}
                if all(k in pred and type(pred[k]) is Fraction for _, k in terms):
                    holds = (sum(c * pred[k] for c, k in terms) == rhs)
                    empty_checked += 1
                    if not holds:
                        falsified = True
                    if all(v.denominator == 1 for v in pinp.values() if type(v) is Fraction):
                        int_empty_checked += 1
                        if not holds:
                            falsified_int = True
            has_discrete = any(
                any(lr.get("form") in discrete_forms for lr in _leaf_rules(outs_map.get(k)))
                for _, k in terms
            )
            inv_kind = "affine_conservation"
            checked_count = empty_checked
            if falsified:
                if rows_all_int and has_discrete and not falsified_int and int_empty_checked >= 1:
                    inv_kind = "lattice_conservation"
                    checked_count = int_empty_checked
                else:
                    continue

            # Display positive terms first (e.g. `faces + vertices - edges = 2`)
            ordered = sorted(terms, key=lambda ck: (0 if ck[0] > 0 else 1, ck[1]))
            parts = []
            for idx, (c, k) in enumerate(ordered):
                if idx == 0:
                    parts.append(k if c == 1 else (f"-{k}" if c == -1 else f"{c} * {k}"))
                elif c == 1:
                    parts.append(f"+ {k}")
                elif c == -1:
                    parts.append(f"- {k}")
                elif c > 0:
                    parts.append(f"+ {c} * {k}")
                else:
                    parts.append(f"- {-c} * {k}")
            eq = " ".join(parts) + f" = {rhs}"
            if eq not in seen_eqs:
                seen_eqs.add(eq)
                entry = {
                    "equation": eq,
                    "kind": inv_kind,
                    "terms": [[c, k] for c, k in ordered],
                    "rhs": rhs,
                    "outputs": [k for _, k in ordered],
                    "verified_rows": len(rows),
                    "empty_space_checked": checked_count,
                }
                if inv_kind == "lattice_conservation":
                    entry["domain"] = "integer"
                invariants.append(entry)

    # 2. Exact Euclidean quotient-remainder conservation (`m * q + r = lhs`)
    outs = program.get("outputs") or {}
    div_rules = [(k, r) for k, r in sorted(outs.items()) if isinstance(r, dict) and r.get("form") in ("div_affine", "quotient")]
    mod_rules = [(k, r) for k, r in sorted(outs.items()) if isinstance(r, dict) and r.get("form") in ("mod_affine", "remainder")]
    for qk, qr in div_rules:
        for rk, rr in mod_rules:
            if qr["form"] == "div_affine" and rr["form"] == "mod_affine":
                if (
                    qr["terms"] != rr["terms"]
                    or qr.get("modulus_field") != rr.get("modulus_field")
                    or qr.get("modulus") != rr.get("modulus")
                ):
                    continue
                mf = qr.get("modulus_field")
                mc = qr.get("modulus")
                if mf is not None:
                    ver_rows = [(x, y) for x, y in examples if qk in y and rk in y and type(x.get(mf)) is Fraction]
                    if len(ver_rows) < 4:
                        continue
                    if not all(x[mf] * y[qk] + y[rk] == _polynomial(qr, x) for x, y in ver_rows):
                        continue
                    empty_checked = 0
                    falsified = False
                    for pr in _probes_for_outputs([qk, rk]):
                        pred = pr.get("predicted") or {}
                        pinp = {**(program.get("defaults") or {}), **(pr.get("inputs") or {})}
                        if qk in pred and rk in pred and type(pinp.get(mf)) is Fraction:
                            empty_checked += 1
                            if pinp[mf] * pred[qk] + pred[rk] != _polynomial(qr, pinp):
                                falsified = True
                                break
                    if falsified:
                        continue
                    eq = f"{mf} * {qk} + {rk} = {_format_terms(qr['terms'])}"
                else:
                    m_frac = Fraction(mc)
                    ver_rows = [(x, y) for x, y in examples if qk in y and rk in y]
                    if len(ver_rows) < 4:
                        continue
                    if not all(m_frac * y[qk] + y[rk] == _polynomial(qr, x) for x, y in ver_rows):
                        continue
                    empty_checked = 0
                    falsified = False
                    for pr in _probes_for_outputs([qk, rk]):
                        pred = pr.get("predicted") or {}
                        pinp = {**(program.get("defaults") or {}), **(pr.get("inputs") or {})}
                        if qk in pred and rk in pred:
                            empty_checked += 1
                            if m_frac * pred[qk] + pred[rk] != _polynomial(qr, pinp):
                                falsified = True
                                break
                    if falsified:
                        continue
                    eq = f"{mc} * {qk} + {rk} = {_format_terms(qr['terms'])}"
                if eq not in seen_eqs:
                    seen_eqs.add(eq)
                    invariants.append(
                        {
                            "equation": eq,
                            "kind": "euclidean_decomposition",
                            "outputs": [qk, rk],
                            "verified_rows": len(ver_rows),
                            "empty_space_checked": empty_checked,
                        }
                    )
            elif qr["form"] == "quotient" and rr["form"] == "remainder":
                if (
                    qr["field"] != rr["field"]
                    or qr["modulus"] != rr["modulus"]
                    or qr.get("offset", 0) != rr.get("offset", 0)
                ):
                    continue
                fld, mod_v, off_v = qr["field"], Fraction(qr["modulus"]), Fraction(qr.get("offset", 0))
                ver_rows = [(x, y) for x, y in examples if qk in y and rk in y and type(x.get(fld)) is Fraction]
                if len(ver_rows) < 4:
                    continue
                if not all(mod_v * y[qk] + y[rk] == x[fld] + off_v for x, y in ver_rows):
                    continue
                empty_checked = 0
                falsified = False
                for pr in _probes_for_outputs([qk, rk]):
                    pred = pr.get("predicted") or {}
                    pinp = {**(program.get("defaults") or {}), **(pr.get("inputs") or {})}
                    if qk in pred and rk in pred and type(pinp.get(fld)) is Fraction:
                        empty_checked += 1
                        if mod_v * pred[qk] + pred[rk] != pinp[fld] + off_v:
                            falsified = True
                            break
                if falsified:
                    continue
                rhs_str = fld if off_v == 0 else (f"{fld} + {int(off_v)}" if off_v > 0 else f"{fld} - {-int(off_v)}")
                eq = f"{qr['modulus']} * {qk} + {rk} = {rhs_str}"
                if eq not in seen_eqs:
                    seen_eqs.add(eq)
                    invariants.append(
                        {
                            "equation": eq,
                            "kind": "euclidean_decomposition",
                            "outputs": [qk, rk],
                            "verified_rows": len(ver_rows),
                            "empty_space_checked": empty_checked,
                        }
                    )

    # 3. Exact boolean partition / mutual-exclusion-and-exhaustiveness (`b_1 + ... + b_k = 1`).
    #    Falsified immediately if any empty-space probe exposes a missing gap (sum == 0) or overlap (sum >= 2).
    for bkeys, rows in sorted(by_bool_schema.items()):
        varying = [k for k in bkeys if len({y[k] for _, y in rows}) == 2]
        if not (2 <= len(varying) <= 6) or len(rows) < max(4, len(varying) + 2):
            continue
        found_sets = []
        for r in range(2, len(varying) + 1):
            for sub in combinations(varying, r):
                sub_set = set(sub)
                if any(fs.issubset(sub_set) for fs in found_sets):
                    continue
                if not all(sum(1 for k in sub if y[k]) == 1 for _, y in rows):
                    continue
                empty_checked = 0
                falsified = False
                for pr in _probes_for_outputs(list(sub)):
                    pred = pr.get("predicted") or {}
                    if all(type(pred.get(k)) is bool for k in sub):
                        empty_checked += 1
                        if sum(1 for k in sub if pred[k]) != 1:
                            falsified = True
                            break
                if falsified or empty_checked < 2:
                    continue
                found_sets.append(sub_set)
                eq = " + ".join(sub) + " = 1"
                if eq not in seen_eqs:
                    seen_eqs.add(eq)
                    invariants.append(
                        {
                            "equation": eq,
                            "kind": "boolean_partition",
                            "outputs": list(sub),
                            "verified_rows": len(rows),
                            "empty_space_checked": empty_checked,
                        }
                    )

    # 4. Exact diagonal quadratic conservation (`sum c_i * y_i^2 = d`), verified in empty space.
    #    Strictly filters out linear-implied squares (requiring participating outputs to be affinely
    #    linearly independent on verified rows), surfacing Pythagoras (a^2 + b^2 - c^2 = 0),
    #    Euclidean circle (x^2 + y^2 = 1), Minkowski hyperbola (gamma^2 - p^2 = 1), and |x|^2 = x^2.
    def _affine_independent(rows_sub, cols):
        pivs = {}
        for _, y in rows_sub:
            vec = [Fraction(1)] + [y[k] for k in cols]
            for j, piv in sorted(pivs.items()):
                if vec[j]:
                    f = vec[j]
                    vec = [a - f * b for a, b in zip(vec, piv)]
            j = next((i for i, v in enumerate(vec) if v), None)
            if j is not None:
                inv = Fraction(1) / vec[j]
                pivs[j] = [v * inv for v in vec]
        return len(pivs) == 1 + len(cols)

    for nkeys, rows in sorted(by_schema.items()):
        varying = [k for k in nkeys if len({y[k] * y[k] for _, y in rows}) >= 2]
        if not (2 <= len(varying) <= 12) or len(rows) < len(varying) + 3:
            continue
        ncols = 1 + len(varying)
        pivots = {}
        for _, y in rows:
            vec = [Fraction(1)] + [y[k] * y[k] for k in varying]
            for j, piv in sorted(pivots.items()):
                if vec[j]:
                    f = vec[j]
                    vec = [a - f * b for a, b in zip(vec, piv)]
            j = next((i for i, v in enumerate(vec) if v), None)
            if j is not None:
                inv = Fraction(1, 1) / vec[j]
                pivots[j] = [v * inv for v in vec]
                for pj in list(pivots):
                    if pj != j and pivots[pj][j]:
                        f = pivots[pj][j]
                        pivots[pj] = [a - f * b for a, b in zip(pivots[pj], pivots[j])]
        free = [j for j in range(ncols) if j not in pivots]
        if not free:
            continue
        qbasis = []
        for fcol in free:
            sol = [Fraction(0)] * ncols
            sol[fcol] = Fraction(1)
            for pj, prow in pivots.items():
                sol[pj] = -prow[fcol]
            lcm = 1
            for v in sol:
                lcm = math.lcm(lcm, v.denominator)
            ints = [int(v * lcm) for v in sol]
            g = 0
            for iv in ints:
                g = math.gcd(g, abs(iv))
            if g > 1:
                ints = [iv // g for iv in ints]
            qbasis.append(ints)
        # Minimal-L1 determinant-1 2-vector basis reduction
        if len(qbasis) >= 2:
            for _ in range(12):
                improved = False
                for i in range(len(qbasis)):
                    for j in range(len(qbasis)):
                        if i == j:
                            continue
                        cur_score = (sum(1 for x in qbasis[i][1:] if x), sum(abs(x) for x in qbasis[i]))
                        for mult in (-2, -1, 1, 2):
                            cand = [a + mult * b for a, b in zip(qbasis[i], qbasis[j])]
                            if not any(cand[1:]):
                                continue
                            g = 0
                            for iv in cand:
                                g = math.gcd(g, abs(iv))
                            if g > 1:
                                cand = [iv // g for iv in cand]
                            sc = (sum(1 for x in cand[1:] if x), sum(abs(x) for x in cand))
                            if sc < cur_score:
                                qbasis[i] = cand
                                cur_score = sc
                                improved = True
                if not improved:
                    break
        for ints in qbasis:
            terms = [(c, k) for c, k in zip(ints[1:], varying) if c]
            if len(terms) < 2:
                continue
            if terms[0][0] < 0:
                ints = [-iv for iv in ints]
                terms = [(-c, k) for c, k in terms]
            rhs = -ints[0]
            sub_keys = [k for _, k in terms]
            if not _affine_independent(rows, sub_keys):
                continue
            empty_checked = 0
            falsified = False
            for pr in _probes_for_outputs(sub_keys):
                pred = pr.get("predicted") or {}
                if all(type(pred.get(k)) is Fraction for k in sub_keys):
                    empty_checked += 1
                    if sum(Fraction(c) * pred[k] * pred[k] for c, k in terms) != Fraction(rhs):
                        falsified = True
                        break
            if falsified or empty_checked < 2:
                continue
            lhs = " + ".join(
                (f"{k}^2" if c == 1 else (f"-{k}^2" if c == -1 else f"{c} * {k}^2"))
                for c, k in terms
            ).replace("+ -", "- ")
            eq = f"{lhs} = {rhs}"
            if eq not in seen_eqs:
                seen_eqs.add(eq)
                invariants.append(
                    {
                        "equation": eq,
                        "kind": "quadratic_conservation",
                        "terms": [[c, k] for c, k in terms],
                        "rhs": rhs,
                        "outputs": sub_keys,
                        "verified_rows": len(rows),
                        "empty_space_checked": empty_checked,
                    }
                )

    # 5. Exact multiplicative / reciprocal product conservation (`y_a * y_b = c` and `y_a * y_b = y_c`).
    #    Captures Schwarzschild metric determinant `g_rr * g_tt = 1`, Carnot `eta * COP_hp = 1`,
    #    endemic equilibrium `S* * R0 = 1`, and feedback control `G * S = T`, deduplicating
    #    redundant multi-hop rewrites via unit-safe exact Z-HNF `_product_in_span`.
    for nkeys, rows in sorted(by_schema.items()):
        varying = [k for k in nkeys if len({y[k] for _, y in rows}) >= 3]
        if len(varying) < 2 or len(rows) < 6:
            continue
        schema_prod_invs = []
        # 5a. Reciprocal / hyperbolic constant product: y_a * y_b = c (c != 0)
        for a, b in combinations(varying, 2):
            if not any(y[a] != y[b] for _, y in rows):
                continue
            prods = {y[a] * y[b] for _, y in rows}
            if len(prods) != 1:
                continue
            c = next(iter(prods))
            if c == 0:
                continue
            c_str = str(c.numerator) if c.denominator == 1 else f"{c.numerator}/{c.denominator}"
            eq = f"{a} * {b} = {c_str}"
            if eq in seen_eqs:
                continue
            cand_spec = {"equation": eq, "kind": "product_conservation", "exponents": ((1, a), (1, b)), "rhs": c}
            if schema_prod_invs and _product_in_span(cand_spec, schema_prod_invs):
                continue
            empty_checked = 0
            falsified = False
            for pr in _probes_for_outputs([a, b]):
                pred = pr.get("predicted") or {}
                if type(pred.get(a)) is Fraction and type(pred.get(b)) is Fraction:
                    empty_checked += 1
                    if pred[a] * pred[b] != c:
                        falsified = True
                        break
            if falsified or empty_checked < 2:
                continue
            seen_eqs.add(eq)
            entry = {
                "equation": eq,
                "kind": "product_conservation",
                "outputs": [a, b],
                "exponents": [[1, a], [1, b]],
                "rhs": int(c.numerator) if c.denominator == 1 else c_str,
                "verified_rows": len(rows),
                "empty_space_checked": empty_checked,
            }
            schema_prod_invs.append(entry)
            invariants.append(entry)
        # 5b. 3-output multiplicative identity: y_a * y_b = y_c
        if len(varying) >= 3:
            for a, b in combinations(varying, 2):
                if not any(y[a] != y[b] for _, y in rows):
                    continue
                for c in varying:
                    if c == a or c == b:
                        continue
                    if not all(y[a] * y[b] == y[c] for _, y in rows):
                        continue
                    eq = f"{a} * {b} = {c}"
                    if eq in seen_eqs:
                        continue
                    cand_spec = {
                        "equation": eq,
                        "kind": "product_conservation",
                        "exponents": ((1, a), (1, b), (-1, c)),
                        "rhs": Fraction(1),
                    }
                    if schema_prod_invs and _product_in_span(cand_spec, schema_prod_invs):
                        continue
                    empty_checked = 0
                    falsified = False
                    for pr in _probes_for_outputs([a, b, c]):
                        pred = pr.get("predicted") or {}
                        if all(type(pred.get(k)) is Fraction for k in (a, b, c)):
                            empty_checked += 1
                            if pred[a] * pred[b] != pred[c]:
                                falsified = True
                                break
                    if falsified or empty_checked < 2:
                        continue
                    seen_eqs.add(eq)
                    entry = {
                        "equation": eq,
                        "kind": "product_conservation",
                        "outputs": [a, b, c],
                        "exponents": [[1, a], [1, b], [-1, c]],
                        "rhs": 1,
                        "verified_rows": len(rows),
                        "empty_space_checked": empty_checked,
                    }
                    schema_prod_invs.append(entry)
                    invariants.append(entry)
        # Index 5b three-output identities `u * x = y` (including earlier schemas whose outputs
        # are subsets of `varying`) so 5d skips pure polynomial consequences implied without division:
        #   (a) shared-factor cross-product: `u * x1 = y1` & `u * x2 = y2` => `y1 * x2 = y2 * x1`
        #   (b) shared-RHS transitivity: `a * b = w` & `c * d = w` => `a * b = c * d`
        #   (c) square substitution with 5c: `x^2 = y` & `x * w = z` => `y * w = x * z`
        varying_set = set(varying)
        three_term_by_factor = {}
        three_term_by_rhs = {}
        three_term_triples = set()
        square_pairs = set()
        for inv_b in invariants:
            if inv_b.get("kind") != "product_conservation" or Fraction(inv_b.get("rhs", 1)) != 1:
                continue
            ex_b = inv_b.get("exponents") or ()
            if not all(str(k) in varying_set for _, k in ex_b):
                continue
            if len(ex_b) == 3:
                pos_b = [str(k) for e, k in ex_b if int(e) == 1]
                neg_b = [str(k) for e, k in ex_b if int(e) == -1]
                if len(pos_b) == 2 and len(neg_b) == 1:
                    u1, u2 = pos_b
                    rhs_k = neg_b[0]
                    three_term_by_factor.setdefault(u1, set()).add((u2, rhs_k))
                    three_term_by_factor.setdefault(u2, set()).add((u1, rhs_k))
                    three_term_by_rhs.setdefault(rhs_k, set()).add(frozenset((u1, u2)))
                    three_term_triples.add((u1, u2, rhs_k))
                    three_term_triples.add((u2, u1, rhs_k))
            elif len(ex_b) == 2:
                sq_pos = [str(k) for e, k in ex_b if int(e) == 2]
                sq_neg = [str(k) for e, k in ex_b if int(e) == -1]
                if len(sq_pos) == 1 and len(sq_neg) == 1:
                    square_pairs.add((sq_pos[0], sq_neg[0]))
        # 5c. Exact square-power / intensity identity: y_a^2 = y_b
        #     Captures Hardy-Weinberg (p^2 = AA), Fresnel/Poynting/Seismic (gamma^2 = R),
        #     and discriminant (spec_gap^2 = disc).
        for a in varying:
            for b in varying:
                if a == b:
                    continue
                if not all(y[a] * y[a] == y[b] for _, y in rows):
                    continue
                eq = f"{a}^2 = {b}"
                if eq in seen_eqs:
                    continue
                cand_spec = {
                    "equation": eq,
                    "kind": "product_conservation",
                    "exponents": ((2, a), (-1, b)),
                    "rhs": Fraction(1),
                }
                if schema_prod_invs and _product_in_span(cand_spec, schema_prod_invs):
                    continue
                empty_checked = 0
                falsified = False
                for pr in _probes_for_outputs([a, b]):
                    pred = pr.get("predicted") or {}
                    if type(pred.get(a)) is Fraction and type(pred.get(b)) is Fraction:
                        empty_checked += 1
                        if pred[a] * pred[a] != pred[b]:
                            falsified = True
                            break
                if falsified or empty_checked < 2:
                    continue
                seen_eqs.add(eq)
                entry = {
                    "equation": eq,
                    "kind": "product_conservation",
                    "outputs": [a, b],
                    "exponents": [[2, a], [-1, b]],
                    "rhs": 1,
                    "verified_rows": len(rows),
                    "empty_space_checked": empty_checked,
                }
                schema_prod_invs.append(entry)
                invariants.append(entry)
                square_pairs.add((a, b))
        # 5d. Exact 4-output multiplicative balance: y_a * y_b = y_c * y_d
        #     Captures irreducible cross-product laws like Voigt-Reuss AM*HM = E1*E2.
        if 4 <= len(varying) <= 14:
            for x0, x1, x2, x3 in combinations(varying, 4):
                for (a, b), (c, d) in (((x0, x1), (x2, x3)), ((x0, x2), (x1, x3)), ((x0, x3), (x1, x2))):
                    if not all(y[a] * y[b] == y[c] * y[d] for _, y in rows):
                        continue
                    if sum(1 for _, y in rows if y[a] != 0 and y[b] != 0) < 4:
                        continue
                    lhs_set = frozenset((a, b))
                    rhs_set = frozenset((c, d))
                    if any(lhs_set in pairs and rhs_set in pairs for pairs in three_term_by_rhs.values()):
                        continue
                    if any(
                        ((b, c) in pairs and (d, a) in pairs)
                        or ((b, d) in pairs and (c, a) in pairs)
                        or ((a, c) in pairs and (d, b) in pairs)
                        or ((a, d) in pairs and (c, b) in pairs)
                        for pairs in three_term_by_factor.values()
                    ):
                        continue
                    if any(
                        (
                            (sx in (a, b) and sy in (c, d) and (sx, d if sy == c else c, b if sx == a else a) in three_term_triples)
                            or (sx in (c, d) and sy in (a, b) and (sx, b if sy == a else a, d if sx == c else c) in three_term_triples)
                        )
                        for sx, sy in square_pairs
                    ):
                        continue
                    eq = f"{a} * {b} = {c} * {d}"
                    if eq in seen_eqs:
                        continue
                    cand_spec = {
                        "equation": eq,
                        "kind": "product_conservation",
                        "exponents": ((1, a), (1, b), (-1, c), (-1, d)),
                        "rhs": Fraction(1),
                    }
                    if schema_prod_invs and _product_in_span(cand_spec, schema_prod_invs):
                        continue
                    empty_checked = 0
                    falsified = False
                    for pr in _probes_for_outputs([a, b, c, d]):
                        pred = pr.get("predicted") or {}
                        if all(type(pred.get(k)) is Fraction for k in (a, b, c, d)):
                            empty_checked += 1
                            if pred[a] * pred[b] != pred[c] * pred[d]:
                                falsified = True
                                break
                    if falsified or empty_checked < 2:
                        continue
                    seen_eqs.add(eq)
                    entry = {
                        "equation": eq,
                        "kind": "product_conservation",
                        "outputs": [a, b, c, d],
                        "exponents": [[1, a], [1, b], [-1, c], [-1, d]],
                        "rhs": 1,
                        "verified_rows": len(rows),
                        "empty_space_checked": empty_checked,
                    }
                    schema_prod_invs.append(entry)
                    invariants.append(entry)
    return invariants


def _affine_in_span(target_inv, basis_invs):
    """Exact Fraction RREF check: is affine conservation law `target_inv` implied by `basis_invs`?"""
    t_terms = target_inv.get("terms")
    if not t_terms:
        return any(b.get("equation") == target_inv.get("equation") for b in basis_invs)
    all_vars = sorted({
        str(k)
        for inv in (target_inv, *basis_invs)
        for _, k in (inv.get("terms") or ())
    })
    if not all_vars:
        return False
    idx_map = {k: i + 1 for i, k in enumerate(all_vars)}
    ncols = 1 + len(all_vars)

    def _to_vec(inv):
        vec = [Fraction(0)] * ncols
        vec[0] = -Fraction(inv.get("rhs", 0))
        for c, k in inv.get("terms") or ():
            vec[idx_map[str(k)]] += Fraction(c)
        return vec

    pivots = {}
    for b in basis_invs:
        if not b.get("terms"):
            continue
        vec = _to_vec(b)
        for j, piv in sorted(pivots.items()):
            if vec[j]:
                f = vec[j]
                vec = [a - f * bv for a, bv in zip(vec, piv)]
        j = next((i for i, v in enumerate(vec) if v), None)
        if j is not None:
            inv_p = Fraction(1, 1) / vec[j]
            pivots[j] = [v * inv_p for v in vec]

    tvec = _to_vec(target_inv)
    for j, piv in sorted(pivots.items()):
        if tvec[j]:
            f = tvec[j]
            tvec = [a - f * bv for a, bv in zip(tvec, piv)]
    return all(v == 0 for v in tvec)


def _factor_positive_int(n):
    """Exact prime factorization of positive int `n` (None if `n` exceeds safe trial bound)."""
    if n <= 0 or n > 10**12:
        return None
    factors = {}
    d = 2
    while d * d <= n:
        while n % d == 0:
            factors[d] = factors.get(d, 0) + 1
            n //= d
        d = 3 if d == 2 else d + 2
    if n > 1:
        factors[n] = factors.get(n, 0) + 1
    return factors


def _parse_product_spec(inv):
    """Extract `(var_exponents_dict, rhs_fraction)` from a `product_conservation` spec."""
    exps = inv.get("exponents")
    if exps is not None:
        rhs = Fraction(inv.get("rhs", 1))
        if rhs == 0:
            return None
        vmap = {}
        for e, k in exps:
            ei = int(e)
            if ei:
                vmap[str(k)] = vmap.get(str(k), 0) + ei
        vmap = {k: e for k, e in vmap.items() if e}
        return (vmap, rhs) if vmap else None
    eq = str(inv.get("equation") or "")
    if " = " not in eq:
        return None
    lhs_s, rhs_s = eq.split(" = ", 1)
    def _add_side(side_str, sign):
        for raw_tok in side_str.split("*"):
            tok = raw_tok.strip()
            if not tok:
                continue
            if "^" in tok:
                name_p, exp_p = tok.rsplit("^", 1)
                name_p = name_p.strip()
                try:
                    ei = int(exp_p.strip())
                except ValueError:
                    return False
                if not name_p or ei <= 0:
                    return False
                vmap[name_p] = vmap.get(name_p, 0) + sign * ei
            else:
                vmap[tok] = vmap.get(tok, 0) + sign
        return True

    vmap = {}
    if not _add_side(lhs_s, 1) or not vmap:
        return None
    rhs_s = rhs_s.strip()
    try:
        rhs = Fraction(rhs_s)
        if rhs == 0:
            return None
        return (vmap, rhs)
    except ValueError:
        if not _add_side(rhs_s, -1):
            return None
        vmap = {k: e for k, e in vmap.items() if e}
        return (vmap, Fraction(1)) if vmap else None


def _in_z_span(target_vec, basis_rows):
    """Exact integer Hermite Normal Form test: is `target_vec` in the Z-rowspan of `basis_rows`?"""
    if not target_vec:
        return True
    ncols = len(target_vec)
    pivots = {}
    for row in basis_rows:
        cur = list(row)
        for col in range(ncols):
            val = cur[col]
            if val == 0:
                continue
            if val < 0:
                cur = [-x for x in cur]
            if col not in pivots:
                pivots[col] = cur
                break
            piv = pivots[col]
            while cur[col] != 0:
                q = piv[col] // cur[col]
                rem = [a - q * b for a, b in zip(piv, cur)]
                piv, cur = cur, rem
                if cur[col] < 0:
                    cur = [-x for x in cur]
            pivots[col] = piv
    rem = list(target_vec)
    for col in range(ncols):
        if rem[col] == 0:
            continue
        piv = pivots.get(col)
        if piv is None or rem[col] % piv[col] != 0:
            return False
        q = rem[col] // piv[col]
        rem = [a - q * b for a, b in zip(rem, piv)]
    return all(x == 0 for x in rem)


def _product_in_span(target_inv, basis_invs):
    """Unit-safe Z-lattice multiplicative implication check in `(Q^x)^n` (exact HNF + mod-2 sign)."""
    if any(b.get("equation") == target_inv.get("equation") for b in basis_invs):
        return True
    t_spec = _parse_product_spec(target_inv)
    if t_spec is None:
        return False
    b_specs = []
    for b in basis_invs:
        sp = _parse_product_spec(b)
        if sp is not None:
            b_specs.append(sp)
    if not b_specs:
        return False

    # 1. Identify provably-nonzero unit variables (cannot divide by a possibly-zero variable).
    units = set()
    for vmap, _ in b_specs:
        if all(e > 0 for e in vmap.values()) or all(e < 0 for e in vmap.values()):
            units.update(vmap.keys())
    changed = True
    while changed:
        changed = False
        for vmap, _ in b_specs:
            pos = [k for k, e in vmap.items() if e > 0]
            neg = [k for k, e in vmap.items() if e < 0]
            if pos and all(k in units for k in pos):
                for k in neg:
                    if k not in units:
                        units.add(k)
                        changed = True
            if neg and all(k in units for k in neg):
                for k in pos:
                    if k not in units:
                        units.add(k)
                        changed = True

    # 2. Factor all rational constants into exact prime exponents + mod-2 sign bit.
    all_vars = sorted({k for vmap, _ in (t_spec, *b_specs) for k in vmap})
    factored = []
    all_primes = set()
    for vmap, rhs in (t_spec, *b_specs):
        sign_bit = 1 if rhs < 0 else 0
        nf = _factor_positive_int(abs(rhs.numerator))
        df = _factor_positive_int(rhs.denominator)
        if nf is None or df is None:
            return False
        pmap = dict(nf)
        for p, e in df.items():
            pmap[p] = pmap.get(p, 0) - e
        pmap = {p: e for p, e in pmap.items() if e}
        all_primes.update(pmap.keys())
        factored.append((vmap, pmap, sign_bit))

    primes = sorted(all_primes)
    v_idx = {k: i for i, k in enumerate(all_vars)}
    p_idx = {p: len(all_vars) + i for i, p in enumerate(primes)}
    ncols = len(all_vars) + len(primes) + 1

    def _to_int_vec(vmap, pmap, sign_bit):
        vec = [0] * ncols
        for k, e in vmap.items():
            vec[v_idx[k]] = e
        for p, e in pmap.items():
            vec[p_idx[p]] = -e
        vec[-1] = sign_bit
        return vec

    t_vmap, t_pmap, t_sign = factored[0]
    t_vec = _to_int_vec(t_vmap, t_pmap, t_sign)
    # Modulus row `[0, ..., 0, 2]` encodes Z/2Z sign parity inside the exact Z-lattice!
    sign_mod_row = [0] * (ncols - 1) + [2]
    unit_rows = [sign_mod_row]
    non_unit_rows = []
    for vmap, pmap, sbit in factored[1:]:
        vec = _to_int_vec(vmap, pmap, sbit)
        if all(k in units for k in vmap):
            unit_rows.append(vec)
        else:
            non_unit_rows.append(vec)

    if all(k in units for k in t_vmap):
        return _in_z_span(t_vec, unit_rows)
    # Non-unit target: may be rewritten by multiplying ONE non-unit law by unit laws (never cancels 0),
    # OR if target is a 4-term pure-polynomial cross-product `a * b = c * d` (rhs=1) implied without
    # division by 5b/5c basis laws (shared-factor cross-product, shared-RHS transitivity, square sub).
    for r_vec in non_unit_rows:
        if _in_z_span([a - b for a, b in zip(t_vec, r_vec)], unit_rows):
            return True
        if _in_z_span([a + b for a, b in zip(t_vec, r_vec)], unit_rows):
            return True
    if t_spec[1] == 1 and len(t_vmap) == 4:
        pos_t = [k for k, e in t_vmap.items() if e == 1]
        neg_t = [k for k, e in t_vmap.items() if e == -1]
        if len(pos_t) == 2 and len(neg_t) == 2:
            a, b = pos_t
            c, d = neg_t
            by_factor: dict[str, set[tuple[str, str]]] = {}
            by_rhs: dict[str, set[frozenset[str]]] = {}
            triples: set[tuple[str, str, str]] = set()
            squares: set[tuple[str, str]] = set()
            for vmap, rhs in b_specs:
                if rhs != 1:
                    continue
                if len(vmap) == 3:
                    ps = [k for k, e in vmap.items() if e == 1]
                    ns = [k for k, e in vmap.items() if e == -1]
                    if len(ps) == 2 and len(ns) == 1:
                        u1, u2 = ps
                        rk = ns[0]
                        by_factor.setdefault(u1, set()).add((u2, rk))
                        by_factor.setdefault(u2, set()).add((u1, rk))
                        by_rhs.setdefault(rk, set()).add(frozenset((u1, u2)))
                        triples.add((u1, u2, rk))
                        triples.add((u2, u1, rk))
                elif len(vmap) == 2:
                    sp = [k for k, e in vmap.items() if e == 2]
                    sn = [k for k, e in vmap.items() if e == -1]
                    if len(sp) == 1 and len(sn) == 1:
                        squares.add((sp[0], sn[0]))
            lhs_set, rhs_set = frozenset((a, b)), frozenset((c, d))
            if any(lhs_set in ps and rhs_set in ps for ps in by_rhs.values()):
                return True
            if any(
                ((b, c) in ps and (d, a) in ps)
                or ((b, d) in ps and (c, a) in ps)
                or ((a, c) in ps and (d, b) in ps)
                or ((a, d) in ps and (c, b) in ps)
                for ps in by_factor.values()
            ):
                return True
            if any(
                (sx in (a, b) and sy in (c, d) and (sx, d if sy == c else c, b if sx == a else a) in triples)
                or (sx in (c, d) and sy in (a, b) and (sx, b if sy == a else a, d if sx == c else c) in triples)
                for sx, sy in squares
            ):
                return True
    return False


def missing_invariants(prev_specs, next_specs):
    """Return equations from `prev_specs` NOT implied by `next_specs` (basis-invariant & Q/Z/B/Q^2/Q^x-aware)."""
    if not prev_specs:
        return []
    if not next_specs:
        return sorted(str(inv["equation"]) for inv in prev_specs)
    n_affine = [inv for inv in next_specs if inv.get("kind") == "affine_conservation"]
    n_affine_or_z = [inv for inv in next_specs if inv.get("kind") in ("affine_conservation", "lattice_conservation")]
    n_quad = [inv for inv in next_specs if inv.get("kind") == "quadratic_conservation"]
    n_prod = [inv for inv in next_specs if inv.get("kind") == "product_conservation"]
    n_exact_by_kind = {(inv.get("kind"), inv.get("equation")) for inv in next_specs}
    missing = []
    for pinv in prev_specs:
        pkind = pinv.get("kind")
        if pkind == "affine_conservation":
            if not _affine_in_span(pinv, n_affine):
                missing.append(str(pinv["equation"]))
        elif pkind == "lattice_conservation":
            if not _affine_in_span(pinv, n_affine_or_z):
                missing.append(str(pinv["equation"]))
        elif pkind == "quadratic_conservation":
            if not _affine_in_span(pinv, n_quad):
                missing.append(str(pinv["equation"]))
        elif pkind == "product_conservation":
            if not _product_in_span(pinv, n_prod):
                missing.append(str(pinv["equation"]))
        else:
            if (pkind, pinv.get("equation")) not in n_exact_by_kind:
                missing.append(str(pinv["equation"]))
    return sorted(missing)


def diff_releases(old_prog, old_laws, new_prog, new_laws, *, limit=6):
    """Semantic diff between two compiled AC releases: formulas, MDL, Q/Z/B invariants, and empty-space witnesses."""
    old_f = {k: formula(r) for k, r in sorted(old_prog["outputs"].items())}
    new_f = {k: formula(r) for k, r in sorted(new_prog["outputs"].items())}
    old_keys, new_keys = set(old_f), set(new_f)
    added = sorted(new_keys - old_keys)
    removed = sorted(old_keys - new_keys)
    changed = {k: {"old": old_f[k], "new": new_f[k]} for k in sorted(old_keys & new_keys) if old_f[k] != new_f[k]}
    unchanged = [k for k in sorted(old_keys & new_keys) if old_f[k] == new_f[k]]

    old_comp = rule_compression(old_prog, old_laws)
    new_comp = rule_compression(new_prog, new_laws)
    old_invs = output_invariants(old_prog, old_laws)
    new_invs = output_invariants(new_prog, new_laws)
    lost_invs = missing_invariants(old_invs, new_invs)
    gained_invs = missing_invariants(new_invs, old_invs)

    # Check whether any previously declared expectation from old_laws is broken by new_prog
    _, old_cases = combine(old_laws)
    broken = []
    for x, y in old_cases:
        got = evaluate(new_prog, x)
        for k, exp_v in sorted(y.items()):
            if k in new_prog["outputs"] and not _same(got, k, exp_v):
                broken.append({"output": k, "inputs": x, "expected_old": exp_v, "got_new": got.get(k)})
                break
        if len(broken) >= 8:
            break

    probes = probe_empty_space(new_prog, new_laws, prior=old_prog, limit=limit)
    if not any(p.get("distinguishes") for p in probes):
        rev = probe_empty_space(old_prog, old_laws, prior=new_prog, limit=limit)
        if any(p.get("distinguishes") for p in rev):
            fixed = []
            for pr in rev:
                new_eval = evaluate(new_prog, pr["inputs"])
                div = {
                    k: {"prior": d["current"], "current": d["prior"]}
                    for k, d in (pr.get("divergent") or {}).items()
                }
                fixed.append(
                    {
                        **pr,
                        "predicted": new_eval,
                        "unknown": sorted(k for k in new_prog["outputs"] if k not in new_eval),
                        "divergent": div,
                    }
                )
            probes = fixed

    return {
        "formulas": {"added": {k: new_f[k] for k in added}, "removed": {k: old_f[k] for k in removed},
                     "changed": changed, "unchanged": unchanged},
        "compression": {
            "old_memorizing": old_comp["memorizing_outputs"],
            "new_memorizing": new_comp["memorizing_outputs"],
            "old_nodes": sum(v["nodes"] for v in old_comp["outputs"].values()),
            "new_nodes": sum(v["nodes"] for v in new_comp["outputs"].values()),
        },
        "invariants": {
            "old": [inv["equation"] for inv in old_invs],
            "new": [inv["equation"] for inv in new_invs],
            "lost": lost_invs,
            "gained": gained_invs,
        },
        "broken_prior_expectations": broken,
        "probes": probes,
    }



