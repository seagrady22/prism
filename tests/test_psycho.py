"""Tests for Prism Psychoacoustic Masking, Loudness Dynamics & Fisher-Rao Information Geometry."""
from __future__ import annotations

import json
import math
from pathlib import Path
from unittest.mock import patch

import pytest

import prism
from prism.cli import main as cli_main
from prism.mcp_server import PrismMCPServer
from prism.psycho import (
    BARK_BAND_ORDER,
    BandMaskingState,
    FisherRaoReport,
    LoudnessReport,
    MaskingReport,
    PsychoBudgetReport,
    allocate_psychoacoustic_budget,
    analyze_loudness_dynamics,
    analyze_paths_psycho,
    analyze_psychoacoustic_masking,
    compute_fisher_rao_distance,
    format_psycho_report,
    schroeder_spreading_db,
)
from prism.skeleton import estimate_tokens
from prism.tag_team import TagTeamPlan, plan_tag_team


# ---------------------------------------------------------------------------
# 1. Schroeder-Atal-Hall Spreading Function & MPEG-1 Psychoacoustic Masking
# ---------------------------------------------------------------------------


def test_schroeder_spreading_normalization_asymmetry_and_masking() -> None:
    assert abs(schroeder_spreading_db(0.0)) < 1e-12
    # Psychoacoustic asymmetry: upward masking (+dz) decays slower (-10 dB/Bark) than downward (-25 dB/Bark)
    assert schroeder_spreading_db(+1.0) > schroeder_spreading_db(-1.0)
    assert schroeder_spreading_db(+3.0) > schroeder_spreading_db(-3.0)
    assert schroeder_spreading_db(1e9) < -1e9  # overflow-safe extreme Bark delta

    # Loud MODEL band (20,000 tok) masks quiet adjacent DOMAIN band (25 tok), while quiet absent bands are SILENT
    rep = analyze_psychoacoustic_masking({"MODEL": 20_000, "DOMAIN": 25, "CONTRACT": 5_000})
    assert isinstance(rep, MaskingReport)
    assert rep.dominant_masker == "MODEL"
    assert "DOMAIN" in rep.masked_bands
    assert "MODEL" not in rep.masked_bands
    by_band = {b.band: b for b in rep.bands}
    assert isinstance(by_band["DOMAIN"], BandMaskingState)
    assert by_band["DOMAIN"].status == "MASKED"
    assert by_band["DOMAIN"].smr_db < 0.0
    assert by_band["PROCESS"].status == "SILENT"

    # Solo active band never self-masks
    solo = analyze_psychoacoustic_masking({"MODEL": 100})
    assert solo.masked_bands == ()

    with pytest.raises(ValueError):
        schroeder_spreading_db(float("nan"))
    with pytest.raises(ValueError):
        analyze_psychoacoustic_masking({"MODEL": -1})
    with pytest.raises(ValueError):
        analyze_psychoacoustic_masking({"MODEL": True})  # type: ignore[dict-item]


# ---------------------------------------------------------------------------
# 2. Exact Cancellation-Free Fisher-Rao Riemannian Geodesic Distance
# ---------------------------------------------------------------------------


