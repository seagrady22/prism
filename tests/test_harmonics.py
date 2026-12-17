"""Tests for Prism Harmonic Topology, Cheeger Conductance, Acoustic Waveguide & Group Delay."""
from __future__ import annotations

import json
import math
from pathlib import Path
import time
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.harmonics import (
    JUST_INTERVALS,
    CheegerCutReport,
    GroupDelayReport,
    TopologyReport,
    WaveguideReport,
    _match_just_interval_log2,
    analyze_graph_topology,
    analyze_paths_topology,
    analyze_waveguide_impedance,
    compute_cheeger_cut,
    format_topology_report,
    measure_group_delay,
    order_for_min_group_delay,
)
from prism.mcp_server import PrismMCPServer
from prism.skeleton import CompressedEvent, CompressedSkeleton, compress_skeleton, estimate_tokens, extract_call_edges, extract_skeleton
from prism.synth import phaser_order_events
from prism.tag_team import TagTeamPlan, plan_tag_team


# ---------------------------------------------------------------------------
# 1. Exact Algebraic Topology (Betti numbers, Euler chi, Tarjan bridges/cuts)
# ---------------------------------------------------------------------------


def test_topology_empty_and_singleton_self_loop() -> None:
    empty = analyze_graph_topology({})
    assert empty.vertices == 0
    assert empty.edges == 0
    assert empty.euler_characteristic == 0
    assert empty.betti_0 == 0
    assert empty.betti_1 == 0
    assert empty.bridges == ()
    assert empty.articulation_points == ()
    assert empty.fundamental_cycles == ()

    loop = analyze_graph_topology({"solo": ["solo"]})
    assert loop.vertices == 1
    assert loop.edges == 1
    assert loop.betti_0 == 1
    assert loop.betti_1 == 1
    assert loop.euler_characteristic == 0
    assert loop.euler_characteristic == loop.betti_0 - loop.betti_1
    assert loop.fundamental_cycles == (("solo", "solo"),)


def test_topology_barbell_star_and_euler_invariant() -> None:
    # Two triangles (a,b,c) and (d,e,f) joined by single bridge c <-> d, plus isolated node z
    edges = {
        "a": ["b", "c"],
        "b": ["c"],
        "c": ["d"],
        "d": ["e", "f"],
        "e": ["f"],
        "z": [],
    }
    topo = analyze_graph_topology(edges)
    assert isinstance(topo, TopologyReport)
    assert topo.vertices == 7
    assert topo.edges == 7
    assert topo.betti_0 == 2
    assert topo.betti_1 == 2
    assert topo.euler_characteristic == 0
    assert topo.euler_characteristic == topo.betti_0 - topo.betti_1
    assert topo.bridges == (("c", "d"),)
    assert topo.articulation_points == ("c", "d")
    assert len(topo.fundamental_cycles) == 2
    assert set(topo.fundamental_cycles) == {("a", "b", "c"), ("d", "e", "f")}

    # Star graph: DFS root ("a_hub") has >= 2 children -> must be detected as articulation point
    star = {"a_hub": ["b1", "b2", "b3"]}
    st = analyze_graph_topology(star)
    assert st.betti_0 == 1
    assert st.betti_1 == 0
    assert st.euler_characteristic == 1
    assert st.articulation_points == ("a_hub",)
    assert len(st.bridges) == 3

    # Validation
    with pytest.raises(ValueError):
        analyze_graph_topology(edges, max_cycles=-1)
    with pytest.raises(ValueError):
        analyze_graph_topology(edges, max_cycles=True)  # type: ignore[arg-type]
    zero_c = analyze_graph_topology(edges, max_cycles=0)
    assert zero_c.fundamental_cycles == ()
    assert zero_c.betti_1 == 2  # Betti_1 still exact even when cycle list truncated


# ---------------------------------------------------------------------------
# 2. Cheeger Spectral Conductance
# ---------------------------------------------------------------------------


