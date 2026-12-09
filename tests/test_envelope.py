"""Unit tests for Prism 12-Band SE EQ, ADSR Envelopes & Cross-Bin Enveloping."""
from __future__ import annotations

import numpy as np
from prism.envelope import (
    PRESET_ENVELOPES,
    SE_BIN_KEYS,
    SE_MAJOR_MINOR_PAIRS,
    EQProfile,
    compose_enveloped_handoff,
    cross_envelop_signal,
    evaluate_lifetime_envelope,
    measure_lshape_efficiency,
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