def test_fisher_rao_metric_axioms_scale_invariance_and_extreme_floats() -> None:
    # Identity & scale invariance
    fr_same = compute_fisher_rao_distance([1.0, 2.0, 3.0], [10.0, 20.0, 30.0])
    assert isinstance(fr_same, FisherRaoReport)
    assert fr_same.fisher_rao_rad == 0.0
    assert fr_same.hellinger_distance == 0.0
    assert math.isclose(fr_same.bhattacharyya_coeff, 1.0, rel_tol=1e-12)

    # Disjoint supports -> exact pi!
    fr_orth = compute_fisher_rao_distance([1.0, 0.0], [0.0, 1.0])
    assert math.isclose(fr_orth.fisher_rao_rad, math.pi, rel_tol=1e-12)
    assert math.isclose(fr_orth.normalized_distance, 1.0, rel_tol=1e-12)
    assert math.isclose(fr_orth.hellinger_distance, 1.0, rel_tol=1e-12)
    assert all(math.isclose(x, 0.5, rel_tol=1e-12) for x in fr_orth.geodesic_midpoint)

    # Exact symmetry, triangle inequality & exact midpoint bisection d(p, m) == d(m, q) == d(p, q)/2
    p = [0.7, 0.2, 0.1]
    q = [0.1, 0.3, 0.6]
    r = [0.2, 0.6, 0.2]
    fpq = compute_fisher_rao_distance(p, q)
    fqp = compute_fisher_rao_distance(q, p)
    fpr = compute_fisher_rao_distance(p, r)
    frq = compute_fisher_rao_distance(r, q)
    assert math.isclose(fpq.fisher_rao_rad, fqp.fisher_rao_rad, rel_tol=1e-12)
    assert fpq.fisher_rao_rad <= fpr.fisher_rao_rad + frq.fisher_rao_rad + 1e-12

    mid = fpq.geodesic_midpoint
    d_pm = compute_fisher_rao_distance(p, mid).fisher_rao_rad
    d_mq = compute_fisher_rao_distance(mid, q).fisher_rao_rad
    assert math.isclose(d_pm, 0.5 * fpq.fisher_rao_rad, rel_tol=1e-12)
    assert math.isclose(d_mq, 0.5 * fpq.fisher_rao_rad, rel_tol=1e-12)

    # Overflow-safe extreme float simplex normalization
    fr_big = compute_fisher_rao_distance([1e308, 1e308], [1.0, 1.0])
    assert fr_big.fisher_rao_rad == 0.0

    with pytest.raises(ValueError):
        compute_fisher_rao_distance([0.0, 0.0], [1.0, 1.0])
    with pytest.raises(ValueError):
        compute_fisher_rao_distance([1.0], [1.0, 2.0])


# ---------------------------------------------------------------------------
# 3. Loudness Dynamics (Crest Factor / LRA) & Anti-Masking Water-Filling Budget
# ---------------------------------------------------------------------------


def test_loudness_monolith_clipping_and_psychoacoustic_budget_conservation() -> None:
    # Uniform flat symbols -> 0 dB crest factor -> BRICKWALL_FLAT
    flat = analyze_loudness_dynamics([100, 100, 100, 100, 100])
    assert isinstance(flat, LoudnessReport)
    assert flat.crest_factor_db == 0.0
    assert flat.lra_db == 0.0
    assert flat.regime == "BRICKWALL_FLAT"

    # One giant 5,000-token monolith among 30 small 20-token functions -> MONOLITH_CLIPPING (>= 12 dB crest!)
    syms = {f"small_{i}": 20 for i in range(30)}
    syms["mega_fn"] = 5000
    mono = analyze_loudness_dynamics(syms)
    assert mono.peak_symbol == "mega_fn"
    assert mono.crest_factor_db >= 12.0
    assert mono.regime == "MONOLITH_CLIPPING"

    # Overflow-safe extreme values (single huge value stays finite; sum overflowing raises ValueError)
    huge_one = analyze_loudness_dynamics([1e308])
    assert huge_one.crest_factor_db == 0.0 and math.isfinite(huge_one.integrated_db)
    with pytest.raises(ValueError, match="overflows"):
        analyze_loudness_dynamics([1e308, 1e308])

    # Budget conservation & anti-masking rescue of adjacent quiet masked CONTRACT band (dz=+1 from TYPES!)
    raw = {"TYPES": 20_000, "CONTRACT": 25, "MODEL": 5_000}
    bg = allocate_psychoacoustic_budget(raw, budget_tokens=1000)
    assert isinstance(bg, PsychoBudgetReport)
    assert bg.allocated_total == 1000
    assert sum(bg.allocated_by_band.values()) == 1000
    for b, v in bg.allocated_by_band.items():
        assert 0 <= v <= raw[b]
    # Adjacent quiet critical CONTRACT band is rescued in full!
    assert bg.allocated_by_band["CONTRACT"] == 25
    assert "CONTRACT" in bg.rescued_bands

    # Oversized budget preserves raw exactly
    bg_full = allocate_psychoacoustic_budget(raw, budget_tokens=50_000)
    assert bg_full.allocated_total == sum(raw.values())
    assert bg_full.spectral_fidelity == 1.0

    with pytest.raises(ValueError):
        allocate_psychoacoustic_budget(raw, budget_tokens=-1)


