"""Prism Protein Fluorescence Tagging, FRET Molecular Ruler & Full-Spectrum Cytometry Unmixing.

Implements quantitative fluorescence spectroscopy & full-spectrum flow cytometry for
unknown ("wild") code across Python, Rust, C/C++, Go, and JS/TS:

  1. **6-Color Epitope Fluorophore Tagging (`tag_source_fluorophores`)**:
     Binds six orthogonal fluorescent protein tags directly to structural/behavioral code
     epitopes (AST + qualified call names + language-aware comment/string lexing):
       - ``BFP`` (380→445 nm · Blue)   : Boundary / Auth / Crypto verification gates
       - ``CFP`` (435→480 nm · Cyan)   : Channel / Wire / IPC / I/O transport
       - ``GFP`` (488→510 nm · Green)  : Control-flow folding, loops, dispatch, fuel
       - ``YFP`` (514→527 nm · Yellow) : Catalytic state mutation, handles, locks, spawn
       - ``OFP`` (548→562 nm · Orange) : Pure algebraic / bitwise / numeric compute
       - ``RFP`` (584→607 nm · Red)    : Execution / effect sinks (eval, os.kill, unsafe)
  2. **Laser Band Excitation & Emission Spillover (`excite_fluorophores`, `build_spillover_matrix`)**:
     Shoots tagged code with a laser band (``380–584 nm`` presets, custom wavelength, or
     full-spectrum sweep), computing Gaussian excitation absorption and Stokes-shifted
     12-channel detector fluorescence including physical spectral bleed-through.
  3. **Förster Resonance Energy Transfer — FRET Molecular Ruler (`compute_fret_efficiency`)**:
     Measures inverse-sixth-power proximity ``E_FRET = 1 / (1 + (r / R_0)^6)`` (with
     reciprocal ``r^{-6}`` evaluation for ``r > R_0``), separating directional **preceding
     chaperoned guards** (``g <= s`` within ``R_0``) from **uncaged toxins** (including
     1-line ``eval(input())`` and post-sink guards written too late!).
  4. **Exact Column-Scaled Lawson-Hanson NNLS Unmixing (`nnls_unmix`)**:
     Pure-stdlib column-normalized **Householder QR + Lawson-Hanson Active-Set NNLS** with
     relative-residual KKT stopping, rejected-column tracking, full-precision outputs, and
     overflow/strict-JSON guards.
  5. **Intrinsic Protein Fold & Chemical Composition Identification (`identify_protein_fold`)**:
     Classifies intrinsic full-spectrum composition + directional FRET into structural protein
     folds (independent of selective single-color laser filters) and derives an empirical
     molar chemical composition formula (e.g. ``B·C3·G9·O``).

Leaf-safe dependency rule: module-level imports ONLY Python stdlib -> guaranteed 0 cycles.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import Any, Mapping, Sequence

__all__ = [
    "FLUOROPHORE_PANEL",
    "DETECTOR_CHANNELS_NM",
    "LASER_PRESETS_NM",
    "FluorophoreSpec",
    "FretPair",
    "UnmixReport",
    "ProteinFoldReport",
    "TaggedCodeProfile",
    "gaussian_spectral_response",
    "build_spillover_matrix",
    "compute_fret_efficiency",
    "nnls_unmix",
    "excite_fluorophores",
    "tag_source_fluorophores",
    "identify_protein_fold",
    "analyze_paths_fluor",
    "format_fluor_report",
]

_FLUOR_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)


@dataclass(frozen=True)
class FluorophoreSpec:
    tag: str          # "BFP" | "CFP" | "GFP" | "YFP" | "OFP" | "RFP"
    color: str
    epitope: str
    ex_peak_nm: float
    ex_sigma_nm: float
    em_peak_nm: float
    em_sigma_nm: float
    quantum_yield: float  # phi in (0, 1]
    symbol: str           # Chemical formula symbol (B, C, G, Y, O, R)


FLUOROPHORE_PANEL: tuple[FluorophoreSpec, ...] = (
    FluorophoreSpec("BFP", "Blue",   "boundary_guard",  380.0, 26.0, 445.0, 24.0, 0.65, "B"),
    FluorophoreSpec("CFP", "Cyan",   "channel_wire",    435.0, 28.0, 480.0, 26.0, 0.72, "C"),
    FluorophoreSpec("GFP", "Green",  "control_fold",    488.0, 26.0, 510.0, 22.0, 0.80, "G"),
    FluorophoreSpec("YFP", "Yellow", "catalytic_state", 514.0, 24.0, 527.0, 22.0, 0.76, "Y"),
    FluorophoreSpec("OFP", "Orange", "pure_compute",    548.0, 26.0, 562.0, 24.0, 0.74, "O"),
    FluorophoreSpec("RFP", "Red",    "effect_sink",     584.0, 28.0, 607.0, 26.0, 0.68, "R"),
)

_SPEC_BY_TAG: dict[str, FluorophoreSpec] = {sp.tag: sp for sp in FLUOROPHORE_PANEL}
_TAG_ORDER: tuple[str, ...] = tuple(sp.tag for sp in FLUOROPHORE_PANEL)

DETECTOR_CHANNELS_NM: tuple[float, ...] = (
    430.0, 450.0, 470.0, 490.0, 510.0, 530.0,
    550.0, 570.0, 590.0, 610.0, 630.0, 650.0,
)

LASER_PRESETS_NM: Mapping[str, tuple[float, ...]] = MappingProxyType(
    {
        "all": (380.0, 435.0, 488.0, 514.0, 548.0, 584.0),
        "uv": (380.0,),
        "violet": (405.0,),
        "cyan": (435.0,),
        "blue": (488.0,),
        "green": (488.0,),
        "yellow": (514.0,),
        "orange": (548.0,),
        "red": (584.0,),
        "BFP": (380.0,),
        "CFP": (435.0,),
        "GFP": (488.0,),
        "YFP": (514.0,),
        "OFP": (548.0,),
        "RFP": (584.0,),
    }
)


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


def _finite_nonneg(val: Any, *, label: str = "value") -> float:
    fv = _finite_float(val, label=label)
    if fv < 0.0:
        raise ValueError(f"{label} must be >= 0, got {fv!r}")
    return fv


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FretPair:
    donor: str
    acceptor: str
    min_line_distance: float
    forster_radius: float
    efficiency: float  # E_FRET in [0, 1]
    coupling_class: str  # "BONDED" (>= 0.5) | "PROXIMAL" (>= 0.1) | "UNCOUPLED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "donor": self.donor,
            "acceptor": self.acceptor,
            "min_line_distance": self.min_line_distance,
            "forster_radius": self.forster_radius,
            "efficiency": self.efficiency,
            "coupling_class": self.coupling_class,
        }


@dataclass(frozen=True)
class UnmixReport:
    tags: tuple[str, ...]
    abundances: Mapping[str, float]
    molar_fractions: Mapping[str, float]
    reconstructed_detector: tuple[float, ...]
    residual_norm: float
    r_squared: float
    autofluorescence_ratio: float
    iterations: int
    converged: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "tags": list(self.tags),
            "abundances": dict(self.abundances),
            "molar_fractions": dict(self.molar_fractions),
            "reconstructed_detector": list(self.reconstructed_detector),
            "residual_norm": self.residual_norm,
            "r_squared": self.r_squared,
            "autofluorescence_ratio": self.autofluorescence_ratio,
            "iterations": self.iterations,
            "converged": self.converged,
        }


@dataclass(frozen=True)
class ProteinFoldReport:
    fold_class: str
    chemical_formula: str
    molar_composition: Mapping[str, float]
    dominant_tags: tuple[str, ...]
    fret_pairs: tuple[FretPair, ...]
    shielded_sink_ratio: float
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "fold_class": self.fold_class,
            "chemical_formula": self.chemical_formula,
            "molar_composition": dict(self.molar_composition),
            "dominant_tags": list(self.dominant_tags),
            "fret_pairs": [fp.to_dict() for fp in self.fret_pairs],
            "shielded_sink_ratio": self.shielded_sink_ratio,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class TaggedCodeProfile:
    path: str
    raw_epitope_counts: Mapping[str, int]
    laser_wavelengths_nm: tuple[float, ...]
    excited_intensities: Mapping[str, float]
    detector_spectrum: tuple[float, ...]
    unmixed: UnmixReport
    protein_fold: ProteinFoldReport
    total_fluorescence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "raw_epitope_counts": dict(self.raw_epitope_counts),
            "laser_wavelengths_nm": list(self.laser_wavelengths_nm),
            "excited_intensities": dict(self.excited_intensities),
            "detector_spectrum": list(self.detector_spectrum),
            "unmixed": self.unmixed.to_dict(),
            "protein_fold": self.protein_fold.to_dict(),
            "total_fluorescence": self.total_fluorescence,
        }


# ---------------------------------------------------------------------------
# 1. Optical Spectroscopy & Förster Resonance Energy Transfer (FRET)
# ---------------------------------------------------------------------------


def gaussian_spectral_response(wavelength_nm: float, peak_nm: float, sigma_nm: float) -> float:
    """Normalized Gaussian absorption/emission spectral response ``exp(-0.5 * ((lam - peak) / sigma)^2)``."""
    lam = _finite_float(wavelength_nm, label="wavelength_nm")
    pk = _finite_float(peak_nm, label="peak_nm")
    sig = _finite_float(sigma_nm, label="sigma_nm")
    if sig <= 0.0:
        raise ValueError("sigma_nm must be > 0")
    z = (lam - pk) / sig
    if not math.isfinite(z) or abs(z) > 38.0:
        return 0.0
    return math.exp(-0.5 * z * z)


def build_spillover_matrix(
    detectors_nm: Sequence[float] = DETECTOR_CHANNELS_NM,
    panel: Sequence[FluorophoreSpec] = FLUOROPHORE_PANEL,
) -> tuple[tuple[float, ...], ...]:
    """Construct the ``D x K`` full-spectrum flow-cytometry emission spillover matrix ``M``.

    Each column ``k`` is normalized to unit L2 norm; raises ``ValueError`` if any fluorophore
    has zero observable response across the provided detector channels.
    """
    if isinstance(detectors_nm, (str, bytes, bytearray)) or not detectors_nm:
        raise ValueError("detectors_nm must be a non-empty sequence of wavelengths")
    if not panel:
        raise ValueError("panel must be non-empty")
    dets = [_finite_float(d, label="detector_nm") for d in detectors_nm]
    m_rows = len(dets)
    n_cols = len(panel)
    cols: list[list[float]] = []
    for sp in panel:
        col = [gaussian_spectral_response(d, sp.em_peak_nm, sp.em_sigma_nm) for d in dets]
        norm = math.hypot(*col)
        if norm <= 0.0:
            raise ValueError(f"fluorophore {sp.tag!r} has zero observable emission across detectors_nm")
        cols.append([v / norm for v in col])
    return tuple(tuple(cols[j][i] for j in range(n_cols)) for i in range(m_rows))


def compute_fret_efficiency(distance: float, forster_radius: float = 12.0) -> float:
    """Exact Förster Resonance Energy Transfer (FRET) efficiency ``E = 1 / (1 + (r / R_0)^6)``.

    Uses reciprocal ``(R_0 / r)^6`` for ``r > R_0`` to preserve representable tiny efficiencies
    (e.g. ``1e-156`` at ``r = 1e26, R_0 = 1``) without premature overflow.
    """
    r = _finite_nonneg(distance, label="distance")
    r0 = _finite_float(forster_radius, label="forster_radius")
    if r0 <= 0.0:
        raise ValueError("forster_radius must be > 0")
    if r == 0.0:
        return 1.0
    if r <= r0:
        ratio = r / r0
        r2 = ratio * ratio
        r6 = r2 * r2 * r2
        return 1.0 / (1.0 + r6)
    inv = r0 / r
    inv2 = inv * inv
    inv6 = inv2 * inv2 * inv2
    return inv6 / (1.0 + inv6)


# ---------------------------------------------------------------------------
# 2. Column-Scaled Householder QR + Lawson-Hanson Active-Set NNLS Unmixing
# ---------------------------------------------------------------------------


def _qr_lstsq(a_cols: Sequence[Sequence[float]], b: Sequence[float]) -> list[float] | None:
    """Solve ``min ||A x - b||_2`` for column-unit-normalized tall/square ``A`` via Householder QR."""
    k = len(a_cols)
    m = len(b)
    if k == 0:
        return []
    if m < k:
        return None
    r_mat = [[a_cols[j][i] for j in range(k)] for i in range(m)]
    qt_b = list(b)

    for col in range(k):
        x_slice = [r_mat[i][col] for i in range(col, m)]
        norm_x = math.hypot(*x_slice)
        if not math.isfinite(norm_x) or norm_x <= 1e-13:
            return None
        sign = 1.0 if x_slice[0] >= 0.0 else -1.0
        u0 = x_slice[0] + sign * norm_x
        if u0 == 0.0 or not math.isfinite(u0):
            return None
        v = [1.0] + [x_slice[i] / u0 for i in range(1, len(x_slice))]
        v_norm2 = math.fsum(u * u for u in v)
        beta = 2.0 / v_norm2

        for j in range(col, k):
            dot = math.fsum(v[i] * r_mat[col + i][j] for i in range(len(v)))
            scale = beta * dot
            for i in range(len(v)):
                r_mat[col + i][j] -= scale * v[i]
        dot_b = math.fsum(v[i] * qt_b[col + i] for i in range(len(v)))
        scale_b = beta * dot_b
        for i in range(len(v)):
            qt_b[col + i] -= scale_b * v[i]

    sol = [0.0] * k
    for i in range(k - 1, -1, -1):
        diag = r_mat[i][i]
        if not math.isfinite(diag) or abs(diag) <= 1e-12:
            return None
        rhs = qt_b[i] - math.fsum(r_mat[i][j] * sol[j] for j in range(i + 1, k))
        sv = rhs / diag
        if not math.isfinite(sv):
            return None
        sol[i] = sv
    return sol


def nnls_unmix(
    spillover: Sequence[Sequence[float]],
    observed: Sequence[float],
    *,
    tags: Sequence[str] = _TAG_ORDER,
    tol: float = 1e-10,
) -> UnmixReport:
    """Solve exact Non-Negative Least Squares ``min_{a >= 0} ||M a - y||_2^2`` via
    column-normalized Householder QR + Lawson-Hanson active-set iteration.

    Preserves full numerical precision in returned abundances & residuals and validates
    finite representability (strict JSON ``allow_nan=False`` safe).
    """
    if isinstance(spillover, (str, bytes, bytearray)) or not spillover:
        raise ValueError("spillover must be a non-empty 2D numeric sequence")
    if isinstance(observed, (str, bytes, bytearray)) or not observed:
        raise ValueError("observed must be a non-empty 1D numeric sequence")
    tol_f = _finite_nonneg(tol, label="tol")

    m = len(spillover)
    if len(observed) != m:
        raise ValueError(f"observed length ({len(observed)}) must match spillover rows ({m})")
    if isinstance(spillover[0], (str, bytes, bytearray)):
        raise ValueError("spillover rows must be numeric sequences")
    n = len(spillover[0])
    if n == 0:
        raise ValueError("spillover must have at least 1 column")
    if isinstance(tags, (str, bytes, bytearray)) or len(tags) != n:
        raise ValueError(f"tags must be a sequence of length {n}")
    tag_list: list[str] = []
    seen_tags: set[str] = set()
    for t in tags:
        if not isinstance(t, str) or not t:
            raise ValueError(f"tag names must be non-empty str, got {t!r}")
        if t in seen_tags:
            raise ValueError(f"duplicate tag name in tags: {t!r}")
        seen_tags.add(t)
        tag_list.append(t)
    tag_tuple = tuple(tag_list)

    mat: list[list[float]] = []
    for r_i, row in enumerate(spillover):
        if isinstance(row, (str, bytes, bytearray)) or len(row) != n:
            raise ValueError(f"spillover row {r_i} must have length {n}")
        mat.append([_finite_nonneg(v, label=f"spillover[{r_i}][{c_i}]") for c_i, v in enumerate(row)])
    y_raw = [_finite_nonneg(v, label=f"observed[{i}]") for i, v in enumerate(observed)]

    y_scale = max(y_raw) if y_raw else 0.0
    if y_scale == 0.0:
        zeros = MappingProxyType({t: 0.0 for t in tag_tuple})
        return UnmixReport(tag_tuple, zeros, zeros, tuple(0.0 for _ in range(m)), 0.0, 1.0, 0.0, 0, True)

    # Normalize BOTH observed vector y and every non-zero column of M to unit scale!
    # Immune to 1e308 Householder overflow AND 1e-15 / 1e-11 small-column gradient vanishing!
    y = [v / y_scale for v in y_raw]
    unit_cols: list[list[float]] = []
    col_norms: list[float] = []
    for j in range(n):
        col = [mat[i][j] for i in range(m)]
        mx_c = max(col) if col else 0.0
        if mx_c <= 0.0:
            unit_cols.append([0.0] * m)
            col_norms.append(0.0)
        else:
            sc = [v / mx_c for v in col]
            n_sc = math.hypot(*sc)
            c_norm = mx_c * n_sc
            if not math.isfinite(c_norm):
                # Keep unit vector exact and track scaled recovery safely
                unit_cols.append([v / n_sc for v in sc])
                col_norms.append(float("inf"))
            else:
                unit_cols.append([v / n_sc for v in sc])
                col_norms.append(c_norm)

    # Solve in normalized coordinates: u_mat * z ≈ y, where original a_j = z_j * y_scale / col_norms[j]
    z = [0.0] * n
    passive: list[int] = []
    rejected: set[int] = set()
    max_outer = max(12, 6 * n)
    iters = 0
    converged = False

    for it in range(1, max_outer + 1):
        iters = it
        res = [y[i] - math.fsum(unit_cols[j][i] * z[j] for j in range(n)) for i in range(m)]
        resid_norm = math.hypot(*res)
        if resid_norm == 0.0:
            converged = True
            break
        w = [
            math.fsum(unit_cols[j][i] * res[i] for i in range(m)) if col_norms[j] > 0.0 else 0.0
            for j in range(n)
        ]
        passive_set = set(passive)
        candidates = [
            (w[j], j) for j in range(n)
            if j not in passive_set and j not in rejected and col_norms[j] > 0.0
        ]
        if not candidates:
            converged = True
            break
        best_w, best_j = max(candidates, key=lambda kv: (kv[0], -kv[1]))
        # Scale stopping criterion against residual norm -> solves [1e12, 1] to exact KKT!
        eff_tol = tol_f * max(1e-15, resid_norm)
        if best_w <= eff_tol:
            converged = True
            break

        passive.append(best_j)
        passive.sort()
        progressed = False

        for _inner in range(max_outer):
            sub_cols = [unit_cols[j] for j in passive]
            s_sub = _qr_lstsq(sub_cols, y)
            if s_sub is None:
                if best_j in passive:
                    passive.remove(best_j)
                rejected.add(best_j)
                break
            s_full = [0.0] * n
            for idx_p, col_j in enumerate(passive):
                s_full[col_j] = s_sub[idx_p]

            if all(s_full[j] > 0.0 for j in passive):
                z = s_full
                progressed = True
                rejected.clear()
                break

            alpha = 1.0
            for j in passive:
                if s_full[j] <= 0.0:
                    denom = z[j] - s_full[j]
                    if denom > 0.0:
                        step = z[j] / denom
                        if step < alpha:
                            alpha = step
            if alpha <= 0.0:
                if best_j in passive:
                    passive.remove(best_j)
                rejected.add(best_j)
                break
            for j in passive:
                z[j] = z[j] + alpha * (s_full[j] - z[j])
            new_passive: list[int] = []
            for j in passive:
                if z[j] <= 1e-13:
                    z[j] = 0.0
                else:
                    new_passive.append(j)
            passive = new_passive
            progressed = True
            rejected.clear()
            if not passive:
                break

        if not progressed and len(rejected) >= sum(1 for cn in col_norms if cn > 0.0):
            break

    # Recover physical abundances a_j = (z_j * y_scale) / col_norms[j] safely without overflow!
    abund_vals: list[float] = []
    for j in range(n):
        if z[j] <= 0.0 or col_norms[j] <= 0.0:
            abund_vals.append(0.0)
            continue
        if not math.isfinite(col_norms[j]):
            # Recover exact factor via max-scaled column norm
            col = [mat[i][j] for i in range(m)]
            mx_c = max(col)
            n_sc = math.hypot(*(v / mx_c for v in col))
            val = (z[j] * (y_scale / mx_c)) / n_sc
        else:
            # Divide largest term first to avoid spurious intermediate overflow
            if y_scale >= col_norms[j]:
                val = z[j] * (y_scale / col_norms[j])
            else:
                val = (z[j] * y_scale) / col_norms[j]
        if not math.isfinite(val):
            raise ValueError(f"unmixed abundance for {tag_tuple[j]!r} overflows IEEE-754 float range")
        abund_vals.append(max(0.0, val))

    # Reconstruct in normalized coordinates first to guarantee finite scale-free R^2
    recon_norm = [math.fsum(unit_cols[j][i] * z[j] for j in range(n)) for i in range(m)]
    diff_scaled = math.hypot(*(y[i] - recon_norm[i] for i in range(m)))
    y_norm_scaled = math.hypot(*y)
    auto_ratio = min(1.0, diff_scaled / y_norm_scaled) if y_norm_scaled > 0.0 else 0.0
    r2 = max(0.0, 1.0 - (auto_ratio * auto_ratio))

    recon: list[float] = []
    for i in range(m):
        rv = recon_norm[i] * y_scale
        if not math.isfinite(rv):
            raise ValueError("reconstructed detector spectrum overflows IEEE-754 float range")
        recon.append(rv)
    diff_norm = diff_scaled * y_scale
    if not math.isfinite(diff_norm):
        raise ValueError("residual norm overflows IEEE-754 float range")

    # Overflow-safe molar fractions via max-scaling (handles [1e308, 1e308] cleanly!)
    max_ab = max(abund_vals) if abund_vals else 0.0
    if max_ab > 0.0:
        scaled_ab = [v / max_ab for v in abund_vals]
        sum_sc = math.fsum(scaled_ab)
        molar = {tag_tuple[j]: scaled_ab[j] / sum_sc for j in range(n)}
    else:
        molar = {tag_tuple[j]: 0.0 for j in range(n)}

    abund_map = {tag_tuple[j]: abund_vals[j] for j in range(n)}
    return UnmixReport(
        tags=tag_tuple,
        abundances=MappingProxyType(abund_map),
        molar_fractions=MappingProxyType(molar),
        reconstructed_detector=tuple(recon),
        residual_norm=diff_norm,
        r_squared=r2,
        autofluorescence_ratio=auto_ratio,
        iterations=iters,
        converged=converged,
    )


# ---------------------------------------------------------------------------
# 3. Laser Excitation Simulation (Shoot Tagged Code With a Color / Laser Band)
# ---------------------------------------------------------------------------


def _resolve_laser_wavelengths(laser: str | float | Sequence[float]) -> tuple[float, ...]:
    if isinstance(laser, bool):
        raise ValueError("laser must be a preset name, wavelength nm, or sequence of wavelengths")
    if isinstance(laser, (int, float)):
        wl = _finite_float(laser, label="laser_nm")
        if wl < 200.0 or wl > 1200.0:
            raise ValueError("laser wavelength must be in [200, 1200] nm")
        return (wl,)
    if isinstance(laser, str):
        key = laser.strip()
        if key in LASER_PRESETS_NM:
            return LASER_PRESETS_NM[key]
        if key.upper() in LASER_PRESETS_NM:
            return LASER_PRESETS_NM[key.upper()]
        if key.lower() in LASER_PRESETS_NM:
            return LASER_PRESETS_NM[key.lower()]
        clean_num = key.lower().removesuffix("nm").strip()
        try:
            wl = float(clean_num)
        except ValueError as exc:
            raise ValueError(f"unknown laser preset or wavelength: {laser!r}") from exc
        if not math.isfinite(wl) or wl < 200.0 or wl > 1200.0:
            raise ValueError(f"laser wavelength out of range [200, 1200] nm: {laser!r}")
        return (wl,)
    if isinstance(laser, (bytes, bytearray)):
        raise ValueError("laser must not be bytes")
    wls: list[float] = []
    for item in laser:
        wl = _finite_float(item, label="laser_nm")
        if wl < 200.0 or wl > 1200.0:
            raise ValueError(f"laser wavelength out of range [200, 1200] nm: {wl}")
        wls.append(wl)
    if not wls:
        raise ValueError("laser wavelength sequence must be non-empty")
    return tuple(dict.fromkeys(wls))


def excite_fluorophores(
    epitope_counts: Mapping[str, int | float],
    *,
    laser: str | float | Sequence[float] = "all",
    detectors_nm: Sequence[float] = DETECTOR_CHANNELS_NM,
) -> tuple[tuple[float, ...], dict[str, float], tuple[float, ...]]:
    """Shoot fluorophore-tagged epitopes with ``laser`` wavelength(s) and measure excited
    tag brightness and 12-channel detector fluorescence (including physical spillover)."""
    if not isinstance(epitope_counts, Mapping):
        raise ValueError("epitope_counts must be a mapping of tag -> count")
    wls = _resolve_laser_wavelengths(laser)
    spill = build_spillover_matrix(detectors_nm)

    excited: dict[str, float] = {}
    exc_vec: list[float] = []
    for sp in FLUOROPHORE_PANEL:
        cnt = _finite_nonneg(epitope_counts.get(sp.tag, 0.0), label=f"epitope[{sp.tag}]")
        ex_gain = max(gaussian_spectral_response(wl, sp.ex_peak_nm, sp.ex_sigma_nm) for wl in wls)
        intensity = cnt * sp.quantum_yield * ex_gain
        if not math.isfinite(intensity):
            raise ValueError(f"excited intensity for {sp.tag!r} overflows IEEE-754 float range")
        excited[sp.tag] = intensity
        exc_vec.append(intensity)

    det_vals: list[float] = []
    for i in range(len(spill)):
        try:
            dv = math.fsum(spill[i][j] * exc_vec[j] for j in range(len(FLUOROPHORE_PANEL)))
        except OverflowError as exc:
            raise ValueError("detector channel fluorescence overflows IEEE-754 float range") from exc
        if not math.isfinite(dv):
            raise ValueError("detector channel fluorescence overflows IEEE-754 float range")
        det_vals.append(dv)
    return wls, excited, tuple(det_vals)


# ---------------------------------------------------------------------------
# 4. Wild-Code Epitope Tagging (AST + Language-Aware Lexer) & Directional FRET
# ---------------------------------------------------------------------------

# Underscore-tolerant guard/wire/compute/sink patterns so verify_signature, validate_input,
# check_auth_token, sanitize_path, os.kill, subprocess.Popen, pickle.loads all register!
_BFP_TOKEN_RX = re.compile(
    r"(?:^|_)(?:sha256|sha512|hmac|verify|validate|check_auth|authorize|authenticate|allowlist|"
    r"ct_eq|constant_time|compare_digest|seal_latch|sanitize|assert|guard|policy)(?:$|_)|KIND_SEAL_LATCH",
    re.IGNORECASE,
)
_CFP_TOKEN_RX = re.compile(
    r"(?:^|_)(?:socket|connect|send|recv|le32|le64|be32|be64|from_le_bytes|to_le_bytes|pack|unpack|"
    r"http|request|response|read_text|write_text|pmemsave|qmp|json|serialize|deserialize|wire|ipc|pipe)(?:$|_)",
    re.IGNORECASE,
)
_YFP_TOKEN_RX = re.compile(
    r"(?:^|_)(?:open|fopen|popen|spawn|fork|malloc|calloc|free|acquire|release|lock|unlock|mutex|"
    r"commit|rollback|into_raw|from_raw|chmod|mkdir|rename|write)(?:$|_)",
    re.IGNORECASE,
)
_OFP_TOKEN_RX = re.compile(
    r"(?:^|_)(?:sqrt|hypot|log2|log10|exp|sin|cos|asin|acos|fsum|gcd|lcm|fraction|decimal|"
    r"wrapping_add|rotate_left|rotate_right|xor|matrix|eigen|rref|fft)(?:$|_)",
    re.IGNORECASE,
)

# Polyglot lexical epitope regexes
_EPITOPE_POLY_RX: dict[str, re.Pattern[str]] = {
    "BFP": re.compile(
        r"\b[A-Za-z0-9_]*(?:sha256|sha512|hmac|verify|validate|check_auth|authorize|authenticate|"
        r"allowlist|ct_eq|constant_time|compare_digest|seal_latch|KIND_SEAL_LATCH|sanitize|guard|policy)[A-Za-z0-9_]*\b",
        re.IGNORECASE,
    ),
    "CFP": re.compile(
        r"\b(?:socket|connect|send|recv|le32|le64|be32|be64|from_le_bytes|to_le_bytes|pack|unpack|"
        r"http|request|response|pmemsave|qmp|json|serialize|deserialize|wire|ipc|pipe)\b",
        re.IGNORECASE,
    ),
    "GFP": re.compile(
        r"\b(?:if|elif|else|match|switch|case|while|for|loop|break|continue|dispatch|fuel|budget|state|fsm)\b"
    ),
    "YFP": re.compile(
        r"\b(?:open|fopen|Popen|spawn|fork|malloc|calloc|free|acquire|release|lock|unlock|mutex|"
        r"commit|rollback|into_raw|from_raw|chmod|mkdir|rename)\b"
    ),
    "OFP": re.compile(
        r"\b(?:sqrt|hypot|log2|log10|exp|sin|cos|asin|acos|fsum|gcd|lcm|Fraction|Decimal|"
        r"wrapping_add|rotate_left|rotate_right|xor|matrix|eigen|rref|fft)\b"
    ),
    "RFP": re.compile(
        r"\b(?:eval|exec|system|os\.kill|killpg|unlink|rmtree|extractall|unsafe|transmute|"
        r"panic|subprocess|__import__|ctypes|pickle\.loads|yaml\.load|marshal\.loads)\b"
    ),
}

# Language-aware strippers (prevent `'http://x'` eating JS code & prevent `//` eating Python floor-div!)
_RUST_STRIP_RX = re.compile(
    r"//[^\n]*|/\*[\s\S]*?\*/|r#\"[\s\S]*?\"#|\"(?:\\.|[^\"\\])*\"|"
    r"'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|.)|[^'\\\n])'"
)
_C_JS_STRIP_RX = re.compile(
    r"//[^\n]*|/\*[\s\S]*?\*/|`[^`]*`|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\\n])*'"
)
_PY_FALLBACK_STRIP_RX = re.compile(
    r"#[^\n]*|\"\"\"[\s\S]*?\"\"\"|'''[\s\S]*?'''|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"
)

_PY_BARE_RFP_NAMES: frozenset[str] = frozenset({"eval", "exec", "__import__", "system", "killpg", "unlink"})
_PY_QUALIFIED_RFP: frozenset[str] = frozenset(
    {
        "builtins.eval", "builtins.exec",
        "os.system", "os.popen", "os.kill", "os.killpg", "os.unlink",
        "shutil.rmtree",
        "subprocess.Popen", "subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output",
        "pickle.loads", "pickle.load", "marshal.loads", "marshal.load", "yaml.load",
    }
)
_PY_ATTR_RFP: frozenset[str] = frozenset({"extractall", "rmtree", "killpg"})

_FRET_DONOR_ACCEPTOR_PAIRS: tuple[tuple[str, str], ...] = (
    ("BFP", "RFP"),  # Directional guard -> sink: chaperoned vs uncaged toxin!
    ("BFP", "CFP"),  # Guard <-> Wire: verified transmembrane gate!
    ("CFP", "GFP"),  # Wire <-> Control: signal transducer!
    ("GFP", "YFP"),  # Control <-> Mutation: allosteric enzyme!
    ("YFP", "RFP"),  # Mutation <-> Sink: catalytic effect coupling!
)


def _qualified_call_name(fn_node: ast.AST) -> tuple[str, str]:
    """Return ``(bare_or_attr_name, dotted_name)`` for an ``ast.Call.func`` node."""
    if isinstance(fn_node, ast.Name):
        return fn_node.id, fn_node.id
    if isinstance(fn_node, ast.Attribute):
        attr = fn_node.attr
        if isinstance(fn_node.value, ast.Name):
            return attr, f"{fn_node.value.id}.{attr}"
        if isinstance(fn_node.value, ast.Attribute):
            return attr, f"{fn_node.value.attr}.{attr}"
        return attr, attr
    return "", ""


def _extract_epitope_line_positions(source: str, path: str) -> dict[str, list[int]]:
    """Extract per-tag epitope line numbers via Python AST (qualified names + BinOp bitwise ops +
    if-raise guards) or language-aware comment/string stripping for Rust/C/JS/Go."""
    positions: dict[str, list[int]] = {t: [] for t in _TAG_ORDER}
    ext = Path(path).suffix.lower()

    if ext in (".py", ".pyi"):
        try:
            tree = ast.parse(source)
            stk: list[ast.AST] = [tree]
            while stk:
                nd = stk.pop()
                ln = getattr(nd, "lineno", 0)
                if isinstance(nd, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.Match)):
                    if ln > 0:
                        positions["GFP"].append(ln)
                    # Guard pattern: `if <cond>: raise ...` counts as a BFP boundary guard!
                    if isinstance(nd, ast.If) and any(isinstance(st, ast.Raise) for st in nd.body) and ln > 0:
                        positions["BFP"].append(ln)
                elif isinstance(nd, ast.Assert):
                    if ln > 0:
                        positions["BFP"].append(ln)
                elif isinstance(nd, (ast.BinOp, ast.AugAssign)):
                    if isinstance(nd.op, (ast.BitXor, ast.BitAnd, ast.BitOr, ast.LShift, ast.RShift)) and ln > 0:
                        positions["OFP"].append(ln)
                elif isinstance(nd, ast.Call) and ln > 0:
                    bare, dotted = _qualified_call_name(nd.func)
                    is_bare = isinstance(nd.func, ast.Name)
                    if bare:
                        if _BFP_TOKEN_RX.search(bare):
                            positions["BFP"].append(ln)
                        if _CFP_TOKEN_RX.search(bare):
                            positions["CFP"].append(ln)
                        if _YFP_TOKEN_RX.search(bare):
                            positions["YFP"].append(ln)
                        if _OFP_TOKEN_RX.search(bare):
                            positions["OFP"].append(ln)
                    # Precision RFP sink matching (avoids model.eval() FP while catching os.kill, subprocess.Popen, etc.)
                    is_rfp = (
                        (is_bare and bare in _PY_BARE_RFP_NAMES)
                        or (dotted in _PY_QUALIFIED_RFP)
                        or (not is_bare and bare in _PY_ATTR_RFP)
                        or any(
                            kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                            for kw in nd.keywords
                        )
                    )
                    if is_rfp:
                        positions["RFP"].append(ln)
                stk.extend(ast.iter_child_nodes(nd))
            for t in _TAG_ORDER:
                positions[t].sort()
            return positions
        except (SyntaxError, RecursionError, ValueError, MemoryError):
            pass

    def _keep_newlines(m: re.Match[str]) -> str:
        return "\n" * m.group(0).count("\n")

    if ext == ".rs":
        cleaned = _RUST_STRIP_RX.sub(_keep_newlines, source)
    elif ext in (".py", ".pyi", ".sh", ".rb", ".yaml", ".yml"):
        cleaned = _PY_FALLBACK_STRIP_RX.sub(_keep_newlines, source)
    else:
        cleaned = _C_JS_STRIP_RX.sub(_keep_newlines, source)

    for lineno, line in enumerate(cleaned.splitlines(), start=1):
        if not line.strip():
            continue
        for tag, rx in _EPITOPE_POLY_RX.items():
            hits = len(rx.findall(line))
            if hits:
                positions[tag].extend([lineno] * hits)
    return positions


def _min_sorted_distance(a: Sequence[int], b: Sequence[int], *, directional: bool = False) -> float | None:
    """Minimum line distance between two sorted line-number lists.

    When ``directional=True`` (used for ``BFP -> RFP`` guard-before-sink shielding), only pairs
    with ``donor <= acceptor`` are valid so a guard written *after* a sink NEVER counts!
    """
    if not a or not b:
        return None
    if not directional:
        i = 0
        j = 0
        best = float("inf")
        while i < len(a) and j < len(b):
            d = abs(a[i] - b[j])
            if d < best:
                best = float(d)
                if best == 0.0:
                    return 0.0
            if a[i] < b[j]:
                i += 1
            else:
                j += 1
        return best if math.isfinite(best) else None

    # Directional: find minimum (b[j] - a[i]) >= 0
    best = float("inf")
    i = 0
    for bj in b:
        while i + 1 < len(a) and a[i + 1] <= bj:
            i += 1
        if a[i] <= bj:
            d = float(bj - a[i])
            if d < best:
                best = d
                if best == 0.0:
                    return 0.0
    return best if math.isfinite(best) else None


def _compute_shielded_sink_ratio(
    guard_lines: Sequence[int], sink_lines: Sequence[int], forster_radius: float
) -> float:
    """Fraction of ``RFP`` sink sites preceded (``0 <= sink - guard <= R_0``) by a ``BFP`` guard."""
    if not sink_lines:
        return 1.0
    if not guard_lines:
        return 0.0
    shielded = 0
    g_idx = 0
    n_g = len(guard_lines)
    for sl in sink_lines:
        while g_idx + 1 < n_g and guard_lines[g_idx + 1] <= sl:
            g_idx += 1
        if guard_lines[g_idx] <= sl and (sl - guard_lines[g_idx]) <= forster_radius:
            shielded += 1
    return shielded / len(sink_lines)


# ---------------------------------------------------------------------------
# 5. Intrinsic Protein Fold & Chemical Composition Identification
# ---------------------------------------------------------------------------


def _build_chemical_formula(molar: Mapping[str, float]) -> str:
    """Derive a clean empirical chemical composition formula (e.g. ``B2·C3·G5·O1``) from molar fractions."""
    nonzero = [(sp.symbol, float(molar.get(sp.tag, 0.0))) for sp in FLUOROPHORE_PANEL if molar.get(sp.tag, 0.0) >= 0.05]
    if not nonzero:
        return "∅ (inert)"
    min_f = min(v for _, v in nonzero)
    parts: list[str] = []
    for sym, frac in nonzero:
        stoich = max(1, min(9, int(round(frac / min_f))))
        parts.append(f"{sym}{stoich}" if stoich > 1 else sym)
    return "·".join(parts)


def identify_protein_fold(
    molar_fractions: Mapping[str, float],
    fret_pairs: Sequence[FretPair] = (),
    *,
    shielded_sink_ratio: float = 1.0,
    total_signal: float = 1.0,
    raw_sink_count: int = 0,
) -> ProteinFoldReport:
    """Identify structural protein fold and chemical composition from intrinsic molar fractions & FRET.

    Any unshielded sink (``raw_sink_count > 0`` or ``r >= 0.12`` with ``shielded_sink_ratio < 1.0``
    or weak preceding ``BFP->RFP`` FRET) is classified ``TOXIN_UNCAGED`` regardless of total signal
    size (even a 1-line ``eval(input())`` file!).
    """
    if not isinstance(molar_fractions, Mapping):
        raise ValueError("molar_fractions must be a mapping")
    molar = {t: _finite_nonneg(molar_fractions.get(t, 0.0), label=f"molar[{t}]") for t in _TAG_ORDER}
    m_sum = math.fsum(molar.values())
    if m_sum > 0.0:
        molar = {t: molar[t] / m_sum for t in _TAG_ORDER}

    b = molar["BFP"]
    c = molar["CFP"]
    g = molar["GFP"]
    y = molar["YFP"]
    o = molar["OFP"]
    r = molar["RFP"]

    fret_map = {(fp.donor, fp.acceptor): fp.efficiency for fp in fret_pairs}
    e_br = fret_map.get(("BFP", "RFP"), 0.0)
    e_bc = fret_map.get(("BFP", "CFP"), 0.0)
    e_gy = fret_map.get(("GFP", "YFP"), 0.0)

    ranked = sorted(
        [(molar[t], t) for t in _TAG_ORDER if molar[t] >= 0.12],
        key=lambda kv: (-kv[0], kv[1]),
    )
    dominant = tuple(t for _, t in ranked[:3])
    formula = _build_chemical_formula(molar)
    sh_ratio = _finite_nonneg(shielded_sink_ratio, label="shielded_sink_ratio")

    # Security-first fold priority: check sinks BEFORE low-signal scaffold cutoff!
    has_sink_presence = (raw_sink_count > 0 and r >= 0.12) or (raw_sink_count > 0 and m_sum > 0.0 and r >= 0.5)
    if (has_sink_presence or r >= 0.12) and (e_br < 0.25 or sh_ratio < 1.0):
        fold = "TOXIN_UNCAGED"
        conf = min(0.99, 0.68 + 0.31 * min(1.0, r * 3.0))
    elif (raw_sink_count > 0 or r >= 0.10) and r >= 0.10 and e_br >= 0.5 and sh_ratio >= 1.0:
        fold = "CHAPERONE_GUARD"
        conf = min(0.99, 0.65 + 0.30 * e_br)
    elif total_signal < 0.5 or m_sum <= 0.0:
        fold = "SCAFFOLD_FIBROUS"
        conf = 0.90
    elif b >= 0.18 and c >= 0.15 and e_bc >= 0.35:
        fold = "TRANSMEMBRANE_GATE"
        conf = min(0.99, 0.65 + 0.30 * (b + c))
    elif o >= 0.32 and (y + r) < 0.15:
        fold = "CRYSTAL_KERNEL"
        conf = min(0.99, 0.60 + 0.35 * o)
    elif c >= 0.25 and g >= 0.20:
        fold = "SIGNAL_TRANSDUCER"
        conf = min(0.99, 0.60 + 0.30 * (c + g))
    elif g >= 0.25 and (y >= 0.10 or o >= 0.10 or e_gy >= 0.5):
        fold = "ALLOSTERIC_ENZYME"
        conf = min(0.99, 0.60 + 0.30 * (g + y + o))
    else:
        fold = "SCAFFOLD_FIBROUS"
        conf = 0.65

    return ProteinFoldReport(
        fold_class=fold,
        chemical_formula=formula,
        molar_composition=MappingProxyType({t: round(molar[t], 4) for t in _TAG_ORDER}),
        dominant_tags=dominant,
        fret_pairs=tuple(fret_pairs),
        shielded_sink_ratio=round(sh_ratio, 4),
        confidence=round(conf, 4),
    )


def tag_source_fluorophores(
    source: str,
    path: str = "snippet.py",
    *,
    laser: str | float | Sequence[float] = "all",
    forster_radius: float = 12.0,
) -> TaggedCodeProfile:
    """Tag wild source code with 6 fluorescent protein markers, shoot with ``laser``, unmix
    full-spectrum detector spillover via NNLS, measure directional FRET, and ID intrinsic fold."""
    if not isinstance(source, str):
        raise ValueError("source must be str")
    if not isinstance(path, str) or not path:
        raise ValueError("path must be non-empty str")
    r0 = _finite_float(forster_radius, label="forster_radius")
    if r0 <= 0.0:
        raise ValueError("forster_radius must be > 0")

    positions = _extract_epitope_line_positions(source, path)
    counts = {t: len(positions[t]) for t in _TAG_ORDER}
    spill = build_spillover_matrix(DETECTOR_CHANNELS_NM)

    # Observed fluorescence under the caller's chosen laser band(s)
    wls, excited, det_spec = excite_fluorophores(counts, laser=laser)
    unmixed = nnls_unmix(spill, det_spec, tags=_TAG_ORDER)

    # Intrinsic full-spectrum unmixing so selective single-color lasers NEVER hide an uncaged toxin!
    if wls == LASER_PRESETS_NM["all"]:
        intrinsic_unmix = unmixed
        intrinsic_total = math.fsum(excited.values())
    else:
        _, full_exc, full_det = excite_fluorophores(counts, laser="all")
        intrinsic_unmix = nnls_unmix(spill, full_det, tags=_TAG_ORDER)
        intrinsic_total = math.fsum(full_exc.values())

    fret_pairs: list[FretPair] = []
    for donor, acc in _FRET_DONOR_ACCEPTOR_PAIRS:
        is_dir = donor == "BFP" and acc == "RFP"
        d_min = _min_sorted_distance(positions[donor], positions[acc], directional=is_dir)
        if d_min is None:
            continue
        eff = compute_fret_efficiency(d_min, forster_radius=r0)
        cls = "BONDED" if eff >= 0.5 else ("PROXIMAL" if eff >= 0.1 else "UNCOUPLED")
        fret_pairs.append(
            FretPair(
                donor=donor,
                acceptor=acc,
                min_line_distance=d_min,
                forster_radius=r0,
                efficiency=round(eff, 6),
                coupling_class=cls,
            )
        )

    shield_ratio = _compute_shielded_sink_ratio(positions["BFP"], positions["RFP"], r0)
    total_fl = math.fsum(excited.values())
    fold = identify_protein_fold(
        intrinsic_unmix.molar_fractions,
        fret_pairs,
        shielded_sink_ratio=shield_ratio,
        total_signal=intrinsic_total,
        raw_sink_count=counts["RFP"],
    )

    return TaggedCodeProfile(
        path=path,
        raw_epitope_counts=MappingProxyType(counts),
        laser_wavelengths_nm=wls,
        excited_intensities=MappingProxyType(excited),
        detector_spectrum=det_spec,
        unmixed=unmixed,
        protein_fold=fold,
        total_fluorescence=round(total_fl, 4),
    )


# ---------------------------------------------------------------------------
# End-to-End CLI Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_fluor(
    paths: Sequence[str | Path],
    *,
    laser: str | float | Sequence[float] = "all",
    forster_radius: float = 12.0,
    top_k: int = 12,
) -> dict[str, Any]:
    """Run atomic FD-pinned fluorescence protein tagging & full-spectrum NNLS cytometry."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    wls = _resolve_laser_wavelengths(laser)
    r0 = _finite_float(forster_radius, label="forster_radius")
    if r0 <= 0.0:
        raise ValueError("forster_radius must be > 0")

    from prism._safe_io import safe_collect_source_files
    from prism.skeleton import SUPPORTED_SKELETON_FILENAMES, SUPPORTED_SKELETON_SUFFIXES

    sources, unreadable_paths = safe_collect_source_files(
        paths,
        skip_dirs=_FLUOR_SKIP_DIRS,
        allowed_suffixes=SUPPORTED_SKELETON_SUFFIXES,
        allowed_filenames=SUPPORTED_SKELETON_FILENAMES,
    )

    profiles: list[TaggedCodeProfile] = []
    fold_histogram: dict[str, int] = {}
    uncaged_toxins: list[str] = []
    agg_counts = {t: 0 for t in _TAG_ORDER}

    for rel in sorted(sources.keys()):
        prof = tag_source_fluorophores(sources[rel], rel, laser=wls, forster_radius=r0)
        profiles.append(prof)
        fc = prof.protein_fold.fold_class
        fold_histogram[fc] = fold_histogram.get(fc, 0) + 1
        if fc == "TOXIN_UNCAGED":
            uncaged_toxins.append(rel)
        for t in _TAG_ORDER:
            agg_counts[t] += prof.raw_epitope_counts[t]

    _, _corpus_exc, corpus_det = excite_fluorophores(agg_counts, laser=wls)
    corpus_unmix = nnls_unmix(build_spillover_matrix(DETECTOR_CHANNELS_NM), corpus_det, tags=_TAG_ORDER)
    corpus_formula = _build_chemical_formula(corpus_unmix.molar_fractions)

    profiles.sort(key=lambda p: (-p.total_fluorescence, p.path))

    return {
        "ok": len(unreadable_paths) == 0,
        "files_analyzed": len(profiles),
        "unreadable_paths": unreadable_paths,
        "laser_wavelengths_nm": list(wls),
        "forster_radius": r0,
        "corpus_chemical_formula": corpus_formula,
        "corpus_unmixed": corpus_unmix.to_dict(),
        "fold_histogram": dict(sorted(fold_histogram.items())),
        "uncaged_toxins": uncaged_toxins,
        "profiles": [p.to_dict() for p in profiles[:top_k]],
    }


