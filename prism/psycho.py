"""Prism Psychoacoustic Masking, Loudness Dynamics & Fisher-Rao Information Geometry.

Unifies Music / Psychoacoustic DSP (Zwicker critical-band Bark scale, Schroeder-Atal-Hall
asymmetric spreading function, MPEG-1 Global Masking Threshold & Signal-to-Mask Ratio ``SMR``,
and perceptual Loudness / Monolith Crest Factor / Dynamic Range ``LRA``), Mathematics /
Information Geometry (exact cancellation-free Fisher-Rao Riemannian geodesic distance
``d_FR(p, q) = min(pi, 4 arcsin(0.5 * ||sqrt(p) - sqrt(q)||_2))``, exact Hellinger metric,
and Riemannian geodesic midpoint on the probability simplex), Physics (log-sum-exp acoustic
power summation and exact arbitrary-precision integer water-filling budget conservation),
and Analytical Chemistry (trace-line resolution against saturated matrix peaks — ensuring
quiet critical security or contract bands like ``ct_eq32`` or ``wire.rs`` are rescued from
masking shadows).

Leaf-safe dependency rule: module-level imports ONLY Python stdlib -> guaranteed 0 cycles.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import stat
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "BARK_BAND_ORDER",
    "BandMaskingState",
    "MaskingReport",
    "LoudnessReport",
    "FisherRaoReport",
    "PsychoBudgetReport",
    "schroeder_spreading_db",
    "analyze_psychoacoustic_masking",
    "compute_fisher_rao_distance",
    "analyze_loudness_dynamics",
    "allocate_psychoacoustic_budget",
    "analyze_paths_psycho",
    "format_psycho_report",
]

# Canonical 12-band engineering ordering from low-frequency structural/doc bloat (Bark 1)
# to high-frequency crisp interface/contract seams (Bark 12), matching prism/bands.py.
BARK_BAND_ORDER: tuple[str, ...] = (
    "PROCESS",
    "DEVOPS",
    "INTEGRATION",
    "INTERACTION",
    "VIEW",
    "CONTROLLER",
    "MODEL",
    "DOMAIN",
    "ARCH",
    "UNIT",
    "TYPES",
    "CONTRACT",
)

_DEFAULT_CRITICAL_BANDS: frozenset[str] = frozenset({"CONTRACT", "TYPES", "ARCH", "UNIT"})
_MAX_PSYCHO_FILE_BYTES = 16 * 1024 * 1024  # 16 MiB cap prevents OOM on giant blobs

_PSYCHO_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)


def _finite_nonneg(val: Any, *, label: str = "value") -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be finite non-negative numeric, got {type(val).__name__}")
    try:
        fv = float(val)
    except OverflowError as exc:
        raise ValueError(f"{label} overflows float") from exc
    if not math.isfinite(fv) or fv < 0.0:
        raise ValueError(f"{label} must be finite and >= 0, got {val!r}")
    return fv


def _finite_float(val: Any, *, label: str = "value") -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be finite numeric, got {type(val).__name__}")
    try:
        fv = float(val)
    except OverflowError as exc:
        raise ValueError(f"{label} overflows float") from exc
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite, got {val!r}")
    return fv


def _db_power_sum(levels_db: Sequence[float]) -> float:
    """Overflow-safe acoustic power sum: ``10 * log10(sum(10^(L_k / 10)))`` via log-sum-exp."""
    if not levels_db:
        return -120.0
    m = max(levels_db)
    if not math.isfinite(m):
        raise ValueError("acoustic power level must be finite")
    acc = math.fsum(10.0 ** ((lv - m) / 10.0) for lv in levels_db if (lv - m) > -300.0)
    res = m + 10.0 * math.log10(acc) if acc > 0.0 else m
    if not math.isfinite(res):
        raise ValueError("acoustic power sum overflows float range")
    return res


def _percentile_linear(sorted_vals: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile ``q in [0, 1]`` on a non-empty sorted sequence."""
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BandMaskingState:
    band: str
    bark_index: int
    tokens: float
    level_db: float
    mask_threshold_db: float
    smr_db: float
    status: str  # "MASKED" | "MARGINAL" | "UNMASKED" | "SILENT"

    def to_dict(self) -> dict[str, Any]:
        return {
            "band": self.band,
            "bark_index": self.bark_index,
            "tokens": self.tokens,
            "level_db": self.level_db,
            "mask_threshold_db": self.mask_threshold_db,
            "smr_db": self.smr_db,
            "status": self.status,
        }


