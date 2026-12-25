"""Tests for Reiss & McPherson DSP Effects (`prism.dsp_fx`) + MCP integration."""
from __future__ import annotations

from pathlib import Path
import pytest

from prism.dsp_fx import (
    _event_elevation_z,
    _return_to_threshold_excess_db,
    _soft_knee_gain,
    apply_anti_alias_oversample,
    apply_cross_adaptive_unmask,
    apply_lookahead_soft_knee,
    apply_split_band_deesser,
    comb_notch_note,
    doppler_trajectory_shift,
    measure_event_slew,
    measure_imd_crosstalk,
    mid_side_encode,
    solve_vbap_3d,
    vocoder_cross_synth,
)
from prism.mcp_server import PrismMCPServer, SecurityError
from prism.skeleton import CompressedEvent, CompressedSkeleton, compress_skeleton, extract_skeleton
from prism.synth import format_delay_tap


HIGH_SLEW_PY = '''\
import os
import ctypes

def flat_label(name: str) -> str:
    """Linear formatter with zero branches or mutations."""
    prefix = "APP"
    mid = name.strip()
    suffix = "OK"
    out = f"{prefix}-{mid}-{suffix}"
    return out

def dangerous_ffi_commit(rows: list[dict], lib_handle: object, dry_run: bool = False) -> int:
    """High-slew branch + guard + mutation FFI boundary."""
    if not rows:
        raise ValueError("empty rows")
    if lib_handle is None:
        return -1
    committed = 0
    for row in rows:
        if row.get("amount", 0) < 0:
            raise ValueError("negative amount")
        if dry_run or os.environ.get("APP_DRY_RUN"):
            continue
        assert row.get("job_id"), "missing job_id"
        if ctypes.c_void_p(0).value is None:
            # UPDATE billing_ledger COMMIT
            committed += 1
    return committed
'''

SIBLING_A_PY = '''\
import hashlib
import math
from pathlib import Path

def shared_checksum(data: bytes) -> str:
    h = hashlib.sha256(data).hexdigest()
    return h[:16]

def compute_rate(hours: float, base: float) -> float:
    if hours <= 0:
        return 0.0
    return round(hours * base, 2)

def unique_a_helper(x: int) -> int:
    return x * 2 + 1
'''

SIBLING_B_PY = '''\
import hashlib
import math
from pathlib import Path
import json

def shared_checksum(data: bytes) -> str:
    h = hashlib.sha256(data).hexdigest()
    return h[:16]

def compute_rate(hours: float, base: float) -> float:
    if hours <= 0:
        return 0.0
    ot = max(0.0, hours - 8.0) * base * 0.5
    return round(hours * base + ot, 2)

def unique_b_serializer(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True)
'''

TEST_MODULATOR_PY = '''\
import pytest
from impl import compute_rate

def test_compute_rate_overtime():
    assert compute_rate(10.0, 100.0) == 1100.0
    assert compute_rate(0.0, 100.0) == 0.0
'''

CARRIER_IMPL_PY = '''\
import os
import ctypes

def compute_rate(hours: float, base: float) -> float:
    if hours <= 0:
        return 0.0
    ot = max(0.0, hours - 8.0) * base * 0.5
    return round(hours * base + ot, 2)

def format_banner(title: str) -> str:
    return f"=== {title} ==="

def untested_rollback_guard(tx_id: str, force: bool = False) -> bool:
    if not tx_id:
        raise ValueError("tx_id required")
    if not force and os.environ.get("LOCK_TX"):
        return False
    assert len(tx_id) >= 4
    if tx_id.startswith("BAD"):
        raise RuntimeError("ROLLBACK DELETE failed")
    return True
'''


# ---------------------------------------------------------------------------
# Ch. 6: Anti-Aliasing Oversampling Filter
# ---------------------------------------------------------------------------


def test_anti_alias_detects_high_slew_and_oversamples() -> None:
    evs = extract_skeleton(HIGH_SLEW_PY, "billing.py")
    by_leaf = {ev.event_id.split("::", 1)[-1]: ev for ev in evs}
    flat_slew = measure_event_slew(by_leaf["flat_label"], HIGH_SLEW_PY)
    hot_slew = measure_event_slew(by_leaf["dangerous_ffi_commit"], HIGH_SLEW_PY)

    assert not flat_slew["nyquist_exceeded"]
    assert hot_slew["nyquist_exceeded"]
    assert hot_slew["slew_rate"] > flat_slew["slew_rate"]

    # Force both down to addr and run Anti-Aliasing Oversampling Filter
    forced = CompressedSkeleton(
        events=tuple(CompressedEvent(ev, "addr", ev.addr_tokens, "multiband_limit") for ev in evs),
        raw_total_tokens=sum(ev.raw_tokens for ev in evs),
        compressed_total_tokens=sum(ev.addr_tokens for ev in evs),
        compression_ratio=2.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=False,
    )
    rebuilt, info = apply_anti_alias_oversample(
        forced,
        {"billing.py": HIGH_SLEW_PY},
        task="audit dangerous_ffi_commit",
        headroom_tokens=500,
    )
    assert info["oversampled"] >= 1
    assert any("dangerous_ffi_commit" in eid for eid in info["oversampled_ids"])
    modes = {ce.event.event_id.split("::", 1)[-1]: ce.mode for ce in rebuilt.events}
    assert modes["dangerous_ffi_commit"] in ("stub", "full")
    assert modes["flat_label"] == "addr"


# ---------------------------------------------------------------------------
# Ch. 4: Cross-Adaptive Unmasking EQ
# ---------------------------------------------------------------------------