def test_cheeger_cut_barbell_and_canonical_graphs() -> None:
    # Barbell of two K4 cliques linked by single bridge a3 <-> b0
    edges: dict[str, list[str]] = {}
    left = [f"a{i}" for i in range(4)]
    right = [f"b{i}" for i in range(4)]
    for grp in (left, right):
        for i, u in enumerate(grp):
            edges[u] = [v for j, v in enumerate(grp) if i != j]
    edges["a3"].append("b0")
    edges["b0"].append("a3")

    ch = compute_cheeger_cut(edges)
    assert isinstance(ch, CheegerCutReport)
    assert ch.cheeger_holds is True
    assert ch.cheeger_lower <= ch.conductance + 1e-6
    assert ch.conductance <= ch.cheeger_upper + 1e-6
    assert ch.cut_edges == (("a3", "b0"),)
    assert {frozenset(ch.side_a), frozenset(ch.side_b)} == {frozenset(left), frozenset(right)}

    # Path P8, Cycle C8, Complete K6, Star K_{1,6}
    path8 = {f"p{i}": [f"p{i + 1}"] for i in range(7)}
    cyc8 = {f"c{i}": [f"c{(i + 1) % 8}"] for i in range(8)}
    k6 = {f"k{i}": [f"k{j}" for j in range(6) if j != i] for i in range(6)}
    star6 = {"center": [f"leaf{i}" for i in range(6)]}
    for g in (path8, cyc8, k6, star6):
        rep = compute_cheeger_cut(g)
        assert rep.cheeger_holds is True
        assert 0.0 < rep.lambda_2 <= 2.0
        assert rep.side_a and rep.side_b and rep.cut_edges

    # Empty / single node / edgeless
    assert compute_cheeger_cut({}).cheeger_holds is True
    assert compute_cheeger_cut({"only": []}).cheeger_holds is True
    assert compute_cheeger_cut({"a": [], "b": []}).cut_edges == ()

    with pytest.raises(ValueError):
        compute_cheeger_cut(edges, max_nodes=1)
    with pytest.raises(ValueError):
        compute_cheeger_cut(edges, max_nodes=True)  # type: ignore[arg-type]


def test_cheeger_cut_large_lanczos_and_subsampling() -> None:
    # 72-node two-community barbell (>64 nodes exercises Sparse Lanczos in solve_laplacian_modes)
    edges: dict[str, list[str]] = {}
    for i in range(36):
        edges[f"L{i:02d}"] = [f"L{(i + d) % 36:02d}" for d in (1, 2, 3)]
        edges[f"R{i:02d}"] = [f"R{(i + d) % 36:02d}" for d in (1, 2, 3)]
    edges["L00"].append("R00")
    ch_big = compute_cheeger_cut(edges, max_nodes=96)
    assert ch_big.cheeger_holds is True
    assert len(ch_big.side_a) + len(ch_big.side_b) == 72
    assert ch_big.conductance < 0.05

    # Subsampling cap
    ch_sub = compute_cheeger_cut(edges, max_nodes=16)
    assert ch_sub.cheeger_holds is True
    assert len(ch_sub.side_a) + len(ch_sub.side_b) <= 16


# ---------------------------------------------------------------------------
# 3. Acoustic Waveguide Impedance & Just-Intonation Consonance
# ---------------------------------------------------------------------------