@dataclass(frozen=True)
class MaskingReport:
    bands: tuple[BandMaskingState, ...]
    masked_bands: tuple[str, ...]
    dominant_masker: str | None
    min_smr_db: float
    max_smr_db: float
    active_band_count: int
    total_tokens: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_band_count": self.active_band_count,
            "total_tokens": self.total_tokens,
            "dominant_masker": self.dominant_masker,
            "masked_bands": list(self.masked_bands),
            "min_smr_db": self.min_smr_db,
            "max_smr_db": self.max_smr_db,
            "bands": [b.to_dict() for b in self.bands],
        }


@dataclass(frozen=True)
class FisherRaoReport:
    fisher_rao_rad: float
    normalized_distance: float  # d_FR / pi in [0, 1]
    hellinger_distance: float
    bhattacharyya_coeff: float
    geodesic_midpoint: tuple[float, ...]
    dimension: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "fisher_rao_rad": self.fisher_rao_rad,
            "normalized_distance": self.normalized_distance,
            "hellinger_distance": self.hellinger_distance,
            "bhattacharyya_coeff": self.bhattacharyya_coeff,
            "geodesic_midpoint": list(self.geodesic_midpoint),
            "dimension": self.dimension,
        }


@dataclass(frozen=True)
class LoudnessReport:
    symbol_count: int
    total_tokens: float
    rms_tokens: float
    peak_tokens: float
    peak_symbol: str | None
    integrated_db: float
    crest_factor_db: float
    lra_db: float
    regime: str  # "MONOLITH_CLIPPING" | "HIGH_DYNAMIC" | "BALANCED" | "BRICKWALL_FLAT" | "EMPTY"

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol_count": self.symbol_count,
            "total_tokens": self.total_tokens,
            "rms_tokens": self.rms_tokens,
            "peak_tokens": self.peak_tokens,
            "peak_symbol": self.peak_symbol,
            "integrated_db": self.integrated_db,
            "crest_factor_db": self.crest_factor_db,
            "lra_db": self.lra_db,
            "regime": self.regime,
        }


@dataclass(frozen=True)
class PsychoBudgetReport:
    budget_tokens: int
    raw_total: int
    allocated_total: int
    allocated_by_band: Mapping[str, int]
    rescued_bands: tuple[str, ...]
    fisher_rao_distortion: float
    spectral_fidelity: float  # 1 - d_FR / pi in [0, 1]

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget_tokens": self.budget_tokens,
            "raw_total": self.raw_total,
            "allocated_total": self.allocated_total,
            "allocated_by_band": dict(self.allocated_by_band),
            "rescued_bands": list(self.rescued_bands),
            "fisher_rao_distortion": self.fisher_rao_distortion,
            "spectral_fidelity": self.spectral_fidelity,
        }


# ---------------------------------------------------------------------------
# 1. Schroeder-Atal-Hall Spreading Function & MPEG-1 Psychoacoustic Masking
# ---------------------------------------------------------------------------

_SF_AT_ZERO: float = 15.81 + 7.5 * 0.474 - 17.5 * math.sqrt(1.0 + 0.474 * 0.474)


def schroeder_spreading_db(delta_bark: float) -> float:
    """Normalized Schroeder-Atal-Hall (1979) asymmetric psychoacoustic spreading function in dB.

    ``delta_bark = z_maskee - z_masker``. Normalized so ``schroeder_spreading_db(0.0) == 0.0`` dB.
    Upward masking (``delta_bark > 0``) rolls off at ``-10`` dB/Bark; downward masking
    (``delta_bark < 0``) rolls off sharply at ``-25`` dB/Bark.
    """
    dz = _finite_float(delta_bark, label="delta_bark")
    x = dz + 0.474
    if not math.isfinite(x):
        raise ValueError("delta_bark overflows float range")
    # Exact asymptotic closed form avoids (7.5*x - 17.5*|x|) inf - inf NaN and premature overflow!
    if x > 1e7:
        val = (15.81 - _SF_AT_ZERO) - 10.0 * x
    elif x < -1e7:
        val = (15.81 - _SF_AT_ZERO) + 25.0 * x
    else:
        val = (15.81 + 7.5 * x - 17.5 * math.hypot(1.0, x)) - _SF_AT_ZERO
    if not math.isfinite(val):
        raise ValueError("schroeder_spreading_db overflows float range")
    return val


