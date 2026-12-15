"""Unit tests for Prism 12-Band SE EQ, ADSR Envelopes & Cross-Bin Enveloping."""
from __future__ import annotations

import numpy as np
from prism.bands import (
    DEFAULT_MULTIBAND_RACK,
    SE_BIN_KEYS,
    SE_MAJOR_MINOR_PAIRS,
    multiband_compress_bands,
)
from lab.envelope import (
    FORM_MINOR_BANDS,
    PRESET_ENVELOPES,
    RHYTHMIC_PUMP_PATTERNS,
    EQProfile,
    compose_enveloped_handoff,
    cross_envelop_signal,
    evaluate_lifetime_envelope,
    evaluate_rhythmic_pump,
    measure_lshape_efficiency,
    sidechain_compress_signal,
    sidechain_duck_bands,
    soft_saturate_bands,
)


def test_twelve_band_se_spectrum_is_six_major_minor_interface_pairs():
    assert len(SE_MAJOR_MINOR_PAIRS) == 6
    assert len(SE_BIN_KEYS) == 12
    assert "MODEL" in SE_BIN_KEYS and "TYPES" in SE_BIN_KEYS
    assert "INTEGRATION" in SE_BIN_KEYS and "UNIT" in SE_BIN_KEYS
    assert "PROCESS" in SE_BIN_KEYS and "DEVOPS" in SE_BIN_KEYS


def test_lshape_attenuation_beats_rectangular_bounding_box():
    # Realistic multi-layer token weights where giant doc/neighbor boxes inflate rectangular area
    raw_tokens = {
        "MODEL": 8_000,
        "TYPES": 2_000,
        "CONTROLLER": 10_000,
        "CONTRACT": 2_500,
        "VIEW": 5_000,
        "INTERACTION": 55_000,   # giant design/frontend monolith
        "UNIT": 6_000,
        "INTEGRATION": 20_000,
        "DOMAIN": 12_000,
        "ARCH": 30_000,
        "PROCESS": 15_000,
        "DEVOPS": 103_000,       # giant infrastructure monolith
    }
    # L-shaped UI/API fix: edit VIEW + CONTROLLER at 1.0, stub CONTRACT/TYPES/UNIT at 0.2, mute DEVOPS/PROCESS
    eq = EQProfile(
        "ui_api_lshape",
        {
            "CONTROLLER": 1.0,
            "CONTRACT": 0.2,
            "VIEW": 1.0,
            "INTERACTION": 0.1,
            "TYPES": 0.2,
            "UNIT": 0.2,
            "DOMAIN": 0.2,
        },
    )
    eff = measure_lshape_efficiency(raw_tokens, eq)
    assert eff["vs_full_ratio"] >= 8.0
    assert eff["vs_box_ratio"] >= 3.0


def test_adsr_two_stroke_envelope_mutes_devops_at_attack_and_swells_at_release():
    steps = evaluate_lifetime_envelope(PRESET_ENVELOPES["two_stroke_feature"], steps=(0.05, 0.50, 0.95))
    attack, sustain, release = steps
    assert attack.phase == "attack"
    assert attack.gains["DOMAIN"] >= 0.8
    assert attack.gains["DEVOPS"] <= 0.1
    assert attack.gains["PROCESS"] <= 0.1

    assert sustain.phase == "sustain"
    assert sustain.gains["MODEL"] >= 0.8
    assert sustain.gains["UNIT"] >= 0.8

    assert release.phase == "release"
    assert release.gains["DEVOPS"] >= 0.9
    assert release.gains["INTEGRATION"] >= 0.9


def test_cross_bin_enveloping_produces_emergent_sidebands_with_less_mass_than_flat_sum():
    t = np.linspace(0, 1, 256, endpoint=False)
    # Slow domain contour (2 Hz) + fine clutter (45 Hz) modulating a pure UI carrier (24 Hz)
    modulator = np.cos(2 * np.pi * 2 * t) + 0.35 * np.sin(2 * np.pi * 45 * t)
    carrier = np.sin(2 * np.pi * 24 * t)

    res = cross_envelop_signal(modulator, carrier, modulator_band="DOMAIN", carrier_band="VIEW", depth=0.9)
    assert res.mass_compression > 1.5
    assert res.sideband_novelty > 0.10  # emergent sidebands at 24 +/- 2 Hz!

    handoff = compose_enveloped_handoff(
        modulator_band="MODEL",
        carrier_band="VIEW",
        contour_invariants=("zero-net credited items show neutral state", "never divide by zero quantity"),
        carrier_goal="Render crisp status badge for credited vs overbilled rows",
    )
    assert "[ENVELOPE MODEL -> VIEW]" in handoff
    assert "do not load raw `MODEL` implementation" in handoff


