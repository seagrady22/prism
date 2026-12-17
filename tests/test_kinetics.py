"""Tests for Prism Reaction Kinetics, Absorbing Markov Containment, BIBO Impulse & Wasserstein W1."""
from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.kinetics import (
    AbsorbingContainmentReport,
    CatalystNode,
    ImpulseResponseReport,
    KineticsReport,
    WassersteinReport,
    analyze_absorbing_containment,
    analyze_catalysis_and_bottlenecks,
    analyze_paths_kinetics,
    compute_impulse_response,
    compute_wasserstein_1d,
    format_kinetics_report,
)
from prism.mcp_server import PrismMCPServer
from prism.skeleton import estimate_tokens
from prism.tag_team import TagTeamPlan, plan_tag_team


# ---------------------------------------------------------------------------
# 1. Exact Absorbing Markov Containment: Fundamental Matrix N = (I - Q)^{-1}
# ---------------------------------------------------------------------------


def test_absorbing_containment_exact_probabilities_and_conservation() -> None:
    # req -> {auth, parse}; parse -> {auth, exec}; auth -> {safe}
    # Undamped (damping=1.0): P(req -> exec) = 0.5 * 0.5 = 0.25, P(req -> safe) = 0.75
    edges = {"req": ["auth", "parse"], "parse": ["auth", "exec"], "auth": ["safe"]}
    rep = analyze_absorbing_containment(edges, absorbing=["safe", "exec"], damping=1.0)
    assert isinstance(rep, AbsorbingContainmentReport)
    assert rep.method == "exact_scc"
    assert abs(rep.absorption_probs["req"]["exec"] - 0.25) < 1e-6
    assert abs(rep.absorption_probs["req"]["safe"] - 0.75) < 1e-6
    assert abs(sum(rep.absorption_probs["req"].values()) - 1.0) < 1e-6
    # Expected steps from req: 1 + 0.5*E[auth] + 0.5*E[parse] = 1 + 0.5*1 + 0.5*(1 + 0.5*1 + 0.5*0) = 2.25
    assert abs(rep.expected_steps["req"] - 2.25) < 1e-4

    # Cyclic graph with damping=0.85 still conserves exact row sum == 1.0 (with __damped__ sink)
    cyc = {"a": ["b"], "b": ["a", "sink"]}
    rep_cyc = analyze_absorbing_containment(cyc, absorbing=["sink"], damping=0.85)
    for u in rep_cyc.transient_nodes:
        assert abs(sum(rep_cyc.absorption_probs[u].values()) - 1.0) < 1e-4

    # Iterator-safe & empty graph
    assert analyze_absorbing_containment({"a": iter(["b"])}, damping=1.0).expected_steps["a"] == 1.0
    assert analyze_absorbing_containment({}).transient_nodes == ()

    # Validation
    for bad_d in (0.0, -0.5, 1.5, float("nan"), True):
        with pytest.raises(ValueError):
            analyze_absorbing_containment(edges, damping=bad_d)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        analyze_absorbing_containment(edges, absorbing="safe")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. DSP Impulse Response, T_60 Decay & Control-Theory BIBO Feedback Stability
# ---------------------------------------------------------------------------


def test_impulse_response_damped_vs_unstable_feedback() -> None:
    # Acyclic chain: decays immediately after last hop
    chain = {"n0": ["n1"], "n1": ["n2"], "n2": ["n3"]}
    imp = compute_impulse_response(chain, ["n0"], gain=0.85, steps=16)
    assert isinstance(imp, ImpulseResponseReport)
    assert imp.bibo_stable is True
    assert imp.regime == "STABLE_DAMPED"
    assert imp.t60_hops == 4
    assert imp.top_reverberation_targets[0][0] == "n1"

    # Positive feedback ring with gain=1.25 -> UNSTABLE_FEEDBACK!
    ring = {"a": ["b"], "b": ["a"]}
    imp_bad = compute_impulse_response(ring, ["a"], gain=1.25, steps=20)
    assert imp_bad.bibo_stable is False
    assert imp_bad.regime == "UNSTABLE_FEEDBACK"
    assert imp_bad.t60_hops is None

    # Damped feedback ring with gain=0.5 -> STABLE_DAMPED, T_60 == ceil(log(1e-3)/log(0.5)) == 10 hops!
    imp_damp = compute_impulse_response(ring, ["a"], gain=0.5, steps=32)
    assert imp_damp.bibo_stable is True
    assert imp_damp.regime == "STABLE_DAMPED"
    assert imp_damp.t60_hops == 10

    # Validation
    with pytest.raises(ValueError):
        compute_impulse_response(chain, "n0")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        compute_impulse_response(chain, ["n0"], gain=0.0)
    with pytest.raises(ValueError):
        compute_impulse_response(chain, ["n0"], steps=0)