def analyze_psychoacoustic_masking(
    band_tokens: Mapping[str, int | float],
    *,
    band_order: Iterable[str] = BARK_BAND_ORDER,
    tonal_offset_db: float = 6.0,
    quiet_floor_db: float = 0.0,
) -> MaskingReport:
    """Compute cross-band psychoacoustic Global Masking Thresholds & Signal-to-Mask Ratios (SMR).

    Active bands with ``SMR < 0 dB`` are ``MASKED`` (drowned out by adjacent bloated bands);
    ``0 <= SMR < 6 dB`` are ``MARGINAL``; ``SMR >= 6 dB`` are ``UNMASKED``; zero-energy bands
    are ``SILENT``.
    """
    if not isinstance(band_tokens, Mapping):
        raise ValueError("band_tokens must be a mapping of band -> token count")
    if isinstance(band_order, (str, bytes, bytearray)):
        raise ValueError("band_order must be a non-empty iterable of str band names")
    raw_order = list(band_order)
    if not raw_order:
        raise ValueError("band_order must be non-empty")
    ordered: list[str] = []
    seen_ord: set[str] = set()
    for b in raw_order:
        if not isinstance(b, str) or not b:
            raise ValueError(f"band_order entries must be non-empty str, got {b!r}")
        if b not in seen_ord:
            seen_ord.add(b)
            ordered.append(b)

    t_off = _finite_nonneg(tonal_offset_db, label="tonal_offset_db")
    q_floor = _finite_float(quiet_floor_db, label="quiet_floor_db")

    clean_tokens: dict[str, float] = {}
    for k, raw in band_tokens.items():
        if not isinstance(k, str) or not k:
            raise ValueError(f"band_tokens keys must be non-empty str, got {k!r}")
        clean_tokens[k] = _finite_nonneg(raw, label=f"band_tokens[{k!r}]")
        if k not in seen_ord:
            seen_ord.add(k)
            ordered.append(k)

    # Sort any appended extra bands deterministically (preserving canonical prefix order)
    prefix_len = len(dict.fromkeys(raw_order))
    if len(ordered) > prefix_len:
        ordered = ordered[:prefix_len] + sorted(ordered[prefix_len:])

    energies: list[float] = []
    levels: list[float | None] = []
    for b in ordered:
        e = clean_tokens.get(b, 0.0)
        energies.append(e)
        levels.append(10.0 * math.log10(e) if e > 0.0 else None)

    active_indices = [i for i, e in enumerate(energies) if e > 0.0]
    try:
        total_tok = math.fsum(energies)
    except OverflowError as exc:
        raise ValueError("band_tokens total overflows IEEE-754 float range") from exc
    if not math.isfinite(total_tok):
        raise ValueError("band_tokens total overflows IEEE-754 float range")

    states: list[BandMaskingState] = []
    masked_names: list[str] = []
    active_smrs: list[float] = []

    for i, b in enumerate(ordered):
        e_i = energies[i]
        lv_i = levels[i]
        contrib = [q_floor]
        for j in active_indices:
            if j == i:
                continue
            lv_j = levels[j]
            assert lv_j is not None
            sf = schroeder_spreading_db(float(i - j))
            c_val = lv_j + sf - t_off
            if math.isfinite(c_val):
                contrib.append(c_val)
        mask_db = _db_power_sum(contrib)

        if lv_i is None:
            states.append(
                BandMaskingState(
                    band=b,
                    bark_index=i + 1,
                    tokens=0.0,
                    level_db=-120.0,
                    mask_threshold_db=round(mask_db, 4),
                    smr_db=-120.0,
                    status="SILENT",
                )
            )
            continue

        smr = lv_i - mask_db
        active_smrs.append(smr)
        if smr < 0.0:
            status = "MASKED"
            masked_names.append(b)
        elif smr < 6.0:
            status = "MARGINAL"
        else:
            status = "UNMASKED"

        states.append(
            BandMaskingState(
                band=b,
                bark_index=i + 1,
                tokens=e_i,
                level_db=round(lv_i, 4),
                mask_threshold_db=round(mask_db, 4),
                smr_db=round(smr, 4),
                status=status,
            )
        )

    dom_masker: str | None = None
    if active_indices:
        best_i = max(active_indices, key=lambda idx: (energies[idx], -idx))
        dom_masker = ordered[best_i]

    return MaskingReport(
        bands=tuple(states),
        masked_bands=tuple(masked_names),
        dominant_masker=dom_masker,
        min_smr_db=round(min(active_smrs), 4) if active_smrs else 0.0,
        max_smr_db=round(max(active_smrs), 4) if active_smrs else 0.0,
        active_band_count=len(active_indices),
        total_tokens=total_tok,
    )


