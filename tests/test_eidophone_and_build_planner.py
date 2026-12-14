"""Tests for Code Eidophone (`prism/eidophone.py`) and Minimal-Build Planner (`prism/build_planner.py`)."""
from __future__ import annotations

from pathlib import Path

from prism.autocomplete import scan_open_triads
from prism.build_planner import compute_blast_cone, plan_minimal_builds, plan_repo_tickets
from prism.eidophone import (
    analyze_modal_mismatch,
    build_code_graph,
    find_rootless_cycles,
    solve_laplacian_modes,
    sweep_eidophone,
)


def _make_two_lobe_repo(root: Path) -> None:
    """Create a synthetic two-lobe Python codebase connected by one nodal bridge `core_bridge.py`."""
    (root / "pkg").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "core_bridge.py").write_text("VALUE = 1\n", encoding="utf-8")

    # Lobe A (billing): dense 4-node clique importing core_bridge
    for name, imports in [
        ("a1.py", ["core_bridge", "a2", "a3", "a4"]),
        ("a2.py", ["a1", "a3", "a4"]),
        ("a3.py", ["a1", "a2", "a4"]),
        ("a4.py", ["a1", "a2", "a3"]),
    ]:
        body = "\n".join(f"from pkg import {m}" for m in imports) + "\n"
        (root / "pkg" / name).write_text(body, encoding="utf-8")

    # Lobe B (maint): dense 4-node clique importing core_bridge
    for name, imports in [
        ("b1.py", ["core_bridge", "b2", "b3", "b4"]),
        ("b2.py", ["b1", "b3", "b4"]),
        ("b3.py", ["b1", "b2", "b4"]),
        ("b4.py", ["b1", "b2", "b3"]),
    ]:
        body = "\n".join(f"from pkg import {m}" for m in imports) + "\n"
        (root / "pkg" / name).write_text(body, encoding="utf-8")

    # Isolated leaf module (zero imports)
    (root / "pkg" / "pure_leaf.py").write_text("def add(x, y): return x + y\n", encoding="utf-8")

    # Tests scoped to each lobe + bridge
    (root / "tests" / "test_a.py").write_text("from pkg import a2\n", encoding="utf-8")
    (root / "tests" / "test_b.py").write_text("from pkg import b2\n", encoding="utf-8")
    (root / "tests" / "test_leaf.py").write_text("from pkg import pure_leaf\n", encoding="utf-8")


def test_eidophone_separates_two_lobes_and_finds_nodal_bridge(tmp_path: Path) -> None:
    _make_two_lobe_repo(tmp_path)
    g = build_code_graph(tmp_path)
    assert "pkg/pure_leaf.py" in [g.nodes[i] for i in g.isolated_indices]
    assert len(g.test_nodes) == 3

    eido = sweep_eidophone(g, max_modes=4)
    assert eido["lcc_size"] == 9
    assert eido["modes"][0]["residual"] < 1e-6

    mode1 = eido["modes"][0]
    pos_files = {r["file"] for r in mode1["pole_pos_top"]}
    neg_files = {r["file"] for r in mode1["pole_neg_top"]}
    # Lobe A and Lobe B must vibrate in opposite signs!
    a_in_pos = any(f.startswith("pkg/a") for f in pos_files)
    b_in_neg = any(f.startswith("pkg/b") for f in neg_files)
    a_in_neg = any(f.startswith("pkg/a") for f in neg_files)
    b_in_pos = any(f.startswith("pkg/b") for f in pos_files)
    assert (a_in_pos and b_in_neg) or (a_in_neg and b_in_pos)

    # core_bridge.py sits right on the nodal line (|psi_1| == 0)!
    nodal_files = {r["file"] for r in mode1["nodal_bridge_top"]}
    assert "pkg/core_bridge.py" in nodal_files


def test_sparse_lanczos_matches_small_path_on_large_two_cluster_graph() -> None:
    # Build 90-node graph (> 64 threshold -> exercises Sparse Lanczos path!)
    # Two 45-node rings joined by 1 thin bridge edge (node 0 <-> node 45).
    n = 90
    adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for start in (0, 45):
        for i in range(45):
            u = start + i
            v = start + ((i + 1) % 45)
            v2 = start + ((i + 2) % 45)
            for nb in (v, v2):
                adj[u].append((nb, 1.0))
                adj[nb].append((u, 1.0))
    # Thin bridge
    adj[0].append((45, 0.5))
    adj[45].append((0, 0.5))

    evals, psis, resids = solve_laplacian_modes(adj, num_modes=3)
    assert len(evals) == 3
    assert evals[0] < 0.02  # thin bridge -> very low Fiedler frequency
    assert resids[0] < 1e-4
    # First 45 nodes and last 45 nodes must have opposite signs on Fiedler mode!
    signs_a = {1 if psis[0][i] > 0 else -1 for i in range(45)}
    signs_b = {1 if psis[0][i] > 0 else -1 for i in range(45, 90)}
    assert len(signs_a) == 1 and len(signs_b) == 1 and signs_a != signs_b