# ---------------------------------------------------------------------------
# 3. Chemical Catalysis (Brandes Exact Betweenness) & Michaelis-Menten Kinetics
# ---------------------------------------------------------------------------


def test_catalysis_brandes_betweenness_and_michaelis_menten() -> None:
    # Hourglass: 3 inputs -> hub -> 3 outputs (hub sits on ALL 9 input->output shortest paths!)
    edges = {
        "in0": ["hub"],
        "in1": ["hub"],
        "in2": ["hub"],
        "hub": ["out0", "out1", "out2"],
    }
    kin = analyze_catalysis_and_bottlenecks(edges, km=3.0)
    assert isinstance(kin, KineticsReport)
    assert kin.node_count == 7 and kin.edge_count == 6
    assert kin.catalysts and isinstance(kin.catalysts[0], CatalystNode)
    assert kin.catalysts[0].node == "hub"
    # Exact Brandes normalized betweenness: 9 / ((7-1)*(7-2)) = 9 / 30 = 0.30
    assert abs(kin.catalysts[0].betweenness - 0.30) < 1e-6
    # Michaelis-Menten at [S]=3, Km=3 -> saturation == 0.50 exactly!
    assert abs(kin.catalysts[0].mm_saturation - 0.50) < 1e-4
    assert kin.catalysts[0].role == "CATALYST_BOTTLENECK"

    assert analyze_catalysis_and_bottlenecks({}).node_count == 0
    with pytest.raises(ValueError):
        analyze_catalysis_and_bottlenecks(edges, km=0.0)


# ---------------------------------------------------------------------------
# 4. Exact 1-D Wasserstein / Earth Mover's Distance W_1
# ---------------------------------------------------------------------------


def test_wasserstein_1d_metric_axioms_and_shift_equivariance() -> None:
    w_same = compute_wasserstein_1d([1.0, 2.0, 3.0], [3.0, 1.0, 2.0])
    assert isinstance(w_same, WassersteinReport)
    assert w_same.distance_w1 == 0.0

    # Exact shift equivariance: W_1(P, P + c) == |c|
    w_shift = compute_wasserstein_1d([1.0, 2.0, 5.0, 9.0], [4.0, 5.0, 8.0, 12.0])
    assert abs(w_shift.distance_w1 - 3.0) < 1e-12
    assert abs(w_shift.shift_delta - 3.0) < 1e-12

    # Symmetry & triangle inequality on unequal sample sizes
    a = [0.0, 1.0, 4.0]
    b = [1.0, 2.0, 3.0, 5.0]
    c = [2.0, 6.0]
    dab = compute_wasserstein_1d(a, b).distance_w1
    dba = compute_wasserstein_1d(b, a).distance_w1
    dbc = compute_wasserstein_1d(b, c).distance_w1
    dac = compute_wasserstein_1d(a, c).distance_w1
    assert math.isclose(dab, dba, rel_tol=1e-12)
    assert dac <= dab + dbc + 1e-12

    # Validation
    with pytest.raises(ValueError):
        compute_wasserstein_1d([], [1.0])
    with pytest.raises(ValueError):
        compute_wasserstein_1d([float("nan")], [1.0])
    with pytest.raises(ValueError):
        compute_wasserstein_1d([True], [1.0])  # type: ignore[list-item]


# ---------------------------------------------------------------------------
# 5. Core Integrations (mcp_server, tag_team, cli, __init__)
# ---------------------------------------------------------------------------