# ---------------------------------------------------------------------------
# 2. Exact Fisher-Rao Riemannian Geodesic Distance on the Probability Simplex
# ---------------------------------------------------------------------------


def _normalize_sqrt_simplex(vec: Iterable[int | float], *, label: str) -> list[float]:
    """Compute exact unit-sphere square-root coordinates ``sqrt(p_i)`` directly, avoiding
    both overflow on ``1e308`` AND premature underflow on ``[1e308, 1e-308]``."""
    if isinstance(vec, (str, bytes, bytearray)):
        raise ValueError(f"{label} must be a non-empty numeric iterable, not str/bytes")
    vals = [_finite_nonneg(x, label=label) for x in vec]
    if not vals:
        raise ValueError(f"{label} must be non-empty")
    mx = max(vals)
    if mx <= 0.0:
        raise ValueError(f"{label} must have strictly positive total mass")
    # Use sqrt(v / mx) for exact scale invariance when v/mx doesn't underflow; fall back to
    # sqrt(v) / sqrt(mx) when v > 0 underflows v/mx (e.g. [1e308, 1e-308]) so tiny mass stays > 0!
    sq_mx = math.sqrt(mx)
    raw_sq: list[float] = []
    for v in vals:
        if v == 0.0:
            raw_sq.append(0.0)
        else:
            ratio = v / mx
            raw_sq.append(math.sqrt(ratio) if ratio > 0.0 else (math.sqrt(v) / sq_mx))
    norm = math.hypot(*raw_sq)
    return [u / norm for u in raw_sq]


def compute_fisher_rao_distance(
    dist_a: Iterable[int | float],
    dist_b: Iterable[int | float],
) -> FisherRaoReport:
    """Compute exact cancellation-free Fisher-Rao Riemannian geodesic distance ``d_FR(p, q)``
    in ``[0, pi]``, Hellinger distance, Bhattacharyya coefficient, and exact geodesic midpoint
    on the probability simplex ``Delta^{K-1}``."""
    sq_a = _normalize_sqrt_simplex(dist_a, label="dist_a")
    sq_b = _normalize_sqrt_simplex(dist_b, label="dist_b")
    if len(sq_a) != len(sq_b):
        raise ValueError(f"dist_a ({len(sq_a)}) and dist_b ({len(sq_b)}) must have equal length")

    # Exact cancellation-free identity: d_FR = min(pi, 4 * arcsin(0.5 * ||sqrt(p) - sqrt(q)||_2))
    l2_diff = math.hypot(*(a - b for a, b in zip(sq_a, sq_b)))
    sin_q = min(1.0, 0.5 * l2_diff)
    d_fr = min(math.pi, 4.0 * math.asin(sin_q))
    norm_d = min(1.0, d_fr / math.pi)
    hellinger = min(1.0, l2_diff / math.sqrt(2.0))
    bc = min(1.0, max(0.0, math.fsum(a * b for a, b in zip(sq_a, sq_b))))

    # Exact Riemannian geodesic midpoint on S^{K-1}_+: normalize(sqrt(p) + sqrt(q)), then square!
    mid_sq = [a + b for a, b in zip(sq_a, sq_b)]
    mid_norm = math.hypot(*mid_sq)
    if mid_norm > 0.0:
        midpoint = tuple((u / mid_norm) ** 2 for u in mid_sq)
    else:
        midpoint = tuple(0.5 * (a * a + b * b) for a, b in zip(sq_a, sq_b))

    return FisherRaoReport(
        fisher_rao_rad=d_fr,
        normalized_distance=norm_d,
        hellinger_distance=hellinger,
        bhattacharyya_coeff=bc,
        geodesic_midpoint=midpoint,
        dimension=len(sq_a),
    )


