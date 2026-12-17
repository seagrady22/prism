"""Tests for Prism Statistical Thermodynamics, Chemical Free Energy & Information Theory Engine."""
from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.mcp_server import PrismMCPServer
from prism.skeleton import compress_skeleton, estimate_tokens, extract_skeleton
from prism.tag_team import TagTeamPlan, plan_tag_team
from prism.thermo import (
    CrossLanguageCoupling,
    DivergenceReport,
    GibbsRefactorReport,
    InformationProfile,
    LandauerErasureReport,
    RateDistortionItem,
    RateDistortionPlan,
    analyze_paths_thermo,
    compute_cross_language_mi,
    compute_information_profile,
    compute_js_divergence,
    evaluate_gibbs_refactor,
    format_thermo_report,
    measure_landauer_erasure,
    optimize_rate_distortion_budget,
)


# ---------------------------------------------------------------------------
# 1. Shannon Entropy, Log-Space Wiener Spectral Flatness & Kolmogorov Proxy
# ---------------------------------------------------------------------------


def test_information_profile_exact_identities_and_flatness() -> None:
    empty = compute_information_profile("")
    assert isinstance(empty, InformationProfile)
    assert empty.token_count == 0
    assert empty.shannon_entropy_bits == 0.0
    assert empty.wiener_spectral_flatness == 0.0

    # Constant repetition: 1 distinct token -> H = 0, flatness = 1.0
    const = compute_information_profile("foo " * 50)
    assert const.vocab_size == 1
    assert const.shannon_entropy_bits == 0.0
    assert const.wiener_spectral_flatness == 1.0

    # Uniform over 4 symbols -> H = 2.0 bits exact, norm = 1.0, flatness = 1.0
    unif = compute_information_profile("alpha beta gamma delta " * 20)
    assert unif.vocab_size == 4
    assert abs(unif.shannon_entropy_bits - 2.0) < 1e-4
    assert unif.normalized_entropy == 1.0
    assert unif.wiener_spectral_flatness == 1.0

    # Large uniform vocabulary (1,000 unique tokens): log-space Wiener flatness must NOT underflow!
    big_unif = compute_information_profile(" ".join(f"sym_{i}" for i in range(1000)))
    assert big_unif.vocab_size == 1000
    assert abs(big_unif.shannon_entropy_bits - math.log2(1000)) < 1e-3
    assert big_unif.wiener_spectral_flatness == 1.0

    # Skewed distribution has strictly lower flatness than uniform
    skewed = compute_information_profile(("hot " * 97) + "rare1 rare2 rare3")
    assert skewed.wiener_spectral_flatness < 0.5
    assert skewed.shannon_entropy_bits < unif.shannon_entropy_bits

    with pytest.raises(ValueError):
        compute_information_profile(123)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. Symmetric Bounded Jensen-Shannon Divergence
# ---------------------------------------------------------------------------


def test_js_divergence_metric_axioms() -> None:
    same = compute_js_divergence("alpha beta gamma", "alpha beta gamma")
    assert isinstance(same, DivergenceReport)
    assert same.js_divergence_bits == 0.0
    assert same.js_distance == 0.0

    # Disjoint support -> exact D_JS = 1.0 bit, distance = 1.0
    disj = compute_js_divergence("alpha beta", "gamma delta")
    assert disj.js_divergence_bits == 1.0
    assert disj.js_distance == 1.0
    assert disj.shared_vocab == 0

    # Symmetry & triangle inequality on metric distance sqrt(D_JS)
    a = "def verify_hash(x): return sha256(x) ^ 0xdeadbeef"
    b = "def verify_hash(x): return blake2b(x) ^ 0xcafebabe"
    c = "struct Frame { uint64_t pc; uint64_t sp; };"
    dab = compute_js_divergence(a, b)
    dba = compute_js_divergence(b, a)
    dbc = compute_js_divergence(b, c)
    dac = compute_js_divergence(a, c)
    assert dab.js_divergence_bits == dba.js_divergence_bits
    assert dac.js_distance <= dab.js_distance + dbc.js_distance + 1e-6

    # Empty vs non-empty and empty vs empty
    assert compute_js_divergence("", "").js_divergence_bits == 0.0
    assert compute_js_divergence("", "token").js_divergence_bits == 1.0

    with pytest.raises(ValueError):
        compute_js_divergence("a", "b", top_k=0)