def test_kinetics_mcp_blind_safe_tag_team_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Hourglass Python module so hub_fn has strictly positive Brandes betweenness
    body = "\n".join(f"    acc += (x ^ {i})" for i in range(14))
    src = (
        f"def leaf_a(x):\n    acc = x\n{body}\n    return acc\n\n"
        f"def leaf_b(x):\n    acc = x + 1\n{body}\n    return acc\n\n"
        f"def hub_fn(x):\n    acc = leaf_a(x) + leaf_b(x)\n{body}\n    return acc\n\n"
        f"def entry_a(x):\n    acc = hub_fn(x)\n{body}\n    return acc\n\n"
        f"def entry_b(x):\n    acc = hub_fn(x + 2)\n{body}\n    return acc\n"
    )
    f = tmp_path / "pipeline.py"
    f.write_text(src, encoding="utf-8")

    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet(
        {"paths": [str(f)], "task": "trace blast radius", "mode": "skeleton", "budget_tokens": 1400}
    )
    assert res["ok"] is True
    assert "kinetics" in res.get("fx", {})
    km = res["fx"]["kinetics"]
    assert set(km.keys()) == {"bibo_stable", "peak_gain", "t60_hops", "top_catalyst_betweenness"}
    assert km["bibo_stable"] is True
    assert km["top_catalyst_betweenness"] > 0.0

    # Blind mode: kinetics emitted & ZERO symbol/filename leaks outside decode maps
    blind_res = srv.tool_prism_packet(
        {"paths": [str(f)], "task": "trace blast radius", "mode": "skeleton", "budget_tokens": 1400, "blind": True}
    )
    assert blind_res["ok"] is True
    assert "kinetics" in blind_res.get("fx", {})
    scrubbed = {k: v for k, v in blind_res.items() if k not in ("blind_file_map", "blind_ident_map")}
    blob = json.dumps(scrubbed)
    for secret in ("pipeline.py", "hub_fn", "leaf_a", "entry_a"):
        assert secret not in blob

    # Tag-team file-level hourglass: in1/in2 -> hub.py -> out1/out2
    d_tt = tmp_path / "tt"
    d_tt.mkdir()
    (d_tt / "out1.py").write_text("def o1():\n    return 1\n", encoding="utf-8")
    (d_tt / "out2.py").write_text("def o2():\n    return 2\n", encoding="utf-8")
    (d_tt / "hub.py").write_text("from out1 import o1\nfrom out2 import o2\ndef mid():\n    return o1() + o2()\n", encoding="utf-8")
    (d_tt / "in1.py").write_text("from hub import mid\ndef e1():\n    return mid() + 1\n", encoding="utf-8")
    (d_tt / "in2.py").write_text("from hub import mid\ndef e2():\n    return mid() + 2\n", encoding="utf-8")

    plan = plan_tag_team(
        d_tt,
        ["in1.py", "in2.py", "hub.py", "out1.py", "out2.py"],
        "refactor hub",
        workers=2,
        budget_per_worker=1500,
    )
    assert plan.kinetics["top_catalyst_betweenness"] > 0.0
    assert plan.to_dict()["kinetics"] == plan.kinetics
    assert "CATALYST_HUB" in "\n".join(w.brief_text for w in plan.workers)
    for w in plan.workers:
        assert w.brief_tokens == estimate_tokens(w.brief_text)

    # Positional TagTeamPlan compat (kinetics comes after isomers)
    pos_plan = TagTeamPlan(
        "r", ".", "t", 1, 1, 1, 256, 1, 1, 1.0, 0.0, 0, {}, {}, [], [], {}, {"sel": 1}, {"b0": 1}, {"g": {}}, {"c": 0}
    )
    assert pos_plan.isomers == {"c": 0}
    assert pos_plan.kinetics == {}

    # CLI `prism kinetics` / `prism blast` / invalid gain / missing path / unreadable file
    rc = cli_main(["kinetics", str(f), "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["ok"] is True
    assert cli_out["kinetics"]["top_catalyst_betweenness"] > 0.0

    rc_alias = cli_main(["blast", str(f), "--seed", "hub_fn"])
    assert rc_alias == 0
    assert "PRISM REACTION KINETICS" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc:
        cli_main(["kinetics", str(f), "--gain", "nan"])
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc2:
        cli_main(["kinetics", str(tmp_path / "missing.py")])
    assert exc2.value.code == 2

    with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
        rc_err = cli_main(["kinetics", str(f)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    for sym in (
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
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 6. Skeptic Audit Regression Tests (v0.11.0 P1/P2 Hardening)
# ---------------------------------------------------------------------------


def test_skeptic_absorbing_closed_cycle_deep_chain_and_self_loops() -> None:
    # Closed cycle with damping=1.0 is NOT an absorbing Markov chain -> ValueError
    with pytest.raises(ValueError, match="not absorbing"):
        analyze_absorbing_containment({"a": ["b"], "b": ["a"]}, damping=1.0)

    # 251-edge chain at damping=1.0 -> exact 251.0 steps & 1.0 absorption (no Neumann truncation!)
    chain = {f"n{i}": [f"n{i + 1}"] for i in range(251)}
    rep_chain = analyze_absorbing_containment(chain, damping=1.0)
    assert rep_chain.method == "exact_scc"
    assert abs(rep_chain.expected_steps["n0"] - 251.0) < 1e-6
    assert abs(rep_chain.absorption_probs["n0"]["n251"] - 1.0) < 1e-12

    # 97 independent self-loops at damping=0.999 -> exact 1/(1-0.999) == 1000.0 steps & prob == 1.0
    loops = {f"s{i}": [f"s{i}"] for i in range(97)}
    rep_loops = analyze_absorbing_containment(loops, damping=0.999)
    assert rep_loops.method == "exact_scc"
    assert abs(rep_loops.expected_steps["s0"] - 1000.0) < 1e-4
    assert abs(rep_loops.absorption_probs["s0"]["__damped__"] - 1.0) < 1e-12

    # Full-precision probability conservation (no 1e-6 rounding drift on 1/3)
    tri = analyze_absorbing_containment({"a": ["x", "y", "z"]}, damping=1.0)
    assert abs(sum(tri.absorption_probs["a"].values()) - 1.0) < 1e-12

    # Fast compute_probs=False keeps exact expected_steps while skipping O(n_t * n_a) prob matrix
    fast = analyze_absorbing_containment(chain, damping=1.0, compute_probs=False)
    assert fast.absorption_probs == {}
    assert abs(fast.expected_steps["n0"] - 251.0) < 1e-6


def test_skeptic_bibo_spectral_radius_edge_cases() -> None:
    ring = {"a": ["b"], "b": ["a"]}

    # Unit-circle pole (rho == 1.0) -> RESONANT_RINGING is NOT BIBO-stable!
    imp_res = compute_impulse_response(ring, ["a"], gain=1.0, steps=16)
    assert imp_res.regime == "RESONANT_RINGING"
    assert imp_res.bibo_stable is False
    assert abs(imp_res.spectral_radius - 1.0) < 1e-6

    # Barely unstable feedback (gain=1.002) -> detected immediately via rho > 1 even before blowup
    imp_slow_blow = compute_impulse_response(ring, ["a"], gain=1.002, steps=16)
    assert imp_slow_blow.regime == "UNSTABLE_FEEDBACK"
    assert imp_slow_blow.bibo_stable is False

    # Short horizon (steps=1) on unstable ring -> still UNSTABLE_FEEDBACK!
    imp_one = compute_impulse_response(ring, ["a"], gain=2.0, steps=1)
    assert imp_one.regime == "UNSTABLE_FEEDBACK"
    assert imp_one.bibo_stable is False

    # Acyclic FIR DAG is ALWAYS BIBO-stable (rho == 0) even with gain=2.0 or gain=1e7!
    dag = {"n0": ["n1"], "n1": ["n2"], "n2": ["n3"]}
    imp_fir = compute_impulse_response(dag, ["n0"], gain=2.0, steps=3)
    assert imp_fir.regime == "STABLE_DAMPED"
    assert imp_fir.bibo_stable is True
    assert imp_fir.spectral_radius == 0.0

    imp_huge_fir = compute_impulse_response(dag, ["n0"], gain=1e7, steps=8)
    assert imp_huge_fir.regime == "STABLE_DAMPED"
    assert imp_huge_fir.bibo_stable is True

    # Extreme gain=1e308 with normalize_out=False must NOT raise OverflowError
    imp_extreme = compute_impulse_response(ring, ["a"], gain=1e308, steps=4, normalize_out=False)
    assert imp_extreme.regime == "UNSTABLE_FEEDBACK"
    assert imp_extreme.bibo_stable is False
    assert math.isfinite(imp_extreme.peak_gain)


def test_skeptic_brandes_bigint_sigma_and_extreme_wasserstein() -> None:
    # 1027-layer 2-node diamond DAG has 2**1026 shortest paths (exceeds IEEE-754 max float ~1.8e308!)
    # Arbitrary-precision int sigma keeps every ratio finite with ZERO NaNs.
    dag: dict[str, list[str]] = {"src": ["L0_0", "L0_1"]}
    layers = 1027
    for i in range(layers - 1):
        dag[f"L{i}_0"] = [f"L{i + 1}_0", f"L{i + 1}_1"]
        dag[f"L{i}_1"] = [f"L{i + 1}_0", f"L{i + 1}_1"]
    dag[f"L{layers - 1}_0"] = ["dst"]
    dag[f"L{layers - 1}_1"] = ["dst"]
    kin_deep = analyze_catalysis_and_bottlenecks(dag, top_k=5)
    assert math.isfinite(kin_deep.top_catalyst_betweenness)
    assert kin_deep.top_catalyst_betweenness > 0.0
    assert all(math.isfinite(c.betweenness) for c in kin_deep.catalysts)

    # Extreme km=1e308 & tiny capacity=1e-308 preserve non-zero unrounded precision
    kin_ext = analyze_catalysis_and_bottlenecks(
        {"a": ["b"], "b": ["c"]}, km=1e308, capacities={"b": 1e-308}
    )
    assert kin_ext.max_saturation > 0.0 and math.isfinite(kin_ext.max_saturation)

    # Extreme Wasserstein: identical [-1e308, 1e308] -> exact 0.0; [1e308, 1e308] mean must not overflow!
    w_id = compute_wasserstein_1d([-1e308, 1e308], [-1e308, 1e308])
    assert w_id.distance_w1 == 0.0
    w_big = compute_wasserstein_1d([1e308, 1e308], [1e308])
    assert w_big.distance_w1 == 0.0
    assert math.isfinite(w_big.mean_a) and w_big.mean_a == 1e308


def test_skeptic_mcp_early_blind_scrub_cli_seed_and_tag_team_isolation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. MCP blind=True must NOT leak paths/symbols across vocoder/granular/mid_side/ambisonic modes
    f_a = tmp_path / "secret_alpha_mod.py"
    f_b = tmp_path / "secret_beta_mod.py"
    f_a.write_text("def hidden_alpha_fn(x):\n    return x + 1\n", encoding="utf-8")
    f_b.write_text("from secret_alpha_mod import hidden_alpha_fn\ndef hidden_beta_fn(x):\n    return hidden_alpha_fn(x)\n", encoding="utf-8")
    srv = PrismMCPServer([str(tmp_path)])
    for mode in ("vocoder", "granular", "mid_side", "ambisonic"):
        res = srv.tool_prism_packet(
            {
                "paths": [str(f_a), str(f_b)],
                "task": "audit blind",
                "mode": mode,
                "budget_tokens": 1200,
                "blind": True,
            }
        )
        assert res["ok"] is True
        scrubbed = {k: v for k, v in res.items() if k not in ("blind_file_map", "blind_ident_map")}
        blob = json.dumps(scrubbed)
        for secret in ("secret_alpha_mod", "secret_beta_mod", "hidden_alpha_fn", "hidden_beta_fn"):
            assert secret not in blob, f"blind leak of {secret!r} in mode={mode}"

    # 2. CLI --seed exact terminal symbol priority (main vs xray_main) & unmatched --seed exits 2
    f_seed = tmp_path / "seed_mod.py"
    f_seed.write_text(
        "def xray_main():\n    return 1\n\ndef main():\n    return xray_main()\n",
        encoding="utf-8",
    )
    rc_ok = cli_main(["kinetics", str(f_seed), "--seed", "main", "--json"])
    assert rc_ok == 0
    out_ok = json.loads(capsys.readouterr().out)
    assert out_ok["seed_matched"] is True
    assert out_ok["impulse_response"]["seed_nodes"] == [f"{f_seed}::main"]

    rc_miss = cli_main(["kinetics", str(f_seed), "--seed", "nonexistent_symbol_xyz"])
    assert rc_miss == 2
    assert "did not match" in capsys.readouterr().err.lower()

    # 3. Tag-team fault isolation: impulse failure preserves catalysts & CATALYST_HUB; catalysis failure preserves schema
    d_tt = tmp_path / "tt_iso"
    d_tt.mkdir()
    (d_tt / "o1.py").write_text("def o1():\n    return 1\n", encoding="utf-8")
    (d_tt / "o2.py").write_text("def o2():\n    return 2\n", encoding="utf-8")
    (d_tt / "hub.py").write_text("from o1 import o1\nfrom o2 import o2\ndef mid():\n    return o1() + o2()\n", encoding="utf-8")
    (d_tt / "i1.py").write_text("from hub import mid\ndef e1():\n    return mid()\n", encoding="utf-8")
    (d_tt / "i2.py").write_text("from hub import mid\ndef e2():\n    return mid()\n", encoding="utf-8")

    with patch("prism.kinetics.compute_impulse_response", side_effect=ArithmeticError("boom")):
        p1 = plan_tag_team(d_tt, ["i1.py", "i2.py", "hub.py", "o1.py", "o2.py"], "audit", workers=2, budget_per_worker=1200)
    assert p1.kinetics["top_catalyst_betweenness"] > 0.0
    assert p1.kinetics["impulse"] is None
    assert "CATALYST_HUB" in "\n".join(w.brief_text for w in p1.workers)

    with patch("prism.kinetics.analyze_catalysis_and_bottlenecks", side_effect=RuntimeError("boom")):
        p2 = plan_tag_team(d_tt, ["i1.py", "i2.py", "hub.py", "o1.py", "o2.py"], "audit", workers=2, budget_per_worker=1200)
    assert set(p2.kinetics.keys()) == {
        "catalysts",
        "bottlenecks",
        "top_catalyst_betweenness",
        "max_saturation",
        "impulse",
    }
