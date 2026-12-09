"""Unit tests for Prism core token spectroscopy and translation phase-delta math."""
from __future__ import annotations

import json
import random
from prism import (
    compute_phase_delta,
    extract_phase_chords,
    octave_spectrum,
    tokenize,
)


def test_shuffled_null_is_flat_white_gas_and_yields_zero_chords():
    code = (
        "def parse_route(req, hdr, path):\n    route_key = normalize_prefix(path, hdr)\n    return dispatch_table[route_key]\n" * 10
        + "def compute_invoice(qty, rate, tax):\n    invoice_net = apply_discount(qty, rate)\n    return ledger_total(invoice_net, tax)\n" * 10
        + "def cluster_fft(signal, win, hop):\n    spectral_bins = complex_dft(signal, win)\n    return phase_chord(spectral_bins, hop)\n" * 10
    )
    toks = tokenize(code)
    shuf = list(toks)
    random.Random(42).shuffle(shuf)

    spec_shuf = octave_spectrum(shuf)
    for band in ("red", "amber", "violet"):
        for oct_key in ("2-4", "4-8", "8-16", "16-32", "32-64"):
            v = spec_shuf[band][oct_key]
            assert v is not None and 0.70 <= v <= 1.30, f"Shuffled {band}[{oct_key}]={v}"

    assert extract_phase_chords(shuf, k_bins=6) == []
    real_chords = extract_phase_chords(toks, k_bins=6)
    assert len(real_chords) == 3


def test_json_records_form_hyperuniform_crystal():
    rows = [{"id": f"e_{i}", "service": f"w-{i % 3}", "latency": 10 + i, "ok": True} for i in range(40)]
    toks = tokenize(json.dumps(rows, indent=2))
    spec = octave_spectrum(toks)
    # Long-wavelength Red syntax power collapses near zero (hyperuniform crystal)
    assert spec["red"]["128-512"] is not None and spec["red"]["128-512"] < 0.05


def test_phase_delta_detects_orthogonal_governance_rotation():
    intent = (
        "Study token spectrograms and find patterns across frequencies. "
        "Separate raw white light streams into conceptual color bands to compress "
        "data into a common semantic language at any resolution."
    )
    aligned = (
        "Analyze token spectrograms across frequency bands, separate conceptual "
        "colors from raw streams, and compress data into a common semantic language."
    )
    rotated = (
        "Take the ticket from the backlog on main. Read the rules first. "
        "Work on a fresh branch and worktree with no env. Never open, print, cat, "
        "grep, or attach real records. Stop at the gate, commit, push, no landing, "
        "no deploy, no secret, and build nothing outside the bounds."
    )

    rep_aligned = compute_phase_delta(intent, aligned)
    rep_rotated = compute_phase_delta(intent, rotated)

    assert rep_aligned.channel_rotation_deg < 25.0
    assert rep_rotated.channel_rotation_deg > 75.0
    assert rep_aligned.polarity_b > 0.0
    assert rep_rotated.polarity_b < -0.5
    assert rep_rotated.signal_to_overhead_db_b < rep_rotated.signal_to_overhead_db_a - 15.0