# ---------------------------------------------------------------------------
# 3. Perceptual Loudness, Monolith Crest Factor & Dynamic Range (LRA)
# ---------------------------------------------------------------------------


def analyze_loudness_dynamics(
    symbol_tokens: Mapping[str, int | float] | Iterable[int | float],
) -> LoudnessReport:
    """Measure attention loudness (dB), Monolith Crest Factor ``20 log10(peak / RMS)``,
    and Loudness Range ``LRA = 20 (log10(P95) - log10(P10))`` across symbol token masses."""
    items: list[tuple[str, float]] = []
    if isinstance(symbol_tokens, Mapping):
        for k in symbol_tokens.keys():
            if not isinstance(k, str) or not k:
                raise ValueError(f"symbol_tokens keys must be non-empty str, got {k!r}")
        for k in sorted(symbol_tokens.keys()):
            v = _finite_nonneg(symbol_tokens[k], label=f"symbol_tokens[{k!r}]")
            if v > 0.0:
                items.append((k, v))
    elif isinstance(symbol_tokens, (str, bytes, bytearray)):
        raise ValueError("symbol_tokens must be a mapping or numeric iterable, not str/bytes")
    else:
        for i, raw in enumerate(symbol_tokens):
            v = _finite_nonneg(raw, label=f"symbol_tokens[{i}]")
            if v > 0.0:
                items.append((f"sym_{i}", v))

    if not items:
        return LoudnessReport(0, 0.0, 0.0, 0.0, None, -120.0, 0.0, 0.0, "EMPTY")

    n = len(items)
    vals = [v for _, v in items]
    # Deterministic tie-breaking: largest peak, then smallest lexicographical symbol name
    peak_sym, peak_v = min(items, key=lambda kv: (-kv[1], kv[0]))
    try:
        total = math.fsum(vals)
    except OverflowError as exc:
        raise ValueError("symbol_tokens total overflows IEEE-754 float range") from exc
    if not math.isfinite(total):
        raise ValueError("symbol_tokens total overflows IEEE-754 float range")

    # Divide directly by peak_v (v / peak_v in (0, 1]) -> immune to 1.0 / 1e-320 subnormal overflow!
    mean_sq_scaled = math.fsum((v / peak_v) ** 2 for v in vals) / n
    rms_ratio = math.sqrt(mean_sq_scaled)  # in (0, 1]
    rms = peak_v * rms_ratio
    crest_db = max(0.0, -20.0 * math.log10(rms_ratio))
    integ_db = 20.0 * math.log10(peak_v) + 10.0 * math.log10(mean_sq_scaled)

    sorted_v = sorted(vals)
    p10 = _percentile_linear(sorted_v, 0.10)
    p95 = _percentile_linear(sorted_v, 0.95)
    # Subtract log10 directly -> immune to p95 / p10 overflow on [1e-300, 1e300]!
    lra_db = max(0.0, 20.0 * (math.log10(p95) - math.log10(p10))) if (p10 > 0.0 and p95 > 0.0) else 0.0

    if n >= 4 and crest_db >= 12.0:
        regime = "MONOLITH_CLIPPING"
    elif crest_db >= 6.0:
        regime = "HIGH_DYNAMIC"
    elif n >= 4 and crest_db < 1.5:
        regime = "BRICKWALL_FLAT"
    else:
        regime = "BALANCED"

    return LoudnessReport(
        symbol_count=n,
        total_tokens=total,
        rms_tokens=round(rms, 4) if (1e-4 <= rms < 1e12) else rms,
        peak_tokens=peak_v,
        peak_symbol=peak_sym,
        integrated_db=round(integ_db, 4),
        crest_factor_db=round(crest_db, 4),
        lra_db=round(lra_db, 4),
        regime=regime,
    )


# ---------------------------------------------------------------------------
# 4. Exact Arbitrary-Precision Integer Water-Filling Budget Allocation
# ---------------------------------------------------------------------------


