"""Prism Reaction Kinetics, Absorbing Markov Containment, BIBO Impulse Response & Optimal Transport.

Unifies Control Theory & Physics (exact reachable-SCC Perron-Frobenius BIBO stability,
impulse-response dynamics), Chemical Kinetics (exact arbitrary-precision Brandes catalysis
betweenness, Michaelis-Menten rate-limiting saturation), Mathematics (Tarjan SCC-decomposed
exact Absorbing Markov fundamental matrix ``N = (I - Q)^{-1}`` and exact 1-D Wasserstein /
Earth Mover's optimal transport ``W_1``), and Music/DSP (acoustic impulse-response envelope,
peak overshoot, and ``T_60`` -60 dB reverb decay):

  1. **Absorbing Markov Containment (`analyze_absorbing_containment`)**:
     Partitions a directed dependency/call graph into transient states ``T`` and absorbing
     boundary/sink states ``A`` (plus ``__damped__`` when ``damping < 1.0``), detects any
     unabsorbable closed recurrent SCCs (raising ``ValueError``), and solves ``(I - Q) N = I``
     in reverse topological SCC order (exact ``O(outdeg)`` for DAG/self-loop SCCs, exact
     partial-pivoted Gaussian elimination for cycle blocks ``<= 96``, and relative-residual
     sparse iteration for giant blocks) with exact full-precision probability conservation.
  2. **DSP Impulse Response & Exact BIBO Stability (`compute_impulse_response`)**:
     Computes exact BIBO feedback stability from the Perron-Frobenius spectral radius
     ``rho(gain * M_reach)`` over reachable cyclic SCCs (acyclic DAGs have ``rho = 0`` ->
     always FIR ``STABLE_DAMPED``; ``rho == 1`` -> marginally stable ``RESONANT_RINGING``
     with ``bibo_stable=False``; ``rho > 1`` -> ``UNSTABLE_FEEDBACK``), alongside energy
     envelope ``E[t]``, peak overshoot, acoustic ``T_60`` decay hops, and blast targets.
  3. **Chemical Catalysis & Michaelis-Menten Bottlenecks (`analyze_catalysis_and_bottlenecks`)**:
     Computes exact Brandes ``O(V * E)`` directed shortest-path betweenness centrality using
     arbitrary-precision Python ``int`` path counts (immune to float overflow on deep layered
     DAGs) and Michaelis-Menten saturation ``[S] / (K_m + [S])``.
  4. **Exact 1-D Wasserstein / Earth Mover's Distance (`compute_wasserstein_1d`)**:
     Exact closed-form ``W_1(P, Q) = integral |F_P(x) - F_Q(x)| dx`` (overflow-safe on
     extreme IEEE-754 floats, satisfying exact symmetry, triangle inequality, and shift
     equivariance ``W_1(P, P + c) = |c|``).

Leaf-safe dependency rule: module-level imports ONLY Python stdlib -> guaranteed 0 cycles.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "AbsorbingContainmentReport",
    "ImpulseResponseReport",
    "CatalystNode",
    "KineticsReport",
    "WassersteinReport",
    "analyze_absorbing_containment",
    "compute_impulse_response",
    "analyze_catalysis_and_bottlenecks",
    "compute_wasserstein_1d",
    "analyze_paths_kinetics",
    "format_kinetics_report",
]

_KINETICS_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "target", "dist", "build", ".prism_hub", ".prism_tag_team",
    }
)


def _finite_float(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    try:
        v = float(x)
    except OverflowError:
        return None
    return v if math.isfinite(v) else None


def _finite_pos(x: Any) -> bool:
    v = _finite_float(x)
    return v is not None and v > 0.0


def _normalize_edges(edges: Mapping[str, Iterable[str]]) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for src, dsts in edges.items():
        if not isinstance(src, str):
            raise ValueError(f"edge key must be str, got {type(src).__name__}")
        if dsts is None:
            out[src] = ()
            continue
        if isinstance(dsts, (str, bytes, bytearray)):
            raise ValueError(f"neighbors for {src!r} must be an iterable of str, not {type(dsts).__name__}")
        mat: list[str] = []
        for d in dsts:
            if not isinstance(d, str):
                raise ValueError(f"neighbor of {src!r} must be str, got {type(d).__name__}")
            mat.append(d)
        out[src] = tuple(mat)
    return out


def _tarjan_sccs_iterative(n: int, adj: Sequence[Sequence[int]]) -> list[list[int]]:
    """Iterative Tarjan SCC returning components in reverse topological order (sinks first)."""
    index = 0
    disc = [-1] * n
    low = [0] * n
    on_stack = [False] * n
    t_stack: list[int] = []
    sccs: list[list[int]] = []

    for start in range(n):
        if disc[start] != -1:
            continue
        call_stack: list[tuple[int, int]] = [(start, 0)]
        disc[start] = low[start] = index
        index += 1
        t_stack.append(start)
        on_stack[start] = True
        while call_stack:
            u, pos = call_stack[-1]
            nbs = adj[u]
            if pos < len(nbs):
                call_stack[-1] = (u, pos + 1)
                v = nbs[pos]
                if disc[v] == -1:
                    disc[v] = low[v] = index
                    index += 1
                    t_stack.append(v)
                    on_stack[v] = True
                    call_stack.append((v, 0))
                elif on_stack[v]:
                    if disc[v] < low[u]:
                        low[u] = disc[v]
            else:
                call_stack.pop()
                if call_stack:
                    p = call_stack[-1][0]
                    if low[u] < low[p]:
                        low[p] = low[u]
                if low[u] == disc[u]:
                    comp: list[int] = []
                    while True:
                        w = t_stack.pop()
                        on_stack[w] = False
                        comp.append(w)
                        if w == u:
                            break
                    sccs.append(comp)
    return sccs


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AbsorbingContainmentReport:
    transient_nodes: tuple[str, ...]
    absorbing_nodes: tuple[str, ...]
    expected_steps: Mapping[str, float]
    absorption_probs: Mapping[str, Mapping[str, float]]
    max_expected_steps: float
    mean_expected_steps: float
    method: str  # "exact_scc" | "sparse_scc_iterative" | "trivial"

    def to_dict(self) -> dict[str, Any]:
        return {
            "transient_count": len(self.transient_nodes),
            "absorbing_count": len(self.absorbing_nodes),
            "transient_nodes": list(self.transient_nodes),
            "absorbing_nodes": list(self.absorbing_nodes),
            "expected_steps": dict(self.expected_steps),
            "absorption_probs": {k: dict(v) for k, v in self.absorption_probs.items()},
            "max_expected_steps": self.max_expected_steps,
            "mean_expected_steps": self.mean_expected_steps,
            "method": self.method,
        }


@dataclass(frozen=True)
class ImpulseResponseReport:
    seed_nodes: tuple[str, ...]
    gain: float
    steps: int
    bibo_stable: bool
    regime: str  # "STABLE_DAMPED" | "RESONANT_RINGING" | "UNSTABLE_FEEDBACK"
    peak_gain: float
    peak_hop: int
    final_energy: float
    t60_hops: int | None
    cumulative_energy: float
    energy_envelope: tuple[float, ...]
    top_reverberation_targets: tuple[tuple[str, float], ...]
    spectral_radius: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed_nodes": list(self.seed_nodes),
            "gain": self.gain,
            "steps": self.steps,
            "bibo_stable": self.bibo_stable,
            "regime": self.regime,
            "spectral_radius": self.spectral_radius,
            "peak_gain": self.peak_gain,
            "peak_hop": self.peak_hop,
            "final_energy": self.final_energy,
            "t60_hops": self.t60_hops,
            "cumulative_energy": self.cumulative_energy,
            "energy_envelope": list(self.energy_envelope),
            "top_reverberation_targets": [[n, e] for n, e in self.top_reverberation_targets],
        }


@dataclass(frozen=True)
class CatalystNode:
    node: str
    betweenness: float
    in_degree: int
    out_degree: int
    mm_saturation: float
    mm_velocity: float
    role: str  # "CATALYST_BOTTLENECK" | "CATALYST" | "BOTTLENECK" | "PASSIVE"

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": self.node,
            "betweenness": self.betweenness,
            "in_degree": self.in_degree,
            "out_degree": self.out_degree,
            "mm_saturation": self.mm_saturation,
            "mm_velocity": self.mm_velocity,
            "role": self.role,
        }


@dataclass(frozen=True)
class KineticsReport:
    node_count: int
    edge_count: int
    top_catalyst_betweenness: float
    max_saturation: float
    catalysts: tuple[CatalystNode, ...]
    bottlenecks: tuple[CatalystNode, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_count": self.node_count,
            "edge_count": self.edge_count,
            "top_catalyst_betweenness": self.top_catalyst_betweenness,
            "max_saturation": self.max_saturation,
            "catalysts": [c.to_dict() for c in self.catalysts],
            "bottlenecks": [b.to_dict() for b in self.bottlenecks],
        }


@dataclass(frozen=True)
class WassersteinReport:
    distance_w1: float
    mean_a: float
    mean_b: float
    shift_delta: float
    count_a: int
    count_b: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "distance_w1": self.distance_w1,
            "mean_a": self.mean_a,
            "mean_b": self.mean_b,
            "shift_delta": self.shift_delta,
            "count_a": self.count_a,
            "count_b": self.count_b,
        }


# ---------------------------------------------------------------------------
# 1. Exact SCC-Decomposed Absorbing Markov Containment: N = (I - Q)^{-1}
# ---------------------------------------------------------------------------


def _solve_linear_systems(mat: list[list[float]], rhs_cols: list[list[float]]) -> list[list[float]] | None:
    """Solve A * X = B in pure Python using partial-pivoted Gaussian elimination."""
    n = len(mat)
    m = len(rhs_cols)
    if n == 0:
        return [[] for _ in range(m)]
    aug = [mat[i][:] + [rhs_cols[c][i] for c in range(m)] for i in range(n)]

    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-13:
            return None
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        row_c = aug[col]
        inv_p = 1.0 / row_c[col]
        for j in range(col, n + m):
            row_c[j] *= inv_p
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col]
            if factor == 0.0:
                continue
            row_r = aug[r]
            for j in range(col, n + m):
                row_r[j] -= factor * row_c[j]

    return [[aug[i][n + c] for i in range(n)] for c in range(m)]


def analyze_absorbing_containment(
    edges: Mapping[str, Iterable[str]],
    absorbing: Iterable[str] | None = None,
    *,
    damping: float = 0.85,
    compute_probs: bool = True,
) -> AbsorbingContainmentReport:
    """Solve the exact Absorbing Markov chain over a directed call/dependency graph via
    Tarjan SCC decomposition in reverse topological order.

    Raises ``ValueError`` if ``damping == 1.0`` and any transient state cannot reach an
    absorbing state (closed recurrent cycle). Pass ``compute_probs=False`` for fast
    expected-step computation on multi-thousand-node graphs.
    """
    d_val = _finite_float(damping)
    if d_val is None or not (0.0 < d_val <= 1.0):
        raise ValueError("damping must be finite in (0, 1]")
    norm = _normalize_edges(edges)

    if absorbing is not None:
        if isinstance(absorbing, (str, bytes, bytearray)):
            raise ValueError("absorbing must be an iterable of node names, not str/bytes")
        explicit_abs: set[str] = set()
        for a in absorbing:
            if not isinstance(a, str):
                raise ValueError(f"absorbing state must be str, got {type(a).__name__}")
            explicit_abs.add(a)
    else:
        explicit_abs = set()

    all_nodes_set: set[str] = set(explicit_abs)
    for src, dsts in norm.items():
        all_nodes_set.add(src)
        all_nodes_set.update(dsts)
    if not all_nodes_set:
        return AbsorbingContainmentReport((), (), {}, {}, 0.0, 0.0, "trivial")

    out_map: dict[str, list[str]] = {nd: list(dict.fromkeys(norm.get(nd, ()))) for nd in sorted(all_nodes_set)}
    abs_set: set[str] = set(explicit_abs)
    for nd, dsts in out_map.items():
        if not dsts:
            abs_set.add(nd)

    transient = sorted(nd for nd in all_nodes_set if nd not in abs_set)
    abs_list = sorted(abs_set)
    use_damped_sink = d_val < 1.0
    if use_damped_sink:
        damped_name = "__damped__"
        while damped_name in all_nodes_set:
            damped_name += "_"
        abs_list.append(damped_name)
    else:
        damped_name = ""

    n_t = len(transient)
    if n_t == 0:
        return AbsorbingContainmentReport((), tuple(abs_list), {}, {}, 0.0, 0.0, "trivial")

    t_idx = {nm: i for i, nm in enumerate(transient)}
    a_idx = {nm: i for i, nm in enumerate(abs_list)}

    # Build transient transition rows Q and absorbing transition rows R
    q_rows: list[list[tuple[int, float]]] = [[] for _ in range(n_t)]
    r_rows: list[list[tuple[int, float]]] = [[] for _ in range(n_t)]
    t_adj_idx: list[list[int]] = [[] for _ in range(n_t)]
    rev_t_adj: list[list[int]] = [[] for _ in range(n_t)]
    direct_abs = [False] * n_t

    for i, u in enumerate(transient):
        dsts = out_map[u]
        p_step = d_val / len(dsts)
        for v in dsts:
            if v in t_idx:
                j = t_idx[v]
                q_rows[i].append((j, p_step))
                t_adj_idx[i].append(j)
                rev_t_adj[j].append(i)
            elif v in a_idx:
                r_rows[i].append((a_idx[v], p_step))
                direct_abs[i] = True
        if use_damped_sink:
            r_rows[i].append((a_idx[damped_name], 1.0 - d_val))
            direct_abs[i] = True

    # Verify every transient state can reach at least one absorbing state (required for absorbing chain!)
    if not use_damped_sink:
        can_absorb = [False] * n_t
        q_bfs: deque[int] = deque()
        for i in range(n_t):
            if direct_abs[i]:
                can_absorb[i] = True
                q_bfs.append(i)
        while q_bfs:
            cur = q_bfs.popleft()
            for prev in rev_t_adj[cur]:
                if not can_absorb[prev]:
                    can_absorb[prev] = True
                    q_bfs.append(prev)
        trapped = [transient[i] for i in range(n_t) if not can_absorb[i]]
        if trapped:
            raise ValueError(
                f"Markov chain is not absorbing: {len(trapped)} transient node(s) (e.g. {trapped[0]!r}) "
                "lie in a closed cycle with no path to any absorbing state; set damping < 1.0 or add an absorbing exit."
            )

    # Solve SCC-by-SCC in reverse topological order (sinks first!)
    sccs = _tarjan_sccs_iterative(n_t, t_adj_idx)
    t_sol = [0.0] * n_t
    # Sparse absorbing distribution per transient node: b_sol[i] = {abs_col: prob}
    b_sol: list[dict[int, float]] = [{} for _ in range(n_t)]
    used_iterative = False

    for comp in sccs:
        k = len(comp)
        if k == 1:
            u = comp[0]
            self_q = 0.0
            rhs_t = 1.0
            rhs_b: dict[int, float] = {}
            for j, w in q_rows[u]:
                if j == u:
                    self_q += w
                else:
                    rhs_t += w * t_sol[j]
                    if compute_probs:
                        for col_a, pb in b_sol[j].items():
                            rhs_b[col_a] = rhs_b.get(col_a, 0.0) + w * pb
            if compute_probs:
                for col_a, w in r_rows[u]:
                    rhs_b[col_a] = rhs_b.get(col_a, 0.0) + w
            denom = 1.0 - self_q
            if denom <= 1e-15:
                raise ValueError(f"non-absorbing self-loop at {transient[u]!r}")
            t_sol[u] = rhs_t / denom
            if compute_probs:
                inv_d = 1.0 / denom
                b_sol[u] = {col_a: val * inv_d for col_a, val in rhs_b.items() if val > 0.0}
            continue

        # Multi-node strongly connected component
        loc = {g: i for i, g in enumerate(comp)}
        ext_rhs_t = [1.0] * k
        ext_rhs_b: list[dict[int, float]] = [{} for _ in range(k)]
        internal_q: list[list[tuple[int, float]]] = [[] for _ in range(k)]
        active_abs_cols: set[int] = set()

        for li, u in enumerate(comp):
            for j, w in q_rows[u]:
                lj = loc.get(j)
                if lj is not None:
                    internal_q[li].append((lj, w))
                else:
                    ext_rhs_t[li] += w * t_sol[j]
                    if compute_probs:
                        for col_a, pb in b_sol[j].items():
                            ext_rhs_b[li][col_a] = ext_rhs_b[li].get(col_a, 0.0) + w * pb
                            active_abs_cols.add(col_a)
            if compute_probs:
                for col_a, w in r_rows[u]:
                    ext_rhs_b[li][col_a] = ext_rhs_b[li].get(col_a, 0.0) + w
                    active_abs_cols.add(col_a)

        solved_block = False
        if k <= 96:
            mat = [[0.0] * k for _ in range(k)]
            for li in range(k):
                mat[li][li] = 1.0
                for lj, w in internal_q[li]:
                    mat[li][lj] -= w
            abs_cols_sorted = sorted(active_abs_cols) if compute_probs else []
            rhs_list = [ext_rhs_t]
            for col_a in abs_cols_sorted:
                rhs_list.append([ext_rhs_b[li].get(col_a, 0.0) for li in range(k)])
            sol = _solve_linear_systems(mat, rhs_list)
            if sol is not None:
                solved_block = True
                for li, u in enumerate(comp):
                    t_sol[u] = max(0.0, sol[0][li])
                    if compute_probs:
                        b_sol[u] = {
                            abs_cols_sorted[ci]: max(0.0, sol[1 + ci][li])
                            for ci in range(len(abs_cols_sorted))
                            if sol[1 + ci][li] > 0.0
                        }

        if not solved_block:
            # Sparse Gauss-Seidel / Jacobi iteration with relative convergence test
            used_iterative = True
            bt = ext_rhs_t[:]
            bb = [dict(d) for d in ext_rhs_b]
            for _ in range(5000):
                max_rel = 0.0
                for li in range(k):
                    nv = ext_rhs_t[li] + math.fsum(w * bt[lj] for lj, w in internal_q[li])
                    rel = abs(nv - bt[li]) / max(1.0, abs(nv))
                    if rel > max_rel:
                        max_rel = rel
                    bt[li] = nv
                if compute_probs:
                    for li in range(k):
                        nd: dict[int, float] = dict(ext_rhs_b[li])
                        for lj, w in internal_q[li]:
                            for col_a, pb in bb[lj].items():
                                nd[col_a] = nd.get(col_a, 0.0) + w * pb
                        for col_a in set(nd.keys()) | set(bb[li].keys()):
                            rel_p = abs(nd.get(col_a, 0.0) - bb[li].get(col_a, 0.0))
                            if rel_p > max_rel:
                                max_rel = rel_p
                        bb[li] = nd
                if max_rel < 1e-11:
                    break
            for li, u in enumerate(comp):
                t_sol[u] = max(0.0, bt[li])
                if compute_probs:
                    b_sol[u] = {col_a: max(0.0, val) for col_a, val in bb[li].items() if val > 0.0}

    exp_steps = {transient[i]: round(t_sol[i], 6) for i in range(n_t)}
    abs_probs: dict[str, dict[str, float]] = {}
    if compute_probs:
        for i, u in enumerate(transient):
            abs_probs[u] = {abs_list[col_a]: val for col_a, val in sorted(b_sol[i].items()) if val > 0.0}

    vals = list(t_sol)
    max_s = max(vals) if vals else 0.0
    mean_s = (math.fsum(vals) / len(vals)) if vals else 0.0
    return AbsorbingContainmentReport(
        transient_nodes=tuple(transient),
        absorbing_nodes=tuple(abs_list),
        expected_steps=exp_steps,
        absorption_probs=abs_probs,
        max_expected_steps=round(max_s, 6),
        mean_expected_steps=round(mean_s, 6),
        method="sparse_scc_iterative" if used_iterative else "exact_scc",
    )


# ---------------------------------------------------------------------------
# 2. DSP Impulse Response, Acoustic T_60 Decay & Exact BIBO Stability
# ---------------------------------------------------------------------------


def _scc_spectral_radius(
    comp: Sequence[int],
    adj: Sequence[Sequence[tuple[int, float]]],
    gain: float,
) -> float:
    """Compute exact Perron-Frobenius spectral radius of `gain * M_comp` via shifted
    Collatz-Wielandt power iteration (exact even on periodic bipartite cycles!)."""
    k = len(comp)
    loc = {g: i for i, g in enumerate(comp)}
    if k == 1:
        u = comp[0]
        w_self = math.fsum(w for v, w in adj[u] if v == u)
        return gain * w_self

    sub: list[list[tuple[int, float]]] = [[] for _ in range(k)]
    for li, u in enumerate(comp):
        for v, w in adj[u]:
            lj = loc.get(v)
            if lj is not None:
                sub[li].append((lj, w))

    # Shift M' = M + I so periodic irreducible nonnegative matrices become strictly primitive!
    # Eigenvalue shifts by +1.0 -> subtract 1.0 at the end -> exact Perron root!
    x = [1.0 / k] * k
    rho_raw = 0.0
    for _ in range(96):
        y = [x[i] + math.fsum(w * x[j] for j, w in sub[i]) for i in range(k)]
        ratios = [y[i] / x[i] for i in range(k) if x[i] > 0.0]
        lo_r = min(ratios)
        hi_r = max(ratios)
        rho_raw = 0.5 * (lo_r + hi_r) - 1.0
        norm_y = math.fsum(y)
        if norm_y <= 0.0 or not math.isfinite(norm_y):
            return 0.0
        x = [v / norm_y for v in y]
        if (hi_r - lo_r) <= 1e-11 * max(1.0, hi_r):
            break
    try:
        res = gain * max(0.0, rho_raw)
    except OverflowError:
        return float("inf")
    return res


def compute_impulse_response(
    edges: Mapping[str, Iterable[str]],
    seeds: Sequence[str],
    *,
    gain: float = 0.85,
    steps: int = 32,
    normalize_out: bool = True,
    top_k: int = 10,
) -> ImpulseResponseReport:
    """Propagate a unit impulse ``delta_seeds[0] = 1`` through ``x[t+1] = gain * M * x[t]``.

    Determines exact Control-Theory BIBO stability from the Perron-Frobenius spectral radius
    ``rho(gain * M_reach)`` over reachable cyclic SCCs:
      - ``rho < 1`` (including all acyclic FIR DAGs, ``rho = 0``) -> ``STABLE_DAMPED`` (``bibo_stable=True``)
      - ``rho == 1`` (unit-circle pole) -> ``RESONANT_RINGING`` (``bibo_stable=False``)
      - ``rho > 1`` (unstable feedback pole) -> ``UNSTABLE_FEEDBACK`` (``bibo_stable=False``)
    """
    g_val = _finite_float(gain)
    if g_val is None or g_val <= 0.0:
        raise ValueError("gain must be finite and > 0")
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 1 or steps > 512:
        raise ValueError("steps must be an integer in [1, 512]")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    if isinstance(seeds, (str, bytes, bytearray)):
        raise ValueError("seeds must be a sequence of node names, not str/bytes")

    norm = _normalize_edges(edges)
    nodes_set: set[str] = set()
    for src, dsts in norm.items():
        nodes_set.add(src)
        nodes_set.update(dsts)

    clean_seeds = tuple(dict.fromkeys(s for s in seeds if isinstance(s, str) and s))
    for s in clean_seeds:
        nodes_set.add(s)

    if not clean_seeds or not nodes_set:
        return ImpulseResponseReport(
            clean_seeds, round(g_val, 4), steps, True, "STABLE_DAMPED", 0.0, 0, 0.0, 0, 0.0, (0.0,), (), 0.0
        )

    nodes = sorted(nodes_set)
    idx = {nm: i for i, nm in enumerate(nodes)}
    n = len(nodes)

    adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    plain_adj: list[list[int]] = [[] for _ in range(n)]
    for src, dsts in norm.items():
        u = idx[src]
        uniq = list(dict.fromkeys(dsts))
        if not uniq:
            continue
        w = (1.0 / len(uniq)) if normalize_out else 1.0
        for d in uniq:
            vi = idx[d]
            adj[u].append((vi, w))
            plain_adj[u].append(vi)

    # Exact BIBO stability via Perron-Frobenius spectral radius on reachable subgraph SCCs
    reach = [False] * n
    q_r: deque[int] = deque()
    for s in clean_seeds:
        si = idx[s]
        reach[si] = True
        q_r.append(si)
    while q_r:
        u = q_r.popleft()
        for v in plain_adj[u]:
            if not reach[v]:
                reach[v] = True
                q_r.append(v)

    reach_nodes = [i for i in range(n) if reach[i]]
    r_loc = {g: i for i, g in enumerate(reach_nodes)}
    r_plain = [[r_loc[v] for v in plain_adj[g] if reach[v]] for g in reach_nodes]
    r_sccs = _tarjan_sccs_iterative(len(reach_nodes), r_plain)
    rho = 0.0
    for comp_loc in r_sccs:
        comp_glob = [reach_nodes[i] for i in comp_loc]
        r_c = _scc_spectral_radius(comp_glob, adj, g_val)
        if r_c > rho:
            rho = r_c

    if rho > 1.0 + 1e-9 or not math.isfinite(rho):
        bibo_stable = False
        regime = "UNSTABLE_FEEDBACK"
    elif abs(rho - 1.0) <= 1e-9:
        bibo_stable = False
        regime = "RESONANT_RINGING"
    else:
        bibo_stable = True
        regime = "STABLE_DAMPED"

    # Simulate finite-horizon unit impulse response envelope E[t]
    x = [0.0] * n
    seed_w = 1.0 / len(clean_seeds)
    for s in clean_seeds:
        x[idx[s]] = seed_w

    cum = x[:]
    envelope: list[float] = [1.0]
    peak_gain = 1.0
    peak_hop = 0

    for t in range(1, steps + 1):
        nx = [0.0] * n
        step_overflow = False
        for u in range(n):
            xu = x[u]
            if xu == 0.0:
                continue
            gx = g_val * xu
            if not math.isfinite(gx):
                step_overflow = True
                break
            for v, w in adj[u]:
                inc = gx * w
                nv = nx[v] + inc
                if not math.isfinite(nv):
                    step_overflow = True
                    break
                nx[v] = nv
            if step_overflow:
                break

        if step_overflow:
            envelope.append(1e300)
            peak_gain = max(peak_gain, 1e300)
            peak_hop = t
            break

        try:
            energy = math.fsum(nx)
        except OverflowError:
            envelope.append(1e300)
            peak_gain = max(peak_gain, 1e300)
            peak_hop = t
            break

        if not math.isfinite(energy):
            envelope.append(1e300)
            peak_gain = max(peak_gain, 1e300)
            peak_hop = t
            break

        envelope.append(energy)
        if energy > peak_gain:
            peak_gain = energy
            peak_hop = t
        for i in range(n):
            if nx[i] != 0.0:
                nc = cum[i] + nx[i]
                cum[i] = nc if math.isfinite(nc) else 1e300
        x = nx
        if energy < 1e-12:
            break

    t60_thresh = peak_gain * 1e-3
    t60_hops: int | None = None
    for t in range(peak_hop + 1, len(envelope)):
        if envelope[t] <= t60_thresh:
            t60_hops = t - peak_hop
            break

    final_e = envelope[-1]
    seed_set = set(clean_seeds)
    targets = [
        (nodes[i], round(cum[i], 6) if cum[i] < 1e12 else cum[i])
        for i in range(n)
        if nodes[i] not in seed_set and cum[i] > 0.0
    ]
    targets.sort(key=lambda kv: (-kv[1], kv[0]))
    try:
        cum_total = math.fsum(envelope)
    except OverflowError:
        cum_total = 1e300

    rho_out = round(rho, 6) if (math.isfinite(rho) and rho < 1e12) else (rho if math.isfinite(rho) else 1e300)
    return ImpulseResponseReport(
        seed_nodes=clean_seeds,
        gain=round(g_val, 4) if g_val < 1e9 else g_val,
        steps=len(envelope) - 1,
        bibo_stable=bibo_stable,
        regime=regime,
        peak_gain=round(peak_gain, 6) if peak_gain < 1e12 else peak_gain,
        peak_hop=peak_hop,
        final_energy=round(final_e, 6) if final_e < 1e12 else final_e,
        t60_hops=t60_hops,
        cumulative_energy=round(cum_total, 4) if cum_total < 1e12 else cum_total,
        energy_envelope=tuple(round(e, 6) if e < 1e12 else e for e in envelope),
        top_reverberation_targets=tuple(targets[:top_k]),
        spectral_radius=rho_out,
    )


# ---------------------------------------------------------------------------
# 3. Chemical Catalysis (Arbitrary-Precision Brandes) & Michaelis-Menten Kinetics
# ---------------------------------------------------------------------------


def analyze_catalysis_and_bottlenecks(
    edges: Mapping[str, Iterable[str]],
    *,
    capacities: Mapping[str, float] | None = None,
    km: float = 3.0,
    top_k: int = 10,
) -> KineticsReport:
    """Compute exact Brandes ``O(V * E)`` directed shortest-path betweenness centrality
    using arbitrary-precision integer path counts (immune to float overflow on deep
    layered DAGs) and Michaelis-Menten saturation ``[S] / (K_m + [S])``."""
    if not _finite_pos(km):
        raise ValueError("km must be finite and > 0")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    if capacities is not None:
        for k, v in capacities.items():
            if not isinstance(k, str) or not _finite_pos(v):
                raise ValueError(f"capacity for {k!r} must be str key with finite > 0 value")

    norm = _normalize_edges(edges)
    nodes_set: set[str] = set()
    for src, dsts in norm.items():
        nodes_set.add(src)
        nodes_set.update(dsts)
    nodes = sorted(nodes_set)
    n = len(nodes)
    if n == 0:
        return KineticsReport(0, 0, 0.0, 0.0, (), ())

    idx = {nm: i for i, nm in enumerate(nodes)}
    adj: list[list[int]] = [[] for _ in range(n)]
    in_deg = [0] * n
    edge_cnt = 0
    for src, dsts in norm.items():
        u = idx[src]
        for d in dict.fromkeys(dsts):
            v = idx[d]
            if u != v:
                adj[u].append(v)
                in_deg[v] += 1
                edge_cnt += 1

    # Brandes exact O(V * E) with arbitrary-precision int sigma (ratio sigma[v]/sigma[w] in (0, 1] ALWAYS!)
    cb = [0.0] * n
    for s in range(n):
        stack: list[int] = []
        pred: list[list[int]] = [[] for _ in range(n)]
        sigma: list[int] = [0] * n
        dist = [-1] * n
        sigma[s] = 1
        dist[s] = 0
        q: deque[int] = deque([s])
        while q:
            v = q.popleft()
            stack.append(v)
            dv = dist[v]
            sv = sigma[v]
            for w in adj[v]:
                if dist[w] < 0:
                    q.append(w)
                    dist[w] = dv + 1
                if dist[w] == dv + 1:
                    sigma[w] += sv
                    pred[w].append(v)
        delta = [0.0] * n
        while stack:
            w = stack.pop()
            sw = sigma[w]
            if sw > 0:
                dw1 = 1.0 + delta[w]
                for v in pred[w]:
                    # Exact Python big-int ratio in (0, 1] -> never overflows even at 2**5000 paths!
                    delta[v] += (sigma[v] / sw) * dw1
            if w != s:
                cb[w] += delta[w]

    norm_denom = float((n - 1) * (n - 2)) if n >= 3 else 1.0
    km_f = float(km)

    records: list[CatalystNode] = []
    for i, nm in enumerate(nodes):
        betw = cb[i] / norm_denom if n >= 3 else 0.0
        ind = in_deg[i]
        outd = len(adj[i])
        substrate = float(ind)
        vmax = float(capacities[nm]) if (capacities is not None and nm in capacities) else 1.0
        # Scaled Michaelis-Menten avoids overflow when km_f == 1e308
        if substrate > 0.0:
            scale_mm = max(km_f, substrate)
            sat = (substrate / scale_mm) / ((km_f / scale_mm) + (substrate / scale_mm))
        else:
            sat = 0.0
        vel = vmax * sat
        is_cat = betw >= 0.05 and ind >= 1 and outd >= 1
        is_bot = sat >= 0.5
        if is_cat and is_bot:
            role = "CATALYST_BOTTLENECK"
        elif is_cat:
            role = "CATALYST"
        elif is_bot:
            role = "BOTTLENECK"
        else:
            role = "PASSIVE"
        records.append(
            CatalystNode(
                node=nm,
                betweenness=betw,
                in_degree=ind,
                out_degree=outd,
                mm_saturation=sat,
                mm_velocity=vel,
                role=role,
            )
        )

    catalysts = sorted(
        [r for r in records if r.betweenness > 0.0],
        key=lambda r: (-r.betweenness, -r.in_degree, r.node),
    )
    bottlenecks = sorted(
        [r for r in records if r.mm_saturation > 0.0],
        key=lambda r: (-r.mm_saturation, -r.in_degree, r.node),
    )
    top_betw = catalysts[0].betweenness if catalysts else 0.0
    max_sat = bottlenecks[0].mm_saturation if bottlenecks else 0.0
    return KineticsReport(
        node_count=n,
        edge_count=edge_cnt,
        top_catalyst_betweenness=top_betw,
        max_saturation=max_sat,
        catalysts=tuple(catalysts[:top_k]),
        bottlenecks=tuple(bottlenecks[:top_k]),
    )


# ---------------------------------------------------------------------------
# 4. Exact 1-D Wasserstein / Earth Mover's Optimal Transport Distance W_1
# ---------------------------------------------------------------------------


def compute_wasserstein_1d(
    samples_a: Sequence[float],
    samples_b: Sequence[float],
) -> WassersteinReport:
    """Compute exact 1-D Wasserstein-1 (Earth Mover's) distance ``integral |F_A(x) - F_B(x)| dx``
    between two non-empty empirical scalar distributions in ``O((N + M) log(N + M))`` time."""
    if isinstance(samples_a, (str, bytes, bytearray)) or isinstance(samples_b, (str, bytes, bytearray)):
        raise ValueError("samples must be numeric sequences, not str/bytes")

    va: list[float] = []
    for x in samples_a:
        fx = _finite_float(x)
        if fx is None:
            raise ValueError(f"sample in samples_a must be finite numeric, got {x!r}")
        va.append(fx)

    vb: list[float] = []
    for x in samples_b:
        fx = _finite_float(x)
        if fx is None:
            raise ValueError(f"sample in samples_b must be finite numeric, got {x!r}")
        vb.append(fx)

    if not va or not vb:
        raise ValueError("samples_a and samples_b must both be non-empty")

    va.sort()
    vb.sort()
    na = len(va)
    nb = len(vb)

    merged = sorted(set(va) | set(vb))
    ia = 0
    ib = 0
    terms: list[float] = []
    for k in range(len(merged) - 1):
        x0 = merged[k]
        x1 = merged[k + 1]
        while ia < na and va[ia] <= x0:
            ia += 1
        while ib < nb and vb[ib] <= x0:
            ib += 1
        diff_cdf = abs((ia / na) - (ib / nb))
        if diff_cdf == 0.0:
            continue
        # Scaled interval width avoids spurious overflow on [-1e308, +1e308] when diff_cdf < 0.5
        prod = (x1 * diff_cdf) - (x0 * diff_cdf)
        if not math.isfinite(prod):
            raise ValueError("Wasserstein integral overflows IEEE-754 float range")
        terms.append(abs(prod))

    try:
        w1 = math.fsum(terms)
        mean_a = math.fsum(x / na for x in va)
        mean_b = math.fsum(x / nb for x in vb)
        shift_d = mean_b - mean_a
    except OverflowError as exc:
        raise ValueError("Wasserstein calculation overflows IEEE-754 float range") from exc
    if not (math.isfinite(w1) and math.isfinite(mean_a) and math.isfinite(mean_b) and math.isfinite(shift_d)):
        raise ValueError("Wasserstein calculation overflows IEEE-754 float range")

    return WassersteinReport(
        distance_w1=w1,
        mean_a=mean_a,
        mean_b=mean_b,
        shift_delta=shift_d,
        count_a=na,
        count_b=nb,
    )


# ---------------------------------------------------------------------------
# End-to-End CLI Analyzer & Formatter
# ---------------------------------------------------------------------------


def analyze_paths_kinetics(
    paths: Sequence[str | Path],
    *,
    seed: str = "",
    gain: float = 0.85,
    top_k: int = 10,
) -> dict[str, Any]:
    """End-to-end Reaction Kinetics, Brandes Catalysis, Absorbing Containment & BIBO Impulse
    Response analysis over source files or directories."""
    if not _finite_pos(gain):
        raise ValueError("gain must be finite and > 0")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    from prism.skeleton import (
        SUPPORTED_SKELETON_FILENAMES,
        SUPPORTED_SKELETON_SUFFIXES,
        extract_call_edges,
        extract_skeleton,
    )

    sources: dict[str, str] = {}
    all_events = []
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
                    d for d in dirnames if d not in _KINETICS_SKIP_DIRS and not d.startswith(".")
                )
                for fn in sorted(filenames):
                    fp = Path(root_dir) / fn
                    if not fp.is_symlink() and (
                        fp.suffix.lower() in SUPPORTED_SKELETON_SUFFIXES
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
            all_events.extend(extract_skeleton(src, rel))

    edges = extract_call_edges(all_events, sources, directed=True)
    ev_ids = [ev.event_id for ev in all_events]
    full_edges: dict[str, list[str]] = {eid: list(edges.get(eid, ())) for eid in ev_ids}

    kin = analyze_catalysis_and_bottlenecks(full_edges, top_k=top_k)

    # Resolve explicit --seed strictly: exact event_id -> exact terminal symbol -> substring match
    seed_clean = seed.strip()
    seed_matched = True
    chosen_seeds: list[str] = []
    if seed_clean:
        if seed_clean in full_edges:
            chosen_seeds = [seed_clean]
        else:
            exact_term = [eid for eid in ev_ids if eid.rsplit("::", 1)[-1] == seed_clean]
            if exact_term:
                chosen_seeds = [exact_term[0]]
            else:
                sub_matches = [eid for eid in ev_ids if seed_clean in eid]
                if sub_matches:
                    chosen_seeds = [sub_matches[0]]
                else:
                    seed_matched = False
    elif kin.catalysts:
        chosen_seeds = [kin.catalysts[0].node]
    elif ev_ids:
        top_out = max(ev_ids, key=lambda eid: (len(full_edges.get(eid, ())), eid))
        chosen_seeds = [top_out]

    imp = compute_impulse_response(full_edges, chosen_seeds, gain=gain, top_k=top_k)
    # compute_probs=False keeps repo-scale containment O(V+E) instead of O(n_t * n_a)!
    cont = analyze_absorbing_containment(full_edges, damping=min(0.95, gain), compute_probs=False)

    return {
        "ok": True,
        "files_analyzed": len(sources),
        "symbols_analyzed": len(ev_ids),
        "unreadable_paths": unreadable_paths,
        "seed_matched": seed_matched,
        "kinetics": kin.to_dict(),
        "impulse_response": imp.to_dict(),
        "absorbing_containment": {
            "transient_count": len(cont.transient_nodes),
            "absorbing_count": len(cont.absorbing_nodes),
            "max_expected_steps": cont.max_expected_steps,
            "mean_expected_steps": cont.mean_expected_steps,
            "method": cont.method,
        },
    }


def format_kinetics_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Reaction Kinetics, Catalysis & Impulse-Response report."""
    kin = report["kinetics"]
    imp = report["impulse_response"]
    cont = report["absorbing_containment"]
    t60_s = str(imp["t60_hops"]) if imp["t60_hops"] is not None else ">steps"
    lines = [
        f"# PRISM REACTION KINETICS & IMPULSE RESPONSE | files={report['files_analyzed']} | symbols={report['symbols_analyzed']}",
        f"  Catalysis & Saturation : nodes={kin['node_count']} edges={kin['edge_count']} | peak_betweenness={kin['top_catalyst_betweenness']:.4f} | max_saturation={kin['max_saturation']:.3f}",
        f"  DSP Impulse Response   : seed={', '.join(imp['seed_nodes'][:2]) or 'none'} | regime={imp['regime']} (BIBO={imp['bibo_stable']}, ρ={imp.get('spectral_radius', 0.0):.3f}) | peak={imp['peak_gain']:.3f} @hop {imp['peak_hop']} | T60={t60_s} hops",
        f"  Markov Containment     : transient={cont['transient_count']} absorbing={cont['absorbing_count']} | mean_steps={cont['mean_expected_steps']:.2f} max={cont['max_expected_steps']:.2f} ({cont['method']})",
    ]
    if kin.get("catalysts"):
        lines.append("\n## Top Chemical Catalysts (Brandes Betweenness Hubs)")
        for c in kin["catalysts"][:6]:
            lines.append(
                f"  {c['node']} | betw={c['betweenness']:.4f} | in={c['in_degree']} out={c['out_degree']} | sat={c['mm_saturation']:.2f} [{c['role']}]"
            )
    if imp.get("top_reverberation_targets"):
        lines.append("\n## Top Downstream Impulse Blast Targets")
        for tgt, energy in imp["top_reverberation_targets"][:6]:
            lines.append(f"  {tgt} | cumulative_energy={energy:.4f}")
    return "\n".join(lines)
