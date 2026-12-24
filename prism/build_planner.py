"""Minimal-Build Bulk-Test Planner & Code-Graph Wave Scheduler (zero external deps).

Combines `prism/eidophone.py` (Normalized Graph Laplacian eigenmodes & Global Nodal Spine)
with directed Blast-Cone propagation and Risk-Stratified Dorfman/Hwang Group Testing to
finish `n` tickets in the mathematically minimal number of builds and test executions:

  1. Wave 0 (Nodal / Interface Freeze): tickets touching the Eidophone Global Nodal Spine
     or shared headers/interfaces land FIRST so they never invalidate downstream caches.
  2. Topological Antichain Layering: builds the ticket invalidation DAG (T_i -> T_j iff
     S_i intersects Deps(T_j)) and schedules bottom-up waves where tickets inside a wave
     have disjoint/minimal cross-invalidation.
  3. Risk-Stratified Group-Testing Batches:
       - RED_CANARY (risk >= 0.45 or Nodal Spine): batch size 1 (never poisons a batch)
       - AMBER_BATCH (0.25 <= risk < 0.45): batch size k* ~= round(1 / sqrt(p))
       - GREEN_BATCH (risk < 0.25): batch size up to min(10, 2*k*)
     With binary bisection on batch failure, expected builds drop from `n` to:
       E[builds] = sum_b (1 + (1 - (1 - p)^|b|) * ceil(log2(|b|)))
  4. 3-Tier Test Funnel per Batch:
       - Tier 0: zero-build static checks (< 1s)
       - Tier 1: exact Blast-Cone affected test slice B(S_batch) (typically 10-40x smaller)
       - Tier 2: ONE full suite build at the cumulative wave tip.

100% pure Python standard library. Zero external dependencies.
"""
from __future__ import annotations

from collections import defaultdict, deque
import math
import pathlib
from typing import Any, Mapping, Sequence

from prism.eidophone import CodeGraph, build_code_graph, sweep_eidophone

__all__ = [
    "compute_blast_cone",
    "compute_dependency_cone",
    "plan_minimal_builds",
    "plan_repo_tickets",
]

_HEADER_EXTS: frozenset[str] = frozenset({".h", ".hpp", ".hxx", ".hh", ".inl", ".sql"})


def _build_adj_maps(graph: CodeGraph) -> tuple[dict[int, list[int]], dict[int, list[int]]]:
    """Return `(forward_deps, reverse_dependents)` from `graph.directed_edges`.
    An edge `(u, v)` means `u` imports/depends on `v`."""
    fwd: dict[int, list[int]] = defaultdict(list)
    rev: dict[int, list[int]] = defaultdict(list)
    for u, v, _ in graph.directed_edges:
        fwd[u].append(v)
        rev[v].append(u)
    return fwd, rev


def _bfs(start_indices: Sequence[int], adj: Mapping[int, Sequence[int]]) -> set[int]:
    seen: set[int] = set(start_indices)
    q: deque[int] = deque(start_indices)
    while q:
        u = q.popleft()
        for v in adj.get(u, ()):
            if v not in seen:
                seen.add(v)
                q.append(v)
    return seen