def test_cross_adaptive_unmask_notches_colliding_companion_band() -> None:
    src_a = "\n\n".join(
        f"def primary_fn_{i}(x: int) -> int:\n    val = x + {i}\n    return val * 2 + {i}\n"
        for i in range(10)
    )
    src_b = "\n\n".join(
        f"def companion_fn_{i}(y: int) -> int:\n    val = y + {i}\n    return val * 3 + {i}\n"
        for i in range(10)
    )
    evs_a = extract_skeleton(src_a, "app/billing/primary.py")
    evs_b = extract_skeleton(src_b, "app/billing/companion.py")
    items = [CompressedEvent(ev, "full", ev.raw_tokens, "multiband_fit") for ev in (*evs_a, *evs_b)]
    comp = CompressedSkeleton(
        events=tuple(items),
        raw_total_tokens=sum(c.tokens_used for c in items),
        compressed_total_tokens=sum(c.tokens_used for c in items),
        compression_ratio=1.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=True,
    )
    unmasked, info = apply_cross_adaptive_unmask(
        comp,
        anchor_path="app/billing/primary.py",
        task="fix primary_fn_0",
        collision_floor_tokens=80,
    )
    assert info["notched_events"] > 0
    assert info["tokens_unmasked"] > 0
    assert info["colliding_bands"]
    # Dominant anchor file stays untouched while companion colliding band gets notched
    assert all(ce.mode == "full" for ce in unmasked.events if ce.event.path == "app/billing/primary.py")
    assert any(ce.reason == "unmask_notch" for ce in unmasked.events if ce.event.path == "app/billing/companion.py")


# ---------------------------------------------------------------------------
# Ch. 5: Lookahead Soft-Knee Compressor
# ---------------------------------------------------------------------------


def test_soft_knee_curve_continuity_and_prevents_starvation() -> None:
    # Continuous soft-knee gain curve (Reiss & McPherson Ch. 5 Eq. 5.6-5.8)
    assert _soft_knee_gain(0.5, threshold=1.0, ratio=4.0, knee=0.25) == 1.0
    g_mid = _soft_knee_gain(1.0, threshold=1.0, ratio=4.0, knee=0.25)
    g_high = _soft_knee_gain(3.0, threshold=1.0, ratio=4.0, knee=0.25)
    assert 0.85 < g_mid < 1.0
    assert 0.30 < g_high < g_mid

    bloated = "\n\n".join(
        f"def giant_helper_{i}(a: int, b: int) -> int:\n    res = a * {i + 1} + b\n    return res + {i}\n"
        for i in range(25)
    )
    lean = "def critical_hook(x: int) -> int:\n    return x + 42\n"
    evs = [*extract_skeleton(bloated, "bloated.py"), *extract_skeleton(lean, "lean.py")]
    comp = CompressedSkeleton(
        events=tuple(CompressedEvent(ev, "full", ev.raw_tokens, "multiband_fit") for ev in evs),
        raw_total_tokens=sum(ev.raw_tokens for ev in evs),
        compressed_total_tokens=sum(ev.raw_tokens for ev in evs),
        compression_ratio=1.0,
        per_band_raw={},
        per_band_compressed={},
        sidechain_active=True,
    )
    compressed, sk = apply_lookahead_soft_knee(comp, budget_tokens=320, task="check critical_hook")
    assert sk["active"] is True
    assert sk["gain_reduction_db"] > 0.0
    assert sk["demoted_events"] > 0
    # Lean file stays full (not starved), bloated file takes the gain reduction
    lean_modes = [ce.mode for ce in compressed.events if ce.event.path == "lean.py"]
    assert lean_modes == ["full"]
    assert "bloated.py" in sk["per_file_gr_db"]


# ---------------------------------------------------------------------------
# Ch. 10: Mid/Side (M/S) Matrix via prism_packet(mode="mid_side")
# ---------------------------------------------------------------------------