# ---------------------------------------------------------------------------
# 4. Core Integrations (mcp_server, tag_team, cli, __init__)
# ---------------------------------------------------------------------------


def test_psycho_mcp_blind_safe_tag_team_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Big MODEL file + tiny CONTRACT file (types/schema) to test real multi-band masking & monolith
    f_big = tmp_path / "secret_engine.py"
    big_body = "\n".join(f"    acc += (x ^ {i})" for i in range(180))
    f_big.write_text(
        f"def secret_monolith(x):\n    acc = x\n{big_body}\n    return acc\n\n"
        + "\n".join(f"def tiny_{i}(x):\n    return x + {i}\n" for i in range(12)),
        encoding="utf-8",
    )
    f_small = tmp_path / "api_contract.py"
    f_small.write_text("def check_sig(b):\n    return len(b) == 32\n", encoding="utf-8")

    srv = PrismMCPServer([str(tmp_path)])
    res = srv.tool_prism_packet(
        {"paths": [str(f_big), str(f_small)], "task": "audit masking", "mode": "skeleton", "budget_tokens": 1200}
    )
    assert res["ok"] is True
    assert "psycho" in res.get("fx", {})
    pf = res["fx"]["psycho"]
    assert set(pf.keys()) == {"masked_bands", "min_smr_db", "crest_factor_db", "regime"}
    assert pf["crest_factor_db"] > 0.0

    # Blind mode: fx.psycho emitted with ZERO filename/symbol leaks outside decode maps
    blind_res = srv.tool_prism_packet(
        {
            "paths": [str(f_big), str(f_small)],
            "task": "audit masking",
            "mode": "skeleton",
            "budget_tokens": 1200,
            "blind": True,
        }
    )
    assert blind_res["ok"] is True
    assert "psycho" in blind_res.get("fx", {})
    scrubbed = {k: v for k, v in blind_res.items() if k not in ("blind_file_map", "blind_ident_map")}
    blob = json.dumps(scrubbed)
    for secret in ("secret_engine", "secret_monolith", "api_contract", "check_sig"):
        assert secret not in blob

    # Tag-team plan.psycho + brief_tokens invariant + positional compat + fault status
    plan = plan_tag_team(
        tmp_path,
        ["secret_engine.py", "api_contract.py"],
        "audit psycho",
        workers=2,
        budget_per_worker=1200,
    )
    assert plan.psycho.get("status") == "ok"
    assert plan.to_dict()["psycho"] == plan.psycho
    for w in plan.workers:
        assert w.brief_tokens == estimate_tokens(w.brief_text)

    with patch("prism.psycho.analyze_psychoacoustic_masking", side_effect=RuntimeError("boom")):
        p_part = plan_tag_team(tmp_path, ["secret_engine.py"], "audit", workers=1, budget_per_worker=1000)
    assert p_part.psycho["status"] == "partial"
    assert p_part.psycho["min_smr_db"] is None
    assert p_part.psycho["crest_factor_db"] is not None

    with (
        patch("prism.psycho.analyze_psychoacoustic_masking", side_effect=RuntimeError("m_boom")),
        patch("prism.psycho.analyze_loudness_dynamics", side_effect=RuntimeError("l_boom")),
    ):
        p_err = plan_tag_team(tmp_path, ["secret_engine.py"], "audit", workers=1, budget_per_worker=1000)
    assert p_err.psycho["status"] == "error"
    assert p_err.psycho["crest_factor_db"] is None

    pos_plan = TagTeamPlan(
        "r", ".", "t", 1, 1, 1, 256, 1, 1, 1.0, 0.0, 0, {}, {}, [], [], {}, {"sel": 1}, {"b0": 1}, {"g": {}}, {"c": 0}, {"k": 1}, {"s": 1}
    )
    assert pos_plan.stoich == {"s": 1}
    assert pos_plan.psycho == {}

    # CLI `prism psycho` / `prism lufs` / invalid budget / missing path / unreadable path
    rc = cli_main(["psycho", str(f_big), str(f_small), "--budget", "500", "--json"])
    assert rc == 0
    cli_out = json.loads(capsys.readouterr().out)
    assert cli_out["ok"] is True
    assert cli_out["budget_allocation"]["allocated_total"] <= 500

    rc_alias = cli_main(["lufs", str(f_big)])
    assert rc_alias == 0
    assert "PRISM PSYCHOACOUSTICS" in capsys.readouterr().out

    with pytest.raises(SystemExit) as exc_b:
        cli_main(["psycho", str(f_big), "--budget", "0"])
    assert exc_b.value.code == 2

    with pytest.raises(SystemExit) as exc_m:
        cli_main(["psycho", str(tmp_path / "missing.py")])
    assert exc_m.value.code == 2

    with patch("os.open", side_effect=PermissionError("denied")):
        rc_err = cli_main(["psycho", str(f_big)])
    assert rc_err == 1
    assert "unreadable" in capsys.readouterr().err.lower()

    # Lazy exports on prism package
    assert len(BARK_BAND_ORDER) == 12
    for sym in (
        "BARK_BAND_ORDER",
        "BandMaskingState",
        "MaskingReport",
        "LoudnessReport",
        "FisherRaoReport",
        "PsychoBudgetReport",
        "schroeder_spreading_db",
        "analyze_psychoacoustic_masking",
        "compute_fisher_rao_distance",
        "analyze_loudness_dynamics",
        "allocate_psychoacoustic_budget",
        "analyze_paths_psycho",
        "format_psycho_report",
    ):
        assert hasattr(prism, sym)