def compute_blast_cone(
    graph: CodeGraph,
    touched_files: Sequence[str],
    *,
    _rev_adj: Mapping[int, Sequence[int]] | None = None,
    _src_to_tests: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Compute exact reverse transitive closure B(S) = Reach_{G^T}(S) and affected test slice."""
    idx_by_name = {fn: i for i, fn in enumerate(graph.nodes)}
    if _rev_adj is None:
        _, _rev_adj = _build_adj_maps(graph)
    if _src_to_tests is None:
        s2t: dict[str, list[str]] = defaultdict(list)
        for tfile, srcs in graph.test_to_src.items():
            for s in srcs:
                s2t[s].append(tfile)
        _src_to_tests = s2t

    known_starts = [idx_by_name[f] for f in touched_files if f in idx_by_name]
    cone_indices = _bfs(known_starts, _rev_adj)
    affected_sources = sorted(graph.nodes[i] for i in cone_indices)

    affected_tests_set: set[str] = set()
    # Direct test edits always run themselves!
    test_set = set(graph.test_nodes)
    for f in touched_files:
        if f in test_set:
            affected_tests_set.add(f)
    for src in affected_sources:
        for tfile in _src_to_tests.get(src, ()):
            affected_tests_set.add(tfile)

    return {
        "touched_count": len(touched_files),
        "affected_sources": affected_sources,
        "affected_sources_count": len(affected_sources),
        "affected_tests": sorted(affected_tests_set),
        "affected_tests_count": len(affected_tests_set),
    }


def compute_dependency_cone(
    graph: CodeGraph,
    touched_files: Sequence[str],
    *,
    _fwd_adj: Mapping[int, Sequence[int]] | None = None,
) -> set[str]:
    """Compute forward dependency closure Deps(S) = Reach_G(S) (files S imports/depends on)."""
    idx_by_name = {fn: i for i, fn in enumerate(graph.nodes)}
    if _fwd_adj is None:
        _fwd_adj, _ = _build_adj_maps(graph)
    starts = [idx_by_name[f] for f in touched_files if f in idx_by_name]
    dep_indices = _bfs(starts, _fwd_adj)
    return {graph.nodes[i] for i in dep_indices}


def _is_interface_file(rel: str) -> bool:
    p = pathlib.PurePosixPath(rel)
    if p.suffix.lower() in _HEADER_EXTS:
        return True
    name_l = p.name.lower()
    if name_l.endswith(".d.ts") or "schema" in name_l or "interface" in name_l:
        return True
    return False


def _expected_builds_for_batch(batch_size: int, p: float) -> float:
    """Expected build count for a batch of size `k` with per-ticket failure probability `p`
    and binary bisection on batch failure (1 initial batch build + bisect only if batch fails)."""
    if batch_size <= 0:
        return 0.0
    if batch_size == 1 or p <= 0.0:
        return 1.0
    p_fail = 1.0 - ((1.0 - p) ** batch_size)
    bisect_steps = math.ceil(math.log2(batch_size))
    # If batch fails, binary bisect isolates the faulty ticket in ~ceil(log2(k)) builds plus 1 confirm build
    return 1.0 + p_fail * (bisect_steps + 1.0)


def _pack_by_common_tone(
    tickets: Sequence[dict[str, Any]],
    cap: int,
) -> list[list[dict[str, Any]]]:
    """Greedy Common-Tone Cache-Overlap packing: place tickets with maximum shared Tier-1 test
    or dependency overlap into the same batch so they deduplicate test runs & share warm caches."""
    if not tickets:
        return []
    remaining = list(tickets)
    batches: list[list[dict[str, Any]]] = []
    while remaining:
        seed = remaining.pop(0)
        batch = [seed]
        batch_tests: set[str] = set(seed["affected_tests"])
        batch_deps: set[str] = set(seed["dep_cone"])
        batch_cells: set[str] = {seed["primary_cell"]}
        while len(batch) < cap and remaining:
            best_idx = 0
            best_score = -1.0
            for idx, cand in enumerate(remaining):
                c_tests = set(cand["affected_tests"])
                c_deps = set(cand["dep_cone"])
                t_union = len(batch_tests | c_tests)
                t_jacc = (len(batch_tests & c_tests) / t_union) if t_union > 0 else 0.0
                d_union = len(batch_deps | c_deps)
                d_jacc = (len(batch_deps & c_deps) / d_union) if d_union > 0 else 0.0
                same_cell = 0.25 if cand["primary_cell"] in batch_cells else 0.0
                score = 0.65 * t_jacc + 0.25 * d_jacc + same_cell
                if score > best_score:
                    best_score = score
                    best_idx = idx
            chosen = remaining.pop(best_idx)
            batch.append(chosen)
            batch_tests.update(chosen["affected_tests"])
            batch_deps.update(chosen["dep_cone"])
            batch_cells.add(chosen["primary_cell"])
        batches.append(batch)
    return batches


def plan_minimal_builds(
    graph: CodeGraph,
    tickets: Sequence[Mapping[str, Any]],
    *,
    eidophone_result: Mapping[str, Any] | None = None,
    failure_rate_p: float = 0.05,
    max_green_batch: int = 10,
    nodal_spine_top_k: int = 8,
    build_seconds: float | None = None,
) -> dict[str, Any]:
    """Order `n` tickets into minimal-build waves & risk-stratified bulk-test batches.

    Each ticket mapping requires:
      - `id`: unique ticket identifier (e.g. "T-1", "APP-1042")
      - `files`: sequence of relative POSIX paths touched by the ticket
      - optional `risk`: float in [0.0, 1.0] (e.g. Prism `rework_risk_r`, defaults to 0.15)
      - optional `title`: short label
    """
    if not tickets:
        return {
            "ticket_count": 0,
            "waves": [],
            "summary": {
                "naive_builds": 0,
                "clean_builds_p0": 0,
                "expected_builds": 0.0,
                "build_reduction_x": 1.0,
                "naive_test_runs": 0,
                "tier1_test_runs": 0,
                "tier1_plus_wave_tip_tests": 0,
                "test_reduction_x": 1.0,
            },
        }

    eido = eidophone_result if eidophone_result is not None else sweep_eidophone(graph)
    nodal_spine = {r["file"] for r in eido.get("global_nodal_spine", [])[:nodal_spine_top_k]}
    cells_map: Mapping[str, str] = eido.get("spectral_cells", {})

    fwd_adj, rev_adj = _build_adj_maps(graph)
    src_to_tests: dict[str, list[str]] = defaultdict(list)
    for tfile, srcs in graph.test_to_src.items():
        for s in srcs:
            src_to_tests[s].append(tfile)

    # 1. Enrich each ticket with Blast Cone, Dep Cone, Spectral Cell, Nodal flag & Risk Lane
    enriched: list[dict[str, Any]] = []
    for raw in tickets:
        tid = str(raw["id"])
        files = sorted({str(f).replace("\\", "/") for f in raw.get("files", ()) if str(f).strip()})
        risk = float(raw.get("risk", 0.15))
        blast = compute_blast_cone(graph, files, _rev_adj=rev_adj, _src_to_tests=src_to_tests)
        deps = compute_dependency_cone(graph, files, _fwd_adj=fwd_adj)
        touches_nodal = any(f in nodal_spine for f in files)
        touches_iface = any(_is_interface_file(f) for f in files)
        ticket_cells = sorted({cells_map.get(f, "unmapped") for f in files})
        primary_cell = ticket_cells[0] if ticket_cells else "unmapped"

        if risk >= 0.45 or touches_nodal:
            lane = "RED_CANARY"
        elif risk >= 0.25 or touches_iface:
            lane = "AMBER_BATCH"
        else:
            lane = "GREEN_BATCH"

        enriched.append(
            {
                "id": tid,
                "title": str(raw.get("title", "")),
                "files": files,
                "file_set": set(files),
                "risk": round(risk, 3),
                "lane": lane,
                "touches_nodal_spine": touches_nodal,
                "touches_interface": touches_iface,
                "primary_cell": primary_cell,
                "cells": ticket_cells,
                "blast_sources": set(blast["affected_sources"]),
                "blast_size": blast["affected_sources_count"],
                "dep_cone": deps,
                "affected_tests": blast["affected_tests"],
                "affected_tests_count": blast["affected_tests_count"],
            }
        )

    # 1b. Detect 0-Common-Tone Multi-Lobe PR Split Candidates (single ticket spanning unrelated lobes)
    split_warnings: list[dict[str, Any]] = []
    for t in enriched:
        if len(t["files"]) < 2:
            continue
        non_nodal_cells = sorted({c for c in t["cells"] if c not in ("nodal-spine", "unmapped")})
        if len(non_nodal_cells) < 2:
            continue
        # Check if touched files share zero deps and zero tests across the cell boundary
        per_file_deps = [compute_dependency_cone(graph, [f], _fwd_adj=fwd_adj) for f in t["files"]]
        per_file_tests = [
            set(compute_blast_cone(graph, [f], _rev_adj=rev_adj, _src_to_tests=src_to_tests)["affected_tests"])
            for f in t["files"]
        ]
        disjoint_pair = None
        for a_i in range(len(t["files"])):
            for b_i in range(a_i + 1, len(t["files"])):
                ca = cells_map.get(t["files"][a_i], "unmapped")
                cb = cells_map.get(t["files"][b_i], "unmapped")
                if ca == cb or ca in ("nodal-spine", "unmapped") or cb in ("nodal-spine", "unmapped"):
                    continue
                if not (per_file_deps[a_i] & per_file_deps[b_i]) and not (per_file_tests[a_i] & per_file_tests[b_i]):
                    disjoint_pair = (t["files"][a_i], ca, t["files"][b_i], cb)
                    break
            if disjoint_pair:
                break
        if disjoint_pair:
            split_warnings.append(
                {
                    "ticket_id": t["id"],
                    "file_a": disjoint_pair[0],
                    "cell_a": disjoint_pair[1],
                    "file_b": disjoint_pair[2],
                    "cell_b": disjoint_pair[3],
                    "reason": "0 common deps & 0 common tests across distinct Eidophone lobes -> split into 2 parallel tickets",
                }
            )

    n = len(enriched)

    # 2. Build Ticket Invalidation DAG: edge i -> j iff ticket i modifies a dependency of ticket j
    #    (skipping mutual cycles, which are co-scheduled into the same wave).
    dag_out: dict[int, set[int]] = {i: set() for i in range(n)}
    in_deg: list[int] = [0] * n
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            i_affects_j = bool(enriched[i]["file_set"] & (enriched[j]["dep_cone"] - enriched[j]["file_set"]))
            j_affects_i = bool(enriched[j]["file_set"] & (enriched[i]["dep_cone"] - enriched[i]["file_set"]))
            if i_affects_j and not j_affects_i:
                dag_out[i].add(j)
                in_deg[j] += 1

    # 3. Assign Topological Antichain Waves (Wave 0 reserved for Nodal Spine / Interface Freeze roots)
    wave_of: dict[int, int] = {}
    rem_in = in_deg[:]
    ready = deque(
        sorted(
            (i for i in range(n) if rem_in[i] == 0),
            key=lambda i: (
                0 if (enriched[i]["touches_nodal_spine"] or enriched[i]["touches_interface"]) else 1,
                -enriched[i]["blast_size"],
                enriched[i]["id"],
            ),
        )
    )

    has_wave0_freeze = any(
        enriched[i]["touches_nodal_spine"] or enriched[i]["touches_interface"]
        for i in range(n)
    )

    while ready:
        u = ready.popleft()
        if u not in wave_of:
            is_freeze = enriched[u]["touches_nodal_spine"] or enriched[u]["touches_interface"]
            wave_of[u] = 0 if is_freeze else (1 if has_wave0_freeze else 0)
        for v in dag_out[u]:
            cand_w = wave_of[u] + 1
            if v not in wave_of or cand_w > wave_of[v]:
                wave_of[v] = cand_w
            rem_in[v] -= 1
            if rem_in[v] == 0:
                ready.append(v)

    # Any cycle remnants (rare) land in the final wave together so they test cumulatively
    max_w = max(wave_of.values(), default=0)
    for i in range(n):
        if i not in wave_of:
            wave_of[i] = max_w + 1

    # Normalize wave numbers contiguously (0, 1, 2, ...)
    distinct_waves = sorted(set(wave_of.values()))
    norm_wave = {w: idx for idx, w in enumerate(distinct_waves)}
    by_wave: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for i, t in enumerate(enriched):
        by_wave[norm_wave[wave_of[i]]].append(t)

    # 4. Optimal Risk-Stratified, Tempo-Aware Batching inside each Wave (Dorfman / Hwang + Common-Tone packing)
    # Loss-band guard: for k=2 with binary bisection E[builds]/k = 0.5 + (1 - (1-p)^2) >= 1.0
    # whenever p >= 1 - 1/sqrt(2) ~= 0.293 (the verified (0.293, 0.44] net-loss band). Cap at k=1
    # whenever failure_rate_p >= 0.25 so group testing never costs more than naive 1.0 build/ticket.
    p_eff = max(0.0, min(0.5, float(failure_rate_p)))
    if p_eff >= 0.25:
        raw_k_star = 1
    else:
        raw_k_star = max(1, min(8, int(round(1.0 / math.sqrt(max(p_eff, 0.005))))))
        while raw_k_star > 1 and (_expected_builds_for_batch(raw_k_star, p_eff) / raw_k_star) >= 1.0:
            raw_k_star -= 1
    # Tempo adjustment: fast-build repos (< 2s) favor small feedback batches (k <= 2); slow builds use full Dorfman k*
    if p_eff >= 0.25:
        tempo_band = (
            "presto"
            if (build_seconds is not None and build_seconds < 2.0)
            else ("moderato" if (build_seconds is not None and build_seconds < 15.0) else ("largo" if build_seconds is not None else "default"))
        )
        k_star = 1
        green_cap = 1
    elif build_seconds is not None and build_seconds < 2.0:
        tempo_band = "presto"
        k_star = min(raw_k_star, 2)
        green_cap = min(max_green_batch, 4)
    elif build_seconds is not None and build_seconds < 15.0:
        tempo_band = "moderato"
        k_star = raw_k_star
        green_cap = max(1, min(max_green_batch, int(round(1.5 * k_star))))
    else:
        tempo_band = "largo" if build_seconds is not None else "default"
        k_star = raw_k_star
        green_cap = max(1, min(max_green_batch, 2 * k_star))
    while green_cap > 1 and (_expected_builds_for_batch(green_cap, p_eff) / green_cap) >= 1.0:
        green_cap -= 1

    waves_out: list[dict[str, Any]] = []
    total_batches = 0
    total_expected_builds = 0.0
    total_tier1_tests = 0
    total_test_suite = len(graph.test_nodes)

    for w_idx in sorted(by_wave.keys()):
        wtickets = by_wave[w_idx]
        reds = sorted(
            (t for t in wtickets if t["lane"] == "RED_CANARY"),
            key=lambda t: (-t["blast_size"], t["id"]),
        )
        ambers = sorted(
            (t for t in wtickets if t["lane"] == "AMBER_BATCH"),
            key=lambda t: (t["primary_cell"], -t["blast_size"], t["id"]),
        )
        greens = sorted(
            (t for t in wtickets if t["lane"] == "GREEN_BATCH"),
            key=lambda t: (t["primary_cell"], -t["blast_size"], t["id"]),
        )

        raw_batches: list[tuple[str, list[dict[str, Any]]]] = []
        for t in reds:
            raw_batches.append(("RED_CANARY", [t]))
        for grp in _pack_by_common_tone(ambers, k_star):
            raw_batches.append(("AMBER_BATCH", grp))
        for grp in _pack_by_common_tone(greens, green_cap):
            raw_batches.append(("GREEN_BATCH", grp))

        batches_out: list[dict[str, Any]] = []
        for b_num, (lane, btickets) in enumerate(raw_batches, start=1):
            b_tests = sorted({tf for t in btickets for tf in t["affected_tests"]})
            b_cells = sorted({t["primary_cell"] for t in btickets})
            b_blast = len({s for t in btickets for s in t["blast_sources"]})
            # Check pairwise blast overlap inside batch (lower = cleaner parallel/cache isolation)
            overlap_pairs = 0
            for a_i in range(len(btickets)):
                for b_i in range(a_i + 1, len(btickets)):
                    if btickets[a_i]["blast_sources"] & btickets[b_i]["blast_sources"]:
                        overlap_pairs += 1
            exp_b = _expected_builds_for_batch(len(btickets), p_eff)
            total_batches += 1
            total_expected_builds += exp_b
            total_tier1_tests += len(b_tests)

            batches_out.append(
                {
                    "batch_id": f"W{w_idx}-B{b_num}",
                    "lane": lane,
                    "ticket_ids": [t["id"] for t in btickets],
                    "ticket_count": len(btickets),
                    "cells": b_cells,
                    "union_blast_sources": b_blast,
                    "pairwise_blast_overlaps": overlap_pairs,
                    "tier1_tests_count": len(b_tests),
                    "tier1_tests_sample": b_tests[:12],
                    "expected_builds": round(exp_b, 2),
                }
            )

        is_freeze_wave = w_idx == 0 and any(
            t["touches_nodal_spine"] or t["touches_interface"] for t in wtickets
        )
        waves_out.append(
            {
                "wave": w_idx,
                "label": "NODAL_INTERFACE_FREEZE" if is_freeze_wave else f"ANTICHAIN_WAVE_{w_idx}",
                "ticket_count": len(wtickets),
                "batch_count": len(batches_out),
                "batches": batches_out,
                "tier2_wave_tip_full_tests": total_test_suite,
            }
        )

    naive_builds = n
    naive_test_runs = n * total_test_suite
    # Planned total test file executions: Tier-1 affected slices across batches + 1 Tier-2 wave-tip per wave
    tier1_plus_tip = total_tier1_tests + len(waves_out) * total_test_suite
    build_red = round(naive_builds / max(0.01, total_expected_builds), 2)
    clean_red = round(naive_builds / max(1, total_batches), 2)
    test_red = round(naive_test_runs / max(1, tier1_plus_tip), 2) if naive_test_runs > 0 else 1.0
    tier1_only_red = round(naive_test_runs / max(1, total_tier1_tests), 2) if naive_test_runs > 0 else 1.0

    summary: dict[str, Any] = {
        "naive_builds": naive_builds,
        "clean_builds_p0": total_batches,
        "clean_build_reduction_x": clean_red,
        "expected_builds_at_p": round(total_expected_builds, 2),
        "expected_build_reduction_x": build_red,
        "total_test_suite_files": total_test_suite,
        "naive_test_runs": naive_test_runs,
        "tier1_affected_test_runs": total_tier1_tests,
        "tier1_only_reduction_x": tier1_only_red,
        "tier1_plus_wave_tip_tests": tier1_plus_tip,
        "end_to_end_test_reduction_x": test_red,
    }
    if build_seconds is not None and build_seconds > 0:
        summary["tempo_band"] = tempo_band
        summary["naive_minutes"] = round((naive_builds * build_seconds) / 60.0, 2)
        summary["expected_minutes"] = round((total_expected_builds * build_seconds) / 60.0, 2)
        summary["minutes_saved"] = round(summary["naive_minutes"] - summary["expected_minutes"], 2)

    return {
        "root": graph.root,
        "ticket_count": n,
        "failure_rate_p": p_eff,
        "tempo_band": tempo_band,
        "optimal_k_star": k_star,
        "green_batch_cap": green_cap,
        "nodal_spine_files": sorted(nodal_spine),
        "split_warnings": split_warnings,
        "waves": waves_out,
        "summary": summary,
    }


def plan_repo_tickets(
    root: str | pathlib.Path,
    tickets: Sequence[Mapping[str, Any]],
    *,
    include_subdirs: Sequence[str] | None = None,
    test_subdirs: Sequence[str] | None = None,
    failure_rate_p: float = 0.05,
    max_modes: int = 10,
) -> dict[str, Any]:
    """One-shot entry point: build CodeGraph, run Eidophone sweep, and produce minimal-build plan."""
    graph = build_code_graph(root, include_subdirs=include_subdirs, test_subdirs=test_subdirs)
    eido = sweep_eidophone(graph, max_modes=max_modes)
    plan = plan_minimal_builds(graph, tickets, eidophone_result=eido, failure_rate_p=failure_rate_p)
    return {
        "eidophone": eido,
        "build_plan": plan,
    }
