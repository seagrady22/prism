"""Tests for Self-Healing Double Helix with Free Movement Inside Fixed 90° Intervals (`prism/helix_self_heal.py`)."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import random

from prism.helix import run_double_helix
from prism.helix_recursive import MODEL_ROSTER
from prism.helix_self_heal import (
    SelfHealPolicy,
    build_quadrant_corridors,
    corridor_index_for_angle,
    format_self_heal_report,
    self_heal_helix_ring,
)


def _synthetic_peak_eval(az_deg: float) -> dict:
    """Synthetic speaker field with sharp peaks OFF exact 0/90/180/270 corners (at 35°, 130°, 215°, 310°)."""
    az = az_deg % 360.0
    peaks = [
        (35.0, "mod_q0.py"),
        (130.0, "mod_q1.py"),
        (215.0, "mod_q2.py"),
        (310.0, "mod_q3.py"),
    ]
    best_f = None
    best_dist = 999.0
    for p_az, fname in peaks:
        d = min(abs(az - p_az), 360.0 - abs(az - p_az))
        if d < best_dist:
            best_dist = d
            best_f = fname
    card = max(0.05, 1.0 - best_dist / 60.0)
    active = [best_f] if best_dist <= 22.0 else []
    return {"azimuth_deg": az, "cardioid_response": round(card, 4), "active_files": active}


def test_free_motion_within_fixed_90_deg_intervals_finds_off_axis_peaks() -> None:
    corridors = build_quadrant_corridors(4, origin_deg=0.0, wall_margin_deg=5.0)
    assert len(corridors) == 4
    assert [c.width_deg for c in corridors] == [90.0, 90.0, 90.0, 90.0]

    # Start agents rigidly on 0°, 90°, 180°, 270° (all in dead zones >22° away from the 35/130/215/310 peaks!)
    rigid_slots = [
        {"slot_id": f"Q{i}", "partner": "claude", "azimuth_deg": float(i * 90), "ok": True}
        for i in range(4)
    ]
    res = self_heal_helix_ring(
        rigid_slots,
        eval_fn=_synthetic_peak_eval,
        origin_deg=0.0,
        policy=SelfHealPolicy(corridor_width_deg=90.0, wall_margin_deg=5.0, probe_step_deg=3.0),
    )
    assert res["ok"] is True
    assert res["self_healed"] is True
    assert res["corridors_covered"] == 4
    # Rigid corners hit 0 peaks; free movement inside fixed 90° corridors captures ALL 4 peaks!
    assert res["unique_files_before"] == 0
    assert res["unique_files_after"] == 4
    assert res["coverage_gain_files"] == 4

    # Every agent stays strictly inside its own fixed 90° interval AND locks near its peak!
    expected_peaks = [35.0, 130.0, 215.0, 310.0]
    for i, sl in enumerate(res["slots"]):
        assert corridor_index_for_angle(sl["azimuth_deg"], origin_deg=0.0, num_corridors=4) == i
        assert abs(sl["azimuth_deg"] - expected_peaks[i]) <= 3.0
        assert sl["active_files"] == [f"mod_q{i}.py"]

    txt = format_self_heal_report(res)
    assert "Self-Heal Ring" in txt and "FREE_CORRIDOR_SEEK" in txt


def test_quadrant_collision_migration_and_cross_family_respawn_and_aperture_fallback() -> None:
    pool = [asdict(m) for m in MODEL_ROSTER]

    # 1. Phase collapse (Q1 collided into Q0 at 20°) + Q2 timed out -> self-heal migrates Q1 & respawns Q2 cross-family!
    wounded = [
        {"slot_id": "Q0", "model_alias": "astra", "family": "openai", "partner": "codex", "azimuth_deg": 35.0, "cardioid_response": 0.95, "ok": True},
        {"slot_id": "Q1", "model_alias": "opus", "family": "anthropic", "partner": "claude", "observed_angle_deg": 20.0, "azimuth_deg": 20.0, "cardioid_response": 0.4, "ok": True},
        {"slot_id": "Q2", "model_alias": "neon", "family": "google", "partner": "agy", "azimuth_deg": 215.0, "status": "TIMEOUT", "ok": False},
        {"slot_id": "Q3", "model_alias": "sonnet", "family": "anthropic", "partner": "claude", "azimuth_deg": 310.0, "cardioid_response": 0.9, "ok": True},
    ]
    healed = self_heal_helix_ring(
        wounded,
        eval_fn=_synthetic_peak_eval,
        origin_deg=0.0,
        model_pool=pool,
        rng=random.Random(12),
    )
    assert healed["ok"] is True
    assert healed["corridors_covered"] == 4
    actions = [a["action"] for a in healed["heal_actions"]]
    assert "RESPAWN_CROSS_FAMILY" in actions
    assert "QUADRANT_MIGRATE" in actions
    # Q2's replacement must be from a different family than failed neon (google) AND its 180° antipode Q0 (openai) -> anthropic!
    q2 = next(s for s in healed["slots"] if s["slot_id"] == "Q2")
    assert q2["status"] == "RESPAWNED"
    assert q2["family"] == "anthropic"
    # Q1 migrated into the vacant Q1 corridor!
    q1 = next(s for s in healed["slots"] if s["slot_id"] == "Q1")
    assert q1["corridor_index"] == 1

    # 2. Aperture fallback when model_pool is empty: 4 -> 3 surviving agents smoothly re-space to 120° corridors!
    fallback = self_heal_helix_ring(
        wounded,
        eval_fn=_synthetic_peak_eval,
        origin_deg=0.0,
        model_pool=(),
        policy=SelfHealPolicy(enable_respawn=False, enable_aperture_fallback=True),
    )
    assert fallback["ok"] is True
    assert fallback["total_corridors"] == 3
    assert fallback["corridors_covered"] == 3
    assert fallback["corridor_width_deg"] == 120.0
    assert any(a["action"] == "APERTURE_REBALANCE" for a in fallback["heal_actions"])


def test_double_helix_cli_integration_with_self_heal(tmp_path: Path) -> None:
    from tests.test_helix import _make_demo_git_repo

    repo = _make_demo_git_repo(tmp_path)
    res = run_double_helix(
        repo,
        partners="claude,codex",
        models=4,
        self_heal=True,
        corridor_margin_deg=5.0,
        include_working_tree=False,
    )
    assert res["ok"] is True
    sh = res["helix_geometry"]["self_heal"]
    assert sh is not None
    assert sh["ok"] is True
    assert sh["corridors_covered"] == 4
    assert sh["corridor_width_deg"] == 90.0
    assert all(c["corridor_bounds_deg"] is not None for c in res["helix_geometry"]["slot_vbap_cones"])


def test_helix_corridors_ac_parity_with_self_heal_engine() -> None:
    from fractions import Fraction
    from prism import ac

    ac_path = Path(__file__).resolve().parents[1] / "lab" / "cartography" / "laws" / "helix_corridors.ac"
    dom, laws = ac.parse(ac_path.read_text(encoding="utf-8"))
    assert dom == "helix_corridors"
    prog = ac.compile_release(laws)
    comp = ac.rule_compression(prog, laws)
    assert comp["memorizing_outputs"] == []
    assert prog["outputs"]["aperture_spacing"]["form"] == "rational"
    assert prog["outputs"]["stepped_angle"]["form"] == "mod_affine"
    assert prog["outputs"]["winding_delta"]["form"] == "div_affine"

    # Unseen 5-agent aperture predicted exactly; 0-agent pole fails closed to unknown
    assert ac.assess(prog, {"active_agents": 5}, laws)["predicted"]["aperture_spacing"] == Fraction(72)
    assert "aperture_spacing" in ac.assess(prog, {"active_agents": 0}, laws)["unknown"]

    # Live 36-corridor parity check against build_quadrant_corridors()
    for origin in (0, 17, 45):
        for margin in (0, 5, 12):
            corridors = build_quadrant_corridors(4, origin_deg=float(origin), wall_margin_deg=float(margin))
            for c in corridors:
                rep = ac.assess(prog, {"origin": origin, "quadrant": c.index, "margin": margin}, laws)
                out = {**rep["verified"], **rep["predicted"]}
                assert round(float(out["corridor_low"]) % 360.0, 4) == c.safe_min_deg
                assert round(float(out["corridor_high"]) % 360.0, 4) == c.safe_max_deg
                assert round(float(out["corridor_width"]), 4) == round(c.width_deg - 2.0 * margin, 4)


def test_self_heal_wrap360_zero_deg_migration_and_double_antipode_respawn() -> None:
    import pytest
    from prism.helix_self_heal import _wrap_360

    # 1. Half-open [0, 360) invariant holds even for tiny negative floats, and rejects NaN/Inf
    assert _wrap_360(-1e-6) == 0.0
    assert _wrap_360(360.0) == 0.0
    with pytest.raises(ValueError, match="finite"):
        _wrap_360(float("nan"))

    # 2. observed_angle_deg == 0.0 is NOT falsy-dropped during QUADRANT_MIGRATE logging
    zero_collided = [
        {"slot_id": "Q0", "model_alias": "astra", "family": "openai", "azimuth_deg": 30.0, "cardioid_response": 0.9, "ok": True},
        {"slot_id": "Q1", "model_alias": "opus", "family": "anthropic", "observed_angle_deg": 0.0, "azimuth_deg": 120.0, "cardioid_response": 0.2, "ok": True},
        {"slot_id": "Q2", "model_alias": "neon", "family": "google", "azimuth_deg": 210.0, "cardioid_response": 0.9, "ok": True},
        {"slot_id": "Q3", "model_alias": "sol", "family": "openai", "azimuth_deg": 300.0, "cardioid_response": 0.9, "ok": True},
    ]
    res_z = self_heal_helix_ring(zero_collided, eval_fn=_synthetic_peak_eval, origin_deg=0.0)
    mig = next(a for a in res_z["heal_actions"] if a["action"] == "QUADRANT_MIGRATE")
    assert mig["from_deg"] == 0.0

    # 3. Simultaneous antipodal failure (Q0 + Q2 both fail) still preserves cross-family antipodal diversity!
    pool = [asdict(m) for m in MODEL_ROSTER]
    for seed in range(20):
        both_dead = [
            {"slot_id": "Q0", "model_alias": "astra", "family": "openai", "azimuth_deg": 35.0, "status": "TIMEOUT", "ok": False},
            {"slot_id": "Q1", "model_alias": "opus", "family": "anthropic", "azimuth_deg": 130.0, "ok": True},
            {"slot_id": "Q2", "model_alias": "neon", "family": "google", "azimuth_deg": 215.0, "status": "TIMEOUT", "ok": False},
            {"slot_id": "Q3", "model_alias": "sol", "family": "openai", "azimuth_deg": 310.0, "ok": True},
        ]
        res_d = self_heal_helix_ring(both_dead, eval_fn=_synthetic_peak_eval, model_pool=pool, rng=random.Random(seed))
        q0 = next(s for s in res_d["slots"] if s["slot_id"] == "Q0")
        q2 = next(s for s in res_d["slots"] if s["slot_id"] == "Q2")
        assert q0["family"] != q2["family"], f"Simultaneous antipode respawn picked same family on seed={seed}"
