"""Prism Harmonic Topology & Acoustic Waveguide Engine (Zero-Dependency Stdlib Core).

Unifies Algebraic Topology (Mathematics) and Waveguide/Group-Delay Acoustics (Music/DSP)
over software call & dependency graphs:

  1. **Exact Algebraic Topology (`analyze_graph_topology`)**:
     Computes Betti numbers (``betti_0`` connected components, ``betti_1 = E - V + betti_0``
     cycle-space rank), Euler characteristic ``chi = V - E``, exact iterative Tarjan
     bridges (single-wire cut-edges) & articulation points (cut-vertices), and a canonical
     fundamental cycle basis.
  2. **Cheeger Spectral Conductance (`compute_cheeger_cut`)**:
     Uses exact dense Jacobi eigendecomposition (``n <= 64``) and full-reorthogonalized
     Sparse Lanczos (``n > 64``) via ``prism.eidophone.solve_laplacian_modes`` on the
     normalized Graph Laplacian ``L_sym = I - D^{-1/2} A D^{-1/2}`` to compute algebraic
     connectivity ``lambda_2`` and sweep the Fiedler vector for the minimum-conductance
     cut ``h(S)``, checking Cheeger's inequality ``lambda_2 / 2 <= h(S) <= sqrt(2 * lambda_2)``.
  3. **Acoustic Waveguide Impedance & Just-Intonation Consonance (`analyze_waveguide_impedance`)**:
     Treats every edge ``u -> v`` as a transmission-line seam between impedances ``Z_u`` and ``Z_v``:
     reflection coefficient ``Gamma = (Z_v - Z_u) / (Z_v + Z_u)``, power transmission
     ``T = 1 - Gamma^2``, ``VSWR = (1 + |Gamma|) / (1 - |Gamma|)``, and octave-folded Just
     Intonation interval matching (cents deviation & dissonance flags).
  4. **Causal Group Delay & Phase-Aligned Ordering (`measure_group_delay`, `order_for_min_group_delay`)**:
     Measures backward-edge inversion rate and token/index dispersion across an ordered
     context stream, and produces a deterministic minimum-group-delay topological order at
     zero extra tokens.

Leaf-safe dependency rule: module-level imports ONLY Python stdlib + ``prism.eidophone``
(which has zero ``prism`` imports) + ``prism.skeleton_types`` -> guaranteed zero import cycles.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from fractions import Fraction
import heapq
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from prism.eidophone import _SKIP_DIRS, solve_laplacian_modes

__all__ = [
    "JUST_INTERVALS",
    "TopologyReport",
    "CheegerCutReport",
    "WaveguideSeam",
    "WaveguideReport",
    "GroupDelayReport",
    "analyze_graph_topology",
    "compute_cheeger_cut",
    "analyze_waveguide_impedance",
    "measure_group_delay",
    "order_for_min_group_delay",
    "analyze_paths_topology",
    "format_topology_report",
]

# 5-limit Just Intonation intervals inside one octave [1.0, 2.0] with consonance rank (higher = more consonant)
JUST_INTERVALS: tuple[tuple[str, float, float], ...] = (
    ("unison (1:1)", 1.0, 1.00),
    ("minor-2nd (16:15)", 16.0 / 15.0, 0.25),
    ("whole-tone (9:8)", 9.0 / 8.0, 0.55),
    ("minor-3rd (6:5)", 6.0 / 5.0, 0.78),
    ("major-3rd (5:4)", 5.0 / 4.0, 0.85),
    ("fourth (4:3)", 4.0 / 3.0, 0.90),
    ("tritone (45:32)", 45.0 / 32.0, 0.15),
    ("fifth (3:2)", 3.0 / 2.0, 0.95),
    ("minor-6th (8:5)", 8.0 / 5.0, 0.75),
    ("major-6th (5:3)", 5.0 / 3.0, 0.82),
    ("minor-7th (9:5)", 9.0 / 5.0, 0.45),
    ("major-7th (15:8)", 15.0 / 8.0, 0.25),
    ("octave (2:1)", 2.0, 0.98),
)


def _finite_pos(x: Any) -> bool:
    if isinstance(x, bool) or not isinstance(x, (int, float, Fraction)):
        return False
    try:
        v = float(x)
    except (OverflowError, ValueError):
        return False
    return math.isfinite(v) and v > 0.0


@dataclass(frozen=True)
class TopologyReport:
    vertices: int
    edges: int
    euler_characteristic: int
    betti_0: int
    betti_1: int
    components: tuple[tuple[str, ...], ...]
    articulation_points: tuple[str, ...]
    bridges: tuple[tuple[str, str], ...]
    fundamental_cycles: tuple[tuple[str, ...], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "vertices": self.vertices,
            "edges": self.edges,
            "euler_characteristic": self.euler_characteristic,
            "betti_0": self.betti_0,
            "betti_1": self.betti_1,
            "components": [list(c) for c in self.components],
            "articulation_points": list(self.articulation_points),
            "bridges": [list(b) for b in self.bridges],
            "fundamental_cycles": [list(c) for c in self.fundamental_cycles],
        }


@dataclass(frozen=True)
class CheegerCutReport:
    lambda_2: float
    conductance: float
    cheeger_lower: float
    cheeger_upper: float
    cheeger_holds: bool
    side_a: tuple[str, ...]
    side_b: tuple[str, ...]
    cut_edges: tuple[tuple[str, str], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "lambda_2": self.lambda_2,
            "conductance": self.conductance,
            "cheeger_lower": self.cheeger_lower,
            "cheeger_upper": self.cheeger_upper,
            "cheeger_holds": self.cheeger_holds,
            "side_a": list(self.side_a),
            "side_b": list(self.side_b),
            "cut_edges": [list(e) for e in self.cut_edges],
        }


@dataclass(frozen=True)
class WaveguideSeam:
    src: str
    dst: str
    z_src: float
    z_dst: float
    reflection_gamma: float
    transmission: float
    vswr: float
    consonance_interval: str
    cents_error: float
    is_dissonant: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "src": self.src,
            "dst": self.dst,
            "z_src": self.z_src,
            "z_dst": self.z_dst,
            "reflection_gamma": self.reflection_gamma,
            "transmission": self.transmission,
            "vswr": self.vswr,
            "consonance_interval": self.consonance_interval,
            "cents_error": self.cents_error,
            "is_dissonant": self.is_dissonant,
        }


@dataclass(frozen=True)
class WaveguideReport:
    seam_count: int
    mean_transmission: float
    max_abs_gamma: float
    mean_vswr: float
    consonance_score: float
    reflections: tuple[WaveguideSeam, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "seam_count": self.seam_count,
            "mean_transmission": self.mean_transmission,
            "max_abs_gamma": self.max_abs_gamma,
            "mean_vswr": self.mean_vswr,
            "consonance_score": self.consonance_score,
            "reflections": [s.to_dict() for s in self.reflections],
        }


@dataclass(frozen=True)
class GroupDelayReport:
    edge_count: int
    forward_edges: int
    backward_edges: int
    inversion_rate: float
    mean_index_span: float
    mean_token_span: float
    dispersion_score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "edge_count": self.edge_count,
            "forward_edges": self.forward_edges,
            "backward_edges": self.backward_edges,
            "inversion_rate": self.inversion_rate,
            "mean_index_span": self.mean_index_span,
            "mean_token_span": self.mean_token_span,
            "dispersion_score": self.dispersion_score,
        }


def _normalize_edge_map(edges: Mapping[str, Iterable[str]]) -> dict[str, tuple[str, ...]]:
    """Materialize an adjacency mapping once (iterator-safe) and reject bare str/bytes values."""
    out: dict[str, tuple[str, ...]] = {}
    for src, dsts in edges.items():
        if not isinstance(src, str):
            raise ValueError(f"edge map key must be str, got {type(src).__name__}")
        if dsts is None:
            out[src] = ()
            continue
        if isinstance(dsts, (str, bytes, bytearray)):
            raise ValueError(f"edge map neighbors for {src!r} must be an iterable of node names, not {type(dsts).__name__}")
        mat: list[str] = []
        for d in dsts:
            if not isinstance(d, str):
                raise ValueError(f"neighbor of {src!r} must be str, got {type(d).__name__}")
            mat.append(d)
        out[src] = tuple(mat)
    return out


def _build_undirected(
    edges: Mapping[str, Iterable[str]],
) -> tuple[list[str], dict[str, int], list[list[int]], set[tuple[int, int]], set[int]]:
    norm = _normalize_edge_map(edges)
    nodes_set: set[str] = set()
    for src, dsts in norm.items():
        nodes_set.add(src)
        nodes_set.update(dsts)
    nodes = sorted(nodes_set)
    idx = {nm: i for i, nm in enumerate(nodes)}
    n = len(nodes)
    undir_edges: set[tuple[int, int]] = set()
    self_loops: set[int] = set()
    for src, dsts in norm.items():
        u = idx[src]
        for d in dsts:
            v = idx[d]
            if u == v:
                self_loops.add(u)
            else:
                a, b = (u, v) if u < v else (v, u)
                undir_edges.add((a, b))
    adj: list[list[int]] = [[] for _ in range(n)]
    for a, b in sorted(undir_edges):
        adj[a].append(b)
        adj[b].append(a)
    return nodes, idx, adj, undir_edges, self_loops


def analyze_graph_topology(
    edges: Mapping[str, Iterable[str]],
    *,
    max_cycles: int = 32,
) -> TopologyReport:
    """Exact algebraic topology via iterative Tarjan DFS: Betti b0/b1, Euler chi, bridges,
    articulation points, and canonical spanning-forest fundamental cycles."""
    if isinstance(max_cycles, bool) or not isinstance(max_cycles, int) or max_cycles < 0:
        raise ValueError("max_cycles must be an integer >= 0")

    nodes, _, adj, undir_edges, self_loops = _build_undirected(edges)
    n = len(nodes)
    e_total = len(undir_edges) + len(self_loops)
    if n == 0:
        return TopologyReport(0, 0, 0, 0, 0, (), (), (), ())

    # Iterative Tarjan DFS for components, bridges, articulation points, and spanning-forest chords
    disc = [-1] * n
    low = [0] * n
    parent = [-1] * n
    depth = [0] * n
    children_count = [0] * n
    timer = 0
    art_set: set[int] = set()
    bridge_set: set[tuple[int, int]] = set()
    components_idx: list[list[int]] = []
    chords: list[tuple[int, int]] = []
    seen_chords: set[tuple[int, int]] = set()

    for root in range(n):
        if disc[root] != -1:
            continue
        comp: list[int] = []
        disc[root] = low[root] = timer
        timer += 1
        comp.append(root)
        # Stack frame: (node, neighbor_cursor)
        stack: list[tuple[int, int]] = [(root, 0)]
        while stack:
            u, pos = stack[-1]
            nbs = adj[u]
            if pos < len(nbs):
                stack[-1] = (u, pos + 1)
                v = nbs[pos]
                if disc[v] == -1:
                    parent[v] = u
                    depth[v] = depth[u] + 1
                    children_count[u] += 1
                    disc[v] = low[v] = timer
                    timer += 1
                    comp.append(v)
                    stack.append((v, 0))
                elif v != parent[u]:
                    if disc[v] < low[u]:
                        low[u] = disc[v]
                    if disc[v] < disc[u]:
                        pair = (u, v) if u < v else (v, u)
                        if pair not in seen_chords:
                            seen_chords.add(pair)
                            chords.append((u, v))
            else:
                stack.pop()
                p = parent[u]
                if p != -1:
                    if low[u] < low[p]:
                        low[p] = low[u]
                    if low[u] > disc[p]:
                        a, b = (p, u) if p < u else (u, p)
                        bridge_set.add((a, b))
                    if parent[p] != -1 and low[u] >= disc[p]:
                        art_set.add(p)
                else:
                    if children_count[u] >= 2:
                        art_set.add(u)
        comp.sort()
        components_idx.append(comp)

    components_idx.sort(key=lambda c: (-len(c), nodes[c[0]]))
    b0 = len(components_idx)
    b1 = e_total - n + b0
    chi = n - e_total

    # Reconstruct fundamental cycle basis (self-loops + spanning-tree chord paths);
    # collect up to a generous cap before sorting so shortest canonical rings always win.
    cycles: list[tuple[str, ...]] = []
    if max_cycles > 0:
        collect_cap = max(max_cycles * 8, 512)
        for sl in sorted(self_loops):
            if len(cycles) >= collect_cap:
                break
            cycles.append((nodes[sl], nodes[sl]))

        for u, v in chords:
            if len(cycles) >= collect_cap:
                break
            # Walk up spanning tree from u and v to LCA
            path_u: list[int] = [u]
            path_v: list[int] = [v]
            cu, cv = u, v
            while depth[cu] > depth[cv]:
                cu = parent[cu]
                path_u.append(cu)
            while depth[cv] > depth[cu]:
                cv = parent[cv]
                path_v.append(cv)
            while cu != cv:
                cu = parent[cu]
                cv = parent[cv]
                path_u.append(cu)
                path_v.append(cv)
            # Cycle vertices without duplicating LCA: path_u + reversed(path_v[:-1])
            ring = path_u + list(reversed(path_v[:-1]))
            if len(ring) >= 3:
                # Canonical rotation starting at lexicographically smallest node
                ring_names = [nodes[i] for i in ring]
                min_pos = min(range(len(ring_names)), key=lambda i: ring_names[i])
                rot = ring_names[min_pos:] + ring_names[:min_pos]
                rev = [rot[0]] + list(reversed(rot[1:]))
                canon = tuple(rot if rot <= rev else rev)
                cycles.append(canon)

        cycles.sort(key=lambda c: (len(c), c))
    return TopologyReport(
        vertices=n,
        edges=e_total,
        euler_characteristic=chi,
        betti_0=b0,
        betti_1=b1,
        components=tuple(tuple(nodes[i] for i in c) for c in components_idx),
        articulation_points=tuple(sorted(nodes[i] for i in art_set)),
        bridges=tuple(sorted((nodes[a], nodes[b]) for a, b in bridge_set)),
        fundamental_cycles=tuple(cycles[:max_cycles]),
    )


def compute_cheeger_cut(
    edges: Mapping[str, Iterable[str]],
    *,
    max_nodes: int = 96,
) -> CheegerCutReport:
    """Compute Fiedler algebraic connectivity ``lambda_2`` and minimum Fiedler sweep conductance
    ``h(S)`` on the largest connected component (exact dense Jacobi for ``n <= 64``,
    full-reorthogonalized Sparse Lanczos for ``n > 64``)."""
    if isinstance(max_nodes, bool) or not isinstance(max_nodes, int) or max_nodes < 2:
        raise ValueError("max_nodes must be an integer >= 2")

    nodes, _, adj, _, _ = _build_undirected(edges)
    n = len(nodes)
    if n < 2:
        return CheegerCutReport(0.0, 0.0, 0.0, 0.0, True, tuple(nodes), (), ())

    # Extract largest connected component
    vis = [False] * n
    best_comp: list[int] = []
    for i in range(n):
        if vis[i] or not adj[i]:
            continue
        comp: list[int] = []
        q = deque([i])
        vis[i] = True
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nb in adj[cur]:
                if not vis[nb]:
                    vis[nb] = True
                    q.append(nb)
        if len(comp) > len(best_comp):
            best_comp = comp

    if len(best_comp) < 2:
        return CheegerCutReport(0.0, 0.0, 0.0, 0.0, True, tuple(nodes), (), ())

    # Cap to max_nodes via deterministic connected frontier growth (highest-degree seed first)
    # so the induced subgraph is ALWAYS connected with size == max_nodes.
    if len(best_comp) > max_nodes:
        comp_set = set(best_comp)
        seed = min(best_comp, key=lambda i: (-len(adj[i]), nodes[i]))
        selected: list[int] = []
        in_sel: set[int] = set()
        in_front: set[int] = {seed}
        frontier: list[tuple[int, str, int]] = [(-len(adj[seed]), nodes[seed], seed)]
        while frontier and len(selected) < max_nodes:
            _, _, cur = heapq.heappop(frontier)
            if cur in in_sel:
                continue
            in_sel.add(cur)
            selected.append(cur)
            for nb in adj[cur]:
                if nb in comp_set and nb not in in_sel and nb not in in_front:
                    in_front.add(nb)
                    heapq.heappush(frontier, (-len(adj[nb]), nodes[nb], nb))
        best_comp = selected

    m = len(best_comp)
    if m < 2:
        return CheegerCutReport(0.0, 0.0, 0.0, 0.0, True, tuple(nodes[i] for i in best_comp), (), ())

    best_comp.sort()
    loc = {g: i for i, g in enumerate(best_comp)}
    sub_adj: list[list[int]] = [[] for _ in range(m)]
    for g in best_comp:
        u = loc[g]
        for nb in adj[g]:
            v = loc.get(nb)
            if v is not None and v != u:
                sub_adj[u].append(v)

    deg = [float(len(sub_adj[i])) for i in range(m)]
    total_vol = sum(deg)
    if total_vol <= 0.0:
        return CheegerCutReport(0.0, 0.0, 0.0, 0.0, True, tuple(nodes[i] for i in best_comp), (), ())

    weighted_adj: list[list[tuple[int, float]]] = [
        [(v, 1.0) for v in row] for row in sub_adj
    ]
    l_steps = min(m - 1, max(128, min(m - 1, 256))) if m > 64 else None
    evals, psis, _ = solve_laplacian_modes(weighted_adj, num_modes=1, lanczos_steps=l_steps)
    if not evals or not psis:
        return CheegerCutReport(0.0, 0.0, 0.0, 0.0, True, tuple(nodes[i] for i in best_comp), (), ())
    lam2 = max(0.0, min(2.0, float(evals[0])))
    fiedler = psis[0]

    # Sweep all m - 1 prefix cuts along sorted Fiedler vector for minimum conductance h(S)
    order = sorted(range(m), key=lambda i: (fiedler[i], nodes[best_comp[i]]))
    in_a = [False] * m
    vol_a = 0.0
    cut_cnt = 0
    best_h = float("inf")
    best_split = 1

    for k in range(m - 1):
        u = order[k]
        in_a[u] = True
        vol_a += deg[u]
        for v in sub_adj[u]:
            if in_a[v]:
                cut_cnt -= 1
            else:
                cut_cnt += 1
        vol_b = total_vol - vol_a
        denom = min(vol_a, vol_b)
        if denom > 0.0:
            h = cut_cnt / denom
            if h < best_h:
                best_h = h
                best_split = k + 1

    side_a_idx = set(order[:best_split])
    side_a = tuple(sorted(nodes[best_comp[i]] for i in side_a_idx))
    side_b = tuple(sorted(nodes[best_comp[i]] for i in range(m) if i not in side_a_idx))
    cut_edges: list[tuple[str, str]] = []
    for u in side_a_idx:
        for v in sub_adj[u]:
            if v not in side_a_idx:
                a_nm, b_nm = nodes[best_comp[u]], nodes[best_comp[v]]
                cut_edges.append((a_nm, b_nm) if a_nm < b_nm else (b_nm, a_nm))
    cut_edges.sort()

    lower = lam2 / 2.0
    upper = math.sqrt(2.0 * lam2)
    holds = (lower - 1e-6) <= best_h <= (upper + 1e-6)
    return CheegerCutReport(
        lambda_2=round(lam2, 6),
        conductance=round(best_h, 6),
        cheeger_lower=round(lower, 6),
        cheeger_upper=round(upper, 6),
        cheeger_holds=holds,
        side_a=side_a,
        side_b=side_b,
        cut_edges=tuple(cut_edges),
    )


def _match_just_interval_log2(log2_ratio: float) -> tuple[str, float, float]:
    """Fold non-negative log2(ratio) onto the octave circle and match nearest 5-limit Just Intonation interval.

    Continuous across octave boundaries (e.g. log2 = 0.99 and log2 = 1.01 both match octave 2:1 at 12.0c).
    """
    abs_l2 = abs(log2_ratio)
    if abs_l2 < 1e-12:
        return JUST_INTERVALS[0][0], 0.0, JUST_INTERVALS[0][2]
    frac = abs_l2 - math.floor(abs_l2)
    r = 2.0 ** frac  # strictly in [1.0, 2.0)
    use_octave_pole = abs_l2 >= 0.5
    best_name = JUST_INTERVALS[-1][0] if use_octave_pole else JUST_INTERVALS[0][0]
    best_cents = float("inf")
    best_cons = JUST_INTERVALS[-1][2] if use_octave_pole else JUST_INTERVALS[0][2]
    for name, ref, cons in JUST_INTERVALS:
        # Collapse unison/octave pole smoothly based on whether ratio spans >= half an octave
        if use_octave_pole and ref == 1.0:
            continue
        if (not use_octave_pole) and ref == 2.0:
            continue
        raw_c = abs(1200.0 * math.log2(r / ref))
        cents = min(raw_c, 1200.0 - raw_c)
        if cents < best_cents:
            best_cents = cents
            best_name = name
            best_cons = cons
    return best_name, round(best_cents, 2), best_cons


def _match_just_interval(ratio: float) -> tuple[str, float, float]:
    """Fold ratio > 0 into [1.0, 2.0] and match nearest 5-limit Just Intonation interval."""
    if not _finite_pos(ratio):
        raise ValueError("ratio must be finite and > 0")
    return _match_just_interval_log2(math.log2(float(ratio)))


def analyze_waveguide_impedance(
    edges: Mapping[str, Iterable[str]],
    impedances: Mapping[str, float],
    *,
    top_k: int = 12,
) -> WaveguideReport:
    """Evaluate acoustic waveguide reflection Gamma, transmission T=1-Gamma^2, VSWR, and
    Just-Intonation consonance across every directed edge seam."""
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("top_k must be an integer >= 1")
    for k, val in impedances.items():
        if not _finite_pos(val):
            raise ValueError(f"impedance for {k!r} must be finite and > 0")

    norm_edges = _normalize_edge_map(edges)
    seams: list[WaveguideSeam] = []
    seen_pairs: set[tuple[str, str]] = set()
    cons_scores: list[float] = []

    for src, dsts in norm_edges.items():
        z1 = float(impedances.get(src, 1.0))
        for dst in dsts:
            if src == dst or (src, dst) in seen_pairs:
                continue
            seen_pairs.add((src, dst))
            z2 = float(impedances.get(dst, 1.0))
            # Scale by max(z1, z2) to eliminate overflow (z1+z2 -> inf) and cancellation in T = 1 - Gamma^2
            scale = max(z1, z2)
            a = z1 / scale
            b = z2 / scale
            denom_ab = a + b
            gamma = (b - a) / denom_ab
            abs_g = abs(gamma)
            trans = max(0.0, min(1.0, (4.0 * a * b) / (denom_ab * denom_ab)))
            lo_ab = min(a, b)
            vswr = (1.0 / lo_ab) if lo_ab > 1e-6 else 1e6
            log2_ratio = abs(math.log2(z1) - math.log2(z2))
            iv_name, cents_err, iv_cons = _match_just_interval_log2(log2_ratio)
            # Effective consonance blends power transmission T with Just-Intonation purity
            pitch_factor = max(0.0, 1.0 - cents_err / 100.0)
            seam_cons = 0.6 * trans + 0.4 * (iv_cons * pitch_factor)
            cons_scores.append(seam_cons)
            is_diss = abs_g >= 0.6 or ("tritone" in iv_name) or (abs_g >= 0.35 and cents_err > 35.0)
            seams.append(
                WaveguideSeam(
                    src=src,
                    dst=dst,
                    z_src=round(z1, 3) if z1 >= 1e-2 else z1,
                    z_dst=round(z2, 3) if z2 >= 1e-2 else z2,
                    reflection_gamma=round(gamma, 4),
                    transmission=round(trans, 4),
                    vswr=round(min(vswr, 1e6), 3),
                    consonance_interval=iv_name,
                    cents_error=cents_err,
                    is_dissonant=is_diss,
                )
            )

    if not seams:
        return WaveguideReport(0, 1.0, 0.0, 1.0, 1.0, ())

    seams.sort(key=lambda s: (-abs(s.reflection_gamma), s.src, s.dst))
    mean_t = sum(s.transmission for s in seams) / len(seams)
    max_g = max(abs(s.reflection_gamma) for s in seams)
    mean_vswr = sum(s.vswr for s in seams) / len(seams)
    mean_cons = sum(cons_scores) / len(cons_scores)
    return WaveguideReport(
        seam_count=len(seams),
        mean_transmission=round(mean_t, 4),
        max_abs_gamma=round(max_g, 4),
        mean_vswr=round(mean_vswr, 3),
        consonance_score=round(mean_cons, 4),
        reflections=tuple(seams[:top_k]),
    )


def measure_group_delay(
    ordered_ids: Sequence[str],
    call_edges: Mapping[str, Iterable[str]],
    *,
    token_weights: Mapping[str, int] | None = None,
) -> GroupDelayReport:
    """Measure causal group-delay dispersion of an ordered sequence of symbols.

    A forward edge ``u -> v`` (caller ``u`` placed before callee ``v``) has positive causal
    alignment; a backward edge (``pos[v] < pos[u]``) is a phase inversion. ``dispersion_score``
    in ``[0, 1]`` blends inversion rate with normalized caller-to-callee distance.
    """
    norm_edges = _normalize_edge_map(call_edges)
    m_len = len(ordered_ids)
    pos: dict[str, int] = {}
    for i, eid in enumerate(ordered_ids):
        if eid not in pos:
            pos[eid] = i
    if len(pos) < 2:
        return GroupDelayReport(0, 0, 0, 0.0, 0.0, 0.0, 0.0)

    # Prefix token offsets across the full stream (immune to duplicate IDs & huge arbitrary-precision ints)
    prefix_tok = [0] * (m_len + 1)
    if token_weights is not None:
        for i, eid in enumerate(ordered_ids):
            raw_w = token_weights.get(eid, 1)
            if isinstance(raw_w, bool):
                w = 1
            elif isinstance(raw_w, int):
                w = min(max(0, raw_w), 10**15)
            elif isinstance(raw_w, float) and math.isfinite(raw_w):
                w = min(max(0, int(raw_w)), 10**15)
            else:
                w = 1
            prefix_tok[i + 1] = prefix_tok[i] + w

    fwd = 0
    bwd = 0
    idx_spans: list[int] = []
    tok_spans: list[int] = []
    seen: set[tuple[str, str]] = set()
    for src, dsts in norm_edges.items():
        ps = pos.get(src)
        if ps is None:
            continue
        for dst in dsts:
            pd = pos.get(dst)
            if pd is None or pd == ps or (src, dst) in seen:
                continue
            seen.add((src, dst))
            if ps < pd:
                fwd += 1
            else:
                bwd += 1
            lo, hi = (ps, pd) if ps < pd else (pd, ps)
            idx_spans.append(hi - lo)
            if token_weights is not None:
                tok_spans.append(prefix_tok[hi] - prefix_tok[lo])

    edge_cnt = fwd + bwd
    if edge_cnt == 0:
        return GroupDelayReport(0, 0, 0, 0.0, 0.0, 0.0, 0.0)

    inv_rate = bwd / edge_cnt
    mean_idx = sum(idx_spans) / edge_cnt
    mean_tok = (sum(tok_spans) / edge_cnt) if tok_spans else mean_idx
    norm_span = min(1.0, (mean_idx - 1.0) / max(1.0, float(m_len - 1)))
    dispersion = min(1.0, max(0.0, 0.6 * inv_rate + 0.4 * norm_span))
    return GroupDelayReport(
        edge_count=edge_cnt,
        forward_edges=fwd,
        backward_edges=bwd,
        inversion_rate=round(inv_rate, 4),
        mean_index_span=round(mean_idx, 3),
        mean_token_span=round(mean_tok, 2),
        dispersion_score=round(dispersion, 4),
    )


def order_for_min_group_delay(
    ids: Sequence[str],
    call_edges: Mapping[str, Iterable[str]],
) -> list[str]:
    """Deterministically reorder ``ids`` into causal minimum-group-delay order (callers before
    callees, pulling direct callees immediately adjacent via DFS-priority Kahn sort).

    Always returns an exact permutation of ``ids`` (deduplicating only if duplicates exist?
    Preserves exact occurrences of input ``ids``) and handles cycles without dropping nodes.
    """
    if len(ids) <= 1:
        return list(ids)
    norm_edges = _normalize_edge_map(call_edges)

    # Deduplicate for graph ordering while keeping exact original order index
    orig_pos: dict[str, int] = {}
    unique_ids: list[str] = []
    dups: dict[str, list[str]] = {}
    for eid in ids:
        if eid not in orig_pos:
            orig_pos[eid] = len(unique_ids)
            unique_ids.append(eid)
        else:
            dups.setdefault(eid, []).append(eid)

    id_set = set(unique_ids)
    out_adj: dict[str, list[str]] = {u: [] for u in unique_ids}
    indeg: dict[str, int] = {u: 0 for u in unique_ids}
    for src in unique_ids:
        seen_d: set[str] = set()
        for dst in norm_edges.get(src, ()):
            if dst in id_set and dst != src and dst not in seen_d:
                seen_d.add(dst)
                out_adj[src].append(dst)
                indeg[dst] += 1
        out_adj[src].sort(key=lambda d: orig_pos[d])

    # Check if there are any edges at all; if none, preserve original order untouched
    if not any(out_adj.values()):
        return list(ids)

    # Causal DFS-biased topological schedule with O((V+E) log V) lazy cycle-break heap:
    # preserves original line order among unrelated ready roots while pulling newly unlocked
    # direct callees immediately after their caller!
    placed: set[str] = set()
    result_unique: list[str] = []
    init_ready = [u for u in unique_ids if indeg[u] == 0]
    init_ready.sort(key=lambda u: orig_pos[u])
    ready: deque[str] = deque(init_ready)
    in_ready: set[str] = set(init_ready)

    cycle_heap: list[tuple[int, int, int, str]] = [
        (indeg[u], -len(out_adj[u]), orig_pos[u], u) for u in unique_ids if indeg[u] > 0
    ]
    heapq.heapify(cycle_heap)

    while len(placed) < len(unique_ids):
        if not ready:
            # Break cycle deterministically in amortized O(log V): fewest remaining in-edges,
            # then highest out-degree, then earliest original index
            picked: str | None = None
            while cycle_heap:
                deg_snap, _, _, cand = heapq.heappop(cycle_heap)
                if cand in placed or deg_snap != indeg[cand]:
                    continue
                picked = cand
                break
            if picked is None:
                # Fallback if all remaining had stale entries
                picked = next(u for u in unique_ids if u not in placed)
            ready.append(picked)
            in_ready.add(picked)
        cur = ready.popleft()
        in_ready.discard(cur)
        if cur in placed:
            continue
        placed.add(cur)
        result_unique.append(cur)
        # Newly unlocked callees jump to the FRONT of ready so caller -> callee stays adjacent!
        unlocked: list[str] = []
        for dst in out_adj[cur]:
            if dst in placed:
                continue
            indeg[dst] = max(0, indeg[dst] - 1)
            if indeg[dst] == 0:
                if dst not in in_ready:
                    unlocked.append(dst)
            else:
                heapq.heappush(cycle_heap, (indeg[dst], -len(out_adj[dst]), orig_pos[dst], dst))
        if unlocked:
            unlocked.sort(key=lambda d: orig_pos[d])
            for d in reversed(unlocked):
                ready.appendleft(d)
                in_ready.add(d)

    # Monotone guarantee: never accept a reorder that worsens inversion rate or dispersion
    gd_orig = measure_group_delay(unique_ids, out_adj)
    gd_cand = measure_group_delay(result_unique, out_adj)
    if (gd_cand.inversion_rate, gd_cand.dispersion_score) > (gd_orig.inversion_rate, gd_orig.dispersion_score):
        return list(ids)

    # Re-attach any duplicate entries in place
    final: list[str] = []
    for u in result_unique:
        final.append(u)
        if u in dups:
            final.extend(dups[u])
    return final


def analyze_paths_topology(
    paths: Sequence[str | Path],
    *,
    top_k: int = 10,
) -> dict[str, Any]:
    """End-to-end Harmonic Topology, Cheeger Cut, Waveguide Impedance, and Group-Delay
    analysis over source files or directories."""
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
                    d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")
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
    # Build node impedances from token mass * (1 + total_degree)
    deg_in: dict[str, int] = {}
    deg_out: dict[str, int] = {}
    for src, dsts in edges.items():
        d_list = list(dsts)
        deg_out[src] = len(d_list)
        for d in d_list:
            deg_in[d] = deg_in.get(d, 0) + 1

    ev_ids = [ev.event_id for ev in all_events]
    tok_weights = {ev.event_id: max(1, ev.raw_tokens) for ev in all_events}
    impedances = {
        ev.event_id: float(max(1, ev.raw_tokens) * (1 + deg_in.get(ev.event_id, 0) + deg_out.get(ev.event_id, 0)))
        for ev in all_events
    }

    # Ensure every event node exists in edges map so isolated components count accurately in betti_0
    full_edges: dict[str, list[str]] = {eid: list(edges.get(eid, ())) for eid in ev_ids}
    topo = analyze_graph_topology(full_edges)
    cheeger = compute_cheeger_cut(full_edges)
    wg = analyze_waveguide_impedance(full_edges, impedances, top_k=top_k)
    gd_before = measure_group_delay(ev_ids, full_edges, token_weights=tok_weights)
    ordered = order_for_min_group_delay(ev_ids, full_edges)
    gd_after = measure_group_delay(ordered, full_edges, token_weights=tok_weights)

    return {
        "ok": True,
        "files_analyzed": len(sources),
        "symbols_analyzed": len(ev_ids),
        "unreadable_paths": unreadable_paths,
        "topology": topo.to_dict(),
        "cheeger_cut": cheeger.to_dict(),
        "waveguide": wg.to_dict(),
        "group_delay_before": gd_before.to_dict(),
        "group_delay_after": gd_after.to_dict(),
    }


def format_topology_report(report: Mapping[str, Any]) -> str:
    """Format a compact human-readable Harmonic Topology & Waveguide report."""
    topo = report["topology"]
    ch = report["cheeger_cut"]
    wg = report["waveguide"]
    gdb = report["group_delay_before"]
    gda = report["group_delay_after"]
    lines = [
        f"# PRISM HARMONIC TOPOLOGY & WAVEGUIDE | files={report['files_analyzed']} | symbols={report['symbols_analyzed']}",
        f"  Algebraic Topology : V={topo['vertices']} E={topo['edges']} χ={topo['euler_characteristic']} | β₀={topo['betti_0']} components | β₁={topo['betti_1']} cycle rank",
        f"  Cut-Sets (Tarjan)  : {len(topo['articulation_points'])} articulation point(s) | {len(topo['bridges'])} bridge seam(s) | {len(topo['fundamental_cycles'])} cycle(s) listed",
        f"  Cheeger Spectral   : λ₂={ch['lambda_2']:.4f} | h(S)={ch['conductance']:.4f} | bounds=[{ch['cheeger_lower']:.4f}, {ch['cheeger_upper']:.4f}] holds={ch['cheeger_holds']}",
        f"  Acoustic Waveguide : seams={wg['seam_count']} | mean T={wg['mean_transmission']:.3f} | max|Γ|={wg['max_abs_gamma']:.3f} | consonance={wg['consonance_score']:.3f}",
        f"  Causal Group Delay : before disp={gdb['dispersion_score']:.3f} (inv={gdb['inversion_rate']:.1%}) -> aligned disp={gda['dispersion_score']:.3f} (inv={gda['inversion_rate']:.1%})",
    ]
    if topo["articulation_points"]:
        lines.append("  Top Chokepoints    : " + ", ".join(topo["articulation_points"][:6]))
    if topo["bridges"]:
        lines.append("  Top Bridge Seams   : " + ", ".join(f"{a} <-> {b}" for a, b in topo["bridges"][:5]))
    if wg["reflections"]:
        lines.append("\n## Highest-Reflection Waveguide Seams (Impedance Mismatch)")
        for s in wg["reflections"][:8]:
            flag = " [DISSONANT]" if s["is_dissonant"] else ""
            lines.append(
                f"  {s['src']} -> {s['dst']} | Γ={s['reflection_gamma']:+.3f} T={s['transmission']:.3f} "
                f"VSWR={s['vswr']:.2f} | {s['consonance_interval']} ({s['cents_error']:.1f}¢){flag}"
            )
    return "\n".join(lines)