def test_sidechain_compression_ducks_pad_on_transient_and_releases_cleanly():
    # Key transient ("kick") hits in frames 20..30, quiet before and after
    key = np.zeros(100)
    key[20:30] = 1.0
    pad = np.ones(100)

    sc = sidechain_compress_signal(key, pad, threshold=0.2, ratio=8.0, attack=0.8, release=0.15)
    assert sc.peak_duck_db < -10.0
    # Ducked sharply during kick, recovered back near 1.0 by frame 90
    assert sc.gain_reduction_curve[25] < 0.25
    assert sc.gain_reduction_curve[90] > 0.95

    ducked = sidechain_duck_bands(
        {"UNIT": 0.8, "MODEL": 1.0, "DEVOPS": 1.0, "ARCH": 1.0},
        key_bands=("UNIT",),
        transient_strength=1.0,
    )
    assert ducked["UNIT"] == 1.0
    assert ducked["DEVOPS"] <= 0.20 and ducked["ARCH"] <= 0.20


def test_multiband_compression_hard_limits_bloated_low_bands_while_preserving_contracts():
    raw = {
        "CONTRACT": 2_800,    # below threshold -> 100% preserved!
        "TYPES": 2_500,       # below threshold -> 100% preserved!
        "MODEL": 12_000,      # moderate 3:1 compression
        "DEVOPS": 103_000,    # giant monolith -> hard limited!
        "INTERACTION": 55_000,
    }
    mb = multiband_compress_bands(raw, rack=DEFAULT_MULTIBAND_RACK)
    assert mb.per_band_compressed["CONTRACT"] == 2_800
    assert mb.per_band_compressed["TYPES"] == 2_500
    assert mb.per_band_compressed["DEVOPS"] <= 3_500
    assert mb.overall_ratio >= 6.0


def test_soft_saturate_bands_is_smooth_monotone_and_bounded():
    raw = {
        "CONTRACT": 2_200,
        "MODEL": 14_000,
        "DEVOPS": 80_000,
    }
    # At warmth=0.0, matches dry multiband_compress_bands
    dry_sat = soft_saturate_bands(raw, rack=DEFAULT_MULTIBAND_RACK, warmth=0.0)
    mb = multiband_compress_bands(raw, rack=DEFAULT_MULTIBAND_RACK)
    assert dry_sat.per_band_saturated == dict(mb.per_band_compressed)
    assert all(g == 0.0 for g in dry_sat.per_band_harmonic_glow.values())

    # At warmth=0.6, never exceeds raw or band ceiling, and emits positive harmonic glow on compressed bands
    warm_sat = soft_saturate_bands(raw, rack=DEFAULT_MULTIBAND_RACK, drive=1.4, warmth=0.6)
    for band, r_tok in raw.items():
        ceil_tok = DEFAULT_MULTIBAND_RACK[band].ceiling_tokens
        assert 1 <= warm_sat.per_band_saturated[band] <= min(r_tok, ceil_tok)
    assert warm_sat.per_band_harmonic_glow["DEVOPS"] > warm_sat.per_band_harmonic_glow["CONTRACT"] > 0.0

    # Strictly non-decreasing across increasing raw load (smooth tanh transfer curve)
    loads = [500, 2_000, 6_000, 12_000, 24_000, 60_000]
    outs = [soft_saturate_bands({"MODEL": x}, drive=1.3, warmth=0.6).per_band_saturated["MODEL"] for x in loads]
    assert outs == sorted(outs) and outs[-1] <= DEFAULT_MULTIBAND_RACK["MODEL"].ceiling_tokens


def test_rhythmic_pump_patterns_exempt_form_bands_and_support_ghost_and_polyrhythm():
    assert set(RHYTHMIC_PUMP_PATTERNS.keys()) == {
        "bar_breathing", "ghost_key", "fast_triage", "slow_refactor", "polyrhythmic",
    }

    # Slow refactor keeps FORM_MINOR_BANDS pinned warm even while Major/background pads duck deep
    slow = evaluate_rhythmic_pump("slow_refactor", steps=16, key_band="MODEL", exempt_form=True)
    assert len(slow) == 16
    assert any(st.gain_reduction_db < -4.0 for st in slow)
    for st in slow:
        for fb in FORM_MINOR_BANDS:
            assert st.gains[fb] >= RHYTHMIC_PUMP_PATTERNS["slow_refactor"].form_floor

    # When exempt_form=False, Form bands DO duck along with pads
    slow_unpinned = evaluate_rhythmic_pump("slow_refactor", steps=16, key_band="MODEL", exempt_form=False)
    assert min(st.gains["CONTRACT"] for st in slow_unpinned) < 0.7

    # Ghost key ducks competing bands including key_band without forcing key_band up to 1.0
    ghost = evaluate_rhythmic_pump("ghost_key", steps=16, key_band="MODEL", base_gains={k: 0.7 for k in SE_BIN_KEYS})
    assert min(st.gains["MODEL"] for st in ghost) < 0.55

    # Polyrhythmic splits cross-pulsed ARCH/DEVOPS from 4-grid VIEW/CONTROLLER
    poly = evaluate_rhythmic_pump("polyrhythmic", steps=16, key_band="MODEL")
    assert any(abs(st.gains["ARCH"] - st.gains["VIEW"]) > 0.05 for st in poly)

