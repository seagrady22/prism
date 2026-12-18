"""Prism Unified Coupled-Field Resonance, Jacobi Eigen-Coherence & Kuramoto Phase-Locking.

Synthesizes Prism's six physical/chemical/mathematical/psychoacoustic analyzers
(``harmonics``, ``thermo``, ``isomers``, ``kinetics``, ``stoich``, ``psycho``) in a single
atomic FD-pinned ``safe_collect_source_files`` read pass into one coupled-field tensor:

  1. **Exact Symmetric Jacobi Eigensolver (`jacobi_symmetric_eigen`)**:
     Computes exact sorted eigenvalues and orthonormal eigenvectors of small real symmetric
     matrices (such as the 6x6 cross-field coherence Gram matrix) in pure stdlib Python,
     yielding the dominant coupled eigenmode, positive-spectrum **Participation Ratio**
     ``PR = (sum lambda_+)^2 / sum(lambda_+^2)``, and spectral dominance.
  2. **Kuramoto Phase-Synchronization Order Parameter (`compute_kuramoto_order`)**:
     Maps per-file or per-oscillator angles ``theta_k`` to the complex centroid
     ``R * exp(i * psi) = (1/N) * sum exp(i * theta_k)``, measuring global phase-locking
     ``R in [0, 1]`` (Physics coupled oscillators / Music ensemble synchronization).
  3. **Constructive Interference Compound Hotspots (`analyze_coupled_resonance`, `analyze_paths_resonance`)**:
     Detects files where independent anomalies across Topology, Thermodynamics, Symmetry,
     Kinetics, Stoichiometry, and Psychoacoustics co-fire constructively — surfacing compound
     failure hotspots missed by any single isolated lens.

Dependency rule: module-level imports ONLY Python stdlib; downward lazy imports of sibling
leaf modules keep the dependency graph strictly acyclic (0 cycles).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "FIELD_AXES",
    "JacobiEigenReport",
    "KuramotoReport",
    "CoupledHotspot",
    "ResonanceReport",
    "jacobi_symmetric_eigen",
    "compute_kuramoto_order",
    "analyze_coupled_resonance",
    "analyze_paths_resonance",
    "format_resonance_report",
]

FIELD_AXES: tuple[str, ...] = (
    "topology",
    "thermo",
    "symmetry",
    "kinetics",
    "stoich",
    "psycho",
)

_MAX_JACOBI_DIM = 32

_RESONANCE_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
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


def _finite_unit(val: Any, *, label: str = "value") -> float:
    fv = _finite_float(val, label=label)
    if fv < 0.0 or fv > 1.0:
        raise ValueError(f"{label} must be in [0, 1], got {fv!r}")
    return fv


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class JacobiEigenReport:
    dimension: int
    eigenvalues: tuple[float, ...]
    eigenvectors: tuple[tuple[float, ...], ...]  # columns corresponding to sorted eigenvalues
    participation_ratio: float
    dominant_fraction: float
    converged: bool
    sweeps: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "eigenvalues": list(self.eigenvalues),
            "eigenvectors": [list(v) for v in self.eigenvectors],
            "participation_ratio": self.participation_ratio,
            "dominant_fraction": self.dominant_fraction,
            "converged": self.converged,
            "sweeps": self.sweeps,
        }


@dataclass(frozen=True)
class KuramotoReport:
    oscillator_count: int
    order_r: float  # R in [0, 1]
    mean_phase_rad: float  # psi in [-pi, pi]
    circular_variance: float  # 1 - R
    regime: str  # "PHASE_LOCKED" | "PARTIAL_SYNC" | "INCOHERENT" | "EMPTY"

    def to_dict(self) -> dict[str, Any]:
        return {
            "oscillator_count": self.oscillator_count,
            "order_r": self.order_r,
            "mean_phase_rad": self.mean_phase_rad,
            "circular_variance": self.circular_variance,
            "regime": self.regime,
        }


@dataclass(frozen=True)
class CoupledHotspot:
    path: str
    resonance_score: float
    active_axes: tuple[str, ...]
    axis_scores: Mapping[str, float]
    interference_gain: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "resonance_score": self.resonance_score,
            "active_axes": list(self.active_axes),
            "axis_scores": dict(self.axis_scores),
            "interference_gain": self.interference_gain,
        }


@dataclass(frozen=True)
class ResonanceReport:
    axes: tuple[str, ...]
    file_count: int
    coherence_matrix: tuple[tuple[float, ...], ...]
    eigen: JacobiEigenReport
    kuramoto: KuramotoReport
    hotspots: tuple[CoupledHotspot, ...]
    coupled_hotspot_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "axes": list(self.axes),
            "file_count": self.file_count,
            "coherence_matrix": [list(row) for row in self.coherence_matrix],
            "eigen": self.eigen.to_dict(),
            "kuramoto": self.kuramoto.to_dict(),
            "coupled_hotspot_count": self.coupled_hotspot_count,
            "hotspots": [h.to_dict() for h in self.hotspots],
        }


# ---------------------------------------------------------------------------
# 1. Exact Symmetric Jacobi Eigenvalue Solver (Pure Stdlib)
# ---------------------------------------------------------------------------


def jacobi_symmetric_eigen(
    matrix: Sequence[Sequence[int | float]],
    *,
    tol: float = 1e-12,
    max_sweeps: int = 80,
) -> JacobiEigenReport:
    """Compute exact sorted eigenvalues and orthonormal eigenvectors of a real symmetric matrix
    via cyclic Jacobi rotations (scale-normalized and overflow-safe up to ``1e308``)."""
    if isinstance(matrix, (str, bytes, bytearray)):
        raise ValueError("matrix must be a 2D numeric sequence, not str/bytes")
    tol_f = _finite_float(tol, label="tol")
    if tol_f <= 0.0:
        raise ValueError("tol must be > 0")
    if isinstance(max_sweeps, bool) or not isinstance(max_sweeps, int) or max_sweeps < 1:
        raise ValueError("max_sweeps must be an integer >= 1")

    n = len(matrix)
    if n == 0:
        return JacobiEigenReport(0, (), (), 0.0, 0.0, True, 0)
    if n > _MAX_JACOBI_DIM:
        raise ValueError(f"matrix dimension {n} exceeds Jacobi cap ({_MAX_JACOBI_DIM})")

    raw_a: list[list[float]] = []
    max_abs = 0.0
    for i, row in enumerate(matrix):
        if isinstance(row, (str, bytes, bytearray)) or len(row) != n:
            raise ValueError(f"matrix row {i} must have length {n}")
        r_vals = [_finite_float(v, label=f"matrix[{i}][{j}]") for j, v in enumerate(row)]
        for v in r_vals:
            if abs(v) > max_abs:
                max_abs = abs(v)
        raw_a.append(r_vals)

    if max_abs == 0.0:
        eye = tuple(tuple(1.0 if i == j else 0.0 for i in range(n)) for j in range(n))
        return JacobiEigenReport(n, tuple(0.0 for _ in range(n)), eye, 0.0, 0.0, True, 0)

    # Verify symmetry relative to matrix scale (no absolute floor of 1.0!) and overflow-safe midpoint
    sym_tol = 1e-8 * max_abs
    for i in range(n):
        for j in range(i + 1, n):
            aij, aji = raw_a[i][j], raw_a[j][i]
            if abs(aij - aji) > sym_tol:
                raise ValueError(f"matrix must be symmetric: A[{i}][{j}]={aij} != A[{j}][{i}]={aji}")
            avg = aij if aij == aji else (0.5 * aij + 0.5 * aji)
            raw_a[i][j] = avg
            raw_a[j][i] = avg

    # Scale matrix by max_abs -> immune to overflow on 1e308 AND underflow on 1e-300!
    a = [[raw_a[i][j] / max_abs for j in range(n)] for i in range(n)]
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]

    def _max_off_diag() -> float:
        mo = 0.0
        for p in range(n - 1):
            for q in range(p + 1, n):
                val = abs(a[p][q])
                if val > mo:
                    mo = val
        return mo

    converged = _max_off_diag() <= tol_f
    sweeps_done = 0
    if not converged:
        for sw in range(1, max_sweeps + 1):
            sweeps_done = sw
            for p in range(n - 1):
                for q in range(p + 1, n):
                    apq = a[p][q]
                    if apq == 0.0:
                        continue
                    app = a[p][p]
                    aqq = a[q][q]
                    diff = aqq - app
                    # Overflow-safe Jacobi rotation angle even when |diff| >> 1e150 * |apq|
                    if abs(diff) > 1e150 * abs(apq):
                        t = apq / diff if diff != 0.0 else 0.0
                    else:
                        tau = diff / (2.0 * apq)
                        t = (
                            (1.0 / (tau + math.hypot(1.0, tau)))
                            if tau >= 0.0
                            else (-1.0 / (-tau + math.hypot(1.0, tau)))
                        )
                    c = 1.0 / math.hypot(1.0, t)
                    s = t * c

                    a[p][p] = app - t * apq
                    a[q][q] = aqq + t * apq
                    a[p][q] = 0.0
                    a[q][p] = 0.0

                    for r in range(n):
                        if r == p or r == q:
                            continue
                        arp = a[r][p]
                        arq = a[r][q]
                        nrp = c * arp - s * arq
                        nrq = s * arp + c * arq
                        a[r][p] = nrp
                        a[p][r] = nrp
                        a[r][q] = nrq
                        a[q][r] = nrq

                    for r in range(n):
                        vrp = v[r][p]
                        vrq = v[r][q]
                        v[r][p] = c * vrp - s * vrq
                        v[r][q] = s * vrp + c * vrq

            # Re-check convergence AFTER sweep completes (fixes max_sweeps=1 on 2x2!)
            if _max_off_diag() <= tol_f:
                converged = True
                break

    # Rescale eigenvalues back to original units and sort descending with canonical eigenvector sign
    pairs: list[tuple[float, tuple[float, ...]]] = []
    for j in range(n):
        lam = a[j][j] * max_abs
        if not math.isfinite(lam):
            raise ValueError("eigenvalue overflows float range")
        col = [v[i][j] for i in range(n)]
        lead_i = max(range(n), key=lambda idx: (abs(col[idx]), -idx))
        if col[lead_i] < 0.0:
            col = [-x for x in col]
        pairs.append((lam, tuple(col)))

    pairs.sort(key=lambda kv: (-kv[0], kv[1]))
    eigs = tuple(lam for lam, _ in pairs)
    vecs = tuple(col for _, col in pairs)

    # Positive-spectrum Participation Ratio PR = (sum lam_+)^2 / sum(lam_+^2)
    pos_eigs = [x for x in eigs if x > 0.0]
    if pos_eigs:
        m_pos = pos_eigs[0]
        scaled_p = [x / m_pos for x in pos_eigs]
        s1 = math.fsum(scaled_p)
        s2 = math.fsum(x * x for x in scaled_p)
        pr = (s1 * s1) / s2 if s2 > 0.0 else 0.0
        dom = 1.0 / s1 if s1 > 0.0 else 0.0
    else:
        pr = 0.0
        dom = 0.0

    return JacobiEigenReport(
        dimension=n,
        eigenvalues=eigs,
        eigenvectors=vecs,
        participation_ratio=round(pr, 6),
        dominant_fraction=round(dom, 6),
        converged=converged,
        sweeps=sweeps_done,
    )


# ---------------------------------------------------------------------------
# 2. Kuramoto Coupled-Oscillator Synchronization Order Parameter
# ---------------------------------------------------------------------------


def compute_kuramoto_order(phases_rad: Iterable[int | float]) -> KuramotoReport:
    """Compute exact Kuramoto synchronization order parameter
    ``R * exp(i * psi) = (1/N) * sum_{k=1}^N exp(i * theta_k)`` in ``[0, 1]``."""
    if isinstance(phases_rad, (str, bytes, bytearray)):
        raise ValueError("phases_rad must be a numeric iterable, not str/bytes")
    angles = [_finite_float(th, label="phase_rad") for th in phases_rad]
    n = len(angles)
    if n == 0:
        return KuramotoReport(0, 0.0, 0.0, 1.0, "EMPTY")

    cx = math.fsum(math.cos(th) for th in angles) / n
    sy = math.fsum(math.sin(th) for th in angles) / n
    r_val = min(1.0, math.hypot(cx, sy))
    r_rounded = round(r_val, 6)
    psi = math.atan2(sy, cx) if r_rounded > 0.0 else 0.0
    c_var = max(0.0, 1.0 - r_val)

    if r_val >= 0.8:
        regime = "PHASE_LOCKED"
    elif r_val >= 0.4:
        regime = "PARTIAL_SYNC"
    else:
        regime = "INCOHERENT"

    return KuramotoReport(
        oscillator_count=n,
        order_r=r_rounded,
        mean_phase_rad=round(psi, 6),
        circular_variance=round(c_var, 6),
        regime=regime,
    )


# ---------------------------------------------------------------------------
# 3. Cross-Domain Coupled-Field Resonance & Constructive Interference
# ---------------------------------------------------------------------------


def analyze_coupled_resonance(
    file_field_scores: Mapping[str, Mapping[str, float]],
    *,
    axes: Iterable[str] = FIELD_AXES,
    active_threshold: float = 0.15,
    top_k: int = 12,
) -> ResonanceReport:
    """Fuse normalized per-file field stress scores ``[0, 1]`` across independent scientific
    axes into a scale-safe symmetric cross-field coherence Gram matrix, exact Jacobi
    eigen-coherence, Kuramoto synchronization, and constructive-interference hotspots."""
    if not isinstance(file_field_scores, Mapping):
        raise ValueError("file_field_scores must be a mapping of path -> {axis: score}")
    if isinstance(axes, (str, bytes, bytearray)):
        raise ValueError("axes must be a non-empty iterable of str")

    # Validate axis elements BEFORE deduplication so unhashable items like [[]] raise ValueError!
    ax_list: list[str] = []
    seen_ax: set[str] = set()
    for a in axes:
        if not isinstance(a, str) or not a:
            raise ValueError(f"axes entries must be non-empty str, got {a!r}")
        if a not in seen_ax:
            seen_ax.add(a)
            ax_list.append(a)
    if not ax_list:
        raise ValueError("axes must be non-empty")
    if len(ax_list) > _MAX_JACOBI_DIM:
        raise ValueError(f"axis count ({len(ax_list)}) exceeds Jacobi cap ({_MAX_JACOBI_DIM})")
    thresh = _finite_unit(active_threshold, label="active_threshold")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")

    # Validate path keys BEFORE sorting so mixed types like {"f": {}, 1: {}} raise ValueError!
    for p in file_field_scores.keys():
        if not isinstance(p, str) or not p:
            raise ValueError(f"path keys must be non-empty str, got {p!r}")

    d = len(ax_list)
    clean_rows: dict[str, list[float]] = {}
    for p in sorted(file_field_scores.keys()):
        score_map = file_field_scores[p]
        if not isinstance(score_map, Mapping):
            raise ValueError(f"scores for {p!r} must be a mapping")
        vec = [_finite_unit(score_map.get(ax, 0.0), label=f"score[{p!r}][{ax!r}]") for ax in ax_list]
        clean_rows[p] = vec

    files = sorted(clean_rows.keys())
    n_files = len(files)

    # Normalize each non-zero column to unit length using max-scaling FIRST -> immune to 1e-200 ZeroDivisionError!
    unit_cols: list[list[float] | None] = []
    for a_i in range(d):
        col = [clean_rows[p][a_i] for p in files]
        mx = max(col) if col else 0.0
        if mx <= 0.0:
            unit_cols.append(None)
        else:
            scaled = [x / mx for x in col]
            norm_s = math.hypot(*scaled)
            unit_cols.append([x / norm_s for x in scaled])

    gram: list[list[float]] = [[0.0] * d for _ in range(d)]
    for i in range(d):
        ui = unit_cols[i]
        if ui is not None:
            gram[i][i] = 1.0
        for j in range(i + 1, d):
            uj = unit_cols[j]
            if ui is not None and uj is not None:
                dot = math.fsum(ui[k] * uj[k] for k in range(n_files))
                cos_ij = min(1.0, max(0.0, dot))
            else:
                cos_ij = 0.0
            gram[i][j] = cos_ij
            gram[j][i] = cos_ij

    eigen = jacobi_symmetric_eigen(gram)

    max_norm = math.sqrt(float(d))
    phases: list[float] = []
    hotspots: list[CoupledHotspot] = []
    coupled_cnt = 0

    for p in files:
        vec = clean_rows[p]
        l2 = math.hypot(*vec)
        if l2 > 0.0:
            phases.append(math.pi * min(1.0, l2 / max_norm))
        # Require strictly positive stress (> 0.0) in addition to >= active_threshold!
        act_idx = [i for i in range(d) if vec[i] > 0.0 and vec[i] >= thresh]
        act_names = tuple(ax_list[i] for i in act_idx)
        k_act = len(act_idx)
        if k_act >= 2:
            coupled_cnt += 1
            pair_vals = [
                gram[act_idx[u]][act_idx[w]]
                for u in range(k_act)
                for w in range(u + 1, k_act)
            ]
            coh = math.fsum(pair_vals) / len(pair_vals) if pair_vals else 0.0
            gain = 1.0 + ((k_act - 1) / max(1, d)) * (0.5 + 0.5 * coh)
        else:
            gain = 1.0
        res_score = l2 * gain
        if res_score > 0.0:
            hotspots.append(
                CoupledHotspot(
                    path=p,
                    resonance_score=round(res_score, 6),
                    active_axes=act_names,
                    axis_scores=MappingProxyType({ax_list[i]: round(vec[i], 4) for i in range(d)}),
                    interference_gain=round(gain, 4),
                )
            )

    kuramoto = compute_kuramoto_order(phases)
    hotspots.sort(key=lambda h: (-h.resonance_score, -len(h.active_axes), h.path))

    return ResonanceReport(
        axes=tuple(ax_list),
        file_count=n_files,
        coherence_matrix=tuple(tuple(round(x, 6) for x in row) for row in gram),
        eigen=eigen,
        kuramoto=kuramoto,
        hotspots=tuple(hotspots[:top_k]),
        coupled_hotspot_count=coupled_cnt,
    )


# ---------------------------------------------------------------------------
# End-to-End Single-Pass Multi-Field Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_resonance(
    paths: Sequence[str | Path],
    *,
    top_k: int = 12,
) -> dict[str, Any]:
    """Run ONE atomic FD-pinned read pass and synthesize all six Prism scientific fields
    (Topology, Thermo, Symmetry, Kinetics, Stoichiometry, Psychoacoustics) into a unified
    Coupled-Field Resonance report."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")

    from prism._safe_io import safe_collect_source_files
    from prism.harmonics import analyze_graph_topology
    from prism.isomers import detect_structural_isomers
    from prism.kinetics import analyze_catalysis_and_bottlenecks
    from prism.psycho import analyze_loudness_dynamics, analyze_psychoacoustic_masking
    from prism.skeleton import (
        SUPPORTED_SKELETON_FILENAMES,
        SUPPORTED_SKELETON_SUFFIXES,
        estimate_tokens,
        extract_call_edges,
        extract_skeleton,
        infer_se_band,
    )
    from prism.stoich import audit_resource_stoichiometry
    from prism.thermo import compute_cross_language_mi, compute_information_profile

    sources, unreadable_paths = safe_collect_source_files(
        paths,
        skip_dirs=_RESONANCE_SKIP_DIRS,
        allowed_suffixes=SUPPORTED_SKELETON_SUFFIXES,
        allowed_filenames=SUPPORTED_SKELETON_FILENAMES,
    )

    files = sorted(sources.keys())
    field_scores: dict[str, dict[str, float]] = {f: {ax: 0.0 for ax in FIELD_AXES} for f in files}
    field_errors: dict[str, str] = {}

    if files:
        all_events = []
        ev_to_file: dict[str, str] = {}
        file_events: dict[str, list[Any]] = {f: [] for f in files}
        for f in files:
            evs = extract_skeleton(sources[f], f)
            file_events[f] = list(evs)
            for ev in evs:
                all_events.append(ev)
                ev_to_file[ev.event_id] = f

        sym_edges = extract_call_edges(all_events, sources, directed=True)
        file_adj: dict[str, set[str]] = {f: set() for f in files}
        for src_ev, dst_evs in sym_edges.items():
            sf = ev_to_file.get(src_ev)
            if not sf:
                continue
            for dst_ev in dst_evs:
                df = ev_to_file.get(dst_ev)
                if df and df != sf:
                    file_adj[sf].add(df)
        file_edges = {f: sorted(nbs) for f, nbs in file_adj.items()}

        # 1. Topology (harmonics)
        try:
            topo = analyze_graph_topology(file_edges)
            art_set = set(topo.articulation_points)
            bridge_cnt: dict[str, int] = {}
            for a, b in topo.bridges:
                bridge_cnt[a] = bridge_cnt.get(a, 0) + 1
                bridge_cnt[b] = bridge_cnt.get(b, 0) + 1
            for f in files:
                s_topo = (0.7 if f in art_set else 0.0) + min(0.3, 0.15 * bridge_cnt.get(f, 0))
                field_scores[f]["topology"] = min(1.0, s_topo)
        except Exception as exc:
            field_errors["topology"] = type(exc).__name__

        # 2. Thermodynamics (thermo)
        try:
            wire_hits: dict[str, float] = {}
            if len(files) >= 2:
                mi_couplings = compute_cross_language_mi(sources, top_k=24)
                for c in mi_couplings:
                    wire_hits[c.file_a] = max(wire_hits.get(c.file_a, 0.0), min(1.0, c.nmi))
                    wire_hits[c.file_b] = max(wire_hits.get(c.file_b, 0.0), min(1.0, c.nmi))
            for f in files:
                ent = compute_information_profile(sources[f])
                s_th = max(wire_hits.get(f, 0.0), min(1.0, max(0.0, (ent.shannon_entropy_bits - 3.5) / 3.0)))
                field_scores[f]["thermo"] = min(1.0, s_th)
        except Exception as exc:
            field_errors["thermo"] = type(exc).__name__

        # 3. Symmetry (isomers)
        try:
            iso = detect_structural_isomers(all_events, sources, top_k=None)
            chiral_cnt: dict[str, int] = {}
            for inv in iso.chiral_inversions:
                chiral_cnt[inv.path] = chiral_cnt.get(inv.path, 0) + 1
            clone_files: set[str] = set()
            for grp in iso.gauge_clone_groups:
                g_files = {ev_to_file.get(mid, mid.rsplit("::", 1)[0]) for mid in grp.members}
                if len(g_files) >= 2:
                    clone_files.update(g_files)
            for f in files:
                s_iso = min(1.0, 0.6 * min(1, chiral_cnt.get(f, 0)) + (0.4 if f in clone_files else 0.0))
                field_scores[f]["symmetry"] = s_iso
        except Exception as exc:
            field_errors["symmetry"] = type(exc).__name__

        # 4. Kinetics (kinetics)
        try:
            kin = analyze_catalysis_and_bottlenecks(file_edges, top_k=max(10, len(files)))
            betw_by_f = {c.node: c.betweenness for c in kin.catalysts}
            sat_by_f = {b.node: b.mm_saturation for b in kin.bottlenecks}
            for f in files:
                s_kin = min(1.0, 0.6 * min(1.0, betw_by_f.get(f, 0.0) * 3.0) + 0.4 * sat_by_f.get(f, 0.0))
                field_scores[f]["kinetics"] = s_kin
        except Exception as exc:
            field_errors["kinetics"] = type(exc).__name__

        # 5. Stoichiometry (stoich)
        try:
            aud = audit_resource_stoichiometry(sources)
            leak_by_f: dict[str, int] = {}
            for fn_id, _sp, delta in aud.positive_leaks:
                fp_key = fn_id.rsplit("::", 1)[0]
                leak_by_f[fp_key] = leak_by_f.get(fp_key, 0) + delta
            for f in files:
                lk = leak_by_f.get(f, 0)
                field_scores[f]["stoich"] = min(1.0, 1.0 - math.exp(-0.5 * lk)) if lk > 0 else 0.0
        except Exception as exc:
            field_errors["stoich"] = type(exc).__name__

        # 6. Psychoacoustics (psycho)
        try:
            band_by_f = {f: infer_se_band(f) for f in files}
            band_tok: dict[str, int] = {}
            for f, b in band_by_f.items():
                band_tok[b] = band_tok.get(b, 0) + estimate_tokens(sources[f])
            mask_rep = analyze_psychoacoustic_masking(band_tok)
            masked_set = set(mask_rep.masked_bands)
            for f in files:
                evs_f = file_events[f]
                toks_f = [max(1, int(getattr(ev, "raw_tokens", 0) or 1)) for ev in evs_f]
                ld = analyze_loudness_dynamics(toks_f)
                crest_norm = min(1.0, max(0.0, (ld.crest_factor_db - 6.0) / 12.0))
                masked_bonus = 0.6 if band_by_f[f] in masked_set else 0.0
                field_scores[f]["psycho"] = min(1.0, max(crest_norm, masked_bonus))
        except Exception as exc:
            field_errors["psycho"] = type(exc).__name__

    res = analyze_coupled_resonance(field_scores, top_k=top_k)
    return {
        "ok": len(unreadable_paths) == 0 and len(field_errors) == 0,
        "files_analyzed": len(files),
        "unreadable_paths": unreadable_paths,
        "field_errors": field_errors,
        "resonance": res.to_dict(),
    }