def test_build_planner_orders_nodal_freeze_first_and_reduces_builds_and_tests(tmp_path: Path) -> None:
    _make_two_lobe_repo(tmp_path)
    tickets = [
        {"id": "T-LEAF", "files": ["pkg/pure_leaf.py"], "risk": 0.10},
        {"id": "T-A2", "files": ["pkg/a2.py"], "risk": 0.15},
        {"id": "T-B2", "files": ["pkg/b2.py"], "risk": 0.15},
        {"id": "T-BRIDGE", "files": ["pkg/core_bridge.py"], "risk": 0.30},
    ]
    res = plan_repo_tickets(tmp_path, tickets, failure_rate_p=0.05)
    plan = res["build_plan"]

    # T-BRIDGE modifies core_bridge.py which both a1 and b1 depend on -> MUST be in Wave 0!
    assert plan["waves"][0]["wave"] == 0
    w0_tickets = [tid for b in plan["waves"][0]["batches"] for tid in b["ticket_ids"]]
    assert "T-BRIDGE" in w0_tickets

    # Blast cone on pure_leaf.py only runs test_leaf.py (1 of 3 tests!)
    g = build_code_graph(tmp_path)
    cone_leaf = compute_blast_cone(g, ["pkg/pure_leaf.py"])
    assert cone_leaf["affected_tests"] == ["tests/test_leaf.py"]

    # Total planned builds must be strictly fewer than naive 4 builds
    assert plan["summary"]["clean_builds_p0"] < plan["summary"]["naive_builds"]
    assert plan["summary"]["expected_builds_at_p"] < plan["summary"]["naive_builds"]
    assert plan["summary"]["tier1_affected_test_runs"] < plan["summary"]["naive_test_runs"]


def test_modal_mismatch_handles_non_git_dir_gracefully(tmp_path: Path) -> None:
    _make_two_lobe_repo(tmp_path)
    g = build_code_graph(tmp_path)
    mm = analyze_modal_mismatch(tmp_path, g)
    assert mm["commits_scanned"] == 0
    assert mm["hidden_contracts"] == []


def test_tarjan_rootless_cycles_tempo_kstar_split_warning_and_open_triads(tmp_path: Path) -> None:
    _make_two_lobe_repo(tmp_path)
    g = build_code_graph(tmp_path)
    # Cliques a1..a4 and b1..b4 are mutually cyclic -> Tarjan detects 2 rootless SCCs with asymmetry_ratio < 1
    cyc = find_rootless_cycles(g)
    assert cyc["cycle_count"] == 2
    assert cyc["asymmetry_ratio"] < 1.0
    assert cyc["cycles"][0]["weakest_feedback_edge"] is not None

    # Tempo-weighted k*: presto (0.2s build) shrinks green_batch_cap vs largo (60s build)
    tickets = [
        {"id": "T-SPLIT", "files": ["pkg/a2.py", "pkg/pure_leaf.py"], "risk": 0.15},
        {"id": "T-B", "files": ["pkg/b2.py"], "risk": 0.15},
    ]
    presto = plan_minimal_builds(g, tickets, failure_rate_p=0.05, build_seconds=0.2)
    largo = plan_minimal_builds(g, tickets, failure_rate_p=0.05, build_seconds=60.0)
    assert presto["tempo_band"] == "presto"
    assert largo["tempo_band"] == "largo"
    assert presto["green_batch_cap"] < largo["green_batch_cap"]
    assert largo["summary"]["minutes_saved"] >= 0.0
    # T-SPLIT touches pkg/a2.py and isolated pkg/pure_leaf.py (0 common deps, 0 common tests) -> flagged!
    assert any(w["ticket_id"] == "T-SPLIT" for w in presto["split_warnings"])

    # Open Triad detector flags an untested degree>=4 hub cleanly
    (tmp_path / "pkg" / "untested_hub.py").write_text("X = 1\n", encoding="utf-8")
    for idx in range(4):
        (tmp_path / "pkg" / f"u{idx}.py").write_text("from pkg import untested_hub\n", encoding="utf-8")
    triads = scan_open_triads(tmp_path, min_degree=4)
    assert any(t["file"] == "pkg/untested_hub.py" for t in triads)