# ---------------------------------------------------------------------------
# 3. Cross-Language Mutual Information (Invisible Wire/FFI Contracts)
# ---------------------------------------------------------------------------


def test_cross_language_mi_detects_python_rust_wire_contract_on_two_files() -> None:
    py_host = (
        "LIVE_HEADER_LEN = 128\n"
        "LIVE_TEXT_BYTES = 36864\n"
        "VERDICTS = ('LSM_HOOK_TAMPERED', 'RAM_LOG_DIVERGENCE', 'STATIC_CALL_HIJACKED')\n"
        "def verify_pmemsave(buf): return buf[:LIVE_HEADER_LEN]\n"
    )
    rs_witness = (
        "pub const LIVE_HEADER_LEN: usize = 128;\n"
        "pub const LIVE_TEXT_BYTES: usize = 36864;\n"
        "fn check() -> &'static str { \"STATIC_CALL_HIJACKED\" }\n"
        "const REASON_A: &str = \"LSM_HOOK_TAMPERED\";\n"
        "const REASON_B: &str = \"RAM_LOG_DIVERGENCE\";\n"
    )
    unrelated_ts = "export const themeColor = '#ffffff'; export function renderButton() { return 1; }\n"

    # Works even on N=2 corpus (zero Berkson paradox!)
    two = compute_cross_language_mi({"host.py": py_host, "witness.rs": rs_witness}, cross_language_only=True)
    assert len(two) == 1
    c = two[0]
    assert isinstance(c, CrossLanguageCoupling)
    assert c.cross_language is True
    assert c.nmi > 0.5
    assert c.shared_info_bits > 5.0
    assert any(tok in c.shared_tokens for tok in ("LSM_HOOK_TAMPERED", "LIVE_HEADER_LEN", "STATIC_CALL_HIJACKED"))

    # Ranks real Python<->Rust contract above unrelated TypeScript file
    three = compute_cross_language_mi(
        {"host.py": py_host, "witness.rs": rs_witness, "ui.ts": unrelated_ts},
        cross_language_only=True,
    )
    assert three[0].file_a == "host.py" and three[0].file_b == "witness.rs"

    with pytest.raises(ValueError):
        compute_cross_language_mi({"a.py": "x", "b.rs": "y"}, top_k=0)


# ---------------------------------------------------------------------------
# 4. Rate-Distortion Water-Filling & Boltzmann Budget Optimizer
# ---------------------------------------------------------------------------


def test_rate_distortion_water_filling_optimality_and_thermodynamics() -> None:
    items = [
        RateDistortionItem("hi_val", addr_tokens=5, stub_tokens=20, full_tokens=60, info_bits=600.0),
        RateDistortionItem("mid_val", addr_tokens=5, stub_tokens=20, full_tokens=60, info_bits=200.0),
        RateDistortionItem("low_val", addr_tokens=5, stub_tokens=20, full_tokens=60, info_bits=20.0),
    ]

    # Generous budget: all full, efficiency=1.0, distortion_u=0.0, beta=0.0
    full_plan = optimize_rate_distortion_budget(items, budget_tokens=500)
    assert isinstance(full_plan, RateDistortionPlan)
    assert full_plan.used_tokens == 180
    assert full_plan.efficiency_rd == 1.0
    assert full_plan.distortion_energy_u == 0.0
    assert full_plan.mode_map() == {"hi_val": "full", "mid_val": "full", "low_val": "full"}

    # Tight budget (85 tokens): hi_val gets full (60), mid_val gets stub (20), low_val gets addr (5)!
    tight = optimize_rate_distortion_budget(items, budget_tokens=85)
    assert tight.used_tokens <= 85
    mm = tight.mode_map()
    assert mm["hi_val"] == "full"
    assert mm["mid_val"] in ("stub", "full")
    assert mm["low_val"] in ("elided", "addr")
    assert tight.efficiency_rd > 0.85
    assert tight.inverse_temperature_beta > 0.0
    assert tight.temperature > 0.0
    assert math.isclose(
        tight.helmholtz_free_energy_f,
        round(tight.distortion_energy_u - tight.temperature * tight.allocation_entropy_bits, 2),
        abs_tol=0.05,
    )

    # Zero budget -> all elided, 0 tokens used
    zero = optimize_rate_distortion_budget(items, budget_tokens=0)
    assert zero.used_tokens == 0
    assert all(m == "elided" for _, m in zero.modes)

    # Validation
    with pytest.raises(ValueError):
        optimize_rate_distortion_budget(items, budget_tokens=-1)
    with pytest.raises(ValueError):
        optimize_rate_distortion_budget([items[0], items[0]], budget_tokens=100)


