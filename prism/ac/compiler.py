"""Fit a program to each cumulative release and score it against every law."""
from __future__ import annotations

from fractions import Fraction
from itertools import combinations, combinations_with_replacement, product
import hashlib
import json
import math

from . import behavior, guards
from .behavior import decode, serial
from .syntax import _identity, combine, parse


def _term(x, term):
    return math.prod((x[k] for k in term), start=Fraction(1))


def _fit(rows, keys, degree):
    """Exact elimination on a small monomial basis, in increasing degree."""
    terms = [term for d in range(degree + 1)
             for term in combinations_with_replacement(keys, d)]
    pivots = {}
    for x, target in rows:
        line = [_term(x, term) for term in terms] + [target]
        for j, pivot in sorted(pivots.items()):
            if line[j]:
                line = [a - line[j]*b for a, b in zip(line, pivot)]
        j = next((i for i, v in enumerate(line[:-1]) if v), None)
        if j is None:
            if line[-1]:
                return None
        else:
            pivots[j] = [v / line[j] for v in line]
    coefficients = [Fraction(0)] * len(terms)
    for j, row in sorted(pivots.items(), reverse=True):
        coefficients[j] = row[-1] - sum(a*b for a, b in zip(row[j+1:-1], coefficients[j+1:]))
    return {"form": "polynomial", "rank": len(pivots), "basis_size": len(terms),
            "terms": [[str(c), list(t)] for c, t in zip(coefficients, terms) if c]}


def _scalar(v):
    # Keep non-integral AC values exact in decision tests and leaves too.
    return int(v) if type(v) is Fraction and v.denominator == 1 else v


def _record(x):
    return {k: _scalar(v) for k, v in x.items()}