# ---------------------------------------------------------------------------
# 5. Skeptic Audit Regression Tests (v0.13.0 Opus + Astra P1/P2 Hardening)
# ---------------------------------------------------------------------------


def test_skeptic_exact_int_budget_subnormal_loudness_lra_and_spreading() -> None:
    # 1. Exact arbitrary-precision integer budget conservation above 2**53 and 10**308!
    bg_53 = allocate_psychoacoustic_budget({"PROCESS": 2**54}, 2**53 + 3)
    assert bg_53.allocated_total == 2**53 + 3
    assert bg_53.allocated_by_band["PROCESS"] == 2**53 + 3

    bg_18 = allocate_psychoacoustic_budget({"PROCESS": 10**18, "DEVOPS": 10**18}, 10**17 + 9)
    assert bg_18.allocated_total == 10**17 + 9
    assert sum(bg_18.allocated_by_band.values()) == 10**17 + 9

    bg_308 = allocate_psychoacoustic_budget({"PROCESS": 10**308, "DEVOPS": 10**308}, 5)
    assert bg_308.allocated_total == 5
    bg_crit_308 = allocate_psychoacoustic_budget({"UNIT": 15 * 10**307, "MODEL": 10**308}, 7)
    assert bg_crit_308.allocated_total == 7

    # Tiny budget (budget=1..3) still rescues masked band!
    bg_tiny = allocate_psychoacoustic_budget({"TYPES": 20_000, "CONTRACT": 25}, 2)
    assert bg_tiny.allocated_total == 2
    assert bg_tiny.allocated_by_band["CONTRACT"] >= 1
    assert "CONTRACT" in bg_tiny.rescued_bands

    # Immutable mapping on frozen PsychoBudgetReport
    with pytest.raises(TypeError):
        bg_tiny.allocated_by_band["CONTRACT"] = 99  # type: ignore[index]

    # 2. Subnormal loudness [1e-320] & [5e-324] must stay finite (no 1.0/peak_v overflow!)
    for tiny_v in (1e-320, 5e-324):
        lr = analyze_loudness_dynamics([tiny_v])
        assert math.isfinite(lr.rms_tokens) and lr.rms_tokens > 0.0
        assert math.isfinite(lr.integrated_db)
        assert lr.crest_factor_db == 0.0

    # 3. LRA log subtraction stays finite on [1e-300, 1e-300, 1e300]
    lra_rep = analyze_loudness_dynamics([1e-300] * 10 + [1e300] * 10)
    assert math.isfinite(lra_rep.lra_db)
    assert abs(lra_rep.lra_db - 12000.0) < 10.0

    # 4. Spreading function closed-form asymptote: 1.1e307 stays finite; 1e308 raises clean ValueError
    sp_ok = schroeder_spreading_db(1.1e307)
    assert math.isfinite(sp_ok) and sp_ok < -1e308
    with pytest.raises(ValueError, match="overflows"):
        schroeder_spreading_db(1e308)

    # 5. Fisher-Rao [1e308, 1e-308] vs [1, 0] preserves positive distance & clamps disjoint to <= pi
    fr_ext = compute_fisher_rao_distance([1e308, 1e-308], [1.0, 0.0])
    assert fr_ext.fisher_rao_rad > 0.0
    fr_disj = compute_fisher_rao_distance([1.0, 0.0], [0.0, 1.0])
    assert fr_disj.fisher_rao_rad <= math.pi
    assert fr_disj.normalized_distance <= 1.0

    # 6. Strict key validation & finite total rejection
    with pytest.raises(ValueError):
        analyze_psychoacoustic_masking({1: -2})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        analyze_psychoacoustic_masking({"MODEL": 1e308, "DOMAIN": 1e308})
    with pytest.raises(ValueError):
        analyze_loudness_dynamics({1: 5, "b": 5})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        analyze_psychoacoustic_masking({"MODEL": 10}, band_order=iter([]))