# ---------------------------------------------------------------------------
# 5. Gibbs Free Energy for Refactoring & Sharding
# ---------------------------------------------------------------------------


def test_gibbs_refactor_exergonic_barbell_vs_endergonic_clique() -> None:
    # Barbell (two K4 cliques joined by 1 bridge): splitting on bridge is strongly EXERGONIC
    barbell: dict[str, list[str]] = {}
    left = [f"a{i}" for i in range(4)]
    right = [f"b{i}" for i in range(4)]
    for grp in (left, right):
        for i, u in enumerate(grp):
            barbell[u] = [v for j, v in enumerate(grp) if i != j]
    barbell["a3"].append("b0")
    g_bar = evaluate_gibbs_refactor(barbell, {"left": left, "right": right})
    assert isinstance(g_bar, GibbsRefactorReport)
    assert g_bar.spontaneous is True
    assert g_bar.regime == "EXERGONIC"
    assert g_bar.delta_g_free_energy < 0.0
    assert g_bar.cut_edges == 1

    # Complete clique K8 split 4+4: cuts 16/28 edges -> ENDERGONIC (do not split!)
    k8 = {f"n{i}": [f"n{j}" for j in range(8) if j != i] for i in range(8)}
    g_k8 = evaluate_gibbs_refactor(k8, {"g1": [f"n{i}" for i in range(4)], "g2": [f"n{i}" for i in range(4, 8)]})
    assert g_k8.spontaneous is False
    assert g_k8.regime == "ENDERGONIC"
    assert g_k8.delta_g_free_energy > 0.0

    # Single group monolith -> EQUILIBRIUM (delta_g == 0)
    g_mono = evaluate_gibbs_refactor(barbell, {"all": left + right})
    assert g_mono.regime == "EQUILIBRIUM"
    assert g_mono.delta_g_free_energy == 0.0

    # Validation: overlapping groups & invalid temperature
    with pytest.raises(ValueError):
        evaluate_gibbs_refactor(barbell, {"g1": ["a0", "a1"], "g2": ["a1", "a2"]})
    with pytest.raises(ValueError):
        evaluate_gibbs_refactor(barbell, {"g1": left, "g2": right}, temperature=0.0)


# ---------------------------------------------------------------------------
# 6. Landauer Erasure & Core Integrations (mcp_server, tag_team, cli, __init__)
# ---------------------------------------------------------------------------


def test_landauer_erasure_and_mcp_blind_safety(tmp_path: Path) -> None:
    f = tmp_path / "engine.py"
    body = "\n".join(f"    acc ^= ((v + {i}) * 0x{100 + i:x})" for i in range(20))
    f.write_text(
        f"def compute_alpha(v: int) -> int:\n    acc = v\n{body}\n    return acc\n\n"
        f"def compute_beta(v: int) -> int:\n    acc = compute_alpha(v)\n{body}\n    return acc + 1\n\n"
        f"def compute_gamma(v: int) -> int:\n    acc = compute_beta(v)\n{body}\n    return acc + 2\n",
        encoding="utf-8",
    )
    src = f.read_text(encoding="utf-8")
    evs = extract_skeleton(src, str(f))
    comp = compress_skeleton(evs)
    le = measure_landauer_erasure(evs, comp.events, {str(f): src})
    assert isinstance(le, LandauerErasureReport)
    assert le.total_events == len(evs)
    assert 0.0 <= le.retained_bits_pct <= 100.0
    assert 0.0 <= le.erasure_ratio <= 1.0
    assert le.reversible_with_hydration is True

    # MCP prism_packet emits strictly numeric fx.thermo and leaks ZERO names under blind=True
    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet(
        {"paths": [str(f)], "task": "inspect engine", "mode": "skeleton", "budget_tokens": 1200}
    )
    assert res["ok"] is True
    assert "thermo" in res.get("fx", {})
    th = res["fx"]["thermo"]
    assert set(th.keys()) == {"retained_bits_pct", "erasure_ratio", "mean_entropy_bits"}

    blind_res = srv.tool_prism_packet(
        {"paths": [str(f)], "task": "inspect engine", "mode": "skeleton", "budget_tokens": 1200, "blind": True}
    )
    assert blind_res["ok"] is True
    assert "thermo" in blind_res.get("fx", {})
    scrubbed = {k: v for k, v in blind_res.items() if k not in ("blind_file_map", "blind_ident_map")}
    blob = json.dumps(scrubbed)
    for secret in ("engine.py", "compute_alpha", "compute_beta", "compute_gamma"):
        assert secret not in blob


