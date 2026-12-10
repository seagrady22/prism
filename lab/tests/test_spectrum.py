"""Unit tests for Prism core token spectroscopy and translation phase-delta math."""
from __future__ import annotations

import json
import random
from lab.spectrum import (
    BAND_SCHEMES,
    assess_rework_risk,
    assess_slice_rework_risk,
    classify_bands,
    compute_phase_delta,
    extract_phase_chords,
    filter_semantic_tokens,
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


def test_seven_band_roygbiv_and_twelve_pole_semantic_classification_and_null():
    code = (
        "def sidechain_compress_signal(key: Sequence[float], ratio: float = 6.0) -> SidechainResult:\n"
        "    threshold = 0.25\n"
        "    if ratio <= threshold:\n"
        "        raise ValueError('OOM_DEADLOCK')\n"
        "    return SidechainResult(key, ratio + 1.0)\n"
    ) * 12
    toks = tokenize(code)

    # 7-band ROYGBIV optical split
    b7, _ = classify_bands(toks, resolution=7)
    by_tok7 = dict(zip(toks, b7))
    assert set(b7) <= set(BAND_SCHEMES[7])
    assert by_tok7["("] == "red"
    assert by_tok7["<="] == "orange" and by_tok7["+"] == "orange"
    assert by_tok7["def"] == "amber" and by_tok7["return"] == "amber"
    assert by_tok7["0.25"] == "green" and by_tok7["6.0"] == "green"
    assert by_tok7["Sequence"] == "cyan" and by_tok7["SidechainResult"] == "cyan"
    assert by_tok7["sidechain_compress_signal"] == "blue"
    assert by_tok7["threshold"] == "violet" and by_tok7["OOM_DEADLOCK"] == "violet"

    # 12-pole semantic prime basis (TWELVE_BASES / p=2..37)
    b12, _ = classify_bands(toks, resolution=12)
    by_tok12 = dict(zip(toks, b12))
    assert set(b12) <= set(BAND_SCHEMES[12])
    assert by_tok12["threshold"] == "BND"
    assert by_tok12["6.0"] == "MAG" and by_tok12["ratio"] == "MAG"
    assert by_tok12["OOM_DEADLOCK"] == "ERR" and by_tok12["raise"] == "ERR"

    # Shuffled null control remains flat ~1.00 across populated bands at both 7 and 12 resolutions
    shuf = list(toks)
    random.Random(7).shuffle(shuf)
    for res in (7, 12):
        spec = octave_spectrum(shuf, resolution=res)
        assert set(spec.keys()) == set(BAND_SCHEMES[res])
        vals = [
            v for row in spec.values() for oct_k in ("2-4", "4-8", "8-16", "16-32")
            if (v := row.get(oct_k)) is not None
        ]
        assert vals and 0.80 <= (sum(vals) / len(vals)) <= 1.20


def test_strip_layout_and_rework_risk_separates_branching_temporal_code_from_schemas():
    # High-rework pattern: heavy SEP (if/else/split/filter) + ORD (time/step/order/sequence) + END (none/drop/stop) with thin BND
    messy = (
        "def replay_window(rows, order_idx):\n"
        "    for step in range(order_idx):\n"
        "        if split_flag or not filter_day:\n"
        "            if time_delta < next_step:\n"
        "                drop_row = None\n"
        "                stop_and_drain(step)\n"
        "        else:\n"
        "            slice_seq = prev_order\n"
    ) * 8

    # Low-rework pattern: strong BND (dataclass/schema/types/limits/contracts) + MAG/TRU
    clean_schema = (
        "@dataclass(frozen=True)\n"
        "class ContractSpec:\n"
        "    schema_limit: int = 100\n"
        "    type_bound: float = 0.25\n"
        "    rule_ceiling: int = 4000\n"
        "    protocol_frame: str = 'v1'\n"
        "    valid_signal: bool = True\n"
    ) * 8

    raw_toks = tokenize(messy)
    sem_toks = filter_semantic_tokens(raw_toks)
    assert len(sem_toks) < len(raw_toks)
    b_pure, _ = classify_bands(raw_toks, resolution=12, strip_layout=True)
    assert len(b_pure) == len(sem_toks)

    r_messy = assess_rework_risk(messy, path="api/services/replay.py")
    r_clean = assess_rework_risk(clean_schema, path="api/schemas/contract.py")
    assert r_messy.rework_ratio > r_clean.rework_ratio * 3.0
    assert r_messy.risk_tier == "high"
    assert r_clean.risk_tier == "low"
    assert r_clean.recommended_preset == "lean_pocket"
    assert r_messy.recommended_preset in ("seam_shield", "decompressed_focus")

    # Active ringing forces surgical_duck regardless of static ratio
    r_ring = assess_rework_risk(clean_schema, path="api/schemas/contract.py", ringing=True)
    assert r_ring.risk_tier == "high" and r_ring.recommended_preset == "surgical_duck"

    # Multi-file slice inherits hotspot peak risk
    slice_risk = assess_slice_rework_risk({
        "api/schemas/contract.py": clean_schema,
        "api/services/replay.py": messy,
    })
    assert slice_risk.risk_tier == "high"
    assert slice_risk.per_file_ratios["api/services/replay.py"] > slice_risk.per_file_ratios["api/schemas/contract.py"]
