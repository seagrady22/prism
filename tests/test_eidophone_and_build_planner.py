"""Tests for Code Eidophone (`prism/eidophone.py`) and Minimal-Build Planner (`prism/build_planner.py`)."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from prism import autocomplete, bands, cli, llm_anatomy
from prism.autocomplete import scan_open_triads
from prism.build_planner import compute_blast_cone, plan_minimal_builds, plan_repo_tickets
from prism.eidophone import (
    _extract_py_imports,
    analyze_modal_mismatch,
    build_code_graph,
    find_rootless_cycles,
    solve_laplacian_modes,
    sweep_eidophone,
)
from prism.llm_anatomy import audit_triad_repo_spectral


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


def test_swift_eidophone_graph_produces_nodes_and_edges(tmp_path: Path) -> None:
    """Bug 2b: Swift repos produce >0 nodes AND >0 cross-file type edges."""
    app_dir = tmp_path / "Sources" / "DriverApp"
    tests_dir = tmp_path / "Tests" / "DriverAppTests"
    app_dir.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    (app_dir / "Models.swift").write_text(
        "public struct ShiftSnapshot: Codable {\n    let id: String\n}\n"
        "enum ShiftPhase: String { case idle, active }\n",
        encoding="utf-8",
    )
    (app_dir / "ShiftStateMachine.swift").write_text(
        "final class ShiftStateMachine {\n"
        "    var phase: ShiftPhase = .idle\n"
        "    func current() -> ShiftSnapshot { ShiftSnapshot(id: \"1\") }\n"
        "}\n",
        encoding="utf-8",
    )
    (app_dir / "TodayView.swift").write_text(
        "struct TodayView {\n"
        "    let machine: ShiftStateMachine\n"
        "    func render() -> ShiftSnapshot { machine.current() }\n"
        "}\n",
        encoding="utf-8",
    )
    # Regression guard: Latest.swift / Contest.swift / Fastest.swift and contests/ must NOT be misclassified as tests!
    (tmp_path / "contests").mkdir(parents=True)
    (tmp_path / "contests" / "Latest.swift").write_text(
        "struct LatestRanking {\n    let snap: ShiftSnapshot\n}\n",
        encoding="utf-8",
    )
    (app_dir / "Contest.swift").write_text("struct ContestItem {}\n", encoding="utf-8")
    (app_dir / "Fastest.swift").write_text("struct FastestRoute {}\n", encoding="utf-8")
    (tests_dir / "ShiftStateMachineTests.swift").write_text(
        "final class ShiftStateMachineTests {\n"
        "    func testRun() { _ = ShiftStateMachine() }\n"
        "}\n",
        encoding="utf-8",
    )

    g = build_code_graph(tmp_path)
    assert len(g.nodes) == 6
    assert "contests/Latest.swift" in g.nodes
    assert "Sources/DriverApp/Contest.swift" in g.nodes
    assert "Sources/DriverApp/Fastest.swift" in g.nodes
    assert len(g.directed_edges) >= 4
    assert len(g.test_nodes) == 1
    assert "Sources/DriverApp/ShiftStateMachine.swift" in g.test_to_src["Tests/DriverAppTests/ShiftStateMachineTests.swift"]

    eido = sweep_eidophone(g, max_modes=2)
    assert eido["lcc_size"] >= 4


def test_ts_import_type_edges_are_non_runtime_and_prevent_false_cycles(tmp_path: Path) -> None:
    """Bug 2b: `import type` / `export type` barrel links must not trigger false runtime cycle warnings."""
    from prism.eidophone import build_code_graph_from_sources

    (tmp_path / "src").mkdir()
    a_src = (
        "import { formatRow } from './b';\n"
        "import type { SharedRow } from './b';\n"
        "export interface RowInput { id: string; }\n"
        "export function runA(r: SharedRow) { return formatRow(r); }\n"
    )
    b_src = (
        "import type { RowInput } from './a';\n"
        "import { type RowInput as RowAlias } from './a';\n"
        "export interface SharedRow { id: string; }\n"
        "export function formatRow(r: RowInput | RowAlias) { return r.id; }\n"
    )
    (tmp_path / "src" / "a.ts").write_text(a_src, encoding="utf-8")
    (tmp_path / "src" / "b.ts").write_text(b_src, encoding="utf-8")

    g_fs = build_code_graph(tmp_path)
    assert len(g_fs.nodes) == 2
    # Only a.ts -> b.ts is a runtime edge; b.ts -> a.ts is type-only -> ZERO cycles!
    assert len(g_fs.directed_edges) == 1
    assert find_rootless_cycles(g_fs)["cycle_count"] == 0

    g_mem = build_code_graph_from_sources({"src/a.ts": a_src, "src/b.ts": b_src})
    assert len(g_mem.directed_edges) == 1
    assert find_rootless_cycles(g_mem)["cycle_count"] == 0

    # Cross-language TS -> Rust/WASM runtime symbol calls MUST stay connected while TS `import type` stays zero-weight
    from prism.skeleton import extract_skeleton

    ts_wasm_src = (
        "import type { RowInput } from './a';\n"
        "export function runCheck(x: RowInput): number { return wasm_checksum_digest(x.id); }\n"
    )
    rust_src = "pub fn wasm_checksum_digest(input: &str) -> u32 { input.len() as u32 }\n"
    mixed = {"src/a.ts": a_src, "src/b.ts": ts_wasm_src, "native/hash.rs": rust_src}
    evs_mixed = {k: extract_skeleton(v, k) for k, v in mixed.items()}
    g_mixed = build_code_graph_from_sources(mixed, events_by_path=evs_mixed)
    edge_pairs = {(g_mixed.nodes[u], g_mixed.nodes[v]) for u, v, _ in g_mixed.directed_edges}
    assert ("src/b.ts", "native/hash.rs") in edge_pairs, f"Expected TS->Rust edge, got {edge_pairs}"
    assert ("src/b.ts", "src/a.ts") not in edge_pairs, f"Type-only TS edge leaked into {edge_pairs}"
    assert find_rootless_cycles(g_mixed)["cycle_count"] == 0


def test_build_planner_loss_band_guard_caps_batch_size_at_one(tmp_path: Path) -> None:
    """Bug 2d: For failure_rate_p >= 0.25 (eliminating (0.293, 0.44] loss band), max batch size is 1."""
    _make_two_lobe_repo(tmp_path)
    g = build_code_graph(tmp_path)
    tickets = [
        {"id": "T-1", "files": ["pkg/pure_leaf.py"], "risk": 0.05},
        {"id": "T-2", "files": ["pkg/a2.py"], "risk": 0.05},
        {"id": "T-3", "files": ["pkg/a3.py"], "risk": 0.05},
        {"id": "T-4", "files": ["pkg/b2.py"], "risk": 0.05},
        {"id": "T-5", "files": ["pkg/b3.py"], "risk": 0.05},
    ]
    for p in (0.25, 0.30, 0.35, 0.44):
        plan = plan_minimal_builds(g, tickets, failure_rate_p=p)
        assert plan["optimal_k_star"] == 1
        assert plan["green_batch_cap"] == 1
        max_bsz = max(b["ticket_count"] for w in plan["waves"] for b in w["batches"])
        assert max_bsz == 1, f"Expected max batch size 1 at p={p}, got {max_bsz}"
        assert plan["summary"]["expected_builds_at_p"] <= plan["summary"]["naive_builds"]


def test_prism_own_package_has_zero_dependency_cycles() -> None:
    """Task 3 invariant: prism/ has 0 circular dependency cycles (104+ node lang_* <-> skeleton cycle shattered)."""
    import subprocess
    import sys

    prism_root = Path(__file__).resolve().parents[1]
    g = build_code_graph(prism_root, include_subdirs=["prism"])
    cyc = find_rootless_cycles(g)
    assert cyc["cycle_count"] == 0, f"Unexpected cycle(s) in prism/: {cyc['cycles']}"
    assert cyc["cycle_nodes"] == 0

    # Standalone import safety: importing prism.lang_tier15 in a fresh subprocess resolves core extractors lazily
    code = (
        "import prism.lang_tier15 as t15\n"
        "vue = '<template><div/></template>\\n<script lang=\"ts\">\\nexport function greet(n: string) { return n; }\\n</script>\\n'\n"
        "evs = t15.extract_sfc_skeleton(vue, 'App.vue')\n"
        "assert any('greet' in e.event_id for e in evs), evs\n"
        "print('STANDALONE_LANG_TIER15_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=prism_root, capture_output=True, text=True, check=True)
    assert "STANDALONE_LANG_TIER15_OK" in proc.stdout


def test_imports_are_found_in_every_kind_of_statement_in_the_order_of_ast_walk() -> None:
    source = """