def _scale_ints_to_floats(vals: Sequence[int]) -> list[float]:
    """Scale arbitrary-precision non-negative ints into safe IEEE-754 floats for Fisher-Rao."""
    mx = max(vals) if vals else 0
    if mx <= 0:
        return [0.0 for _ in vals]
    shift = max(0, mx.bit_length() - 900)
    if shift == 0:
        return [float(v) for v in vals]
    return [float(v >> shift) for v in vals]


def allocate_psychoacoustic_budget(
    band_tokens: Mapping[str, int],
    budget_tokens: int,
    *,
    band_order: Iterable[str] = BARK_BAND_ORDER,
    critical_bands: Iterable[str] = _DEFAULT_CRITICAL_BANDS,
    rescue_reserve_frac: float = 0.25,
) -> PsychoBudgetReport:
    """Allocate ``budget_tokens`` across bands with anti-masking rescue for ``MASKED`` bands
    and exact arbitrary-precision integer ``divmod`` water-filling (guaranteed
    ``sum(alloc) == min(budget_tokens, raw_total)`` and ``0 <= alloc[b] <= raw[b]`` even
    above ``2**53`` and ``10**308``)."""
    if isinstance(budget_tokens, bool) or not isinstance(budget_tokens, int) or budget_tokens < 0:
        raise ValueError("budget_tokens must be an integer >= 0")
    r_frac = _finite_nonneg(rescue_reserve_frac, label="rescue_reserve_frac")
    if r_frac > 1.0:
        raise ValueError("rescue_reserve_frac must be in [0, 1]")
    if isinstance(critical_bands, (str, bytes, bytearray)):
        raise ValueError("critical_bands must be an iterable of band names, not str/bytes")
    crit_set = {str(b) for b in critical_bands}

    if not isinstance(band_tokens, Mapping):
        raise ValueError("band_tokens must be a mapping of str -> int")
    if isinstance(band_order, (str, bytes, bytearray)):
        raise ValueError("band_order must be a non-empty iterable of str")
    order_list = list(band_order)
    if not order_list or any(not isinstance(b, str) or not b for b in order_list):
        raise ValueError("band_order must contain non-empty str band names")

    ordered: list[str] = list(dict.fromkeys(order_list))
    seen_ord = set(ordered)
    raw_int: dict[str, int] = {}
    for k, rv in band_tokens.items():
        if not isinstance(k, str) or not k:
            raise ValueError(f"band_tokens keys must be non-empty str, got {k!r}")
        if isinstance(rv, bool) or not isinstance(rv, int) or rv < 0:
            raise ValueError(f"band_tokens[{k!r}] must be an integer >= 0")
        raw_int[k] = rv
        if k not in seen_ord:
            seen_ord.add(k)
            ordered.append(k)
    prefix_len = len(dict.fromkeys(order_list))
    if len(ordered) > prefix_len:
        ordered = ordered[:prefix_len] + sorted(ordered[prefix_len:])
    for b in ordered:
        raw_int.setdefault(b, 0)

    raw_total = sum(raw_int.values())
    if raw_total == 0 or budget_tokens == 0:
        zeros = {b: 0 for b in ordered if raw_int[b] > 0}
        return PsychoBudgetReport(budget_tokens, raw_total, 0, MappingProxyType(zeros), (), 0.0, 1.0)

    if budget_tokens >= raw_total:
        alloc_full = {b: raw_int[b] for b in ordered if raw_int[b] > 0}
        return PsychoBudgetReport(
            budget_tokens, raw_total, raw_total, MappingProxyType(alloc_full), (), 0.0, 1.0
        )

    # Compute psychoacoustic masking on scaled floats so even 10**308+ integers never overflow!
    active = [b for b in ordered if raw_int[b] > 0]
    scaled_active = _scale_ints_to_floats([raw_int[b] for b in active])
    mask_rep = analyze_psychoacoustic_masking(
        {b: val for b, val in zip(active, scaled_active)},
        band_order=ordered,
    )

    alloc: dict[str, int] = {b: 0 for b in active}
    rem_budget = budget_tokens

    # Phase 1: Anti-masking rescue reserve for MASKED bands (critical bands first, smallest first)
    masked_set = set(mask_rep.masked_bands)
    rescue_candidates = sorted(
        [b for b in active if b in masked_set],
        key=lambda b: (0 if b in crit_set else 1, raw_int[b], b),
    )
    rescued: list[str] = []
    if rescue_candidates and r_frac > 0.0:
        # Exact integer reserve calculation (with >= 1 rescue floor when budget >= 1)
        frac_scaled = int(round(r_frac * 10_000))
        reserve = min(rem_budget, max(1, (budget_tokens * frac_scaled) // 10_000))
        rem_res = reserve
        for idx_r, b in enumerate(rescue_candidates):
            if rem_res <= 0:
                break
            slots_left = len(rescue_candidates) - idx_r
            share = max(1, rem_res // slots_left)
            give = min(raw_int[b], share, rem_res)
            if give > 0:
                alloc[b] += give
                rem_res -= give
                rem_budget -= give
                rescued.append(b)

    # Phase 2: Exact integer-weight divmod water-filling (zero float rounding error at ANY scale!)
    smr_by_band = {s.band: s.smr_db for s in mask_rep.bands}
    while rem_budget > 0:
        hungry = [b for b in active if alloc[b] < raw_int[b]]
        if not hungry:
            break
        weights: dict[str, int] = {}
        for b in hungry:
            cap_left = raw_int[b] - alloc[b]
            boost = 150 if b in crit_set else 100
            if smr_by_band.get(b, 0.0) < 0.0:
                boost = (boost * 135) // 100
            weights[b] = cap_left * boost
        w_sum = sum(weights.values())
        if w_sum <= 0:
            break

        added_any = 0
        remainders: list[tuple[int, str]] = []
        for b in hungry:
            cap = raw_int[b] - alloc[b]
            q, rem_num = divmod(rem_budget * weights[b], w_sum)
            give = min(cap, q, rem_budget - added_any)
            alloc[b] += give
            added_any += give
            if alloc[b] < raw_int[b]:
                remainders.append((rem_num, b))
        rem_budget -= added_any
        if rem_budget > 0:
            remainders.sort(key=lambda kv: (-kv[0], kv[1]))
            progressed = 0
            for _rem_num, b in remainders:
                if rem_budget <= 0:
                    break
                if alloc[b] < raw_int[b]:
                    alloc[b] += 1
                    rem_budget -= 1
                    progressed += 1
            if added_any == 0 and progressed == 0:
                break

    alloc_total = sum(alloc.values())
    if alloc_total > 0 and len(active) >= 2:
        fr = compute_fisher_rao_distance(
            _scale_ints_to_floats([raw_int[b] for b in active]),
            _scale_ints_to_floats([alloc[b] for b in active]),
        )
        fr_dist = round(fr.fisher_rao_rad, 6)
        fidelity = round(max(0.0, 1.0 - fr.normalized_distance), 6)
    else:
        fr_dist = 0.0
        fidelity = 1.0

    return PsychoBudgetReport(
        budget_tokens=budget_tokens,
        raw_total=raw_total,
        allocated_total=alloc_total,
        allocated_by_band=MappingProxyType(alloc),
        rescued_bands=tuple(rescued),
        fisher_rao_distortion=fr_dist,
        spectral_fidelity=fidelity,
    )


# ---------------------------------------------------------------------------
# End-to-End CLI Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_psycho(
    paths: Sequence[str | Path],
    *,
    budget_tokens: int = 4000,
) -> dict[str, Any]:
    """End-to-end Psychoacoustic Masking, Loudness Dynamics & Budget Fidelity audit."""
    if isinstance(budget_tokens, bool) or not isinstance(budget_tokens, int) or budget_tokens < 1:
        raise ValueError("budget_tokens must be an integer >= 1")
    from prism.skeleton import (
        SUPPORTED_SKELETON_FILENAMES,
        SUPPORTED_SKELETON_SUFFIXES,
        estimate_tokens,
        extract_skeleton,
        infer_se_band,
    )

    band_tokens: dict[str, int] = {}
    symbol_tokens: dict[str, int] = {}
    seen_files: set[Path] = set()
    unreadable_paths: list[str] = []
    files_analyzed = 0

    def _walk_err(err: OSError) -> None:
        bad_p = getattr(err, "filename", None)
        unreadable_paths.append(str(bad_p) if bad_p else str(err))

    for raw_p in paths:
        p = Path(raw_p)
        targets: list[Path] = []
        try:
            st_root = p.lstat()
        except OSError:
            unreadable_paths.append(str(raw_p))
            continue
        if stat.S_ISREG(st_root.st_mode):
            targets.append(p)
        elif stat.S_ISDIR(st_root.st_mode):
            for root_dir, dirnames, filenames in os.walk(p, followlinks=False, onerror=_walk_err):
                dirnames[:] = sorted(
                    d for d in dirnames if d not in _PSYCHO_SKIP_DIRS and not d.startswith(".")
                )
                for fn in sorted(filenames):
                    fp = Path(root_dir) / fn
                    if not (
                        fp.suffix.lower() in SUPPORTED_SKELETON_SUFFIXES
                        or fn in SUPPORTED_SKELETON_FILENAMES
                    ):
                        continue
                    try:
                        st_f = fp.lstat()
                    except OSError:
                        unreadable_paths.append(str(fp))
                        continue
                    # Strictly skip symlinks, FIFOs/named pipes, sockets, and devices!
                    if not stat.S_ISREG(st_f.st_mode):
                        continue
                    if st_f.st_size > _MAX_PSYCHO_FILE_BYTES:
                        unreadable_paths.append(f"{fp} (exceeds {_MAX_PSYCHO_FILE_BYTES} B cap)")
                        continue
                    targets.append(fp)
        else:
            unreadable_paths.append(str(raw_p))

        for fp in targets:
            try:
                st_t = fp.lstat()
                if not stat.S_ISREG(st_t.st_mode):
                    continue
                if st_t.st_size > _MAX_PSYCHO_FILE_BYTES:
                    unreadable_paths.append(f"{fp} (exceeds {_MAX_PSYCHO_FILE_BYTES} B cap)")
                    continue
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
            files_analyzed += 1
            band = infer_se_band(rel)
            ftok = estimate_tokens(src)
            band_tokens[band] = band_tokens.get(band, 0) + ftok
            for ev in extract_skeleton(src, rel):
                etok = max(1, int(getattr(ev, "raw_tokens", 0) or estimate_tokens(getattr(ev, "signature", ""))))
                symbol_tokens[ev.event_id] = etok

    mask_rep = analyze_psychoacoustic_masking(band_tokens)
    loud_rep = analyze_loudness_dynamics(symbol_tokens)
    budget_rep = allocate_psychoacoustic_budget(band_tokens, budget_tokens)

    return {
        "ok": len(unreadable_paths) == 0,
        "files_analyzed": files_analyzed,
        "unreadable_paths": unreadable_paths,
        "masking": mask_rep.to_dict(),
        "loudness": loud_rep.to_dict(),
        "budget_allocation": budget_rep.to_dict(),
    }


def format_psycho_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Psychoacoustic Masking & Loudness report."""
    mk = report["masking"]
    ld = report["loudness"]
    bg = report["budget_allocation"]
    masked_s = ", ".join(mk["masked_bands"]) if mk.get("masked_bands") else "none"
    lines = [
        f"# PRISM PSYCHOACOUSTICS & FISHER-RAO GEOMETRY | files={report['files_analyzed']} | symbols={ld['symbol_count']}",
        f"  Bark Masking    : active_bands={mk['active_band_count']} | dominant={mk['dominant_masker'] or 'none'} | masked={masked_s} | min_SMR={mk['min_smr_db']:+.2f} dB",
        f"  Loudness / LRA  : integrated={ld['integrated_db']:.1f} dB | crest={ld['crest_factor_db']:.2f} dB | LRA={ld['lra_db']:.2f} dB [{ld['regime']}]",
        f"  Perceptual Cap  : {bg['raw_total']} -> {bg['allocated_total']}/{bg['budget_tokens']} tok | Fisher-Rao d={bg['fisher_rao_distortion']:.4f} rad | fidelity={bg['spectral_fidelity']:.3f}",
    ]
    if ld.get("peak_symbol"):
        lines.append(f"  Peak Monolith   : {ld['peak_symbol']} ({int(ld['peak_tokens'])} tok vs RMS {ld['rms_tokens']:.1f} tok)")
    if bg.get("rescued_bands"):
        lines.append(f"  Anti-Mask Rescue: {', '.join(bg['rescued_bands'])}")
    return "\n".join(lines)
