"""Unit tests for Prism core token spectroscopy and translation phase-delta math."""
from __future__ import annotations

import json
import random
from lab.spectrum import (
    BAND_SCHEMES,
    assess_rework_risk,
    assess_slice_rework_risk,
    classify_bands,
    compute_asymmetric_diff_distortion,
    compute_phase_delta,
    extract_phase_chords,
    filter_semantic_tokens,
    measure_carrier_payload_ringing,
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


def test_latex_atomic_tokenization_12pole_mapping_and_python_escape_safety():
    # Single-letter Python escapes (\n, \t, \d) must NOT merge into LaTeX commands
    py_str = r'pat = "\n\t\d+"'
    py_toks = tokenize(py_str)
    assert "\\n" not in py_toks and "\\t" not in py_toks and "\\d" not in py_toks

    # LaTeX commands tokenize atomically and map to true optical & 12-pole semantic atoms
    tex = (
        r"\begin{requirement} "
        r"\forall x \in \mathcal{D} \implies \neg\exists y \notin \mathcal{D} \vdash \top \neq \bot "
        r"\lambda z \mapsto \sum_i z_i "
        r"\end{requirement}"
    )
    toks = tokenize(tex)
    assert "\\forall" in toks and "\\implies" in toks and "\\begin" in toks and "\\end" in toks
    assert "\\" not in toks

    # 4-band keeps structural/math commands in amber and domain identifiers in violet (exceptions: \bot -> violet)
    b4, _ = classify_bands(toks, resolution=4)
    by4 = dict(zip(toks, b4))
    assert by4["\\begin"] == "amber"
    assert by4["\\forall"] == "amber"
    assert by4["\\bot"] == "violet"
    assert by4["requirement"] == "violet"

    # 7-band routes math operators to orange, layout commands to amber, \mathcal to cyan, \bot to violet
    b7, _ = classify_bands(toks, resolution=7)
    by7 = dict(zip(toks, b7))
    assert by7["\\forall"] == "orange"
    assert by7["\\implies"] == "orange"
    assert by7["\\begin"] == "amber"
    assert by7["\\mathcal"] == "cyan"
    assert by7["\\bot"] == "violet"

    # strip_layout=True drops \begin / \end while keeping semantic math operators in 12-pole space
    sem = filter_semantic_tokens(toks)
    assert "\\begin" not in sem and "\\end" not in sem
    assert "\\forall" in sem and "\\implies" in sem and "\\vdash" in sem and "\\bot" in sem
    b12, _ = classify_bands(toks, resolution=12, strip_layout=True)
    by12 = dict(zip(sem, b12))
    assert by12["\\forall"] == "BND" and by12["\\in"] == "BND"
    assert by12["\\notin"] == "SEP" and by12["\\neg"] == "SEP" and by12["\\neq"] == "SEP"
    assert by12["\\lambda"] == "TRN" and by12["\\implies"] == "TRN" and by12["\\mapsto"] == "TRN"
    assert by12["\\vdash"] == "TRU" and by12["\\top"] == "TRU"
    assert by12["\\bot"] == "ERR"
    assert by12["\\sum"] == "MAG"


def test_carrier_payload_ringing_separates_rabbit_hole_from_convergent_chain():
    # Cyclic 6-round rabbit hole: same failure payload repeats at fixed cadence
    rhd = "\n".join(
        rf"\round{{{k}}} \domain{{ast_guard}} \quant{{\forall}} \target{{shares_blank}} \fault{{alias_bypass}} \probe{{synthetic}} \verdict{{bounce}}"
        for k in range(1, 7)
    )
    # Convergent 6-step chain: same LaTeX carrier cadence, but every step resolves a distinct real entity
    steps = [
        ("corliss_sand", "missing_rate", "row_2005_a", "probe_a", "land_a"),
        ("granite_haul", "wrong_unit", "row_2314_b", "probe_b", "land_b"),
        ("calportland_pit", "dup_ticket", "row_2602_c", "probe_c", "land_c"),
        ("miles_gravel", "credit_sign", "row_2401_d", "probe_d", "land_d"),
        ("vendor_alpha_batch", "void_flag", "row_2303_e", "probe_e", "land_e"),
        ("cadman_agg", "tax_line", "row_2607_f", "probe_f", "land_f"),
    ]
    conv = "\n".join(
        rf"\round{{{k}}} \domain{{{d}}} \quant{{\exists}} \target{{{t}}} \fault{{{f}}} \probe{{{p}}} \verdict{{{v}}}"
        for k, (d, f, t, p, v) in enumerate(steps, 1)
    )

    rep_rhd = measure_carrier_payload_ringing(rhd)
    rep_conv = measure_carrier_payload_ringing(conv)

    assert rep_rhd.carrier_peak_ratio >= 4.0
    assert rep_rhd.payload_peak_ratio >= 4.0
    assert rep_rhd.repeating_payload_ratio == 1.0
    assert rep_rhd.ringing_detected is True

    # Carrier still ticks periodically on the convergent chain, but payload does NOT ring!
    assert rep_conv.carrier_peak_ratio >= 4.0
    assert rep_conv.payload_peak_ratio == 0.0
    assert rep_conv.repeating_payload_ratio == 0.0
    assert rep_conv.ringing_detected is False


def test_asymmetric_diff_distortion_alarms_on_deleted_guards_and_stays_quiet_on_additions():
    # 1. Pure benign feature addition stays completely quiet
    benign = compute_asymmetric_diff_distortion(
        removed_text="",
        added_text="def format_label(name: str) -> str:\n    return name.strip().upper()\n",
    )
    assert benign.guard_drop_score == 0.0
    assert benign.alarm is False
    assert benign.dropped_guard_tokens == ()

    # 2. Strengthening guards (net gain of BND/MAG/TRU) stays quiet
    stronger = compute_asymmetric_diff_distortion(
        removed_text="if qty > 0:\n    return qty\n",
        added_text="assert qty is not None\nif qty >= 1 and qty <= 500:\n    return qty\nraise ValueError('bad qty')\n",
    )
    assert stronger.alarm is False
    assert stronger.net_pole_deltas["TRU"] >= 0

    # 3. Deleting asserts, bounds, null checks & raises triggers sharp asymmetric alarm
    dropped = compute_asymmetric_diff_distortion(
        removed_text=(
            "assert max_limit > 0\n"
            "if invoice_total is None or invoice_total > max_limit:\n"
            "    raise ValueError('limit exceeded')\n"
        ),
        added_text="return invoice_total\n",
    )
    assert dropped.alarm is True
    assert dropped.guard_drop_score >= 8.0
    assert dropped.thd_ratio > 4.0
    assert any(tok.startswith(("BND:", "TRU:", "ERR:", "MAG:")) for tok in dropped.dropped_guard_tokens)