import top
if a:
    import in_if
else:
    import in_else
for x in y:
    import in_for
else:
    import in_for_else
while a:
    import in_while
with a:
    from in_with import b
try:
    import in_try
except A:
    import in_except
else:
    import in_try_else
finally:
    import in_finally
match a:
    case 1:
        import in_case
def f():
    import in_function
    class C:
        import in_class
        async def g():
            async with a:
                import deep
"""
    want = [
        node.module if isinstance(node, ast.ImportFrom) else node.names[0].name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    assert [name for name, _ in _extract_py_imports(source, "pkg/mod.py")] == want
    assert len(want) == 15


def test_the_repo_audit_builds_the_graph_once_unless_it_left_files_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("a", "b", "c", "test_a"):
        (tmp_path / f"{name}.py").write_text("import a\n", encoding="utf-8")
    built: list[str] = []

    def counted(root: Path, **options: object):
        built.append(str(root))
        return build_code_graph(root, **options)

    monkeypatch.setattr(autocomplete, "build_code_graph", counted)
    audit_triad_repo_spectral(tmp_path)
    assert not built
    audit_triad_repo_spectral(tmp_path, max_files=2)  # the triad scan has a limit of its own, and sees every file
    assert len(built) == 1


def test_xray_reads_each_skeleton_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sources = {"pay.py": "def pay(hours):\n    return hours * 2\n", "run.ps1": "function Get-Total {\n  42\n}\n", "notes.md": "# Plan\n\nText\n", "empty.py": "# a\n"}
    for name, text in sources.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    read: list[str] = []
    extract = llm_anatomy.extract_skeleton
    monkeypatch.setattr(llm_anatomy, "extract_skeleton", lambda source, path: read.append(path) or extract(source, path))
    cli.run_repo_xray(tmp_path, include_llm=False)
    assert sorted(read) == sorted(sources)
    # Entries that are there already give the same figures
    events = {path: llm_anatomy.extract_llm_skeleton(text, path, reclassify_bands=False) for path, text in sources.items()}
    density = llm_anatomy.measure_compression_density
    for hint in ("", "eval"):
        expected = density(sources, vertex_hint=hint)
        assert density(sources, vertex_hint=hint, events_by_path=events) == expected
        # Partial or empty caches fall back cleanly instead of raising KeyError
        assert density(sources, vertex_hint=hint, events_by_path={}) == expected
        assert density(sources, vertex_hint=hint, events_by_path={"empty.py": events["empty.py"]}) == expected


def test_the_spectrum_classifies_each_word_once(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "def pay(hours, rate):\n    return hours * rate + hours\n" * 20
    seen: list[str] = []
    classify = bands._stdlib_classify_pole
    monkeypatch.setattr(bands, "_stdlib_classify_pole", lambda word: seen.append(word) or classify(word))

    found = bands._stdlib_assess_spectrum(text, "pay.py")

    assert sorted(seen) == sorted(set(seen))
    words = [word for word in bands._TOK_RX.findall(text) if bands._SEMANTIC_TOK_RX.match(word)]
    assert found["semantic_tokens"] == len(words)
    poles = [classify(word) for word in words]
    assert found["pole_shares"] == {pole: round(poles.count(pole) / len(words), 4) for pole in bands._POLES_12}