def _fit_rational(rows, keys, num_deg, den_deg):
    """Exact homogeneous Fraction RREF fitter for P(x) / Q(x) with unique 1D nullspace."""
    if len(keys) > 4:
        return None
    num_terms = [term for d in range(num_deg + 1)
                 for term in combinations_with_replacement(keys, d)]
    den_terms = [term for d in range(den_deg + 1)
                 for term in combinations_with_replacement(keys, d)]
    ncols = len(num_terms) + len(den_terms)
    # Require strictly more rows than free scale degrees (and >= 2 extra verifying equations
    # for deg (2,2) so symmetric piecewise curves like |x| on 6 points cannot be Padé-overfit).
    min_rows = ncols + (2 if (num_deg >= 2 and den_deg >= 2) else 0)
    if len(rows) < min_rows:
        return None
    pivots = {}
    for x, target in rows:
        vec = [_term(x, t) for t in num_terms] + [-target * _term(x, t) for t in den_terms]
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
            if len(pivots) == ncols:
                return None
    free = [j for j in range(ncols) if j not in pivots]
    if len(free) != 1:
        return None
    fcol = free[0]
    sol = [Fraction(0)] * ncols
    sol[fcol] = Fraction(1)
    for pj, prow in pivots.items():
        sol[pj] = -prow[fcol]
    # Denominator must be non-constant (constant denominators are already polynomials).
    if not any(sol[len(num_terms) + 1:]):
        return None
    lcm = 1
    for v in sol:
        lcm = math.lcm(lcm, v.denominator)
    ints = [int(v * lcm) for v in sol]
    g = 0
    for iv in ints:
        g = math.gcd(g, abs(iv))
    if g > 1:
        ints = [iv // g for iv in ints]
    first_den = next((iv for iv in ints[len(num_terms):] if iv != 0), 0)
    if first_den == 0:
        return None
    if first_den < 0:
        ints = [-iv for iv in ints]
    numerator = [[str(c), list(t)] for c, t in zip(ints[:len(num_terms)], num_terms) if c]
    denominator = [[str(c), list(t)] for c, t in zip(ints[len(num_terms):], den_terms) if c]
    if not denominator:
        return None
    for x, target in rows:
        nv = sum((Fraction(c) * _term(x, t) for c, t in numerator), Fraction(0))
        dv = sum((Fraction(c) * _term(x, t) for c, t in denominator), Fraction(0))
        if dv == 0 or nv / dv != target:
            return None
    return {"form": "rational", "numerator": numerator, "denominator": denominator}


def _fit_rational_search(rows, keys):
    """Search exact rational laws P(x)/Q(x), preferring verified minimal active-variable subsets."""
    for r in range(1, min(len(keys), 4) + 1):
        deg_pairs = (
            ((1, 1), (2, 1), (1, 2), (2, 2), (2, 3), (3, 2), (2, 4))
            if r <= 2
            else (((1, 1), (2, 1), (1, 2), (2, 2)) if r == 3 else ((1, 1), (2, 1), (1, 2)))
        )
        subset_hits = []
        for sub in combinations(keys, r):
            sub_list = list(sub)
            if r < len(keys):
                dropped = [k for k in keys if k not in sub]
                by_sub = {}
                consistent = True
                for x, y in rows:
                    sk = tuple(x[k] for k in sub_list)
                    prev = by_sub.get(sk)
                    if prev is None:
                        by_sub[sk] = (y, {dk: {x[dk]} for dk in dropped})
                    else:
                        if prev[0] != y:
                            consistent = False
                            break
                        for dk in dropped:
                            prev[1][dk].add(x[dk])
                if not consistent:
                    continue
                if not all(sum(1 for _, dv in by_sub.values() if len(dv[dk]) >= 2) >= 2 for dk in dropped):
                    continue
                sub_rows = [({k: sk[i] for i, k in enumerate(sub_list)}, val[0]) for sk, val in by_sub.items()]
            else:
                sub_rows = rows
            hit = None
            for nd, dd in deg_pairs:
                hit = _fit_rational(sub_rows, sub_list, nd, dd)
                if hit is not None:
                    break
            if hit is not None:
                subset_hits.append(hit)
                if len(subset_hits) > 1:
                    break
        if len(subset_hits) == 1:
            return subset_hits[0]
    return None


def _fit_modular_affine(rows, keys):
    """Exact small-integer cyclic fitter for `(c0 + sum c_k*x_k) % m_field` and `// m_field`."""
    if not (2 <= len(keys) <= 4) or len(rows) < 6:
        return None
    if not all(type(y) is Fraction and y.denominator == 1 and
               all(type(x.get(k)) is Fraction and x[k].denominator == 1 for k in keys) for x, y in rows):
        return None
    int_rows = [({k: int(x[k]) for k in keys}, int(y)) for x, y in rows]
    hits = []
    for m_key in keys:
        if any(x[m_key] <= 1 for x, _ in int_rows):
            continue
        other = [k for k in keys if k != m_key]
        for op in ("mod_affine", "div_affine"):
            if op == "mod_affine" and not all(0 <= y < x[m_key] for x, y in int_rows):
                continue
            best_l1 = None
            best_matches = []
            for coeffs in product((-2, -1, 0, 1, 2), repeat=len(other)):
                if not any(coeffs):
                    continue
                l1 = sum(abs(c) for c in coeffs)
                if best_l1 is not None and l1 > best_l1:
                    continue
                for c0 in (0, 1, -1):
                    tot_l1 = l1 + abs(c0)
                    if best_l1 is not None and tot_l1 > best_l1:
                        continue
                    ok = True
                    wraps = set()
                    for x, y in int_rows:
                        val = c0 + sum(c * x[k] for c, k in zip(coeffs, other))
                        m = x[m_key]
                        if (val % m if op == "mod_affine" else val // m) != y:
                            ok = False
                            break
                        wraps.add(val // m)
                    if ok and len(wraps) >= 2:
                        terms = ([[str(c0), []]] if c0 else []) + [
                            [str(c), [k]] for c, k in zip(coeffs, other) if c
                        ]
                        cand = {"form": op, "terms": terms, "modulus_field": m_key}
                        if best_l1 is None or tot_l1 < best_l1:
                            best_l1 = tot_l1
                            best_matches = [cand]
                        elif tot_l1 == best_l1:
                            best_matches.append(cand)
            if len(best_matches) == 1:
                hits.append((best_l1, best_matches[0]))
    if not hits:
        return None
    hits.sort(key=lambda h: h[0])
    if len(hits) == 1 or hits[0][0] < hits[1][0]:
        return hits[0][1]
    return None


def _fit_shifted_mod_div(rows, keys):
    """Exact small-modulus shifted integer division `(x + off) // m` and `(x + off) % m`.

    Captures ceiling division `(n + m - 1) // m`, border-subtracting splits `(n - 1) // 2`,
    and 1-indexed modular wrap `(k - 1) % m` while failing closed on ambiguous ties.
    """
    if len(rows) < 6 or not keys:
        return None
    if not all(type(y) is Fraction and y.denominator == 1 and
               all(type(x.get(k)) is Fraction and x[k].denominator == 1 for k in keys) for x, y in rows):
        return None
    int_rows = [({k: int(x[k]) for k in keys}, int(y)) for x, y in rows]
    best_cost = None
    matches = []
    for m in range(2, 13):
        if len(int_rows) < max(6, m + 3):
            continue
        if best_cost is not None and (m, 1) > best_cost:
            break
        q_offsets = [off for d in range(1, m) for off in (-d, d)]
        r_offsets = [off for off in range(-((m - 1) // 2), (m // 2) + 1) if off != 0]
        r_offsets.sort(key=lambda o: (abs(o), o))
        for k in keys:
            xs = [x[k] for x, _ in int_rows]
            ys = [y for _, y in int_rows]
            for op, offsets in (("quotient", q_offsets), ("remainder", r_offsets)):
                if op == "remainder" and not all(0 <= y < m for y in ys):
                    continue
                for off in offsets:
                    cost = (m, abs(off))
                    if best_cost is not None and cost > best_cost:
                        continue
                    if op == "quotient":
                        if not all((xv + off) // m == yv for xv, yv in zip(xs, ys)):
                            continue
                        if len(set(ys)) < 3:
                            continue
                    else:
                        if not all((xv + off) % m == yv for xv, yv in zip(xs, ys)):
                            continue
                        if len({(xv + off) // m for xv in xs}) < 2 or len(set(ys)) < 2:
                            continue
                    cand = {"form": op, "field": k, "modulus": m, "offset": off}
                    if best_cost is None or cost < best_cost:
                        best_cost = cost
                        matches = [cand]
                    elif cost == best_cost:
                        matches.append(cand)
    return matches[0] if len(matches) == 1 else None


_CONST_MOD_FACTORS = (
    (2, ((2, 1),)),
    (3, ((3, 1),)),
    (4, ((2, 2),)),
    (5, ((5, 1),)),
    (6, ((2, 1), (3, 1))),
    (7, ((7, 1),)),
    (8, ((2, 3),)),
    (10, ((2, 1), (5, 1))),
    (11, ((11, 1),)),
    (12, ((2, 2), (3, 1))),
    (13, ((13, 1),)),
    (16, ((2, 4),)),
    (24, ((2, 3), (3, 1))),
)


def _solve_prime_power_mod(A, ys, p, e):
    """Exact Gauss-Jordan inverse mod p + Hensel lift to Z/p^e Z; fails closed unless full rank."""
    d = len(A[0])
    piv_rows = []
    basis = []
    for r_idx, row in enumerate(A):
        v = [x % p for x in row]
        for prow, pcol in basis:
            f = v[pcol]
            if f:
                v = [(a - f * b) % p for a, b in zip(v, prow)]
        pcol = next((j for j, val in enumerate(v) if val), None)
        if pcol is not None:
            inv_v = pow(v[pcol], -1, p)
            basis.append(([(x * inv_v) % p for x in v], pcol))
            piv_rows.append(r_idx)
            if len(piv_rows) == d:
                break
    if len(piv_rows) < d:
        return None
    M = [[A[ri][j] % p for j in range(d)] for ri in piv_rows]
    inv_m = [[1 if i == j else 0 for j in range(d)] for i in range(d)]
    for col in range(d):
        piv = next((r for r in range(col, d) if M[r][col] % p != 0), None)
        if piv is None:
            return None
        M[col], M[piv] = M[piv], M[col]
        inv_m[col], inv_m[piv] = inv_m[piv], inv_m[col]
        inv_p = pow(M[col][col], -1, p)
        M[col] = [(x * inv_p) % p for x in M[col]]
        inv_m[col] = [(x * inv_p) % p for x in inv_m[col]]
        for r in range(d):
            if r != col and M[r][col]:
                f = M[r][col]
                M[r] = [(a - f * b) % p for a, b in zip(M[r], M[col])]
                inv_m[r] = [(a - f * b) % p for a, b in zip(inv_m[r], inv_m[col])]
    M_exact = [A[ri] for ri in piv_rows]
    y_piv = [ys[ri] for ri in piv_rows]
    c = [0] * d
    pk = 1
    for _ in range(e):
        rem = [((y_piv[i] - sum(M_exact[i][j] * c[j] for j in range(d))) // pk) % p for i in range(d)]
        delta = [sum(inv_m[i][j] * rem[j] for j in range(d)) % p for i in range(d)]
        pk_next = pk * p
        c = [(c[j] + pk * delta[j]) % pk_next for j in range(d)]
        pk = pk_next
    q = p ** e
    if not all(sum(row[j] * c[j] for j in range(d)) % q == y % q for row, y in zip(A, ys)):
        return None
    return c


def _fit_const_mod_div_affine(rows, keys):
    """Exact multivariate constant-modulus `(c0 + sum c_k*x_k) % m` (Hensel+CRT) and `// m`."""
    if not (2 <= len(keys) <= 6) or len(rows) < max(len(keys) + 4, 8):
        return None
    if not all(type(y) is Fraction and y.denominator == 1 and
               all(type(x.get(k)) is Fraction and x[k].denominator == 1 for k in keys) for x, y in rows):
        return None
    int_rows = [({k: int(x[k]) for k in keys}, int(y)) for x, y in rows]
    ys = [y for _, y in int_rows]
    y_min, y_max = min(ys), max(ys)
    distinct_y = len(set(ys))
    if distinct_y < 2:
        return None
    A = [[1] + [x[k] for k in keys] for x, _ in int_rows]
    d = len(keys) + 1

    # 1. Exact modular linear algebra over Z/mZ (prime fields + prime-power Hensel lift + CRT)
    if y_min >= 0:
        for m, factors in _CONST_MOD_FACTORS:
            if y_max >= m:
                continue
            parts = []
            ok_factors = True
            for p, e in factors:
                cp = _solve_prime_power_mod(A, ys, p, e)
                if cp is None:
                    ok_factors = False
                    break
                parts.append((cp, p ** e))
            if not ok_factors:
                continue
            if len(parts) == 1:
                sol = parts[0][0]
            else:
                sol = [0] * d
                for cp, q in parts:
                    m_i = m // q
                    inv_i = pow(m_i, -1, q)
                    for j in range(d):
                        sol[j] = (sol[j] + cp[j] * m_i * inv_i) % m
            if m >= 3:
                sol = [v if v <= m // 2 else v - m for v in sol]
            if sum(1 for v in sol[1:] if v != 0) < 2:
                continue
            wraps = set()
            valid = True
            for row, y in zip(A, ys):
                val = sum(a * b for a, b in zip(row, sol))
                if val % m != y:
                    valid = False
                    break
                wraps.add(val // m)
            if valid and len(wraps) >= 2:
                terms = ([[str(sol[0]), []]] if sol[0] else []) + [
                    [str(c), [k]] for c, k in zip(sol[1:], keys) if c
                ]
                return {"form": "mod_affine", "terms": terms, "modulus": m}

    # 2. Constant-modulus multivariate quotient `(c0 + sum c_k*x_k) // m` (requires >= 3 distinct quotients)
    if len(keys) <= 3 and distinct_y >= 3:
        best_cost = None
        matches = []
        coeff_vals = (-3, -2, -1, 0, 1, 2, 3) if len(keys) == 2 else (-1, 0, 1, 2)
        for m in (2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 24):
            if best_cost is not None and (m, 2) > best_cost:
                break
            for coeffs in product(coeff_vals, repeat=len(keys)):
                if sum(1 for c in coeffs if c != 0) < 2:
                    continue
                l1 = sum(abs(c) for c in coeffs)
                for c0 in (0, 1, -1):
                    cost = (m, l1 + abs(c0))
                    if best_cost is not None and cost > best_cost:
                        continue
                    ok = True
                    for x, y in int_rows:
                        if (c0 + sum(c * x[k] for c, k in zip(coeffs, keys))) // m != y:
                            ok = False
                            break
                    if ok:
                        terms = ([[str(c0), []]] if c0 else []) + [
                            [str(c), [k]] for c, k in zip(coeffs, keys) if c
                        ]
                        cand = {"form": "div_affine", "terms": terms, "modulus": m}
                        if best_cost is None or cost < best_cost:
                            best_cost = cost
                            matches = [cand]
                        elif cost == best_cost:
                            matches.append(cand)
        if len(matches) == 1:
            return matches[0]
    return None


def _fit_piecewise_hinge(rows, keys):
    """Discover an exact 2-slope piecewise linear hinge `(L_left if x[k] <= t else L_right)`.

    When the two full-rank linear regimes intersect continuously at an exact Fraction `x*`
    inside the gap `[split, next_val]`, uses `x*` directly — rediscovering hidden knees
    (such as an audio compressor threshold T or |x| at 0) strictly from empty space.
    """
    if not (1 <= len(keys) <= 4) or len(rows) < 2 * (len(keys) + 2):
        return None
    min_side = len(keys) + 2
    matches = []
    seen = set()

    for k in keys:
        vals = sorted({x[k] for x, _ in rows})
        for idx, s in enumerate(vals[:-1]):
            left = [(x, y) for x, y in rows if x[k] <= s]
            right = [(x, y) for x, y in rows if x[k] > s]
            if len(left) < min_side or len(right) < min_side:
                continue
            p_left = _fit(left, keys, 1)
            if p_left is None or p_left["rank"] != p_left["basis_size"]:
                continue
            p_right = _fit(right, keys, 1)
            if p_right is None or p_right["rank"] != p_right["basis_size"]:
                continue
            if p_left["terms"] == p_right["terms"]:
                continue

            # Compute exact algebraic intersection along axis `k` if all other slopes match
            l_map = {tuple(t): Fraction(c) for c, t in p_left["terms"]}
            r_map = {tuple(t): Fraction(c) for c, t in p_right["terms"]}
            other_same = all(
                l_map.get((oj,), Fraction(0)) == r_map.get((oj,), Fraction(0))
                for oj in keys if oj != k
            )
            threshold = s
            continuous = False
            next_v = vals[idx + 1]
            if other_same:
                da = l_map.get((k,), Fraction(0)) - r_map.get((k,), Fraction(0))
                db = r_map.get((), Fraction(0)) - l_map.get((), Fraction(0))
                if da != 0:
                    x_star = db / da
                    if s <= x_star <= next_v:
                        threshold = x_star
                        continuous = True

            # Verify exact match on every row with the resolved threshold
            cand = {
                "form": "piecewise",
                "field": k,
                "threshold": str(threshold),
                "continuous": continuous,
                "left": p_left["terms"],
                "right": p_right["terms"],
            }
            sig = (k, str(threshold), tuple((c, tuple(t)) for c, t in cand["left"]),
                   tuple((c, tuple(t)) for c, t in cand["right"]))
            if sig in seen:
                continue
            ok = True
            for x, target in rows:
                terms = cand["left"] if x[k] <= threshold else cand["right"]
                got = sum((Fraction(c) * _term(x, t) for c, t in terms), Fraction(0))
                if got != target:
                    ok = False
                    break
            if ok:
                seen.add(sig)
                matches.append(cand)

    if matches:
        # Prefer continuous algebraic intersections; fail closed if multiple distinct models tie
        cont = [m for m in matches if m["continuous"]]
        pool = cont if cont else matches
        return pool[0] if len(pool) == 1 else None

    # 3-piece continuous piecewise linear (e.g., deadzone / LASSO soft-thresholding / long strangle):
    # left (x[k] <= t1), mid (t1 < x[k] < t2), right (x[k] >= t2) with exact continuous knots t1 < t2.
    if len(rows) < 3 * min_side:
        return None
    tri_matches = []
    tri_seen = set()
    for k in keys:
        vals = sorted({x[k] for x, _ in rows})
        if len(vals) < 6 or len(vals) > 48:
            continue
        for i in range(len(vals) - 2):
            s1 = vals[i]
            left = [(x, y) for x, y in rows if x[k] <= s1]
            if len(left) < min_side:
                continue
            p_left = _fit(left, keys, 1)
            if p_left is None or p_left["rank"] != p_left["basis_size"]:
                continue
            l_map = {tuple(t): Fraction(c) for c, t in p_left["terms"]}
            for j in range(i + 1, len(vals) - 1):
                s2 = vals[j]
                mid = [(x, y) for x, y in rows if s1 < x[k] <= s2]
                if len(mid) < min_side:
                    continue
                right = [(x, y) for x, y in rows if x[k] > s2]
                if len(right) < min_side:
                    break
                p_mid = _fit(mid, keys, 1)
                if p_mid is None or p_mid["rank"] != p_mid["basis_size"] or p_mid["terms"] == p_left["terms"]:
                    continue
                p_right = _fit(right, keys, 1)
                if p_right is None or p_right["rank"] != p_right["basis_size"] or p_right["terms"] == p_mid["terms"]:
                    continue
                m_map = {tuple(t): Fraction(c) for c, t in p_mid["terms"]}
                r_map = {tuple(t): Fraction(c) for c, t in p_right["terms"]}
                if not all(
                    l_map.get((oj,), Fraction(0)) == m_map.get((oj,), Fraction(0)) == r_map.get((oj,), Fraction(0))
                    for oj in keys if oj != k
                ):
                    continue
                da1 = l_map.get((k,), Fraction(0)) - m_map.get((k,), Fraction(0))
                db1 = m_map.get((), Fraction(0)) - l_map.get((), Fraction(0))
                da2 = m_map.get((k,), Fraction(0)) - r_map.get((k,), Fraction(0))
                db2 = r_map.get((), Fraction(0)) - m_map.get((), Fraction(0))
                if da1 == 0 or da2 == 0:
                    continue
                t1 = db1 / da1
                t2 = db2 / da2
                if not (s1 <= t1 <= vals[i + 1] and s2 <= t2 <= vals[j + 1] and t1 < t2):
                    continue
                cand = {
                    "form": "piecewise",
                    "field": k,
                    "threshold": str(t1),
                    "high_threshold": str(t2),
                    "continuous": True,
                    "left": p_left["terms"],
                    "mid": p_mid["terms"],
                    "right": p_right["terms"],
                }
                sig = (
                    k,
                    str(t1),
                    str(t2),
                    tuple((c, tuple(t)) for c, t in cand["left"]),
                    tuple((c, tuple(t)) for c, t in cand["mid"]),
                    tuple((c, tuple(t)) for c, t in cand["right"]),
                )
                if sig in tri_seen:
                    continue
                ok = True
                for x, target in rows:
                    xv = x[k]
                    terms = cand["left"] if xv <= t1 else (cand["right"] if xv >= t2 else cand["mid"])
                    got = sum((Fraction(c) * _term(x, t) for c, t in terms), Fraction(0))
                    if got != target:
                        ok = False
                        break
                if ok:
                    tri_seen.add(sig)
                    tri_matches.append(cand)
    return tri_matches[0] if len(tri_matches) == 1 else None


def _fit_minmax_linear(rows, keys):
    """Discover an exact continuous 2-face piecewise-linear law `min(L1, L2)` or `max(L1, L2)`.

    Every continuous 2-piece piecewise-linear function in Q^d is identically either concave
    (`min(L1, L2)`) or convex (`max(L1, L2)`) across its crease hyperplane `L1(x) == L2(x)`.
    Uses deterministic projection-slice seeding + exact Fraction residual peeling, failing
    closed unless both faces have full rank, >= d+2 strictly active rows, and a unique match.
    """
    if not (2 <= len(keys) <= 4) or len(rows) < 2 * (len(keys) + 2):
        return None
    min_side = len(keys) + 2

    # Deterministic scalar projections: axes + pairwise differences/sums
    projs = [lambda x, k=k: x[k] for k in keys]
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            ki, kj = keys[i], keys[j]
            projs.append(lambda x, a=ki, b=kj: x[a] - x[b])
            projs.append(lambda x, a=ki, b=kj: x[a] + x[b])

    matches = []
    seen = set()
    tried_p1 = set()

    for proj in projs:
        pvals = [proj(x) for x, _ in rows]
        uniq = sorted(set(pvals))
        if len(uniq) < 3:
            continue
        idxs = sorted({max(0, min(len(uniq) - 1, (len(uniq) * num) // den))
                       for num, den in ((1, 4), (1, 3), (1, 2), (2, 3), (3, 4))})
        for ci in idxs:
            cut = uniq[ci]
            for sub in (
                [row for row, pv in zip(rows, pvals) if pv <= cut],
                [row for row, pv in zip(rows, pvals) if pv >= cut],
            ):
                if len(sub) < min_side or len(sub) >= len(rows) - min_side + 1:
                    continue
                p1 = _fit(sub, keys, 1)
                if p1 is None or p1["rank"] != p1["basis_size"]:
                    continue
                p1_sig = tuple((c, tuple(t)) for c, t in p1["terms"])
                if p1_sig in tried_p1:
                    continue
                tried_p1.add(p1_sig)

                rest = [(x, y) for x, y in rows if _polynomial(p1, x) != y]
                if len(rest) < min_side:
                    continue
                p2 = _fit(rest, keys, 1)
                if p2 is None or p2["rank"] != p2["basis_size"] or p2["terms"] == p1["terms"]:
                    continue

                left_t, right_t = sorted([p1["terms"], p2["terms"]], key=lambda ts: (len(ts), ts))
                left_r, right_r = {"terms": left_t}, {"terms": right_t}
                vals_lr = [(_polynomial(left_r, x), _polynomial(right_r, x), y) for x, y in rows]
                n_lt = sum(1 for lv, rv, _ in vals_lr if lv < rv)
                n_gt = sum(1 for lv, rv, _ in vals_lr if lv > rv)
                if n_lt < min_side or n_gt < min_side:
                    continue

                for op in ("min", "max"):
                    ok = all((lv if (lv <= rv if op == "min" else lv >= rv) else rv) == y
                             for lv, rv, y in vals_lr)
                    if ok:
                        sig = (
                            op,
                            tuple((c, tuple(t)) for c, t in left_t),
                            tuple((c, tuple(t)) for c, t in right_t),
                        )
                        if sig not in seen:
                            seen.add(sig)
                            matches.append({"form": "minmax", "op": op, "left": left_t, "right": right_t})

    return matches[0] if len(matches) == 1 else None


_EXTENDED_SCIENTIFIC_MODULI = (30, 32, 36, 48, 60, 64, 90, 100, 120, 128, 180, 256, 360, 1000)


def _numeric_rule(rows):
    """Only expanded input and expected values enter fitting. No AC expressions."""
    keys = sorted({k for x, _ in rows for k in x})
    numeric = (len(keys) <= 6 and all(type(y) is Fraction and
               all(type(x.get(k)) is Fraction for k in keys) for x, y in rows))
    if numeric:
        program = _fit(rows, keys, 1)
        if program is not None:
            return program
        rem_quot_hits = []
        for m in range(2, 25):
            for k in keys:
                for op in ("remainder", "quotient"):
                    if all((x[k] % m if op == "remainder" else x[k] // m) == y for x, y in rows):
                        rem_quot_hits.append({"form": op, "field": k, "modulus": m})
        if len(rem_quot_hits) == 1:
            return rem_quot_hits[0]
        if not rem_quot_hits:
            ext_hits = []
            for k in keys:
                vals = [x[k] for x, _ in rows]
                if not vals:
                    continue
                span = max(vals) - min(vals)
                for m in _EXTENDED_SCIENTIFIC_MODULI:
                    if span < m or len({v // m for v in vals}) < 3:
                        continue
                    for op in ("remainder", "quotient"):
                        fn = (lambda a, b: a % b) if op == "remainder" else (lambda a, b: a // b)
                        if not all(fn(x[k], m) == y for x, y in rows):
                            continue
                        # Neighbor uniqueness: reject sparse-grid collisions where m-1 or m+1 also fits all rows.
                        if any(all(fn(x[k], nb) == y for x, y in rows) for nb in (m - 1, m + 1)):
                            continue
                        ext_hits.append({"form": op, "field": k, "modulus": m})
            if len(ext_hits) == 1:
                return ext_hits[0]
        underdet_poly = None
        for d in (2, 3):
            program = _fit(rows, keys, d)
            if program is not None:
                if program["rank"] == program["basis_size"]:
                    return program
                if underdet_poly is None:
                    underdet_poly = program
        program = _fit_rational_search(rows, keys)
        if program is not None:
            return program
        program = _fit_const_mod_div_affine(rows, keys)
        if program is not None:
            return program
        if underdet_poly is not None:
            return underdet_poly
        program = _fit_modular_affine(rows, keys)
        if program is not None:
            return program
        program = _fit_shifted_mod_div(rows, keys)
        if program is not None:
            return program
        program = guards.infer_self(rows, lambda r, ks: _fit(r, ks, 1), _polynomial)
        if program is not None:
            return program
        program = _fit_piecewise_hinge(rows, keys)
        if program is not None:
            return program
        program = _fit_minmax_linear(rows, keys)
        if program is not None:
            return program
    return None


def _fit_categorical_dispatch(rows):
    """Fit exact linear (or null) rules partitioned by categorical (`str`/`bool`) input keys."""
    keys = sorted({k for x, _ in rows for k in x})
    if len(keys) < 2 or len(rows) < 6:
        return None
    if not all(y is None or type(y) is Fraction for _, y in rows):
        return None
    if not any(type(y) is Fraction for _, y in rows):
        return None
    cat_keys = []
    num_keys = []
    for k in keys:
        vals = [x.get(k) for x, _ in rows]
        if all(type(v) in (str, bool) for v in vals):
            cat_keys.append(k)
        elif all(type(v) is Fraction for v in vals):
            num_keys.append(k)
        else:
            return None
    if not (1 <= len(cat_keys) <= 3) or not (1 <= len(num_keys) <= 4):
        return None
    groups = {}
    for x, y in rows:
        gkey = tuple(x[k] for k in cat_keys)
        groups.setdefault(gkey, []).append((x, y))
    if not (2 <= len(groups) <= 32) or len(groups) * 2 > len(rows):
        return None
    min_group = len(num_keys) + 2
    cases = []
    has_nonconstant = False
    for gkey in sorted(groups, key=lambda tup: tuple((type(v).__name__, v) for v in tup)):
        grows = groups[gkey]
        if len(grows) < min_group:
            return None
        if all(y is None for _, y in grows):
            cases.append([list(gkey), {"kind": "null"}])
            continue
        if not all(type(y) is Fraction for _, y in grows):
            return None
        poly = _fit(grows, num_keys, 1)
        if poly is None or poly["rank"] != poly["basis_size"]:
            return None
        if any(t for _, t in poly["terms"]):
            has_nonconstant = True
        cases.append([list(gkey), {"kind": "polynomial", "terms": poly["terms"]}])
    if not has_nonconstant:
        return None
    return {"form": "dispatch", "cat_keys": cat_keys, "num_keys": num_keys, "cases": cases}


def _fit_boolean_clause(rows, keys, true_rows, false_rows):
    """Exact Valiant sole-witness conjunction (`bool_and`) and disjunction (`bool_or`) over bool flags.

    Fails closed unless EVERY candidate literal has an observed sole-witness counterexample
    (eliminating constant columns and correlated duplicate flags automatically) and `len(lits) >= 2`.
    """
    if not (2 <= len(keys) <= 16) or len(rows) < 4:
        return None
    if not all(all(type(x.get(k)) is bool for k in keys) for x, _ in rows):
        return None

    def _fit_and(pos_rows, neg_rows):
        cand = []
        for k in keys:
            if all(x[k] is True for x, _ in pos_rows):
                cand.append([k, True])
            elif all(x[k] is False for x, _ in pos_rows):
                cand.append([k, False])
        if len(cand) < 2 or len(rows) < max(4, len(cand) + 2):
            return None
        sole_hit = set()
        for x, _ in neg_rows:
            violated = [i for i, (k, pol) in enumerate(cand) if x[k] != pol]
            if not violated:
                return None
            if len(violated) == 1:
                sole_hit.add(violated[0])
        if len(sole_hit) != len(cand):
            return None
        return cand

    and_lits = _fit_and(true_rows, false_rows)
    if and_lits is not None:
        return {"form": "predicate", "op": "bool_and", "literals": and_lits}
    or_dual = _fit_and(false_rows, true_rows)
    if or_dual is not None:
        return {"form": "predicate", "op": "bool_or", "literals": [[k, not pol] for k, pol in or_dual]}
    return None


def _fit_boolean_predicate(rows):
    """Exact pure-stdlib geometric & logic boolean law fitter.

    Discovers parameter-free or uniquely determined exact predicates:
      0. ``bool_and`` / ``bool_or``: Valiant exact sole-witness conjunction/disjunction over bool flags.
      1. ``eq_zero`` / ``ne_zero``: unique 1-D nullspace affine hyperplane ``c0 + sum c_k*x_k == 0``
         (e.g. conservation law ``a + b - c - d == 0``).
      2. ``abs_le`` / ``abs_lt``: witnessed symmetric tolerance band ``|x_a - x_b| <= x_r``
         or origin-centered cone ``|x_a| <= x_r``.
    """
    if not rows or not all(type(y) is bool for _, y in rows):
        return None
    keys = sorted({k for x, _ in rows for k in x})
    true_rows = [(x, y) for x, y in rows if y is True]
    false_rows = [(x, y) for x, y in rows if y is False]
    if not true_rows or not false_rows:
        return None
    clause = _fit_boolean_clause(rows, keys, true_rows, false_rows)
    if clause is not None:
        return clause
    if not (1 <= len(keys) <= 6):
        return None
    if not all(all(type(x.get(k)) is Fraction for k in keys) for x, _ in rows):
        return None

    # 1. Exact affine hyperplane (`eq_zero` on True rows, or `ne_zero` on False rows)
    terms_basis = [()] + [(k,) for k in keys]
    ncols = len(terms_basis)
    for op, zero_rows, nonzero_rows in (("eq_zero", true_rows, false_rows), ("ne_zero", false_rows, true_rows)):
        if len(zero_rows) < len(keys) + 2 or len(nonzero_rows) < 2:
            continue
        pivots = {}
        for x, _ in zero_rows:
            vec = [_term(x, t) for t in terms_basis]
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
        if len(free) != 1:
            continue
        fcol = free[0]
        sol = [Fraction(0)] * ncols
        sol[fcol] = Fraction(1)
        for pj, prow in pivots.items():
            sol[pj] = -prow[fcol]
        if not any(sol[1:]):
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
        first_var = next((iv for iv in ints[1:] if iv != 0), 0)
        if first_var < 0:
            ints = [-iv for iv in ints]
        terms = [[str(c), list(t)] for c, t in zip(ints, terms_basis) if c]
        if all(sum((Fraction(c) * _term(x, t) for c, t in terms), Fraction(0)) == 0 for x, _ in zero_rows) and all(
            sum((Fraction(c) * _term(x, t) for c, t in terms), Fraction(0)) != 0 for x, _ in nonzero_rows
        ):
            return {"form": "predicate", "op": op, "terms": terms}

    # 2. Exact symmetric tolerance band `|a - b| <= r` / `|a - b| < r`, or origin-centered cone `|a| <= r` / `|a| < r`
    if len(keys) >= 2 and len(true_rows) >= 4 and len(false_rows) >= 4 and len(rows) >= 12:
        band_hits = []
        if len(keys) >= 3:
            for i, a in enumerate(keys):
                for b in keys[i + 1:]:
                    for r in keys:
                        if r == a or r == b:
                            continue
                        for op in ("abs_le", "abs_lt"):
                            ok = True
                            saw_eq = False
                            saw_pos_fail = False
                            saw_neg_fail = False
                            saw_nondeg = False
                            for x, y in rows:
                                diff = x[a] - x[b]
                                rad = x[r]
                                ad = abs(diff)
                                pred = (ad <= rad) if op == "abs_le" else (ad < rad)
                                if pred != y:
                                    ok = False
                                    break
                                if ad == rad:
                                    saw_eq = True
                                if not y:
                                    if diff > rad:
                                        saw_pos_fail = True
                                    elif -diff > rad:
                                        saw_neg_fail = True
                                elif diff != 0 or rad > 0:
                                    saw_nondeg = True
                            if ok and saw_eq and saw_pos_fail and saw_neg_fail and saw_nondeg:
                                band_hits.append({"form": "predicate", "op": op, "left": a, "right": b, "radius": r})
        if len(band_hits) == 1:
            return band_hits[0]
        if not band_hits:
            cone_hits = []
            for a in keys:
                for r in keys:
                    if r == a:
                        continue
                    for op in ("abs_le", "abs_lt"):
                        ok = True
                        saw_eq = False
                        saw_pos_fail = False
                        saw_neg_fail = False
                        saw_nondeg = False
                        for x, y in rows:
                            diff = x[a]
                            rad = x[r]
                            ad = abs(diff)
                            pred = (ad <= rad) if op == "abs_le" else (ad < rad)
                            if pred != y:
                                ok = False
                                break
                            if ad == rad:
                                saw_eq = True
                            if not y:
                                if diff > rad:
                                    saw_pos_fail = True
                                elif -diff > rad:
                                    saw_neg_fail = True
                            elif diff != 0 or rad > 0:
                                saw_nondeg = True
                        if ok and saw_eq and saw_pos_fail and saw_neg_fail and saw_nondeg:
                            cone_hits.append({"form": "predicate", "op": op, "left": a, "radius": r})
            if len(cone_hits) == 1:
                return cone_hits[0]

    # 3. 1-D witnessed closed convex interval `lo <= x[k] <= hi`
    # Requires >= 3 distinct True values and witnessed False walls on BOTH sides (`< lo` and `> hi`);
    # fails closed if multiple axes tie (e.g. correlated duplicate columns).
    interval_hits = []
    for k in keys:
        t_vals = sorted({x[k] for x, _ in true_rows})
        if len(t_vals) < 3:
            continue
        lo, hi = t_vals[0], t_vals[-1]
        if not (lo < hi):
            continue
        saw_below = False
        saw_above = False
        ok = True
        for x, _ in false_rows:
            v = x[k]
            if lo <= v <= hi:
                ok = False
                break
            if v < lo:
                saw_below = True
            else:
                saw_above = True
        if ok and saw_below and saw_above:
            interval_hits.append({"form": "predicate", "op": "interval", "field": k, "low": str(lo), "high": str(hi)})
    if len(interval_hits) == 1:
        return interval_hits[0]
    # 4. Monotone 1-D half-line threshold (`x >= threshold` or `x <= threshold`), requiring >= 3
    #    distinct values on BOTH sides and failing closed if multiple correlated axes tie.
    ray_hits = []
    for k in keys:
        t_vals = sorted({x[k] for x, _ in true_rows})
        f_vals = sorted({x[k] for x, _ in false_rows})
        if len(t_vals) < 3 or len(f_vals) < 3:
            continue
        if f_vals[-1] < t_vals[0]:
            ray_hits.append({"form": "predicate", "op": "ge", "field": k, "threshold": str(t_vals[0])})
        elif t_vals[-1] < f_vals[0]:
            ray_hits.append({"form": "predicate", "op": "le", "field": k, "threshold": str(t_vals[-1])})
    if len(ray_hits) == 1:
        return ray_hits[0]
    # 5. Exact multi-variable affine half-space (`c0 + sum c_k*x_k <= 0` or `< 0`),
    #    requiring >= d affinely independent wall witnesses on H(x)=0, >= 2 interior points
    #    on both sides, minimum L1 complexity, and failing closed on ties.
    if 2 <= len(keys) <= 3 and len(true_rows) >= len(keys) + 2 and len(false_rows) >= len(keys) + 2:
        d = len(keys)

        def _affine_rank(pts):
            pivs = {}
            for x in pts:
                vec = [Fraction(1)] + [x[k] for k in keys]
                for j, piv in sorted(pivs.items()):
                    if vec[j]:
                        f = vec[j]
                        vec = [a - f * b for a, b in zip(vec, piv)]
                j = next((i for i, v in enumerate(vec) if v), None)
                if j is not None:
                    inv = Fraction(1, 1) / vec[j]
                    pivs[j] = [v * inv for v in vec]
                if len(pivs) == d:
                    return d
            return len(pivs)

        best_cost = None
        hs_hits = []
        coeff_rng = (-3, -2, -1, 0, 1, 2, 3) if d == 2 else (-2, -1, 0, 1, 2)
        for coeffs in product(coeff_rng, repeat=d):
            if sum(1 for c in coeffs if c != 0) < 2:
                continue
            l1_w = sum(abs(c) for c in coeffs)
            if l1_w > 6:
                continue
            g_w = 0
            for c in coeffs:
                g_w = math.gcd(g_w, abs(c))
            if g_w != 1:
                continue
            t_projs = [sum((c * x[k] for c, k in zip(coeffs, keys)), Fraction(0)) for x, _ in true_rows]
            f_projs = [sum((c * x[k] for c, k in zip(coeffs, keys)), Fraction(0)) for x, _ in false_rows]
            t_max = max(t_projs)
            f_min = min(f_projs)
            if not (t_max < f_min):
                continue
            for op, boundary, wall_rows, wall_projs, other_projs, is_lt in (
                ("le_zero", t_max, true_rows, t_projs, f_projs, False),
                ("lt_zero", f_min, false_rows, f_projs, t_projs, True),
            ):
                c0 = -boundary
                # Normalize rational c0 to primitive integers
                lcm_c = c0.denominator
                ints = [int(c0 * lcm_c)] + [c * lcm_c for c in coeffs]
                g_all = 0
                for iv in ints:
                    g_all = math.gcd(g_all, abs(iv))
                if g_all > 1:
                    ints = [iv // g_all for iv in ints]
                cost = (sum(abs(iv) for iv in ints), 1 if ints[0] != 0 else 0, sum(1 for iv in ints[1:] if iv != 0))
                if best_cost is not None and cost > best_cost:
                    continue
                strict_same = sum(1 for p in wall_projs if (p > boundary if is_lt else p < boundary))
                if strict_same < 2 or len(other_projs) < 2:
                    continue
                wall_pts = [x for (x, _), p in zip(wall_rows, wall_projs) if p == boundary]
                if len(wall_pts) < d or _affine_rank(wall_pts) < d:
                    continue
                terms = ([[str(ints[0]), []]] if ints[0] else []) + [
                    [str(iv), [k]] for iv, k in zip(ints[1:], keys) if iv
                ]
                cand = {"form": "predicate", "op": op, "terms": terms}
                if best_cost is None or cost < best_cost:
                    best_cost = cost
                    hs_hits = [cand]
                elif cost == best_cost and cand not in hs_hits:
                    hs_hits.append(cand)
        if len(hs_hits) == 1:
            return hs_hits[0]
    return None


def _decision(rows):
    program = behavior.synthesize([(_record(x), _scalar(y)) for x, y in rows])
    return {"form": "decision", "program": program}


def induce(rows):
    """Independent fit of one output with no companion observations."""
    return _numeric_rule(rows) or _fit_boolean_predicate(rows) or _fit_categorical_dispatch(rows) or _decision(rows)


def _polynomial(rule, x):
    return sum((Fraction(c) * _term(x, t) for c, t in rule["terms"]), Fraction(0))


def _reuse(rules, examples):
    """Only consider full-rank polynomials with all required inputs available."""
    keys = set(examples[0][0])
    for x, _ in examples:
        keys.intersection_update(x)
    choices = []
    seen_terms = set()
    for rule in rules.values():
        if (rule["form"] == "polynomial" and rule["rank"] == rule["basis_size"]
                and set(fields(rule)) <= keys):
            sig = tuple((c, tuple(t)) for c, t in rule["terms"])
            if sig not in seen_terms:
                seen_terms.add(sig)
                choices.append(rule)
    if len(choices) > 8:
        return None
    found = None
    for rule in choices:
        match = guards.infer(examples, rule, _polynomial)
        if match:
            if found and found != match:
                return None
            found = match
    return found


def fields(rule):
    if rule["form"] == "select":
        return sorted(set(rule["selector"]["fields"]) |
                      set(fields(rule["previous"])) | set(fields(rule["revised"])))
    if rule["form"] in ("polynomial", "guarded"):
        keys = {k for _, term in rule["terms"] for k in term}
        return sorted(keys | {g["field"] for g in rule.get("guards", []) if g["field"]})
    if rule["form"] == "rational":
        keys = {k for _, term in rule["numerator"] for k in term}
        keys |= {k for _, term in rule["denominator"] for k in term}
        return sorted(keys)
    if rule["form"] in ("mod_affine", "div_affine"):
        keys = {k for _, term in rule["terms"] for k in term}
        if "modulus_field" in rule:
            keys.add(rule["modulus_field"])
        return sorted(keys)
    if rule["form"] == "piecewise":
        keys = {k for _, term in rule["left"] for k in term}
        keys |= {k for _, term in rule.get("mid", ()) for k in term}
        keys |= {k for _, term in rule["right"] for k in term}
        keys.add(rule["field"])
        return sorted(keys)
    if rule["form"] == "minmax":
        keys = {k for _, term in rule["left"] for k in term}
        keys |= {k for _, term in rule["right"] for k in term}
        return sorted(keys)
    if rule["form"] == "dispatch":
        keys = set(rule["cat_keys"])
        for _, br in rule["cases"]:
            if br["kind"] == "polynomial":
                keys |= {k for _, term in br["terms"] for k in term}
        return sorted(keys)
    if rule["form"] == "predicate":
        if rule["op"] in ("bool_and", "bool_or"):
            return sorted(k for k, _ in rule["literals"])
        if rule["op"] in ("eq_zero", "ne_zero", "le_zero", "lt_zero"):
            return sorted({k for _, term in rule["terms"] for k in term})
        if rule["op"] in ("interval", "ge", "le"):
            return [rule["field"]]
        return sorted({k for k in (rule["left"], rule.get("right"), rule["radius"]) if k})
    if rule["form"] == "decision":
        return rule["program"]["fields"]
    return [rule["field"]]


def evaluate(program, raw):
    x = {**program["defaults"], **raw}
    out = {}
    for name, rule in program["outputs"].items():
        if rule["form"] == "select":
            choice = behavior.execute(rule["selector"], _record(x)).get("result")
            if choice not in ("previous", "revised"):
                continue
            rule = rule[choice]
        form = rule["form"]
        if form == "decision":
            pred = behavior.execute(rule["program"], _record(x))
            if "result" in pred:
                v = pred["result"]
                out[name] = Fraction(str(v)) if type(v) in (int, float) else v
        elif form == "dispatch":
            ck = rule["cat_keys"]
            if all(k in x and type(x[k]) in (str, bool) for k in ck):
                want = [x[k] for k in ck]
                branch = next(
                    (br for cvals, br in rule["cases"]
                     if len(cvals) == len(want) and all(type(a) is type(b) and a == b for a, b in zip(cvals, want))),
                    None,
                )
                if branch is not None:
                    if branch["kind"] == "null":
                        out[name] = None
                    elif all(type(x.get(k)) in (int, Fraction) for _, t in branch["terms"] for k in t):
                        out[name] = sum((Fraction(c) * _term(x, t) for c, t in branch["terms"]), Fraction(0))
        elif form == "predicate" and rule["op"] in ("bool_and", "bool_or"):
            if all(type(x.get(k)) is bool for k in fields(rule)):
                if rule["op"] == "bool_and":
                    out[name] = all(x[k] is pol for k, pol in rule["literals"])
                else:
                    out[name] = any(x[k] is pol for k, pol in rule["literals"])
        elif all(type(x.get(k)) in (int, Fraction) for k in fields(rule)):
            if form in ("polynomial", "guarded"):
                value = _polynomial(rule, x)
                out[name] = guards.apply(rule, x, value) if form == "guarded" else value
            elif form == "rational":
                num = sum((Fraction(c) * _term(x, t) for c, t in rule["numerator"]), Fraction(0))
                den = sum((Fraction(c) * _term(x, t) for c, t in rule["denominator"]), Fraction(0))
                if den != 0:
                    out[name] = num / den
            elif form in ("mod_affine", "div_affine"):
                val = _polynomial(rule, x)
                mod = x[rule["modulus_field"]] if "modulus_field" in rule else rule["modulus"]
                if mod > 0:
                    out[name] = Fraction(val % mod if form == "mod_affine" else val // mod)
            elif form == "piecewise":
                xv = x[rule["field"]]
                if "high_threshold" in rule:
                    if xv <= Fraction(rule["threshold"]):
                        terms = rule["left"]
                    elif xv >= Fraction(rule["high_threshold"]):
                        terms = rule["right"]
                    else:
                        terms = rule["mid"]
                else:
                    terms = rule["left"] if xv <= Fraction(rule["threshold"]) else rule["right"]
                out[name] = sum((Fraction(c) * _term(x, t) for c, t in terms), Fraction(0))
            elif form == "minmax":
                lv = sum((Fraction(c) * _term(x, t) for c, t in rule["left"]), Fraction(0))
                rv = sum((Fraction(c) * _term(x, t) for c, t in rule["right"]), Fraction(0))
                out[name] = lv if (lv <= rv if rule["op"] == "min" else lv >= rv) else rv
            elif form == "predicate":
                op = rule["op"]
                if op == "eq_zero":
                    out[name] = (_polynomial(rule, x) == 0)
                elif op == "ne_zero":
                    out[name] = (_polynomial(rule, x) != 0)
                elif op == "le_zero":
                    out[name] = (_polynomial(rule, x) <= 0)
                elif op == "lt_zero":
                    out[name] = (_polynomial(rule, x) < 0)
                elif op in ("abs_le", "abs_lt"):
                    diff = x[rule["left"]] - (x[rule["right"]] if rule.get("right") else Fraction(0))
                    out[name] = (abs(diff) <= x[rule["radius"]]) if op == "abs_le" else (abs(diff) < x[rule["radius"]])
                elif op == "interval":
                    v = x[rule["field"]]
                    out[name] = (Fraction(rule["low"]) <= v <= Fraction(rule["high"]))
                elif op == "ge":
                    out[name] = (x[rule["field"]] >= Fraction(rule["threshold"]))
                elif op == "le":
                    out[name] = (x[rule["field"]] <= Fraction(rule["threshold"]))
            else:
                a, m, off = x[rule["field"]], rule["modulus"], rule.get("offset", 0)
                out[name] = Fraction((a + off) % m if form == "remainder" else (a + off) // m)
    return out


def _format_terms(terms):
    parts = []
    for c, names in terms:
        coefficient = [] if names and c == "1" else [c]
        parts.append(" * ".join(coefficient + names))
    return " + ".join(parts).replace("+ -", "- ") or "0"


def formula(rule):
    if rule["form"] == "select":
        return "select " + formula({"form": "decision", "program": rule["selector"]})
    if rule["form"] == "decision":
        raw = json.dumps(rule["program"], default=serial, sort_keys=True, ensure_ascii=False,
                         allow_nan=False, indent=2) + "\n"
        return "decision " + hashlib.sha256(raw.encode()).hexdigest()[:8]
    if rule["form"] in ("polynomial", "guarded"):
        body = _format_terms(rule["terms"])
        return guards.expression(rule, body) if rule["form"] == "guarded" else body
    if rule["form"] == "rational":
        return f"({_format_terms(rule['numerator'])}) / ({_format_terms(rule['denominator'])})"
    if rule["form"] in ("mod_affine", "div_affine"):
        op = "%" if rule["form"] == "mod_affine" else "//"
        mod_s = rule["modulus_field"] if "modulus_field" in rule else str(rule["modulus"])
        return f"({_format_terms(rule['terms'])}) {op} {mod_s}"
    if rule["form"] == "piecewise":
        if "high_threshold" in rule:
            return (
                f"({_format_terms(rule['left'])} if {rule['field']} <= {rule['threshold']} "
                f"else ({_format_terms(rule['right'])} if {rule['field']} >= {rule['high_threshold']} "
                f"else {_format_terms(rule['mid'])}))"
            )
        return f"({_format_terms(rule['left'])} if {rule['field']} <= {rule['threshold']} else {_format_terms(rule['right'])})"
    if rule["form"] == "minmax":
        return f"{rule['op']}({_format_terms(rule['left'])}, {_format_terms(rule['right'])})"
    if rule["form"] == "predicate":
        op = rule["op"]
        if op in ("bool_and", "bool_or"):
            joiner = " and " if op == "bool_and" else " or "
            return joiner.join(k if pol else f"not {k}" for k, pol in rule["literals"])
        if op == "eq_zero":
            return f"({_format_terms(rule['terms'])}) == 0"
        if op == "ne_zero":
            return f"({_format_terms(rule['terms'])}) != 0"
        if op == "le_zero":
            return f"({_format_terms(rule['terms'])}) <= 0"
        if op == "lt_zero":
            return f"({_format_terms(rule['terms'])}) < 0"
        if op == "interval":
            return f"{rule['low']} <= {rule['field']} <= {rule['high']}"
        if op == "ge":
            return f"{rule['field']} >= {rule['threshold']}"
        if op == "le":
            return f"{rule['field']} <= {rule['threshold']}"
        cmp_op = "<=" if op == "abs_le" else "<"
        lhs_expr = f"{rule['left']} - {rule['right']}" if rule.get("right") else rule["left"]
        return f"|{lhs_expr}| {cmp_op} {rule['radius']}"
    if rule["form"] == "dispatch":
        n_lin = sum(1 for _, br in rule["cases"] if br["kind"] == "polynomial")
        n_null = len(rule["cases"]) - n_lin
        return f"dispatch({', '.join(rule['cat_keys'])}): {n_lin} linear, {n_null} null"
    op = "%" if rule["form"] == "remainder" else "//"
    off = rule.get("offset", 0)
    if off:
        lhs = f"({rule['field']} + {off})" if off > 0 else f"({rule['field']} - {-off})"
        return f"{lhs} {op} {rule['modulus']}"
    return f"{rule['field']} {op} {rule['modulus']}"


def _columns(records, prefix):
    names = sorted({k for record in records for k in record})
    # Preserve the existing tie-break order even when there are more than ten fields.
    width = len(str(len(names) - 1))
    return {name: f"{prefix}{i:0{width}}" for i, name in enumerate(names)}


def _prepare(laws):
    """Resolve the contract before removing its source metadata and column labels."""
    defaults, cases = combine(laws)
    inputs = _columns((x for x, _ in cases), "x")
    outputs = _columns((y for _, y in cases), "y")
    rows = [
        {"inputs": {inputs[k]: x[k] for k in sorted(x)},
         "expected": {outputs[k]: y[k] for k in sorted(y)}}
        for x, y in cases
    ]
    rows.sort(key=lambda r: _identity(r["inputs"]))
    return defaults, {slot: k for k, slot in inputs.items()}, outputs, rows


def observations(laws):
    """Return the positional records available for discovery, including partial outputs."""
    return _prepare(laws)[-1]


def _bind(rule, names):
    """Restore the public interface on a freshly fitted rule. Never rename literal data."""
    if rule["form"] in ("polynomial", "guarded"):
        # A polynomial can be shared by several candidate outputs.
        rule["terms"] = [[c, [names[k] for k in term]] for c, term in rule["terms"]]
        for guard in rule.get("guards", []):
            if guard["field"] is not None:
                guard["field"] = names[guard["field"]]
    elif rule["form"] == "rational":
        rule["numerator"] = [[c, [names[k] for k in term]] for c, term in rule["numerator"]]
        rule["denominator"] = [[c, [names[k] for k in term]] for c, term in rule["denominator"]]
    elif rule["form"] in ("mod_affine", "div_affine"):
        rule["terms"] = [[c, [names[k] for k in term]] for c, term in rule["terms"]]
        if "modulus_field" in rule:
            rule["modulus_field"] = names[rule["modulus_field"]]
    elif rule["form"] == "piecewise":
        rule["field"] = names[rule["field"]]
        rule["left"] = [[c, [names[k] for k in term]] for c, term in rule["left"]]
        if "mid" in rule:
            rule["mid"] = [[c, [names[k] for k in term]] for c, term in rule["mid"]]
        rule["right"] = [[c, [names[k] for k in term]] for c, term in rule["right"]]
    elif rule["form"] == "minmax":
        rule["left"] = [[c, [names[k] for k in term]] for c, term in rule["left"]]
        rule["right"] = [[c, [names[k] for k in term]] for c, term in rule["right"]]
    elif rule["form"] == "dispatch":
        rule["cat_keys"] = [names[k] for k in rule["cat_keys"]]
        rule["num_keys"] = [names[k] for k in rule["num_keys"]]
        for _, br in rule["cases"]:
            if br["kind"] == "polynomial":
                br["terms"] = [[c, [names[k] for k in term]] for c, term in br["terms"]]
    elif rule["form"] == "predicate":
        if rule["op"] in ("bool_and", "bool_or"):
            rule["literals"] = sorted([[names[k], pol] for k, pol in rule["literals"]], key=lambda item: item[0])
        elif rule["op"] in ("eq_zero", "ne_zero", "le_zero", "lt_zero"):
            rule["terms"] = [[c, [names[k] for k in term]] for c, term in rule["terms"]]
        elif rule["op"] in ("interval", "ge", "le"):
            rule["field"] = names[rule["field"]]
        else:
            rule["left"] = names[rule["left"]]
            if rule.get("right") is not None:
                rule["right"] = names[rule["right"]]
            rule["radius"] = names[rule["radius"]]
    elif rule["form"] == "decision":
        behavior.bind_fields(rule["program"], names)
    else:
        rule["field"] = names[rule["field"]]
    return rule


def compile_release(laws):
    """Fit from positional observations alone. Continuation is a separate operation."""
    defaults, names, outputs, rows = _prepare(laws)
    samples = {s: [(r["inputs"], r["expected"][s]) for r in rows if s in r["expected"]]
               for s in outputs.values()}
    if len(samples) == 1:
        fits = {s: induce(examples) for s, examples in samples.items()}
    else:
        # Explore shared rules before constructing a potentially large tree.
        numeric = {s: r for s, rows_for_slot in samples.items()
                   if (r := _numeric_rule(rows_for_slot)) is not None}
        fits = {s: numeric.get(s) or _reuse(numeric, examples) or _fit_boolean_predicate(examples)
                or _fit_categorical_dispatch(examples) or _decision(examples)
                for s, examples in samples.items()}
    rules = {name: _bind(fits[slot], names) for name, slot in outputs.items()}
    inputs = sorted({k for r in rules.values() for k in fields(r)})
    program = {"defaults": defaults, "inputs": inputs, "outputs": rules,
               "bindings": {k: fields(r) for k, r in rules.items()}}
    # Verify the bound model against the stated laws, including output types.
    for law in laws:
        if score(program, law.cases)[0] != len(law.cases):
            raise ValueError(f"fitted program does not satisfy {law.name}")
    return program


def score(program, cases):
    count = 0
    for x, y in cases:
        got = evaluate(program, x)
        count += all(k in got and type(v) is type(got[k]) and got[k] == v for k, v in y.items())
    return [count, len(cases)]


def _diff(previous, program):
    if previous is None:
        return ["initial"]
    change = []
    before, after = set(previous["inputs"]), set(program["inputs"])
    for k in sorted(after-before):
        change.append("input +" + k)
    for k in sorted(before-after):
        change.append("input -" + k)
    for k, r in program["outputs"].items():
        if k not in previous["outputs"]:
            change.append("output +" + k)
        elif formula(previous["outputs"][k]) != formula(r):
            change.append("rule " + k)
    if previous["defaults"] != program["defaults"]:
        change.append("defaults")
    return change or ["confirmed"]


def series(text):
    domain, laws = parse(text)
    versions, previous = [], None
    for i, law in enumerate(laws, 1):
        model = compile_release(laws[:i])
        matrix = [score(model, item.cases) for item in laws]
        if any(a != b for a, b in matrix[:i]):
            raise ValueError(f"{law.name} cannot preserve all earlier requirements")
        versions.append({"index": i, "law": law.name, "line": law.line,
                         "changes": _diff(previous, model), "program": model,
                         "rules": {k: formula(v) for k, v in model["outputs"].items()},
                         "scores": matrix})
        previous = model
    return {"domain": domain, "source": hashlib.sha256(text.encode()).hexdigest(), "versions": versions}