def test_tag_team_thermo_gibbs_wire_contracts_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "host.py").write_text(
        "LIVE_HEADER_LEN = 128\n"
        "LIVE_TEXT_BYTES = 36864\n"
        "WIRE_CODES = ('LSM_HOOK_TAMPERED', 'RAM_LOG_DIVERGENCE', 'STATIC_CALL_HIJACKED', 'STACK_OUT_OF_TEXT')\n"
        "def verify_host_snapshot(buf: bytes) -> int:\n    return len(buf) + LIVE_HEADER_LEN + LIVE_TEXT_BYTES\n",
        encoding="utf-8",
    )
    (tmp_path / "witness.rs").write_text(
        "pub const LIVE_HEADER_LEN: usize = 128;\n"
        "pub const LIVE_TEXT_BYTES: usize = 36864;\n"
        "pub const CODE_1: &str = \"LSM_HOOK_TAMPERED\";\n"
        "pub const CODE_2: &str = \"RAM_LOG_DIVERGENCE\";\n"
        "pub const CODE_3: &str = \"STATIC_CALL_HIJACKED\";\n"
        "pub const CODE_4: &str = \"STACK_OUT_OF_TEXT\";\n"
        "pub fn verify_guest() -> usize { LIVE_HEADER_LEN + LIVE_TEXT_BYTES }\n",
        encoding="utf-8",
    )

    plan = plan_tag_team(
        tmp_path,
        ["host.py", "witness.rs"],
        "audit wire protocol",
        workers=2,
        budget_per_worker=1500,
    )
    assert "gibbs" in plan.thermo
    assert "cross_language_couplings" in plan.thermo
    assert len(plan.thermo["cross_language_couplings"]) == 1
    assert plan.to_dict()["thermo"] == plan.thermo
    for w in plan.workers:
        assert w.brief_tokens == estimate_tokens(w.brief_text)
    if len(plan.workers) >= 2:
        all_briefs = "\n".join(w.brief_text for w in plan.workers)
        assert "WIRE_CONTRACT(cross-lang)" in all_briefs

    # Positional TagTeamPlan compatibility preserved (thermo comes after topology)
    pos_plan = TagTeamPlan(
        "r", ".", "t", 1, 1, 1, 256, 1, 1, 1.0, 0.0, 0, {}, {}, [], [], {}, {"selected": 1}, {"betti_0": 1}
    )
    assert pos_plan.lambdaphone_focus == {"selected": 1}
    assert pos_plan.topology == {"betti_0": 1}
    assert pos_plan.thermo == {}

    # CLI `prism thermo` / `prism entropy` / unreadable file exit 1 / missing path exit 2
    rc = cli_main(["thermo", str(tmp_path), "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["files_analyzed"] == 2
    assert len(out["implicit_couplings"]) == 1

    rc_alias = cli_main(["entropy", str(tmp_path)])
    assert rc_alias == 0
    assert "PRISM THERMODYNAMICS" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc:
        cli_main(["thermo", str(tmp_path / "missing.py")])
    assert exc.value.code == 2

    with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
        rc_err = cli_main(["thermo", str(tmp_path / "host.py")])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    for sym in (
        "InformationProfile",
        "DivergenceReport",
        "CrossLanguageCoupling",
        "RateDistortionItem",
        "RateDistortionPlan",
        "GibbsRefactorReport",
        "LandauerErasureReport",
        "compute_information_profile",
        "compute_js_divergence",
        "compute_cross_language_mi",
        "optimize_rate_distortion_budget",
        "evaluate_gibbs_refactor",
        "measure_landauer_erasure",
        "analyze_paths_thermo",
        "format_thermo_report",
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 7. Cross-Family Skeptic Regression Suite (Claude Opus + Codex GPT-6.3 Astra)
# ---------------------------------------------------------------------------


def test_skeptic_regressions_mckp_optimality_and_overflow_guards() -> None:
    # P1 #1: Hull pruning must NOT drop discrete affordable addr mode
    p1 = optimize_rate_distortion_budget([RateDistortionItem("a", 1, 2, 3, 10.0)], budget_tokens=1)
    assert p1.retained_bits == 1.5
    assert p1.mode_map() == {"a": "addr"}

    # P1 #2: Exact MCKP DP beats greedy slope order
    p2 = optimize_rate_distortion_budget(
        [
            RateDistortionItem("a", 2, 2, 2, 3.0),
            RateDistortionItem("b", 3, 3, 3, 4.0),
        ],
        budget_tokens=3,
    )
    assert p2.retained_bits == 4.0
    assert p2.mode_map() == {"a": "elided", "b": "full"}

    # Claude P2 #4: Exact DP beats greedy on (10->10) vs (1->1.5) at budget 10
    p3 = optimize_rate_distortion_budget(
        [
            RateDistortionItem("A", 10, 10, 10, 10.0, 1.0, 1.0),
            RateDistortionItem("B", 1, 1, 1, 1.5, 1.0, 1.0),
        ],
        budget_tokens=10,
    )
    assert p3.retained_bits == 10.0
    assert p3.mode_map() == {"A": "full", "B": "elided"}

    # Codex P2 #5: Tiny positive info_bits=1e-13 computes representable T=1e13 & F≈-1e13
    p_tiny = optimize_rate_distortion_budget(
        [RateDistortionItem(f"i{k}", 1, 1, 1, 1e-13) for k in range(3)],
        budget_tokens=2,
    )
    assert p_tiny.inverse_temperature_beta > 0.0
    assert p_tiny.temperature > 1e12
    assert p_tiny.helmholtz_free_energy_f < -1e12

    # Codex P2 #4 + Claude P2 #3: Overflowing info_bits raise ValueError (never OverflowError)
    with pytest.raises(ValueError):
        optimize_rate_distortion_budget([RateDistortionItem("big", 1, 2, 3, 10**400)], budget_tokens=5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        optimize_rate_distortion_budget(
            [RateDistortionItem("x", 1, 1, 1, 1e308), RateDistortionItem("y", 1, 1, 1, 1e308)],
            budget_tokens=5,
        )


def test_skeptic_regressions_unicode_triangle_deflate_gibbs_and_mi() -> None:
    # Codex P2 #1: Complete Unicode tokens & >64-char identifiers without mid-word splitting
    assert compute_js_divergence("变量", "签名").js_distance == 1.0
    long_a = "a" * 64 + "foo"
    long_b = "a" * 64 + "bar"
    assert compute_cross_language_mi({"x.py": long_a, "y.rs": long_b}, min_shared_tokens=1) == ()

    # Codex P2 #2: Exact triangle inequality without 6-decimal rounding violation
    s = lambda i: ("a " * i) + ("b " * (108 - i))
    d53_54 = compute_js_divergence(s(53), s(54)).js_distance
    d54_55 = compute_js_divergence(s(54), s(55)).js_distance
    d53_55 = compute_js_divergence(s(53), s(55)).js_distance
    assert d53_55 <= d53_54 + d54_55 + 1e-15

    # Claude P2 #2: Tiny 1-line snippet does not clamp kolmogorov_ratio to 1.0
    tiny_prof = compute_information_profile("from .a import b")
    assert tiny_prof.kolmogorov_ratio < 0.8

    # Codex P2 #3: Validate sources BEFORE n_files < 2 shortcut
    with pytest.raises(ValueError):
        compute_cross_language_mi({"a.py": None})  # type: ignore[dict-item]

    # Claude Lower: Same-language family (.c / .h) is NOT cross_language=True
    same_fam = compute_cross_language_mi(
        {
            "mod.c": "LIVE_HEADER_LEN = 128; STATIC_CALL_HIJACKED = 1; LSM_HOOK_TAMPERED = 2;",
            "mod.h": "LIVE_HEADER_LEN = 128; STATIC_CALL_HIJACKED = 1; LSM_HOOK_TAMPERED = 2;",
        },
        cross_language_only=True,
    )
    assert same_fam == ()

    # Codex P2 #6: Gibbs extreme weights & validation before early return
    with pytest.raises(ValueError):
        evaluate_gibbs_refactor({"a": []}, {"g": ["a"]}, node_weights={"a": False})  # type: ignore[dict-item]
    g_big = evaluate_gibbs_refactor({"a": ["b"]}, {"g1": ["a"], "g2": ["b"]}, node_weights={"a": 1e308, "b": 1e308})
    assert math.isfinite(g_big.delta_g_free_energy) and g_big.delta_s_entropy == 1.0
    g_skew = evaluate_gibbs_refactor({"a": ["b"]}, {"g1": ["a"], "g2": ["b"]}, node_weights={"a": 1e308, "b": 1e-308})
    assert math.isfinite(g_skew.delta_g_free_energy)
    with pytest.raises(ValueError):
        evaluate_gibbs_refactor(
            {},
            {"g1": ["a"], "g2": ["b"], "g3": ["c"], "g4": ["d"]},
            temperature=1e308,
        )


def test_skeptic_regressions_landauer_mcp_clip_and_tag_team_wires(tmp_path: Path) -> None:
    import types
    import zlib

    # Codex P2 #7 + Claude P2 #5: Invalid line ranges mark reversible=False, duplicates deduped, None lines safe
    ev_bad = types.SimpleNamespace(event_id="f.py::bad", path="f.py", start_line=3, end_line=3, signature="alpha beta")
    ev_none = types.SimpleNamespace(event_id="f.py::n", path="f.py", start_line=None, end_line=None, signature="alpha")
    le_bad = measure_landauer_erasure([ev_bad, ev_bad, ev_none], [], {"f.py": "alpha beta"})
    assert le_bad.total_events == 2
    assert le_bad.reversible_with_hydration is False

    # Codex P2 #8 & #9: Zero zlib.compress calls in tool_prism_packet + post-clip retention distinguishes budgets
    repo_root = Path(__file__).resolve().parents[1]
    srv = PrismMCPServer([str(repo_root)])
    with patch.object(zlib, "compress", side_effect=AssertionError("zlib.compress must not run in prism_packet")):
        r_cmp = srv.tool_prism_packet(
            {"paths": ["prism/thermo.py"], "task": "compute_js_divergence", "compact": True, "budget_tokens": 500}
        )
        assert r_cmp["ok"] is True
        r_256 = srv.tool_prism_packet(
            {"paths": ["prism/thermo.py"], "task": "compute_js_divergence", "blind": True, "budget_tokens": 256}
        )
        r_600 = srv.tool_prism_packet(
            {"paths": ["prism/thermo.py"], "task": "compute_js_divergence", "blind": True, "budget_tokens": 600}
        )
        assert r_256["ok"] is True and r_600["ok"] is True
        t256 = r_256.get("fx", {}).get("thermo", {})
        t600 = r_600.get("fx", {}).get("thermo", {})
        assert t256 and t600
        assert t256["retained_bits_pct"] != t600["retained_bits_pct"]

    # Claude P2 #1: No false WIRE_CONTRACT from pyproject.toml prose/comma-numbers ("5,900", "works")
    (tmp_path / "pyproject.toml").write_text(
        'description = "5,900 file suffixes and https://example.com/how-prism-works.md"\n',
        encoding="utf-8",
    )
    (tmp_path / "mod.py").write_text(
        "forbidden_ttl_s = 900.0\ndef helper():\n    '''How this module works in practice.'''\n    return 900\n",
        encoding="utf-8",
    )
    plan_clean = plan_tag_team(tmp_path, ["pyproject.toml", "mod.py"], "audit", workers=2, budget_per_worker=1200)
    assert "WIRE_CONTRACT" not in "\n".join(w.brief_text for w in plan_clean.workers)