def format_resonance_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Coupled-Field Resonance & Interference report."""
    res = report["resonance"]
    eig = res["eigen"]
    kur = res["kuramoto"]
    lines = [
        f"# PRISM COUPLED-FIELD RESONANCE | files={report['files_analyzed']} | coupled_hotspots={res['coupled_hotspot_count']}",
        f"  Jacobi Spectrum : dominant_mode={eig['dominant_fraction']:.3f} | participation_ratio={eig['participation_ratio']:.2f}/{eig['dimension']} | sweeps={eig['sweeps']}",
        f"  Kuramoto Sync   : R={kur['order_r']:.3f} | mean_phase={kur['mean_phase_rad']:+.3f} rad | var={kur['circular_variance']:.3f} [{kur['regime']}]",
    ]
    if report.get("field_errors"):
        err_s = ", ".join(f"{k}={v}" for k, v in sorted(report["field_errors"].items()))
        lines.append(f"  Field Errors    : {err_s}")
    if res.get("hotspots"):
        lines.append("\n## Top Constructive-Interference Compound Hotspots")
        for h in res["hotspots"][:8]:
            axes_s = "+".join(h["active_axes"]) if h["active_axes"] else "none"
            lines.append(
                f"  {h['path']} | score={h['resonance_score']:.3f} (gain={h['interference_gain']:.2f}x) | axes=[{axes_s}]"
            )
    return "\n".join(lines)