def test_waveguide_impedance_physics_intervals_and_extremes() -> None:
    assert len(JUST_INTERVALS) == 13
    edges = {
        "u": ["v_same", "v_oct", "v_fifth", "v_tritone"],
    }
    impedances = {
        "u": 100.0,
        "v_same": 100.0,
        "v_oct": 200.0,
        "v_fifth": 150.0,
        "v_tritone": 100.0 * (45.0 / 32.0),
    }
    wg = analyze_waveguide_impedance(edges, impedances)
    assert isinstance(wg, WaveguideReport)
    assert wg.seam_count == 4
    by_dst = {s.dst: s for s in wg.reflections}

    assert by_dst["v_same"].reflection_gamma == 0.0
    assert by_dst["v_same"].transmission == 1.0
    assert by_dst["v_same"].vswr == 1.0
    assert by_dst["v_same"].consonance_interval == "unison (1:1)"
    assert by_dst["v_same"].cents_error == 0.0
    assert by_dst["v_same"].is_dissonant is False

    assert by_dst["v_oct"].consonance_interval == "octave (2:1)"
    assert by_dst["v_oct"].cents_error == 0.0
    assert abs(by_dst["v_oct"].reflection_gamma - (1.0 / 3.0)) < 1e-3
    assert abs(by_dst["v_oct"].transmission - (8.0 / 9.0)) < 1e-3

    assert by_dst["v_fifth"].consonance_interval == "fifth (3:2)"
    assert by_dst["v_fifth"].cents_error == 0.0
    assert by_dst["v_tritone"].consonance_interval == "tritone (45:32)"
    assert by_dst["v_tritone"].is_dissonant is True

    # Extreme IEEE-754 floats: must NEVER overflow or hang
    wg_ext = analyze_waveguide_impedance(
        {"tiny": ["huge"], "big1": ["big2"], "eq1": ["eq2"]},
        {"tiny": 1e-300, "huge": 1e300, "big1": 1e308, "big2": 5e307, "eq1": 1e308, "eq2": 1e308},
    )
    ext_map = {(s.src, s.dst): s for s in wg_ext.reflections}
    assert ext_map[("tiny", "huge")].reflection_gamma == 1.0
    assert ext_map[("tiny", "huge")].vswr == 1e6
    assert abs(ext_map[("big1", "big2")].reflection_gamma - (-1.0 / 3.0)) < 1e-3
    assert ext_map[("eq1", "eq2")].reflection_gamma == 0.0
    assert ext_map[("eq1", "eq2")].transmission == 1.0

    # Validation
    for bad in (0.0, -1.0, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            analyze_waveguide_impedance({"a": ["b"]}, {"a": bad})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        analyze_waveguide_impedance({"a": ["b"]}, {"a": 1.0, "b": 1.0}, top_k=0)


# ---------------------------------------------------------------------------
# 4. Causal Group Delay & Phase-Aligned Ordering
# ---------------------------------------------------------------------------


def test_group_delay_reordering_cycles_and_duplicates() -> None:
    edges = {"a": ["b"], "b": ["c"], "c": ["d"]}
    rev = ["d", "c", "b", "a"]
    weights = {"a": 10, "b": 20, "c": 30, "d": 40}

    before = measure_group_delay(rev, edges, token_weights=weights)
    assert isinstance(before, GroupDelayReport)
    assert before.edge_count == 3
    assert before.backward_edges == 3
    assert before.inversion_rate == 1.0

    aligned = order_for_min_group_delay(rev, edges)
    assert aligned == ["a", "b", "c", "d"]
    after = measure_group_delay(aligned, edges, token_weights=weights)
    assert after.inversion_rate == 0.0
    assert after.mean_index_span == 1.0
    assert after.dispersion_score == 0.0

    # 2-element inverted pair must reorder
    assert order_for_min_group_delay(["callee", "caller"], {"caller": ["callee"]}) == ["caller", "callee"]

    # Duplicates must NOT raise IndexError in measure_group_delay or drop elements in order_for_min_group_delay
    dup_ids = ["b", "b", "a"]
    gd_dup = measure_group_delay(dup_ids, {"a": ["b"]}, token_weights={"a": 10, "b": 20})
    assert gd_dup.edge_count == 1
    assert gd_dup.inversion_rate == 1.0
    reordered_dup = order_for_min_group_delay(dup_ids, {"a": ["b"]})
    assert sorted(reordered_dup) == sorted(dup_ids)
    assert reordered_dup.index("a") < reordered_dup.index("b")

    # Cycle handling: deterministic exact permutation, zero dropped nodes
    cyc_edges = {"x": ["y"], "y": ["z"], "z": ["x"]}
    cyc_out = order_for_min_group_delay(["z", "y", "x"], cyc_edges)
    assert sorted(cyc_out) == ["x", "y", "z"]

    # Zero edges preserves original input order untouched
    assert order_for_min_group_delay(["c", "a", "b"], {}) == ["c", "a", "b"]


# ---------------------------------------------------------------------------
# 5. Core Integrations (skeleton, synth, mcp_server, tag_team, cli, __init__)
# ---------------------------------------------------------------------------


def test_directed_call_edges_and_phaser_group_delay() -> None:
    src = (
        "def leaf(x: int) -> int:\n"
        "    return x + 1\n\n"
        "def middle(x: int) -> int:\n"
        "    return leaf(x) * 2\n\n"
        "def entry(x: int) -> int:\n"
        "    return middle(x) + 3\n"
    )
    evs = extract_skeleton(src, "mod.py")
    dir_edges = extract_call_edges(evs, {"mod.py": src}, directed=True)
    undir_edges = extract_call_edges(evs, {"mod.py": src}, directed=False)
    assert "mod.py::middle" in dir_edges.get("mod.py::entry", ())
    assert "mod.py::entry" not in dir_edges.get("mod.py::middle", ())
    assert "mod.py::entry" in undir_edges.get("mod.py::middle", ())

    comp = compress_skeleton(evs)
    legacy = phaser_order_events(comp, anchor_path="mod.py")
    aligned = phaser_order_events(comp, anchor_path="mod.py", call_edges=dir_edges)
    # Zero token cost & exact same event set
    assert aligned.compressed_total_tokens == legacy.compressed_total_tokens
    assert {ce.event.event_id for ce in aligned.events} == {ce.event.event_id for ce in legacy.events}
    gd_legacy = measure_group_delay([ce.event.event_id for ce in legacy.events], dir_edges)
    gd_aligned = measure_group_delay([ce.event.event_id for ce in aligned.events], dir_edges)
    assert gd_aligned.inversion_rate <= gd_legacy.inversion_rate
    assert gd_aligned.inversion_rate == 0.0


def test_mcp_packet_emits_blind_safe_group_delay(tmp_path: Path) -> None:
    f = tmp_path / "pipeline.py"
    body = "\n".join(f"    acc += (v ^ {i}) * ({i + 1})" for i in range(18))
    f.write_text(
        f"def step_three(v: int) -> int:\n    acc = v + 1\n{body}\n    return acc\n\n"
        f"def step_two(v: int) -> int:\n    acc = step_three(v)\n{body}\n    return acc * 2\n\n"
        f"def step_one(v: int) -> int:\n    acc = step_two(v)\n{body}\n    return acc + 5\n\n"
        f"def step_zero(v: int) -> int:\n    acc = step_one(v)\n{body}\n    return acc - 1\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet({"paths": [str(f)], "task": "inspect pipeline", "mode": "skeleton", "budget_tokens": 1200})
    assert res["ok"] is True
    assert "fx" in res and "group_delay" in res["fx"]
    gd = res["fx"]["group_delay"]
    assert set(gd.keys()) == {"edges", "inversion_rate", "dispersion"}
    assert gd["edges"] >= 2
    assert gd["inversion_rate"] == 0.0

    # Blind mode: group_delay still emitted and ZERO filename/symbol leaks outside decode maps
    blind_res = srv.tool_prism_packet(
        {"paths": [str(f)], "task": "inspect pipeline", "mode": "skeleton", "budget_tokens": 1200, "blind": True}
    )
    assert blind_res["ok"] is True
    assert "group_delay" in blind_res.get("fx", {})
    scrubbed = {k: v for k, v in blind_res.items() if k not in ("blind_file_map", "blind_ident_map")}
    raw_json = json.dumps(scrubbed)
    for secret in ("pipeline.py", "step_one", "step_two", "step_three"):
        assert secret not in raw_json


def test_tag_team_topology_and_chokepoint_guards(tmp_path: Path) -> None:
    # Linear import chain a.py -> b.py -> c.py so b.py is an articulation point & edges are bridges
    (tmp_path / "c.py").write_text("def leaf_val() -> int:\n    return 42\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("from c import leaf_val\ndef mid_val() -> int:\n    return leaf_val() + 1\n", encoding="utf-8")
    (tmp_path / "a.py").write_text("from b import mid_val\ndef top_val() -> int:\n    return mid_val() * 2\n", encoding="utf-8")

    plan = plan_tag_team(
        tmp_path,
        ["a.py", "b.py", "c.py"],
        "refactor pipeline",
        workers=2,
        budget_per_worker=1200,
    )
    assert plan.topology
    assert plan.topology["betti_0"] == 1
    assert plan.topology["betti_1"] == 0
    assert "b.py" in plan.topology["articulation_points"]
    assert len(plan.topology["bridges"]) == 2
    d = plan.to_dict()
    assert d["topology"] == plan.topology
    all_briefs = "\n".join(w.brief_text for w in plan.workers)
    assert "TOPO_CHOKEPOINT" in all_briefs
    assert "BRIDGE_SEAM" in all_briefs


def test_cli_topo_json_and_skip_venv(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src_dir = tmp_path / "pkg"
    src_dir.mkdir()
    (src_dir / "core.py").write_text(
        "def sub(x: int) -> int:\n    return x - 1\n\ndef run(x: int) -> int:\n    return sub(x)\n",
        encoding="utf-8",
    )
    # Hidden/venv directory must be pruned by analyze_paths_topology
    venv_dir = src_dir / ".venv"
    venv_dir.mkdir()
    (venv_dir / "ignored.py").write_text("def never_read():\n    return 999\n", encoding="utf-8")

    rep = analyze_paths_topology([src_dir])
    assert rep["files_analyzed"] == 1
    txt = format_topology_report(rep)
    assert "PRISM HARMONIC TOPOLOGY" in txt

    rc = cli_main(["topo", str(src_dir), "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["files_analyzed"] == 1

    rc_alias = cli_main(["harmonics", str(src_dir)])
    assert rc_alias == 0
    assert "Cheeger Spectral" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc:
        cli_main(["topo", str(tmp_path / "does_not_exist.py")])
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc2:
        cli_main(["topo", str(src_dir), "--top", "0"])
    assert exc2.value.code == 2

    # Lazy exports from top-level prism package
    for name in (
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
    ):
        assert hasattr(prism, name)


# ---------------------------------------------------------------------------
# 6. Cross-Family Skeptic Regression Suite (Claude Opus + Codex GPT-6.3 Astra)
# ---------------------------------------------------------------------------


def test_skeptic_regressions_iterators_sampling_lanczos_and_waveguide() -> None:
    # P1: One-shot iterators must NOT be exhausted between passes
    t_iter = analyze_graph_topology({"a": iter(["b"])})
    assert t_iter.edges == 1 and t_iter.betti_0 == 1
    ch_iter = compute_cheeger_cut({"a": iter(["b"])})
    assert ch_iter.cut_edges == (("a", "b"),)
    wg_iter = analyze_waveguide_impedance({"a": iter(["b"])}, {"a": 10.0, "b": 20.0})
    assert wg_iter.seam_count == 1

    # P2: Bare string values must raise ValueError (not split into characters)
    with pytest.raises(ValueError):
        analyze_graph_topology({"a": "bc"})  # type: ignore[dict-item]

    # P1: max_nodes=2 on a 4-cycle must still grow a connected 2-node subgraph
    ch_c4 = compute_cheeger_cut({"a": ["c"], "c": ["b"], "b": ["d"], "d": ["a"]}, max_nodes=2)
    assert ch_c4.side_a and ch_c4.side_b
    assert ch_c4.lambda_2 == 2.0
    assert ch_c4.conductance == 1.0
    assert ch_c4.cheeger_holds is True

    # P2: 128-node path graph Lanczos eigenvalue matches analytical 1 - cos(pi/127)
    p128 = {str(i): [str(i + 1)] for i in range(127)}
    ch_128 = compute_cheeger_cut(p128, max_nodes=128)
    expected_lam2 = 1.0 - math.cos(math.pi / 127.0)
    assert abs(ch_128.lambda_2 - expected_lam2) < 1e-4
    assert ch_128.cheeger_holds is True

    # P2: Subnormal impedances stay positive (not rounded to 0.0) & octave boundary is continuous
    wg_sub = analyze_waveguide_impedance({"a": ["b"]}, {"a": 5e-324, "b": 1e-323})
    assert wg_sub.reflections[0].z_src > 0.0
    assert wg_sub.reflections[0].z_dst > 0.0
    assert wg_sub.reflections[0].vswr == 2.0

    iv_lo, c_lo, cons_lo = _match_just_interval_log2(0.99)
    iv_hi, c_hi, cons_hi = _match_just_interval_log2(1.01)
    assert iv_lo == iv_hi == "octave (2:1)"
    assert c_lo == c_hi == 12.0
    assert cons_lo == cons_hi


def test_skeptic_regressions_group_delay_perf_monotone_and_phaser() -> None:
    # P2: Arbitrary-precision huge int token weights must not raise OverflowError
    gd_huge = measure_group_delay(["a", "b"], {"a": ["b"]}, token_weights={"a": 10**400, "b": 5})
    assert gd_huge.edge_count == 1
    assert gd_huge.inversion_rate == 0.0

    # P2: Unrelated earlier nodes stay in line order; already-causal DAG never worsens dispersion
    assert order_for_min_group_delay(["x", "y", "a", "b", "z"], {"a": ["b"]}) == ["x", "y", "a", "b", "z"]
    dag_ids = ["a", "b", "c", "d"]
    dag_edges = {"a": ["c"], "b": ["c", "d"], "c": ["d"]}
    gd_before = measure_group_delay(dag_ids, dag_edges)
    dag_after = order_for_min_group_delay(dag_ids, dag_edges)
    gd_after = measure_group_delay(dag_after, dag_edges)
    assert (gd_after.inversion_rate, gd_after.dispersion_score) <= (
        gd_before.inversion_rate,
        gd_before.dispersion_score,
    )

    # P2: O((V+E) log V) lazy heap cycle breaking handles 4,000 nodes (2,000 2-cycles) fast
    n_cyc = 4000
    ids_4k = [str(i) for i in range(n_cyc)]
    edges_4k = {str(i): [str(i ^ 1)] for i in range(n_cyc)}
    t0 = time.monotonic()
    out_4k = order_for_min_group_delay(ids_4k, edges_4k)
    dt = time.monotonic() - t0
    assert len(out_4k) == n_cyc
    assert dt < 0.5

    # P2: Empty call_edges={} keeps 2-event phaser order byte-identical to call_edges=None
    src = "def first():\n    return 1\n\ndef second():\n    return 2\n"
    evs = extract_skeleton(src, "m.py")
    rev_comp = CompressedSkeleton(
        events=(
            CompressedEvent(evs[1], "stub", evs[1].stub_tokens, "stub"),
            CompressedEvent(evs[0], "stub", evs[0].stub_tokens, "stub"),
        ),
        raw_total_tokens=20,
        compressed_total_tokens=10,
        compression_ratio=2.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=False,
    )
    assert phaser_order_events(rev_comp, call_edges={}) == phaser_order_events(rev_comp, call_edges=None)


def test_skeptic_regressions_blind_leaks_nested_git_and_unreadable_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # P1: Blind mode must scrub gut_feeling.closure_ids, stop_brake_gate, node_delta (including cache hits!)
    repo_root = Path(__file__).resolve().parents[1]
    srv = PrismMCPServer([str(repo_root)])
    req1 = {"paths": ["prism/harmonics.py"], "task": "check topology", "blind": True, "budget_tokens": 3000}
    req2 = {
        "paths": ["prism/harmonics.py", "prism/synth.py"],
        "task": "check topology",
        "blind": True,
        "budget_tokens": 2500,
    }
    r1 = srv.tool_prism_packet(req1)
    r1_cached = srv.tool_prism_packet(req1)
    r2 = srv.tool_prism_packet(req2)
    for res in (r1, r1_cached, r2):
        assert res["ok"] is True
        scrubbed = {k: v for k, v in res.items() if k not in ("blind_file_map", "blind_ident_map")}
        blob = json.dumps(scrubbed)
        for leak in (
            "prism/harmonics.py",
            "prism/synth.py",
            "_match_just_interval",
            "measure_group_delay",
            "granular_cloud",
        ):
            assert leak not in blob

    # P1 + P2: Nested .git repo label alignment, rpartition handoff guard, exact brief_tokens, positional compat
    ws = tmp_path / "ws"
    sub = ws / "repo"
    (sub / ".git").mkdir(parents=True)
    (sub / "c.py").write_text("def leaf_fn() -> int:\n    return 1\n", encoding="utf-8")
    (sub / "b.py").write_text("from c import leaf_fn\ndef mid_fn() -> int:\n    return leaf_fn()\n", encoding="utf-8")
    (sub / "a.py").write_text("from b import mid_fn\ndef top_fn() -> int:\n    return mid_fn()\n", encoding="utf-8")

    task_tricky = "audit # TAG-TEAM HANDOFF safely"
    plan = plan_tag_team(ws, ["repo/a.py", "repo/b.py", "repo/c.py"], task_tricky, workers=2, budget_per_worker=1500)
    assert "repo/b.py" in plan.topology["articulation_points"]
    all_briefs = "\n".join(w.brief_text for w in plan.workers)
    assert "TOPO_CHOKEPOINT" in all_briefs
    assert "BRIDGE_SEAM" in all_briefs
    for w in plan.workers:
        assert w.brief_tokens == estimate_tokens(w.brief_text)
        # Task line must stay intact (guard inserted at FINAL handoff marker via rpartition)
        assert f"# TASK: {task_tricky}" in w.brief_text
    assert plan.brief_tokens_total == sum(w.brief_tokens for w in plan.workers)

    # Positional TagTeamPlan compatibility: lambdaphone_focus stays before topology
    pos_plan = TagTeamPlan("r", ".", "t", 1, 1, 1, 256, 1, 1, 1.0, 0.0, 0, {}, {}, [], [], {}, {"selected": 1})
    assert pos_plan.lambdaphone_focus == {"selected": 1}
    assert pos_plan.topology == {}

    # P2: Unreadable file returns exit code 1 in `prism topo`
    bad_f = tmp_path / "locked.py"
    bad_f.write_text("def x(): pass\n", encoding="utf-8")
    with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
        rc_err = cli_main(["topo", str(bad_f)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()