def _safe_disp(path: str) -> str:
    return path.replace("\r", "\\r").replace("\n", "\\n")


def format_fluor_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Fluorescence Tagging & Protein Fold Cytometry report."""
    wls_s = ",".join(f"{int(w)}nm" for w in report.get("laser_wavelengths_nm", ()))
    cu = report["corpus_unmixed"]
    molar_s = " ".join(
        f"{t}={cu['molar_fractions'][t]*100:.0f}%"
        for t in _TAG_ORDER
        if cu["molar_fractions"].get(t, 0.0) >= 0.03
    )
    folds_s = ", ".join(f"{k}:{v}" for k, v in report.get("fold_histogram", {}).items()) or "none"
    r2_s = f"{cu['r_squared']:.4f}" if report.get("files_analyzed", 0) > 0 else "n/a"
    lines = [
        f"# PRISM FLUORESCENCE PROTEIN TAGGING & CYTOMETRY | files={report['files_analyzed']} | laser=[{wls_s}]",
        f"  Chemical Formula : {report['corpus_chemical_formula']} | NNLS R²={r2_s} | unmixed=[{molar_s or 'dark'}]",
        f"  Protein Folds    : {folds_s}",
    ]
    if report.get("uncaged_toxins"):
        tox_s = ", ".join(_safe_disp(p) for p in report["uncaged_toxins"][:6])
        lines.append(f"  Uncaged Toxins   : {tox_s}")
    if report.get("profiles"):
        lines.append("\n## Brightest Fluorescent Protein Structures")
        for p in report["profiles"][:8]:
            pf = p["protein_fold"]
            fret_s = ",".join(
                f"{fp['donor']}→{fp['acceptor']}:{fp['efficiency']:.2f}"
                for fp in pf.get("fret_pairs", ())
                if fp["efficiency"] >= 0.1
            ) or "none"
            lines.append(
                f"  {_safe_disp(p['path'])} | {pf['fold_class']} ({pf['chemical_formula']}) | glow={p['total_fluorescence']:.1f} | FRET=[{fret_s}]"
            )
    return "\n".join(lines)