def test_skeptic_fifo_nonblocking_walk_and_tag_team_partial_isolation(tmp_path: Path) -> None:
    import os

    # Named pipe (FIFO) in directory must be skipped (NEVER hang read_text!)
    fifo_p = tmp_path / "blocked_pipe.py"
    real_p = tmp_path / "real_mod.py"
    real_p.write_text("def ok():\n    return 1\n", encoding="utf-8")
    if hasattr(os, "mkfifo"):  # Windows has no named pipes in folders
        os.mkfifo(fifo_p)
    rep = analyze_paths_psycho([tmp_path], budget_tokens=500)
    assert rep["ok"] is True
    assert rep["files_analyzed"] == 1
    # Strict JSON serialization with allow_nan=False must succeed!
    json.dumps(rep, allow_nan=False)

    # Loudness failure in plan_tag_team must NOT drop valid masking / MASKED_BAND guards!
    d = tmp_path / "tt_mask"
    d.mkdir()
    big_types = d / "types_giant.py"
    big_types.write_text("\n".join(f"X_{i} = {i}" for i in range(600)) + "\n", encoding="utf-8")
    small_contract = d / "api_contract.py"
    small_contract.write_text("def verify(x):\n    return x\n", encoding="utf-8")
    with patch("prism.psycho.analyze_loudness_dynamics", side_effect=OverflowError("l_boom")):
        p_iso = plan_tag_team(d, ["types_giant.py", "api_contract.py"], "audit", workers=2, budget_per_worker=1200)
    assert p_iso.psycho["status"] == "partial"
    assert p_iso.psycho["active_band_count"] >= 1
    assert p_iso.psycho["crest_factor_db"] is None
    assert p_iso.psycho["min_smr_db"] is not None
    # Newline-safe owned path header check
    for w in p_iso.workers:
        assert w.brief_text.count("# OWNED FILES (exclusive write scope):") == 1