def test_mcp_packet_mid_side_matrix(tmp_path: Path) -> None:
    p_a = tmp_path / "mod_a.py"
    p_b = tmp_path / "mod_b.py"
    p_a.write_text(SIBLING_A_PY, encoding="utf-8")
    p_b.write_text(SIBLING_B_PY, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    res = srv.tool_prism_packet(
        {
            "paths": [str(p_a), str(p_b)],
            "task": "compare compute_rate across mod_a and mod_b",
            "mode": "mid_side",
            "budget_tokens": 1200,
        }
    )
    assert res["ok"] is True
    assert res["mode"] == "mid_side"
    assert res["shared_imports"] == 3
    assert res["shared_identical_blocks"] == 1
    assert res["shared_divergent_symbols"] == 1
    assert 0.0 < res["stereo_width"] < 1.0
    assert "MID · Identical `shared_checksum`" in res["packet"]
    assert "MID · Shared Contract `compute_rate`" in res["packet"]
    assert "+    ot = max(0.0, hours - 8.0)" in res["packet"]
    assert "unique_a_helper" in res["packet"]
    assert "unique_b_serializer" in res["packet"]

    with pytest.raises(ValueError, match="at least 2 paths"):
        srv.tool_prism_packet({"paths": [str(p_a)], "task": "single", "mode": "mid_side"})


# ---------------------------------------------------------------------------
# Ch. 8-9 Channel Vocoder + Ch. 7 Ring-Mod Difference Sideband
# ---------------------------------------------------------------------------


def test_mcp_packet_vocoder_and_ring_diff_untested(tmp_path: Path) -> None:
    p_test = tmp_path / "test_impl.py"
    p_impl = tmp_path / "impl.py"
    p_test.write_text(TEST_MODULATOR_PY, encoding="utf-8")
    p_impl.write_text(CARRIER_IMPL_PY, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    res = srv.tool_prism_packet(
        {
            "paths": [str(p_test), str(p_impl)],
            "task": "verify overtime calculation",
            "mode": "vocoder",
            "budget_tokens": 1200,
        }
    )
    assert res["ok"] is True
    assert res["mode"] == "vocoder"
    assert res["excited_full"] >= 1
    assert "compute_rate" in res["packet"]
    # High-slew untested_rollback_guard must surface in Ring-Mod difference sideband (f_carrier - f_modulator)
    untested_ids = [r["event_id"] for r in res["ring_diff_untested"]]
    assert any("untested_rollback_guard" in eid for eid in untested_ids)
    assert "@ring_diff_untested" in res["packet"]

    # Single-file vocoder mode uses task as spectral modulator cleanly
    single = srv.tool_prism_packet(
        {
            "paths": [str(p_impl)],
            "task": "compute_rate overtime hours",
            "mode": "vocoder",
            "budget_tokens": 800,
        }
    )
    assert single["ok"] is True
    assert single["modulator"] == "task_envelope"


# ---------------------------------------------------------------------------
# Ch. 11 Convolution Repo IR + Ch. 2-3 IIR Comb Notch + Ch. 10 Doppler Shift
# ---------------------------------------------------------------------------


def test_spectrum_closure_emits_repo_ir_and_slew(tmp_path: Path) -> None:
    p_test = tmp_path / "test_billing.py"
    p_impl = tmp_path / "billing.py"
    p_test.write_text(TEST_MODULATOR_PY, encoding="utf-8")
    p_impl.write_text(HIGH_SLEW_PY, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    spec = srv.tool_prism_spectrum({"paths": [str(p_test), str(p_impl)], "closure": True})
    assert spec["ok"] is True
    assert "repo_ir" in spec
    ir = spec["repo_ir"]
    assert ir["ir_tokens"] <= 160
    assert ir["recommended_fx"] == "vocoder"
    assert "@repo_ir[" in ir["ir_prompt"]
    billing_entry = next(f for f in spec["files"] if Path(f["path"]).name == "billing.py")
    assert billing_entry["nyquist_hotspots"] >= 1
    assert billing_entry["max_slew_rate"] >= 0.30


def test_session_comb_notch_and_doppler_trajectory_shift(tmp_path: Path) -> None:
    p_impl = tmp_path / "billing.py"
    p_impl.write_text(HIGH_SLEW_PY + "\n\n" + SIBLING_A_PY, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    started = srv.tool_prism_session({"op": "start", "paths": [str(p_impl)], "task": "trace billing"})
    sid = started["session_id"]

    # Turn 2: touch flat_label + send boilerplate status line
    boiler = "STATUS: running full verification gate across billing module"
    d1 = srv.tool_prism_session(
        {"op": "delta", "session_id": sid, "focus_cue_ids": ["flat_label"], "note": boiler}
    )
    assert d1["prefix_intact"] is True
    assert d1["comb_cancelled_lines"] == 0
    assert any("flat_label" in r["event_id"] for r in d1["doppler"]["blue_shifted"])

    # Turn 3: move focus to dangerous_ffi_commit, repeat boilerplate -> IIR Comb Notch cancels it!
    d2 = srv.tool_prism_session(
        {
            "op": "delta",
            "session_id": sid,
            "focus_cue_ids": ["dangerous_ffi_commit"],
            "note": f"{boiler}\nNEW: inspecting FFI boundary now",
        }
    )
    assert d2["prefix_intact"] is True
    assert d2["comb_cancelled_lines"] == 1
    assert "@comb_notch[cancelled=1" in d2["delta_text"]

    # Turn 4: stay on dangerous_ffi_commit -> flat_label is now age >= 2 turns -> RED-SHIFTED!
    d3 = srv.tool_prism_session(
        {"op": "delta", "session_id": sid, "focus_cue_ids": ["dangerous_ffi_commit"]}
    )
    assert d3["prefix_intact"] is True
    blue = d3["doppler"]["blue_shifted"]
    red = d3["doppler"]["red_shifted"]
    assert any("dangerous_ffi_commit" in r["event_id"] and r["shift_factor"] > 1.0 for r in blue)
    assert any("flat_label" in r["event_id"] and r["shift_factor"] < 1.0 for r in red)

    # Pure unit check on comb_notch_note & doppler_trajectory_shift
    seen: set[str] = set()
    t1, c1 = comb_notch_note("A sufficiently long repeated status message line", seen)
    t2, c2 = comb_notch_note("A sufficiently long repeated status message line", seen)
    assert c1 == 0 and c2 == 1 and "@comb_notch" in t2

    state: dict[str, int] = {"a": 1}
    dop = doppler_trajectory_shift(4, ["b"], state)
    assert dop["blue_shifted"][0]["shift_factor"] > 1.0
    assert dop["red_shifted"][0]["event_id"] == "a"
    assert dop["red_shifted"][0]["shift_factor"] < 1.0


# ---------------------------------------------------------------------------
# Ch. 12 (pp. 293-304) & Ch. 8/11: De-Esser Gate, Dynamic EQ, Parallel Upward,
# Ducked Reverb, Schroeder Mutually-Prime Tap & Norris-Eyring RT60
# ---------------------------------------------------------------------------


def test_ch12_deesser_gate_waterfill_and_reverb_ducking(tmp_path: Path) -> None:
    # Monolith with 60 irrelevant constants/helpers + 1 lean companion with the target loader
    consts = "\n".join(f"_CONST_{i} = {i}" for i in range(30))
    helpers = "\n\n".join(
        f"def unrelated_helper_{i}(x: int) -> int:\n    return x + {i}\n" for i in range(40)
    )
    monolith = (
        f"{consts}\n\n{helpers}\n\n"
        "def check_vendor_key(a: str) -> str:\n    return a.strip().lower()\n\n"
        "def match_duplicate_invoice(a: str, b: str) -> bool:\n    return check_vendor_key(a) == check_vendor_key(b)\n"
    )
    lean = (
        "def find_native_lib(name: str) -> str:\n    return f'/lib/{name}'\n\n"
        "def load_native_lib(name: str) -> object:\n    return find_native_lib(name)\n"
    )
    p_mono = tmp_path / "double_pay.py"
    p_lean = tmp_path / "_native_loader.py"
    p_mono.write_text(monolith, encoding="utf-8")
    p_lean.write_text(lean, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    tight = srv.tool_prism_packet(
        {
            "paths": [str(p_mono), str(p_lean)],
            "task": "check match_duplicate_invoice and load_native_lib",
            "budget_tokens": 900,
        }
    )
    assert tight["ok"] is True
    fx = tight["fx"]
    assert fx["deesser_gate"]["gated_events"] > 0
    # Water-filling anti-punching: lean companion takes 0.0 dB GR and keeps real signatures!
    assert "_native_loader.py" not in fx.get("soft_knee", {}).get("per_file_gr_db", {})
    assert "## _native_loader.py" in tight["packet"]
    assert any(
        ("::load_native_lib" in ln or "::find_native_lib" in ln) and (":stub]" in ln or ":full]" in ln)
        for ln in tight["packet"].splitlines()
    )

    # Reverb Ducking (p. 303): generous budget opens strictly higher duck_gain than tight saturated budget
    generous = srv.tool_prism_packet(
        {
            "paths": [str(p_mono), str(p_lean)],
            "task": "check match_duplicate_invoice and load_native_lib",
            "budget_tokens": 6000,
        }
    )
    assert generous["fx"]["reverb_halo"]["hop1"] >= 1
    assert generous["fx"]["reverb_halo"]["duck_gain"] > tight["fx"]["reverb_halo"]["duck_gain"]


def test_ch12_dynamic_eq_schroeder_prime_tap_and_norris_eyring_rt60(tmp_path: Path) -> None:
    # Schroeder mutually-prime delay taps: D=4 primary & D=7p secondary (gcd(4,7)==1)
    assert format_delay_tap(3, "abcdef12", "task=test") is None
    t4 = format_delay_tap(4, "abcdef12", "task=test")
    t7 = format_delay_tap(7, "abcdef12", "task=test")
    assert t4 is not None and "@delay_tap[D=4, turn=4," in t4
    assert t7 is not None and "@delay_tap[D=7p, turn=7," in t7

    # Norris-Eyring RT60 & absorption alpha in Repo IR
    p_a = tmp_path / "mod_a.py"
    p_b = tmp_path / "mod_b.py"
    p_a.write_text(SIBLING_A_PY, encoding="utf-8")
    p_b.write_text(SIBLING_B_PY, encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    spec = srv.tool_prism_spectrum({"paths": [str(p_a), str(p_b)], "closure": True})
    ir = spec["repo_ir"]
    assert 0.15 <= ir["absorption_alpha"] <= 0.95
    assert ir["rt60_hops"] > 0.0
    assert "rt60=" in ir["ir_prompt"]
    assert ir["ir_tokens"] <= 160

    # Direct unit test on apply_split_band_deesser
    evs = extract_skeleton(SIBLING_A_PY, "mod_a.py")
    comp = compress_skeleton(evs)
    rebuilt, gated, meta = apply_split_band_deesser(comp, budget_tokens=40, task="compute_rate")
    assert meta["tokens_saved"] >= 0
    assert isinstance(gated, list)
    assert rebuilt.compressed_total_tokens <= comp.compressed_total_tokens


def test_ch9_ambisonic_bformat_wxyz_and_steering(tmp_path: Path) -> None:
    p_a = tmp_path / "mod_a.py"
    p_b = tmp_path / "mod_b.py"
    p_ffi = tmp_path / "_native_mod.py"
    p_test = tmp_path / "test_mod.py"
    p_a.write_text(SIBLING_A_PY, encoding="utf-8")
    p_b.write_text(SIBLING_B_PY, encoding="utf-8")
    p_ffi.write_text(HIGH_SLEW_PY, encoding="utf-8")
    p_test.write_text(TEST_MODULATOR_PY, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    all_paths = [str(p_a), str(p_b), str(p_ffi), str(p_test)]

    # 1. Lateral diff steering (Y lobe) + FFI downward elevation (-Z lobe)
    res_ffi = srv.tool_prism_packet(
        {
            "paths": all_paths,
            "task": "compare compute_rate drift across siblings and audit ctypes FFI native memory",
            "mode": "ambisonic",
            "budget_tokens": 1400,
        }
    )
    assert res_ffi["ok"] is True
    assert res_ffi["mode"] == "ambisonic"
    assert res_ffi["packet_tokens"] <= 1450
    bf = res_ffi["bformat"]
    assert bf["W"] > 0.0
    assert 0.0 <= bf["diffuseness"] <= 1.0
    assert bf["steer_azimuth_deg"] == 60.0
    assert bf["steer_elevation_deg"] == -45.0
    assert bf["shared_identical_blocks"] >= 1
    assert bf["divergent_diffs"] >= 1
    assert len(bf["speaker_ring"]) == 4
    assert "## W · Shared Imports" in res_ffi["packet"]
    assert "## Y · Lateral Divergence Lobe" in res_ffi["packet"]
    assert "### Y · Divergent `compute_rate`" in res_ffi["packet"]

    # 2. Upward elevation steering (+Z contracts/tests lobe)
    res_up = srv.tool_prism_packet(
        {
            "paths": all_paths,
            "task": "verify test oracle contract invariant for overtime",
            "mode": "ambisonic",
            "budget_tokens": 1400,
        }
    )
    assert res_up["ok"] is True
    assert res_up["bformat"]["steer_azimuth_deg"] == 0.0
    assert res_up["bformat"]["steer_elevation_deg"] == 45.0
    assert "+Z(contracts/tests)" in res_up["bformat"]["steer_mode"]

    # 3. Ch. 8 p. 211 Chirp bin-crossing tracker in doppler_trajectory_shift
    state: dict[str, int] = {}
    band_ref: list[str] = []
    ev_bands = {"a::fn1": "TESTS", "b::fn2": "FFI"}
    d1 = doppler_trajectory_shift(2, ["a::fn1"], state, event_bands=ev_bands, last_band_ref=band_ref)
    assert "chirp_crossing" not in d1
    d2 = doppler_trajectory_shift(3, ["b::fn2"], state, event_bands=ev_bands, last_band_ref=band_ref)
    assert d2["chirp_crossing"] == {"from_band": "TESTS", "to_band": "FFI", "phase_reset_guard": True}

    # 4. Ch. 9 Eq. 9.9-9.12 3D VBAP constant-power invariant (sum g^2 == 1.0)
    trip = bf["vbap_triplet"]
    assert 1 <= len(trip) <= 3
    power_sum = sum(r["gain"] ** 2 for r in trip)
    assert abs(power_sum - 1.0) < 1e-2
    assert "VBAP=[" in res_ffi["packet"]

    exact_vbap = solve_vbap_3d(
        {"x_spk": (1.0, 0.0, 0.0), "y_spk": (0.0, 1.0, 0.0), "z_spk": (0.0, 0.0, 1.0)},
        (0.6, 0.8, 0.0),
    )
    gains = {r["file"]: r["gain"] for r in exact_vbap}
    assert abs(gains["x_spk"] - 0.6) < 1e-3
    assert abs(gains["y_spk"] - 0.8) < 1e-3
    assert abs(sum(r["gain"] ** 2 for r in exact_vbap) - 1.0) < 1e-3


def test_ch7_imd_crosstalk_and_ch6_return_to_threshold(tmp_path: Path) -> None:
    # Ch. 6 Eq. 6.18 Return-to-threshold detector: zero below T, exact dB excess above T
    assert _return_to_threshold_excess_db(0.5, threshold=1.0) == 0.0
    assert _return_to_threshold_excess_db(1.0, threshold=1.0) == 0.0
    assert abs(_return_to_threshold_excess_db(2.0, threshold=1.0) - 6.021) < 0.01

    # Ch. 7 Eq. 7.12-7.15 IMD Cross-Talk: two UNRELATED high-slew files collide non-harmonically
    p1 = tmp_path / "billing_commit.py"
    p2 = tmp_path / "gps_flush.py"
    p1.write_text(HIGH_SLEW_PY, encoding="utf-8")
    p2.write_text(CARRIER_IMPL_PY, encoding="utf-8")

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    spec = srv.tool_prism_spectrum({"paths": [str(p1), str(p2)], "closure": True})
    imd = spec["imd_crosstalk"]
    assert imd["imd_risk"] > 0.0
    assert imd["non_harmonic_pairs"]

    # Harmonic pair (direct call edge between dangerous_ffi_commit -> untested_rollback_guard)
    # eliminates that pair from non-harmonic IMD and strictly lowers total imd_risk!
    assert any(
        "dangerous_ffi_commit" in (p["a"] + p["b"]) and "untested_rollback_guard" in (p["a"] + p["b"])
        for p in imd["non_harmonic_pairs"]
    )
    caller_src = HIGH_SLEW_PY.replace("return committed", "return untested_rollback_guard('TX01')")
    evs_h = [*extract_skeleton(caller_src, "a.py"), *extract_skeleton(CARRIER_IMPL_PY, "b.py")]
    imd_harm = measure_imd_crosstalk(evs_h, {"a.py": caller_src, "b.py": CARRIER_IMPL_PY})
    assert imd_harm["imd_risk"] < imd["imd_risk"]
    assert not any(
        "dangerous_ffi_commit" in (p["a"] + p["b"]) and "untested_rollback_guard" in (p["a"] + p["b"])
        for p in imd_harm["non_harmonic_pairs"]
    )


def test_imd_single_file_domination_and_generic_leaf_stoplist() -> None:
    def _hot_fn(name: str, extra: int = 0) -> str:
        guards = "\n".join(f"    if x == {k}: raise ValueError('bad {k}')" for k in range(4 + extra))
        return f"def {name}(x: int, h: object) -> int:\n{guards}\n    assert h is not None\n    # UPDATE COMMIT\n    return x\n"

    # File A has 14 very hot functions; File B has 1 moderately hot function -> must NOT be starved!
    src_a = "\n\n".join(_hot_fn(f"mono_hot_{i}", extra=3) for i in range(14))
    src_b = _hot_fn("companion_commit", extra=0)
    evs = [*extract_skeleton(src_a, "monolith.py"), *extract_skeleton(src_b, "companion.py")]
    imd = measure_imd_crosstalk(evs, {"monolith.py": src_a, "companion.py": src_b})
    assert imd["imd_risk"] > 0.0
    assert any("companion_commit" in (p["a"] + p["b"]) for p in imd["non_harmonic_pairs"])

    # Generic leaf name `main` in two unrelated files must NOT be treated as a shared harmonic contract!
    src_m1 = _hot_fn("main", extra=1)
    src_m2 = _hot_fn("main", extra=1)
    evs_m = [*extract_skeleton(src_m1, "svc_a.py"), *extract_skeleton(src_m2, "svc_b.py")]
    imd_m = measure_imd_crosstalk(evs_m, {"svc_a.py": src_m1, "svc_b.py": src_m2})
    assert imd_m["imd_risk"] > 0.0
    assert any("svc_a.py::main" in (p["a"], p["b"]) and "svc_b.py::main" in (p["a"], p["b"]) for p in imd_m["non_harmonic_pairs"])


def test_vbap_degenerate_inputs_and_threshold_doppler_guards(tmp_path: Path) -> None:
    # Exact VBAP flags fallback=False with tight constant-power sum(g^2)==1
    exact = solve_vbap_3d(
        {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)},
        (0.6, 0.8, 0.0),
    )
    assert all(r["fallback"] is False for r in exact)
    assert abs(sum(r["gain"] ** 2 for r in exact) - 1.0) < 1e-3

    # Coplanar speakers, zero target, and NaN target all trigger explicit fallback=True with constant power
    coplanar = {"a": (1.0, 0.0, 0.0), "b": (0.0, 1.0, 0.0), "c": (-1.0, 0.0, 0.0)}
    for tgt in ((0.0, 0.0, 1.0), (0.0, 0.0, 0.0), (float("nan"), 1.0, 0.0)):
        fb = solve_vbap_3d(coplanar, tgt)
        assert fb and all(r["fallback"] is True for r in fb)
        assert abs(sum(r["gain"] ** 2 for r in fb) - 1.0) < 1e-3

    # Invalid threshold <= 0 and c_turns <= 0 raise ValueError
    with pytest.raises(ValueError, match="threshold"):
        _return_to_threshold_excess_db(2.0, threshold=0.0)
    with pytest.raises(ValueError, match="threshold"):
        _return_to_threshold_excess_db(2.0, threshold=-0.5)
    with pytest.raises(ValueError, match="c_turns"):
        doppler_trajectory_shift(2, ["a.py::fn"], {}, c_turns=0.0)

    # Filename `latest.py` must NOT be misclassified as a +Z test file
    latest_evs = extract_skeleton("def compute_latest(x: int) -> int:\n    return x + 1\n", "pkg/latest.py")
    assert _event_elevation_z(latest_evs[0], "def compute_latest(x: int) -> int:\n    return x + 1\n") < 0.65

    # Stale path matching requires normalized full-path match (no blind suffix collision)
    dop = doppler_trajectory_shift(
        2,
        ["pkg/hours.py::paid_hours"],
        {"pkg/hours.py::paid_hours": 1},
        stale_paths=["other/hours.py"],
    )
    assert "sonic_boom_collisions" not in dop

    # Ambisonic mode strictly enforces Blue-Team deny-list and root confinement
    (tmp_path / "ok.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    (tmp_path / ".envrc").write_text("export SECRET=1\n", encoding="utf-8")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    with pytest.raises(SecurityError):
        srv.tool_prism_packet({"paths": [str(tmp_path / "ok.py"), str(tmp_path / ".envrc")], "task": "audit", "mode": "ambisonic"})


# ---------------------------------------------------------------------------
# Prompt & Conversation DSP: Fuzzy Mid/Side Prose Clustering + Prose Vocoder
# ---------------------------------------------------------------------------


def test_mid_side_fuzzy_prose_clustering_collapses_daily_checkins(tmp_path: Path) -> None:
    day1 = """# Open items 2026-12-12

## Estimating catalog to object storage, piece: push decision
The estimating breakdown archive holds twelve customer spreadsheets waiting for mirror verification.
Catalog parser checks every sheet header and skips malformed rows fail-closed before uploading.
Waiting on owner approval for the final mirror push.

## Time review equipment column (TICKET-402), pre-deploy questions
Operator equipment selector in api/routers/time_review.py displays vehicle class beside shift hours.
Passkey guard remains disabled on time review per policy while payroll routes stay protected.
Two minor formatting issues remain in the mobile responsive drawer.
"""
    day2 = """# Open items 2026-12-13 (Sunday)

## Estimating catalog archive to object storage, push decision
The estimating breakdown archive holds twelve customer spreadsheets waiting for mirror verification.
Catalog parser checks every sheet header and skips malformed rows fail-closed before uploading.
Owner requested a quick sample count before approving the final mirror push.

## Time review equipment column (TICKET-402), open questions
Operator equipment selector in api/routers/time_review.py displays vehicle class beside shift hours.
Passkey guard remains disabled on time review per policy while payroll routes stay protected.
Mobile responsive drawer formatting was fixed and verified on viewport width.

## Brand new Monday gate ticket
Check nightly build runner queue after Postgres migration upgrade completes.
"""
    p1 = tmp_path / "open_2026-12-12.md"
    p2 = tmp_path / "open_2026-12-13.md"
    p1.write_text(day1, encoding="utf-8")
    p2.write_text(day2, encoding="utf-8")

    # End-to-end through PrismMCPServer prism_packet(mode="mid_side")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    res = srv.tool_prism_packet(
        {
            "paths": [str(p1), str(p2)],
            "task": "daily delta between 12-12 and 12-13",
            "mode": "mid_side",
            "budget_tokens": 1500,
        }
    )
    assert res["ok"] is True
    assert res["fuzzy_mid_clusters"] >= 2
    assert res["mid_tokens"] > 0
    assert res["stereo_width"] < 0.90
    assert "MID · Fuzzy Baseline" in res["packet"]
    assert "jaccard=" in res["packet"]
    assert "Brand new Monday gate ticket" in res["packet"]

    # Disabling fuzzy clustering via Python API falls back cleanly to exact-only matching
    s1 = extract_skeleton(day1, "open_2026-12-12.md")
    s2 = extract_skeleton(day2, "open_2026-12-13.md")
    exact_only = mid_side_encode(
        {"open_2026-12-12.md": day1, "open_2026-12-13.md": day2},
        {"open_2026-12-12.md": s1, "open_2026-12-13.md": s2},
        fuzzy_mid_threshold=0.0,
        budget_tokens=1500,
    )
    assert exact_only["fuzzy_mid_clusters"] == 0
    assert "MID · Fuzzy Baseline" not in exact_only["packet"]
    assert res["mid_tokens"] > exact_only["mid_tokens"]


def test_vocoder_prose_carrier_finds_files_in_windows_spelling() -> None:
    diff = "--- a/src/Pay/Rates.cs\n+++ b/src/Pay/Rates.cs\n@@ -1 +1 @@\n-40\n+42\n"

    def strongest(document: str, modulator: str = "", task: str = "") -> float:
        story = f"# Ticket\n\n## Scope\nLook at {document} first.\n"
        events = extract_skeleton(story, "story.md")
        res = vocoder_cross_synth("landed.diff", modulator, [], {"story.md": story}, events, task=task, carrier_mode="prose")
        return max((row["excitation"] for row in res["top_resonances"]), default=0.0)

    windows, linux, only_words = r"src\Pay\Rates.cs", "src/Pay/Rates.cs", "src Pay Rates.cs"
    assert strongest(windows, diff) == strongest(linux, diff) > strongest(only_words, diff)
    assert strongest(linux, task=windows) == strongest(linux, task=linux) > strongest(linux, task=only_words)


def test_vocoder_prose_carrier_audits_prompt_against_diff(tmp_path: Path) -> None:
    landed_diff = """--- a/api/routers/time_review.py
+++ b/api/routers/time_review.py
@@ -10,4 +10,9 @@
+def compute_equipment_col(row: dict) -> str:
+    if not row.get("vehicle_id"):
+        return ""
+    return f"{row['vehicle_class']} #{row['vehicle_id']}"
--- a/api/services/hidden_guard.py
+++ b/api/services/hidden_guard.py
@@ -1,2 +1,6 @@
+def enforce_clock_invariant(shift_start: str, tz_name: str) -> bool:
+    if not tz_name:
+        raise ValueError("missing timezone")
+    return True
"""
    prompt_story = """# TICKET-402 Equipment Column Fix

## Target Scope and Bounds
Update `api/routers/time_review.py` and `compute_equipment_col` to render vehicle class beside the unit number.
Done when: real-week fixture shows operator equipment with pytest passing.
Never touch billing_engine.py and never re-add passkey guard on time review routes.

## Unrelated Office Chatter
Remember to order coffee filters and check the breakroom microwave before Friday lunch.
Also compare three ergonomic desk chairs for the front reception hallway.
"""
    diff_p = tmp_path / "landed.diff"
    story_p = tmp_path / "story_402.md"
    diff_p.write_text(landed_diff, encoding="utf-8")
    story_p.write_text(prompt_story, encoding="utf-8")

    # Direct Python API (auto-detects prose carrier for .md)
    diff_evs = extract_skeleton(landed_diff, "landed.diff")
    story_evs = extract_skeleton(prompt_story, "story_402.md")
    res = vocoder_cross_synth(
        "landed.diff",
        landed_diff,
        diff_evs,
        {"story_402.md": prompt_story},
        story_evs,
        task="audit prompt against landed diff",
        budget_tokens=1200,
    )
    assert res["carrier_mode"] == "prose"
    assert res["excited_full"] >= 1
    assert res["gated_events"] >= 1
    assert "prose_audit" in res
    audit = res["prose_audit"]
    assert audit["prompt_excitation_pct"] > 0.0
    assert audit["unexcited_waste_events"] >= 1
    assert audit["unexcited_waste_tokens"] > 0
    assert audit["negative_bounds_count"] >= 2
    # Diff-modified unmentioned file/function MUST surface in prompt_blind_spots
    assert any("hidden_guard.py" in bs for bs in audit["prompt_blind_spots"])
    assert any("enforce_clock_invariant" in bs for bs in audit["prompt_blind_spots"])
    assert "@prompt_blind_spots" in res["packet"]
    assert "Target Scope and Bounds" in res["packet"]
    assert "coffee filters" not in res["packet"]

    # Invalid carrier_mode raises ValueError
    with pytest.raises(ValueError, match="carrier_mode"):
        vocoder_cross_synth(
            "landed.diff", landed_diff, diff_evs, {"story_402.md": prompt_story}, story_evs, carrier_mode="bogus"
        )

    # End-to-end through PrismMCPServer prism_packet(mode="vocoder")
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    mcp_res = srv.tool_prism_packet(
        {
            "paths": [str(diff_p), str(story_p)],
            "task": "audit TICKET-402 prompt against landed diff",
            "mode": "vocoder",
            "budget_tokens": 1200,
        }
    )
    assert mcp_res["ok"] is True
    assert mcp_res["carrier_mode"] == "prose"
    assert mcp_res["excited_full"] >= 1
    assert mcp_res["prose_audit"]["prompt_blind_spot_count"] >= 1


def test_cross_synth_readout_fixes(tmp_path: Path) -> None:
    """Regression suite for cross-language Mid/Side, Vocoder ranking/ring_diff, and xray graph_spectrum."""
    # 1. Comment/copyright banners & preprocessor-only blocks must NEVER falsely collide as identical Mid
    cpp_a = tmp_path / "pacer.cpp"
    c_b = tmp_path / "evict.c"
    cpp_a.write_text(
        "// Copyright (c) 2026 Example Corp. All rights reserved.\n"
        "// SPDX-License-Identifier: BSD-3-Clause\n\n"
        "int token_bucket_accumulate(int rate, int elapsed, int burst) {\n"
        "    int tokens = rate * elapsed;\n"
        "    if (tokens > burst) return burst;\n"
        "    return tokens;\n"
        "}\n",
        encoding="utf-8",
    )
    c_b.write_text(
        "/* Copyright (c) 2026 Another Project */\n"
        "#define EVPOOL_SIZE 16\n"
        "#define EVICTION_LIMIT_US 500\n\n"
        "int perform_evictions(int tenacity, int used_mem, int max_mem) {\n"
        "    if (used_mem <= max_mem) return 0;\n"
        "    int limit = tenacity * 50;\n"
        "    if (limit > EVICTION_LIMIT_US) limit = EVICTION_LIMIT_US;\n"
        "    return limit;\n"
        "}\n",
        encoding="utf-8",
    )
    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])
    ms = srv.tool_prism_packet(
        {
            "paths": [str(cpp_a), str(c_b)],
            "task": "shared core vs orthogonal sideband",
            "mode": "mid_side",
            "budget_tokens": 1500,
        }
    )
    assert ms["shared_identical_blocks"] == 0
    assert 0.0 <= ms["spectral_cosine"] <= 1.0
    assert abs((1.0 - ms["spectral_cosine"]) - ms["spectral_distance"]) < 1e-3
    assert "duty_cycle_pacing" in ms["shared_motifs"]
    assert "Cross-Language Spectral & Motif Contrast" in ms["packet"]

    # 2. Vocoder ring_diff_untested prefers real stateful functions over tiny 3-line branchy leaf helpers
    go_carr = tmp_path / "sublist.go"
    go_carr.write_text(
        "package server\n\n"
        "func tinyLeaf(a, b, c int) bool {\n"
        "    if a > 0 && b > 0 || c < 0 { return true }\n"
        "    return false\n"
        "}\n\n"
        "func complexSublistMatch(subject string, cache map[string]int, gen uint64, lock bool) int {\n"
        "    if subject == \"\" { return -1 }\n"
        "    if v, ok := cache[subject]; ok && gen > 0 {\n"
        "        return v\n"
        "    }\n"
        "    acc := 0\n"
        "    for i := 0; i < len(subject); i++ {\n"
        "        if subject[i] == '.' {\n"
        "            acc += 1\n"
        "        } else if subject[i] == '*' {\n"
        "            acc += 2\n"
        "        } else if subject[i] == '>' {\n"
        "            if lock { return acc + 10 }\n"
        "            return acc + 5\n"
        "        }\n"
        "    }\n"
        "    if lock && gen == 0 { return -2 }\n"
        "    cache[subject] = acc\n"
        "    return acc\n"
        "}\n",
        encoding="utf-8",
    )
    voc = srv.tool_prism_packet(
        {
            "paths": [str(cpp_a), str(go_carr)],
            "task": "cross-modulate pacer onto sublist",
            "mode": "vocoder",
            "budget_tokens": 1500,
        }
    )
    assert voc["ring_diff_untested"]
    assert voc["ring_diff_total"] >= len(voc["ring_diff_untested"])
    assert isinstance(voc.get("top_resonances"), list)
    assert "complexSublistMatch" in voc["ring_diff_untested"][0]["event_id"]
    assert voc["ring_diff_untested"][0]["slew_energy"] > 0.0
    for rd in voc["ring_diff_untested"]:
        if rd["excitation"] > 0.0:
            assert rd["sideband_kind"] != "strict_zero"
    # License/doc headers & imports must be gated out of vocoder resonance
    assert "__doc__" not in voc["packet"]
    assert "::imports" not in voc["packet"]

    # 3. prism_spectrum(audit="xray") emits graph_spectrum with Fiedler lambda_1, eigengap K*, cycles, primary_oscillator
    go_a = tmp_path / "raft.go"
    go_b = tmp_path / "log.go"
    go_c = tmp_path / "node.go"
    go_a.write_text(
        "package raft\nfunc RaftStep(l *RaftLog) int {\n    return l.CommitWatermark()\n}\n",
        encoding="utf-8",
    )
    go_b.write_text(
        "package raft\ntype RaftLog struct { committed int }\nfunc (l *RaftLog) CommitWatermark() int {\n    return RaftStep(l) + l.committed\n}\n",
        encoding="utf-8",
    )
    go_c.write_text(
        "package raft\nfunc NodeRun(l *RaftLog) int {\n    return RaftStep(l) + l.CommitWatermark()\n}\n",
        encoding="utf-8",
    )
    sp = srv.tool_prism_spectrum(
        {"paths": [str(go_a), str(go_b), str(go_c)], "depth": 1, "closure": True, "audit": "xray"}
    )
    gs = sp["audit"]["graph_spectrum"]
    assert gs["graph_basis"] == "files"
    assert gs["lcc_size"] == 3
    assert gs["fiedler_lambda_1"] > 0.0
    assert gs["eigengap_k"] >= 2
    assert gs["dependency_cycles_count"] >= 1
    assert gs["dependency_cycles"][0]["members"]
    assert gs["dependency_cycles"][0]["weakest_cut"] is not None
    assert gs["primary_oscillator"] is not None
    assert "untested_hubs" in gs
    assert "symbol_fiedler_lambda_1" in gs

    # 4. prism_hydrate accepts L-prefixed line ranges matching prism_packet/prism_spectrum span output
    hyd_l = srv.tool_prism_hydrate({"path": str(go_a), "lines": ["L1-L3"]})
    assert hyd_l["ok"] is True
    assert hyd_l["spans"][0]["start_line"] == 1 and hyd_l["spans"][0]["end_line"] == 3

