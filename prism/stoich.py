"""Prism Exact Rational Stoichiometry, Conservation Laws & Polyrhythmic Metering.

Unifies Exact Rational Algebra (Gauss-Jordan RREF and primitive integer rational-basis
nullspaces over ``Q`` via ``fractions.Fraction`` with bit-length safety caps — zero
floating-point drift), Chemical Stoichiometry & Physics Conservation Laws (exact
Motzkin-Burger double-description extreme rays for semipositive Petri-net P-invariants
``ker(S^T) >= 0`` and irreversible T-invariants ``ker(S) >= 0``, plus exact reaction
equation balancing with positive-feasibility proofs), Real Systems Resource Auditing
(full-corpus Python AST context-manager/wrapper/receiver-aware + Rust-lifetime-safe
polyglot acquire/release/latch stoichiometry with parse-error propagation), and
Music/DSP Polyrhythmic Metering ($O(n)$ quotient-remainder Bjorklund Euclidean rhythms,
exact rational bar conservation, LCM super-period alignment, and Tenney harmonic height).

Leaf-safe dependency rule: module-level imports ONLY Python stdlib -> guaranteed 0 cycles.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from fractions import Fraction
import math
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

__all__ = [
    "StoichiometryReport",
    "ReactionBalanceReport",
    "RationalMeterReport",
    "ResourceAuditReport",
    "rational_rref",
    "rational_nullspace",
    "analyze_stoichiometry",
    "balance_reaction",
    "bjorklund_rhythm",
    "analyze_rational_meter",
    "audit_resource_stoichiometry",
    "analyze_paths_stoich",
    "format_stoich_report",
]

_STOICH_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)

_MAX_RREF_DIM = 128
_MAX_RATIONAL_BITS = 8192
_MAX_CONE_DIM = 48
_MAX_CONE_PAIRS = 4096
_MAX_CONE_RAYS = 128
_MAX_BJORKLUND_STEPS = 250_000


def _check_fraction_bits(q: Fraction, *, label: str = "rational") -> Fraction:
    if q.numerator.bit_length() > _MAX_RATIONAL_BITS or q.denominator.bit_length() > _MAX_RATIONAL_BITS:
        raise ValueError(f"{label} exceeded exact rational bit-length limit ({_MAX_RATIONAL_BITS} bits)")
    return q


def _to_fraction(val: Any, *, label: str = "value") -> Fraction:
    """Convert an exact int, Fraction, or finite float into an exact Fraction (reject bool/NaN/Inf)."""
    if isinstance(val, bool):
        raise ValueError(f"{label} must be numeric (int, float, or Fraction), not bool")
    if isinstance(val, Fraction):
        return _check_fraction_bits(val, label=label)
    if isinstance(val, int):
        if val.bit_length() > _MAX_RATIONAL_BITS:
            raise ValueError(f"{label} exceeded exact integer bit-length limit ({_MAX_RATIONAL_BITS} bits)")
        return Fraction(val, 1)
    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValueError(f"{label} must be finite, got {val!r}")
        # Parse decimal representation so 0.1 -> Fraction(1, 10) instead of IEEE-754 binary fraction
        return _check_fraction_bits(Fraction(str(val)), label=label)
    raise ValueError(f"{label} must be int, float, or Fraction, got {type(val).__name__}")


def _primitive_int_vector(vec: Sequence[Fraction]) -> tuple[int, ...]:
    """Scale a rational vector to canonical primitive integers (gcd == 1, first nonzero > 0)."""
    if not vec:
        return ()
    lcm_den = 1
    for x in vec:
        if x.denominator != 1:
            lcm_den = math.lcm(lcm_den, x.denominator)
            if lcm_den.bit_length() > _MAX_RATIONAL_BITS:
                raise ValueError(f"nullspace denominator LCM exceeded {_MAX_RATIONAL_BITS} bits")
    ints = [int(x.numerator * (lcm_den // x.denominator)) for x in vec]
    g = 0
    for v in ints:
        if v != 0:
            g = math.gcd(g, abs(v))
    if g > 1:
        ints = [v // g for v in ints]
    for v in ints:
        if v != 0:
            if v < 0:
                ints = [-u for u in ints]
            break
    return tuple(ints)


def _lcm_fraction(a: Fraction, b: Fraction) -> Fraction:
    """Exact least common multiple of two positive rational numbers: lcm(p/q, r/s) = lcm(p,r)/gcd(q,s)."""
    num = math.lcm(a.numerator, b.numerator)
    den = math.gcd(a.denominator, b.denominator)
    return _check_fraction_bits(Fraction(num, den), label="super_period")


def _semipositive_nullspace_rays(
    matrix: Sequence[Sequence[Fraction]],
) -> tuple[tuple[tuple[int, ...], ...], bool]:
    """Compute exact minimal extreme rays of the semipositive kernel ``{x >= 0 : A x = 0}``
    via Motzkin-Burger / Double-Description elimination over exact ``Q``.

    Returns ``(rays, complete)``. When the dimension or intermediate pair budget exceeds
    exact-cone limits, returns ``((), False)`` so callers can fall back gracefully.
    """
    m = len(matrix)
    if m == 0:
        return (), True
    n = len(matrix[0])
    if n == 0:
        return (), True
    if n > _MAX_CONE_DIM:
        return (), False

    # Each ray is stored as (vector_tuple, support_bitmask)
    rays: list[tuple[tuple[int, ...], int]] = [
        (tuple(1 if j == i else 0 for j in range(n)), 1 << i)
        for i in range(n)
    ]

    for row in matrix:
        if all(x == 0 for x in row):
            continue
        zeros: list[tuple[tuple[int, ...], int]] = []
        pos: list[tuple[tuple[int, ...], int, Fraction]] = []
        neg: list[tuple[tuple[int, ...], int, Fraction]] = []

        for vec, mask in rays:
            dot = Fraction(0, 1)
            for j in range(n):
                if vec[j] != 0 and row[j] != 0:
                    dot += row[j] * vec[j]
            if dot == 0:
                zeros.append((vec, mask))
            elif dot > 0:
                pos.append((vec, mask, dot))
            else:
                neg.append((vec, mask, dot))

        if len(pos) * len(neg) > _MAX_CONE_PAIRS:
            return (), False

        zero_masks = [msk for _, msk in zeros]
        candidates: list[tuple[tuple[int, ...], int]] = list(zeros)
        seen_vecs: set[tuple[int, ...]] = {v for v, _ in zeros}

        for vp, mp, dp in pos:
            for vn, mn, dn in neg:
                comb_mask = mp | mn
                # Combinatorial adjacency / minimality prune: skip if any existing zero ray is a subset
                if any((zm & comb_mask) == zm for zm in zero_masks):
                    continue
                alpha = -dn  # > 0
                beta = dp    # > 0
                raw = [alpha * vp[j] + beta * vn[j] for j in range(n)]
                try:
                    prim = _primitive_int_vector(raw)
                except ValueError:
                    return (), False
                if prim not in seen_vecs and any(x != 0 for x in prim):
                    seen_vecs.add(prim)
                    candidates.append((prim, comb_mask))

        # Prune non-minimal rays (any ray whose support is a strict superset of another ray's support)
        candidates.sort(key=lambda item: (item[1].bit_count(), item[0]))
        minimal: list[tuple[tuple[int, ...], int]] = []
        for vec, mask in candidates:
            if any((km & mask) == km and km != mask for _, km in minimal):
                continue
            minimal.append((vec, mask))
            if len(minimal) > _MAX_CONE_RAYS:
                return (), False
        rays = minimal
        if not rays:
            break

    return tuple(sorted(v for v, _ in rays)), True


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StoichiometryReport:
    species: tuple[str, ...]
    reactions: tuple[str, ...]
    rank: int
    flux_modes: tuple[tuple[int, ...], ...]
    semipositive_flux_modes: tuple[tuple[int, ...], ...]
    conservation_laws: tuple[tuple[int, ...], ...]
    semipositive_conservation_laws: tuple[tuple[int, ...], ...]
    conserved_species: tuple[str, ...]
    unbalanced_reactions: tuple[str, ...]
    balance_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "species_count": len(self.species),
            "reaction_count": len(self.reactions),
            "species": list(self.species),
            "reactions": list(self.reactions),
            "rank": self.rank,
            "flux_mode_count": len(self.flux_modes),
            "flux_modes": [list(v) for v in self.flux_modes],
            "semipositive_flux_modes": [list(v) for v in self.semipositive_flux_modes],
            "conservation_law_count": len(self.conservation_laws),
            "conservation_laws": [list(v) for v in self.conservation_laws],
            "semipositive_conservation_laws": [list(v) for v in self.semipositive_conservation_laws],
            "conserved_species": list(self.conserved_species),
            "unbalanced_reactions": list(self.unbalanced_reactions),
            "balance_ratio": self.balance_ratio,
        }


@dataclass(frozen=True)
class ReactionBalanceReport:
    balanced: bool
    status: str  # "UNIQUE_BALANCED" | "UNDERDETERMINED" | "NON_POSITIVE_SOLUTION" | "UNBALANCEABLE"
    reactant_names: tuple[str, ...]
    product_names: tuple[str, ...]
    reactant_coeffs: tuple[int, ...]
    product_coeffs: tuple[int, ...]
    nullity: int
    basis: tuple[tuple[int, ...], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "balanced": self.balanced,
            "status": self.status,
            "reactant_names": list(self.reactant_names),
            "product_names": list(self.product_names),
            "reactant_coeffs": list(self.reactant_coeffs),
            "product_coeffs": list(self.product_coeffs),
            "nullity": self.nullity,
            "basis": [list(v) for v in self.basis],
        }


@dataclass(frozen=True)
class RationalMeterReport:
    bar_length: str
    voice_totals: Mapping[str, str]
    conserved_voices: tuple[str, ...]
    drifting_voices: tuple[str, ...]
    super_period: str
    tenney_heights: Mapping[str, float]
    max_tenney_height: float
    all_conserved: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "bar_length": self.bar_length,
            "voice_totals": dict(self.voice_totals),
            "conserved_voices": list(self.conserved_voices),
            "drifting_voices": list(self.drifting_voices),
            "super_period": self.super_period,
            "tenney_heights": dict(self.tenney_heights),
            "max_tenney_height": self.max_tenney_height,
            "all_conserved": self.all_conserved,
        }


@dataclass(frozen=True)
class ResourceAuditReport:
    files_audited: int
    functions_with_ops: int
    active_species: tuple[str, ...]
    net_species_delta: Mapping[str, int]
    unbalanced_species: tuple[str, ...]
    unbalanced_functions: tuple[tuple[str, str, int], ...]
    stoichiometry: StoichiometryReport
    positive_leaks: tuple[tuple[str, str, int], ...] = ()
    parse_errors: tuple[str, ...] = ()
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "files_audited": self.files_audited,
            "functions_with_ops": self.functions_with_ops,
            "active_species": list(self.active_species),
            "net_species_delta": dict(self.net_species_delta),
            "unbalanced_species": list(self.unbalanced_species),
            "unbalanced_functions": [[fn, sp, d] for fn, sp, d in self.unbalanced_functions],
            "positive_leaks": [[fn, sp, d] for fn, sp, d in self.positive_leaks],
            "parse_errors": list(self.parse_errors),
            "truncated": self.truncated,
            "stoichiometry": self.stoichiometry.to_dict(),
        }


# ---------------------------------------------------------------------------
# 1. Exact Rational Linear Algebra over Q (Zero Float Rounding Error)
# ---------------------------------------------------------------------------


def rational_rref(
    matrix: Sequence[Sequence[int | float | Fraction]],
) -> tuple[tuple[tuple[Fraction, ...], ...], tuple[int, ...], int]:
    """Compute exact Reduced Row Echelon Form (RREF) over ``Q`` (``fractions.Fraction``).

    Returns ``(rref_rows, pivot_columns, rank)``. Validates all rows strictly before any
    early return and bounds intermediate rational bit-length to prevent exponential blowup.
    """
    if isinstance(matrix, (str, bytes, bytearray)):
        raise ValueError("matrix must be a 2D sequence of numbers, not str/bytes")
    m = len(matrix)
    if m == 0:
        return (), (), 0
    if m > _MAX_RREF_DIM:
        raise ValueError(f"matrix row count ({m}) exceeds exact RREF cap ({_MAX_RREF_DIM})")
    if isinstance(matrix[0], (str, bytes, bytearray)):
        raise ValueError("matrix rows must be sequences of numbers, not str/bytes")
    n = len(matrix[0])
    if n > _MAX_RREF_DIM:
        raise ValueError(f"matrix column count ({n}) exceeds exact RREF cap ({_MAX_RREF_DIM})")

    grid: list[list[Fraction]] = []
    for r_i, row in enumerate(matrix):
        if isinstance(row, (str, bytes, bytearray)) or len(row) != n:
            raise ValueError(f"matrix row {r_i} must have length {n}")
        grid.append([_to_fraction(v, label=f"matrix[{r_i}][{c_i}]") for c_i, v in enumerate(row)])

    if n == 0:
        return tuple(() for _ in range(m)), (), 0

    pivots: list[int] = []
    row_idx = 0
    for col in range(n):
        if row_idx >= m:
            break
        piv = -1
        for r in range(row_idx, m):
            if grid[r][col] != 0:
                piv = r
                break
        if piv == -1:
            continue
        if piv != row_idx:
            grid[row_idx], grid[piv] = grid[piv], grid[row_idx]
        pv = grid[row_idx][col]
        if pv != 1:
            grid[row_idx] = [_check_fraction_bits(x / pv, label="rref_pivot") for x in grid[row_idx]]
        piv_row = grid[row_idx]
        for r in range(m):
            if r == row_idx:
                continue
            factor = grid[r][col]
            if factor != 0:
                cur = grid[r]
                for c in range(col, n):
                    if piv_row[c] != 0:
                        cur[c] = _check_fraction_bits(cur[c] - factor * piv_row[c], label="rref_elim")
        pivots.append(col)
        row_idx += 1

    return tuple(tuple(r) for r in grid), tuple(pivots), len(pivots)


def rational_nullspace(
    matrix: Sequence[Sequence[int | float | Fraction]],
) -> tuple[tuple[int, ...], ...]:
    """Compute a rational-space basis for ``ker(A) = {v in Q^n : A v = 0}``, scaled to
    canonical primitive integer vectors (``gcd == 1``, first nonzero entry ``> 0``)."""
    rref, pivots, _rank = rational_rref(matrix)
    if not rref:
        return ()
    n = len(rref[0])
    if n == 0:
        return ()
    piv_set = set(pivots)
    free_cols = [c for c in range(n) if c not in piv_set]
    basis: list[tuple[int, ...]] = []
    zero = Fraction(0, 1)
    one = Fraction(1, 1)
    for fc in free_cols:
        vec = [zero] * n
        vec[fc] = one
        for r_i, pc in enumerate(pivots):
            val = rref[r_i][fc]
            if val != 0:
                vec[pc] = -val
        basis.append(_primitive_int_vector(vec))
    return tuple(basis)


# ---------------------------------------------------------------------------
# 2. Chemical Stoichiometry & Petri-Net P/T Conservation Laws
# ---------------------------------------------------------------------------


def analyze_stoichiometry(
    matrix: Sequence[Sequence[int | float | Fraction]],
    *,
    species: Sequence[str] | None = None,
    reactions: Sequence[str] | None = None,
    reversible: bool = False,
) -> StoichiometryReport:
    """Compute exact Petri-net P-invariants (``ker(S^T)`` conservation laws) and T-invariants
    (``ker(S)`` steady-state reaction/lifecycle cycles) over ``Q``.

    By default (``reversible=False``), reaction balance requires nonnegative (irreversible)
    steady-state flux cycles ``v >= 0, S v = 0`` so two unidirectional leaks ``[[1, 1]]``
    cannot cancel via an impossible reverse reaction ``(1, -1)``. Pass ``reversible=True``
    for signed Kirchhoff flux feasibility.
    """
    rref, _pivs, rank = rational_rref(matrix)
    m = len(rref)
    n = len(rref[0]) if m > 0 else 0

    if species is not None:
        if isinstance(species, (str, bytes, bytearray)) or len(species) != m:
            raise ValueError(f"species must be a sequence of length {m}")
        sp_names = tuple(str(s) for s in species)
    else:
        sp_names = tuple(f"S{i}" for i in range(m))

    if reactions is not None:
        if isinstance(reactions, (str, bytes, bytearray)) or len(reactions) != n:
            raise ValueError(f"reactions must be a sequence of length {n}")
        rx_names = tuple(str(r) for r in reactions)
    else:
        rx_names = tuple(f"R{j}" for j in range(n))

    if m == 0:
        return StoichiometryReport(sp_names, rx_names, 0, (), (), (), (), (), (), 1.0)

    if n == 0:
        # Zero reactions -> every single species is trivially conserved (ker(S^T) = Q^m)!
        ident = tuple(tuple(1 if j == i else 0 for j in range(m)) for i in range(m))
        return StoichiometryReport(sp_names, rx_names, 0, (), (), ident, ident, sp_names, (), 1.0)

    grid = [[_to_fraction(v) for v in row] for row in matrix]
    flux_modes = rational_nullspace(grid)
    transpose = [[grid[r][c] for r in range(m)] for c in range(n)]
    cons_laws = rational_nullspace(transpose)

    # Exact semipositive P-invariants (conserved chemical moieties: c >= 0, c^T S = 0)
    semipos_p, p_complete = _semipositive_nullspace_rays(transpose)
    if not p_complete:
        semipos_p = tuple(c for c in cons_laws if all(x >= 0 for x in c) and any(x > 0 for x in c))

    # Exact semipositive T-invariants (irreversible closed lifecycle cycles: v >= 0, S v = 0)
    semipos_t, t_complete = _semipositive_nullspace_rays(grid)
    if not t_complete:
        # Fallback when cone enumeration exceeds cap: keep nonnegative basis vectors + zero columns
        nonneg_list = [v for v in flux_modes if all(x >= 0 for x in v) and any(x > 0 for x in v)]
        for j in range(n):
            if all(grid[i][j] == 0 for i in range(m)):
                ej = tuple(1 if k == j else 0 for k in range(n))
                if ej not in nonneg_list:
                    nonneg_list.append(ej)
        semipos_t = tuple(nonneg_list)

    conserved_sp = tuple(
        sp_names[i] for i in range(m) if any(law[i] != 0 for law in cons_laws)
    )

    active_modes = flux_modes if reversible else semipos_t
    unbalanced: list[str] = []
    for j in range(n):
        if not any(mode[j] != 0 for mode in active_modes):
            unbalanced.append(rx_names[j])

    bal_ratio = (n - len(unbalanced)) / n if n > 0 else 1.0

    return StoichiometryReport(
        species=sp_names,
        reactions=rx_names,
        rank=rank,
        flux_modes=flux_modes,
        semipositive_flux_modes=semipos_t,
        conservation_laws=cons_laws,
        semipositive_conservation_laws=semipos_p,
        conserved_species=conserved_sp,
        unbalanced_reactions=tuple(unbalanced),
        balance_ratio=round(bal_ratio, 6),
    )


def balance_reaction(
    reactants: Sequence[Mapping[str, int | float | Fraction]],
    products: Sequence[Mapping[str, int | float | Fraction]],
    *,
    reactant_names: Sequence[str] | None = None,
    product_names: Sequence[str] | None = None,
) -> ReactionBalanceReport:
    """Exactly balance a chemical or wire-protocol reaction ``sum(a_i R_i) -> sum(b_j P_j)``
    into minimal positive integer coefficients over ``Q``."""
    if not reactants or not products:
        raise ValueError("reactants and products must both be non-empty")
    nr = len(reactants)
    np_ = len(products)
    r_names = (
        tuple(str(x) for x in reactant_names)
        if reactant_names is not None
        else tuple(f"R{i}" for i in range(nr))
    )
    p_names = (
        tuple(str(x) for x in product_names)
        if product_names is not None
        else tuple(f"P{j}" for j in range(np_))
    )
    if len(r_names) != nr or len(p_names) != np_:
        raise ValueError("reactant_names / product_names length mismatch")

    elements: set[str] = set()
    for idx_c, comp in enumerate(list(reactants) + list(products)):
        if not isinstance(comp, Mapping) or not comp:
            raise ValueError("each reactant/product must be a non-empty {element: count} mapping")
        total_mass = Fraction(0, 1)
        for el, cnt in comp.items():
            if not isinstance(el, str) or not el:
                raise ValueError(f"element key must be non-empty str, got {el!r}")
            fv = _to_fraction(cnt, label=f"count[{el}]")
            if fv < 0:
                raise ValueError(f"element count for {el!r} must be >= 0")
            total_mass += fv
            if fv > 0:
                elements.add(el)
        if total_mass == 0:
            raise ValueError(f"compound #{idx_c} has zero total elemental mass")

    el_list = sorted(elements)
    mat: list[list[Fraction]] = []
    for el in el_list:
        row: list[Fraction] = []
        for comp in reactants:
            row.append(_to_fraction(comp.get(el, 0)))
        for comp in products:
            row.append(-_to_fraction(comp.get(el, 0)))
        mat.append(row)

    null = rational_nullspace(mat)
    nullity = len(null)
    if nullity == 0:
        return ReactionBalanceReport(False, "UNBALANCEABLE", r_names, p_names, (), (), 0, ())
    if nullity == 1:
        vec = null[0]
        if all(x > 0 for x in vec):
            return ReactionBalanceReport(
                True, "UNIQUE_BALANCED", r_names, p_names, vec[:nr], vec[nr:], 1, null
            )
        if all(x < 0 for x in vec):
            pos = tuple(-x for x in vec)
            return ReactionBalanceReport(
                True, "UNIQUE_BALANCED", r_names, p_names, pos[:nr], pos[nr:], 1, (pos,)
            )
        return ReactionBalanceReport(
            False, "NON_POSITIVE_SOLUTION", r_names, p_names, (), (), 1, null
        )

    # Nullity >= 2: verify positive feasibility via semipositive extreme rays before claiming UNDERDETERMINED
    rays, complete = _semipositive_nullspace_rays(mat)
    if complete:
        covered = [False] * (nr + np_)
        for r in rays:
            for j, val in enumerate(r):
                if val > 0:
                    covered[j] = True
        if not all(covered):
            return ReactionBalanceReport(
                False, "NON_POSITIVE_SOLUTION", r_names, p_names, (), (), nullity, null
            )

    return ReactionBalanceReport(False, "UNDERDETERMINED", r_names, p_names, (), (), nullity, null)


# ---------------------------------------------------------------------------
# 3. Music & Deterministic Metering: O(n) Bjorklund Rhythm & Exact Q Meter
# ---------------------------------------------------------------------------


def bjorklund_rhythm(pulses: int, steps: int) -> tuple[int, ...]:
    """Compute the maximally-even Euclidean rhythm ``E(pulses, steps)`` in ``O(n)`` time via
    quotient-remainder Bjorklund pattern reduction."""
    if isinstance(pulses, bool) or isinstance(steps, bool) or not isinstance(pulses, int) or not isinstance(steps, int):
        raise ValueError("pulses and steps must be integers")
    if steps < 1 or steps > _MAX_BJORKLUND_STEPS:
        raise ValueError(f"steps must be in [1, {_MAX_BJORKLUND_STEPS}]")
    if pulses < 0 or pulses > steps:
        raise ValueError("pulses must satisfy 0 <= pulses <= steps")
    if pulses == 0:
        return (0,) * steps
    if pulses == steps:
        return (1,) * steps

    cnt_g = pulses
    pat_g = [1]
    cnt_r = steps - pulses
    pat_r = [0]

    while cnt_r > 1:
        if cnt_r >= cnt_g:
            q, rem = divmod(cnt_r, cnt_g)
            pat_g = pat_g + pat_r * q
            cnt_r = rem
            if cnt_r == 0:
                break
        else:
            new_pat_g = pat_g + pat_r
            new_cnt_g = cnt_r
            pat_r = pat_g
            cnt_r = cnt_g - cnt_r
            pat_g = new_pat_g
            cnt_g = new_cnt_g

    seq = pat_g * cnt_g + (pat_r * cnt_r if cnt_r > 0 else [])
    return tuple(seq)


def analyze_rational_meter(
    voice_durations: Mapping[str, Sequence[int | float | Fraction]],
    *,
    bar_length: int | float | Fraction = 1,
) -> RationalMeterReport:
    """Audit exact ``Q`` bar-duration conservation, LCM super-period alignment, and Tenney
    harmonic height ``log2(p * q)`` across concurrent voices/schedules/fuel loops."""
    bar_q = _to_fraction(bar_length, label="bar_length")
    if bar_q <= 0:
        raise ValueError("bar_length must be > 0")
    if not isinstance(voice_durations, Mapping) or not voice_durations:
        raise ValueError("voice_durations must be a non-empty mapping of voice -> durations")

    totals: dict[str, Fraction] = {}
    conserved: list[str] = []
    drifting: list[str] = []

    for voice in sorted(voice_durations.keys()):
        if not isinstance(voice, str) or not voice:
            raise ValueError("voice names must be non-empty str")
        durs = voice_durations[voice]
        if isinstance(durs, (str, bytes, bytearray)) or not durs:
            raise ValueError(f"durations for voice {voice!r} must be a non-empty sequence")
        total = Fraction(0, 1)
        for d in durs:
            dq = _to_fraction(d, label=f"duration[{voice}]")
            if dq <= 0:
                raise ValueError(f"all durations for voice {voice!r} must be > 0")
            total = _check_fraction_bits(total + dq, label=f"total[{voice}]")
        totals[voice] = total
        ratio_bar = total / bar_q
        if ratio_bar.denominator == 1:
            conserved.append(voice)
        else:
            drifting.append(voice)

    v_list = sorted(totals.keys())
    super_p = totals[v_list[0]]
    for v in v_list[1:]:
        super_p = _lcm_fraction(super_p, totals[v])

    # Avoid ambiguous ':' collisions when voice names themselves contain ':'
    use_repr_keys = any(":" in v for v in v_list)
    tenney: dict[str, float] = {}
    max_th = 0.0
    for i in range(len(v_list)):
        for j in range(i + 1, len(v_list)):
            va, vb = v_list[i], v_list[j]
            ratio = totals[va] / totals[vb]
            th = math.log2(ratio.numerator) + math.log2(ratio.denominator)
            pair_lbl = f"{va!r}:{vb!r}" if use_repr_keys else f"{va}:{vb}"
            key = f"{pair_lbl} ({ratio.numerator}/{ratio.denominator})"
            tenney[key] = round(th, 6)
            if th > max_th:
                max_th = th

    return RationalMeterReport(
        bar_length=str(bar_q),
        voice_totals={k: str(v) for k, v in totals.items()},
        conserved_voices=tuple(conserved),
        drifting_voices=tuple(drifting),
        super_period=str(super_p),
        tenney_heights=tenney,
        max_tenney_height=round(max_th, 6),
        all_conserved=(len(drifting) == 0),
    )


# ---------------------------------------------------------------------------
# 4. Real Codebase & SPL Resource/Lifecycle Stoichiometry Auditing
# ---------------------------------------------------------------------------

_PY_ACQUIRE_BUILTINS: dict[str, str] = {
    "open": "file_handle",
    "fdopen": "file_handle",
    "Popen": "process_vm",
    "fork": "process_vm",
    "spawn": "process_vm",
    "mmap": "heap_mem",
}
_PY_FILE_OPEN_MODULES: frozenset[str] = frozenset({"io", "builtins", "os", "codecs", "path"})
_PY_LOCK_RX = re.compile(r"(?:lock|mutex|rlock|sem|lk)", re.IGNORECASE)
_PY_TX_RX = re.compile(r"(?:tx|txn|conn|db|cursor|session|sql|trans)", re.IGNORECASE)
_PY_NON_PROC_WAIT_RX = re.compile(r"(?:event|cond|cv|barrier|fut|future|task|asyncio|thread|queue)", re.IGNORECASE)
_PY_NON_FILE_CLOSE_RX = re.compile(r"(?:sock|socket|conn|cursor|db|client|session|pool|loop|chan|gen)", re.IGNORECASE)
_PY_CONTEXT_WRAPPERS: frozenset[str] = frozenset({"closing", "enter_context", "enter_async_context"})

_POLY_EXTS: frozenset[str] = frozenset(
    {".rs", ".c", ".h", ".cc", ".cpp", ".cxx", ".hh", ".hpp", ".go", ".js", ".jsx", ".mjs", ".ts", ".tsx"}
)
_PY_EXTS: frozenset[str] = frozenset({".py", ".pyi"})

_POLY_RULES: tuple[tuple[str, re.Pattern[str], int], ...] = (
    ("file_handle", re.compile(r"(?<!\.)\bfopen\s*\("), +1),
    ("file_handle", re.compile(r"(?<!\.)\bfclose\s*\("), -1),
    ("lock_mutex", re.compile(r"\bpthread_mutex_lock\s*\("), +1),
    ("lock_mutex", re.compile(r"\bpthread_mutex_unlock\s*\("), -1),
    ("heap_mem", re.compile(r"(?<!\.)\b(?:malloc|calloc|Box::into_raw)\s*\("), +1),
    ("heap_mem", re.compile(r"(?<!\.)\b(?:free|Box::from_raw)\s*\("), -1),
    ("process_vm", re.compile(r"(?<!\.)\b(?:fork|vfork)\s*\("), +1),
    ("process_vm", re.compile(r"(?<!\.)\b(?:waitpid|killpg)\s*\("), -1),
    ("seal_latch", re.compile(r"\bKIND_ADMIT\b"), +1),
    ("seal_latch", re.compile(r"\bKIND_SEAL_LATCH\b"), -1),
)

# Rust-lifetime-safe comment & literal stripper: single-quoted char literals match ONLY 1 char/escape
# (never eating `'static` / `'a` lifetime annotations across code!), plus Rust raw strings & backtick strings.
_POLY_STRIP_RX = re.compile(
    r"//[^\n]*"
    r"|/\*[\s\S]*?\*/"
    r"|r#\"[\s\S]*?\"#"
    r"|`[^`]*`"
    r"|\"(?:\\.|[^\"\\])*\""
    r"|'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|.)|[^'\\\n])'",
)


def _strip_poly_noise(code: str) -> str:
    """Strip C/C++/Rust/Go/JS comments and string/char literals without corrupting Rust lifetimes."""
    return _POLY_STRIP_RX.sub(" ", code)


def _receiver_name(func_node: ast.AST) -> str:
    if isinstance(func_node, ast.Attribute):
        val = func_node.value
        if isinstance(val, ast.Name):
            return val.id
        if isinstance(val, ast.Attribute):
            return val.attr
    return ""


def _mark_subtree_calls(node: ast.AST, managed: set[int]) -> None:
    """Mark all ast.Call nodes inside a context-managed expression (stopping at nested defs/lambdas)."""
    stk: list[ast.AST] = [node]
    while stk:
        cur = stk.pop()
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(cur, ast.Call):
            managed.add(id(cur))
        stk.extend(ast.iter_child_nodes(cur))


def _extract_py_function_deltas(
    src: str, rel_path: str
) -> tuple[dict[str, dict[str, int]], bool]:
    """Extract exact per-function net resource stoichiometry deltas from Python via iterative AST.

    Walks all nested statements (`if`, `try`, `with`, `for`, etc.), disambiguates duplicate
    function names with `@L{lineno}`, recognizes `with ...:`, `closing(...)`, `enter_context(...)`,
    and `var = open(...); with var:` as self-balancing, and guards method receivers against
    generic false positives (`self.acquire(...)`, `door.open()`, `event.wait()`).

    Returns ``(deltas, parse_ok)``.
    """
    try:
        tree = ast.parse(src)
    except (SyntaxError, RecursionError, ValueError, MemoryError):
        return {}, False

    # Discover every function iteratively — walking inside if/try/with/for/while/match blocks too!
    raw_fns: list[tuple[str, int, ast.AST]] = []
    scan_stack: list[tuple[str, ast.AST]] = [("", tree)]
    while scan_stack:
        prefix, cur = scan_stack.pop()
        for child in reversed(list(ast.iter_child_nodes(cur))):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qname = f"{prefix}.{child.name}" if prefix else child.name
                raw_fns.append((qname, getattr(child, "lineno", 0), child))
                scan_stack.append((qname, child))
            elif isinstance(child, ast.ClassDef):
                qname = f"{prefix}.{child.name}" if prefix else child.name
                scan_stack.append((qname, child))
            else:
                scan_stack.append((prefix, child))

    # Count duplicates so duplicate names (property setter, conditional redef) never overwrite each other
    q_counts: dict[str, int] = {}
    for qn, _, _ in raw_fns:
        q_counts[qn] = q_counts.get(qn, 0) + 1

    deltas: dict[str, dict[str, int]] = {}
    for qname, lineno, fn_node in raw_fns:
        fn_id = f"{rel_path}::{qname}@L{lineno}" if q_counts[qname] > 1 else f"{rel_path}::{qname}"

        # Pass 1: find all context-managed calls (with-items, closing(), enter_context(), and `var = ...; with var:`)
        ctx_managed_ids: set[int] = set()
        with_var_names: set[str] = set()
        assigned_calls: dict[str, list[int]] = {}

        pre_stack: list[ast.AST] = list(getattr(fn_node, "body", ()))
        while pre_stack:
            nd = pre_stack.pop()
            if isinstance(nd, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(nd, (ast.With, ast.AsyncWith)):
                for item in nd.items:
                    _mark_subtree_calls(item.context_expr, ctx_managed_ids)
                    if isinstance(item.context_expr, ast.Name):
                        with_var_names.add(item.context_expr.id)
            elif isinstance(nd, ast.Call):
                fn_attr = nd.func.attr if isinstance(nd.func, ast.Attribute) else (nd.func.id if isinstance(nd.func, ast.Name) else "")
                if fn_attr in _PY_CONTEXT_WRAPPERS:
                    for arg in nd.args:
                        _mark_subtree_calls(arg, ctx_managed_ids)
                    for kw in nd.keywords:
                        _mark_subtree_calls(kw.value, ctx_managed_ids)
            elif isinstance(nd, ast.Assign) and isinstance(nd.value, ast.Call):
                for tgt in nd.targets:
                    if isinstance(tgt, ast.Name):
                        assigned_calls.setdefault(tgt.id, []).append(id(nd.value))
            elif isinstance(nd, ast.AnnAssign) and isinstance(nd.target, ast.Name) and isinstance(nd.value, ast.Call):
                assigned_calls.setdefault(nd.target.id, []).append(id(nd.value))
            pre_stack.extend(ast.iter_child_nodes(nd))

        for vname in with_var_names:
            for cid in assigned_calls.get(vname, ()):
                ctx_managed_ids.add(cid)

        # Pass 2: tally unbalanced acquire / release calls inside this function scope only
        net: dict[str, int] = {}
        body_stack: list[ast.AST] = list(getattr(fn_node, "body", ()))
        while body_stack:
            nd = body_stack.pop()
            if isinstance(nd, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            if isinstance(nd, ast.Call) and id(nd) not in ctx_managed_ids:
                fn_ref = nd.func
                if isinstance(fn_ref, ast.Name):
                    nm = fn_ref.id
                    if nm in _PY_ACQUIRE_BUILTINS:
                        sp = _PY_ACQUIRE_BUILTINS[nm]
                        net[sp] = net.get(sp, 0) + 1
                    elif nm in ("kill", "killpg", "waitpid"):
                        net["process_vm"] = net.get("process_vm", 0) - 1
                elif isinstance(fn_ref, ast.Attribute):
                    nm = fn_ref.attr
                    recv = _receiver_name(fn_ref)
                    if nm == "Popen" or (nm in ("fork", "spawn") and recv in ("os", "pty", "subprocess", "multiprocessing")):
                        net["process_vm"] = net.get("process_vm", 0) + 1
                    elif nm == "open" and (recv.lower() in _PY_FILE_OPEN_MODULES or recv.endswith("_path") or recv == "p" or recv == "fp"):
                        net["file_handle"] = net.get("file_handle", 0) + 1
                    elif nm == "mmap" and recv == "mmap":
                        net["heap_mem"] = net.get("heap_mem", 0) + 1
                    elif nm == "acquire" and _PY_LOCK_RX.search(recv):
                        net["lock_mutex"] = net.get("lock_mutex", 0) + 1
                    elif nm == "release" and _PY_LOCK_RX.search(recv):
                        net["lock_mutex"] = net.get("lock_mutex", 0) - 1
                    elif nm == "close" and not _PY_NON_FILE_CLOSE_RX.search(recv):
                        net["file_handle"] = net.get("file_handle", 0) - 1
                    elif nm in ("communicate", "kill", "terminate", "killpg", "waitpid"):
                        net["process_vm"] = net.get("process_vm", 0) - 1
                    elif nm == "wait" and not _PY_NON_PROC_WAIT_RX.search(recv):
                        net["process_vm"] = net.get("process_vm", 0) - 1
                    elif nm == "begin" and _PY_TX_RX.search(recv):
                        net["transaction"] = net.get("transaction", 0) + 1
                    elif nm in ("commit", "rollback") and _PY_TX_RX.search(recv):
                        net["transaction"] = net.get("transaction", 0) - 1
                    elif nm in ("admit", "register_admit"):
                        net["seal_latch"] = net.get("seal_latch", 0) + 1
                    elif nm in ("seal", "seal_latch"):
                        net["seal_latch"] = net.get("seal_latch", 0) - 1
            body_stack.extend(ast.iter_child_nodes(nd))

        if net:
            deltas[fn_id] = net

    return deltas, True


def _extract_poly_deltas(src: str, rel_path: str) -> dict[str, dict[str, int]]:
    """Extract net resource stoichiometry for non-Python files (C/C++/Rust/Go/JS/TS)."""
    cleaned = _strip_poly_noise(src)
    net: dict[str, int] = {}
    for sp, rx, sign in _POLY_RULES:
        hits = len(rx.findall(cleaned))
        if hits:
            net[sp] = net.get(sp, 0) + sign * hits
    if not net:
        return {}
    return {f"{rel_path}::<module>": net}


def audit_resource_stoichiometry(
    sources: Mapping[str, str],
) -> ResourceAuditReport:
    """Audit exact acquire/release/latch stoichiometry across ALL source files using ``Q`` nullspaces.

    Computes corpus-wide totals, ``functions_with_ops``, and uncapped ``positive_leaks`` across
    every function BEFORE applying the ``_MAX_RREF_DIM`` column cap to the exact RREF matrix.
    """
    if not isinstance(sources, Mapping):
        raise ValueError("sources must be a mapping of path -> source text")

    fn_deltas: dict[str, dict[str, int]] = {}
    parse_errors: list[str] = []

    for rel_path in sorted(sources.keys()):
        src = sources[rel_path]
        if not isinstance(src, str):
            continue
        ext = Path(rel_path).suffix.lower()
        if ext in _PY_EXTS:
            d_py, ok = _extract_py_function_deltas(src, rel_path)
            if not ok:
                parse_errors.append(rel_path)
            else:
                fn_deltas.update(d_py)
        elif ext in _POLY_EXTS:
            fn_deltas.update(_extract_poly_deltas(src, rel_path))

    all_species = sorted({sp for d in fn_deltas.values() for sp in d.keys()})
    all_fn_ids = sorted(fn_deltas.keys())
    if not all_species or not all_fn_ids:
        empty_stoich = StoichiometryReport((), (), 0, (), (), (), (), (), (), 1.0)
        return ResourceAuditReport(
            len(sources), 0, (), {}, (), (), empty_stoich, (), tuple(parse_errors), False
        )

    # Compute exact corpus-wide totals & uncapped positive leaks over ALL functions BEFORE RREF cap!
    net_totals = {
        sp: sum(fn_deltas[fid].get(sp, 0) for fid in all_fn_ids)
        for sp in all_species
    }
    unbalanced_sp = tuple(sp for sp in all_species if net_totals[sp] != 0)

    truncated = False
    if len(all_fn_ids) > _MAX_RREF_DIM:
        truncated = True
        ranked = sorted(
            all_fn_ids,
            key=lambda fid: (-sum(abs(v) for v in fn_deltas[fid].values()), fid),
        )
        kept = sorted(ranked[: _MAX_RREF_DIM - 1])
        dropped = ranked[_MAX_RREF_DIM - 1 :]
        overflow_col: dict[str, int] = {}
        for fid in dropped:
            for sp, v in fn_deltas[fid].items():
                overflow_col[sp] = overflow_col.get(sp, 0) + v
        mat_fn_ids = kept + ["<aggregated_overflow>"]
        mat = [
            [fn_deltas[fid].get(sp, 0) for fid in kept] + [overflow_col.get(sp, 0)]
            for sp in all_species
        ]
    else:
        mat_fn_ids = all_fn_ids
        mat = [
            [fn_deltas[fid].get(sp, 0) for fid in mat_fn_ids]
            for sp in all_species
        ]

    stoich = analyze_stoichiometry(mat, species=all_species, reactions=mat_fn_ids, reversible=False)

    unbal_rx_set = set(stoich.unbalanced_reactions)
    unbal_fns: list[tuple[str, str, int]] = []
    pos_leaks: list[tuple[str, str, int]] = []
    for fid in all_fn_ids:
        for sp, delta in sorted(fn_deltas[fid].items()):
            if delta != 0 and (fid in unbal_rx_set or net_totals.get(sp, 0) != 0):
                unbal_fns.append((fid, sp, delta))
                if delta > 0:
                    pos_leaks.append((fid, sp, delta))

    unbal_fns.sort(key=lambda row: (-abs(row[2]), row[0], row[1]))
    pos_leaks.sort(key=lambda row: (-row[2], row[0], row[1]))

    return ResourceAuditReport(
        files_audited=len(sources),
        functions_with_ops=len(all_fn_ids),
        active_species=tuple(all_species),
        net_species_delta=net_totals,
        unbalanced_species=unbalanced_sp,
        unbalanced_functions=tuple(unbal_fns[:24]),
        stoichiometry=stoich,
        positive_leaks=tuple(pos_leaks),
        parse_errors=tuple(parse_errors),
        truncated=truncated,
    )


# ---------------------------------------------------------------------------
# End-to-End CLI Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_stoich(
    paths: Sequence[str | Path],
) -> dict[str, Any]:
    """End-to-end exact rational stoichiometry & resource conservation audit over files/dirs."""
    from prism.skeleton import SUPPORTED_SKELETON_FILENAMES, SUPPORTED_SKELETON_SUFFIXES

    sources: dict[str, str] = {}
    seen_files: set[Path] = set()
    unreadable_paths: list[str] = []

    def _walk_err(err: OSError) -> None:
        bad_p = getattr(err, "filename", None)
        unreadable_paths.append(str(bad_p) if bad_p else str(err))

    for raw_p in paths:
        p = Path(raw_p)
        targets: list[Path] = []
        if p.is_file():
            targets.append(p)
        elif p.is_dir():
            for root_dir, dirnames, filenames in os.walk(p, followlinks=False, onerror=_walk_err):
                dirnames[:] = sorted(
                    d for d in dirnames if d not in _STOICH_SKIP_DIRS and not d.startswith(".")
                )
                for fn in sorted(filenames):
                    fp = Path(root_dir) / fn
                    if not fp.is_symlink() and (
                        fp.suffix.lower() in SUPPORTED_SKELETON_SUFFIXES
                        or fp.suffix.lower() in _PY_EXTS
                        or fp.suffix.lower() in _POLY_EXTS
                        or fn in SUPPORTED_SKELETON_FILENAMES
                    ):
                        targets.append(fp)
        else:
            unreadable_paths.append(str(raw_p))

        for fp in targets:
            try:
                resolved = fp.resolve()
            except OSError:
                unreadable_paths.append(str(fp))
                continue
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            rel = str(fp)
            try:
                src = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                unreadable_paths.append(rel)
                continue
            sources[rel] = src

    audit = audit_resource_stoichiometry(sources)
    return {
        "ok": len(unreadable_paths) == 0 and len(audit.parse_errors) == 0,
        "files_analyzed": len(sources),
        "unreadable_paths": unreadable_paths,
        "parse_errors": list(audit.parse_errors),
        "audit": audit.to_dict(),
    }


def format_stoich_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Exact Rational Stoichiometry & Conservation report."""
    aud = report["audit"]
    st = aud["stoichiometry"]
    trunc_s = " [matrix-aggregated]" if aud.get("truncated") else ""
    lines = [
        f"# PRISM EXACT RATIONAL STOICHIOMETRY & CONSERVATION | files={report['files_analyzed']} | active_fns={aud['functions_with_ops']}{trunc_s}",
        f"  Exact Q-Matrix  : species={st['species_count']} reactions={st['reaction_count']} | rank={st['rank']} | balance_ratio={st['balance_ratio']:.3f}",
        f"  Nullspace Laws  : conserved_moieties(ker S^T)={st['conservation_law_count']} (semipos={len(st.get('semipositive_conservation_laws', ()))}) | flux_cycles(ker S)={st['flux_mode_count']}",
    ]
    if aud.get("net_species_delta"):
        deltas_s = ", ".join(f"{k}={v:+d}" for k, v in sorted(aud["net_species_delta"].items()))
        lines.append(f"  Net Species Sum : {deltas_s}")
    if aud.get("unbalanced_species"):
        lines.append(f"  Unbalanced      : {', '.join(aud['unbalanced_species'])}")
    if aud.get("unbalanced_functions"):
        lines.append("\n## Top Unbalanced Resource Stoichiometry Scopes")
        for fn, sp, delta in aud["unbalanced_functions"][:8]:
            direction = "LEAK/ACQUIRE" if delta > 0 else "ORPHAN/RELEASE"
            lines.append(f"  {fn} | {sp}={delta:+d} [{direction}]")
    return "\n".join(lines)
