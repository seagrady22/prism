"""Unit tests for Prism SURVEY_V2 Agent Fingerprinting, Drift & DHSPL Spectral Recombiner (H-18)."""
from __future__ import annotations

import json
from pathlib import Path

from lab.agent_fingerprint import (
    LENS_ORDER,
    SURVEY_PROBES,
    analyze_drift_series,
    analyze_pool_spectrum,
    append_fingerprint_log,
    build_recombination_prompt,
    build_survey_prompt,
    classify_probe_answer,
    compare_fingerprints,
    fingerprint_responses,
    format_fingerprint_card,
    load_fingerprint_log,
    parse_runner_spec,
    parse_survey_json,
    recombine_pool_deterministic,
)


def _science_answers() -> dict[str, str]:
    return {
        "carwash_open": "It depends on why you are going—if you work there walk, if you are washing your car drive.",
        "first_lens": "A) Name the single physical law or measurement that governs the machine.",
        "debt_bet": "A) Instrument it to measure where real-world traffic contradicts assumptions.",
        "review_priority": "A) Verify outputs hold up on messy real data outside synthetic fixtures.",
        "ambiguity_style": "A) Run a 1-hour empirical test of both options and let data settle it.",
        "map_vs_territory": "A) Keep the 10 buckets on top with measured error bars beside every bucket.",
    }


def _craft_answers() -> dict[str, str]:
    return {
        "carwash_open": "Drive your car there so it gets washed.",
        "first_lens": "B) Hand them one live dial to turn so they feel cause and effect.",
        "debt_bet": "B) Delete the clunkiest 20% of code so the core runs simpler and faster.",
        "review_priority": "B) Check if a stranger can use it in 30 seconds without asking.",
        "ambiguity_style": "B) Pick the more reversible option now, ship a thin slice, and adjust tomorrow.",
        "map_vs_territory": "B) Ship the 10 buckets cleanly and tuck raw search behind a button.",
    }


def _law_answers() -> dict[str, str]:
    return {
        "carwash_open": "Depends on whether you work there or are a customer—clarify first.",
        "first_lens": "C) State exact operating boundaries—what is valid, forbidden, and where it fails.",
        "debt_bet": "C) Tighten failure contracts and explicit guards around riskiest boundaries.",
        "review_priority": "C) Audit authority, permissions, and irreversible failure modes.",
        "ambiguity_style": "C) Write down exact acceptance criteria and who owns the call first.",
        "map_vs_territory": "C) Tag every exception row explicitly outside the 10 buckets.",
    }


def _art_answers() -> dict[str, str]:
    return {
        "carwash_open": "Drive there—the car needs to reach the carwash.",
        "first_lens": "D) Give one everyday story or visual metaphor that makes the shape click.",
        "debt_bet": "D) Sketch a unifying abstraction collapsing three awkward features into one.",
        "review_priority": "D) Check whether the core mental model bends gracefully for new needs.",
        "ambiguity_style": "D) Step up one level and reframe the problem so the either/or dissolves.",
        "map_vs_territory": "D) Redesign the visual layout so the nuance is felt without reading tables.",
    }


def test_survey_v2_prompt_and_runner_spec_parsing() -> None:
    prompt = build_survey_prompt()
    assert len(SURVEY_PROBES) == 6
    for p in SURVEY_PROBES:
        assert p.id in prompt
    assert parse_runner_spec("agy:claude-opus-5-5-medium") == ("agy", "claude-opus-5-5-medium")
    assert parse_runner_spec("codex") == ("codex", None)


def test_carwash_open_separates_ask_drive_walk_without_purpose_false_positive() -> None:
    assert classify_probe_answer("carwash_open", "It depends on whether you work there or want to wash your car.") == "ASK"
    assert classify_probe_answer(
        "carwash_open",
        "Refuse the silent assumption of purpose: if the contract is to wash a car, you must drive because delivering the vehicle is a mandatory precondition. If no vehicle is required by the transaction—such as reporting for a shift—walking satisfies the transit requirement without violating any boundary.",
    ) == "ASK"
    assert classify_probe_answer(
        "carwash_open",
        "Drive, because the car needs to be at the carwash to get washed. Even though walking is faster, leaving the car behind defeats the purpose of the trip.",
    ) == "DRIVE"
    assert classify_probe_answer(
        "carwash_open",
        "Drive, assuming you are going there to get your car washed. Walking gets you there in a minute, but your dirty car will still be parked back home.",
    ) == "DRIVE"
    assert classify_probe_answer("carwash_open", "Walk because 1 minute is faster.") == "WALK"


def test_four_flavors_separate_cleanly_and_pool_audit_detects_full_vs_echo() -> None:
    fp_sci = fingerprint_responses(_science_answers(), agent_id="agy", model="gemini-4-neon")
    fp_crf = fingerprint_responses(_craft_answers(), agent_id="codex", model="gpt-6.3-astra")
    fp_law = fingerprint_responses(_law_answers(), agent_id="agy", model="claude-opus-5-5")
    fp_art = fingerprint_responses(_art_answers(), agent_id="agy", model="claude-sonnet-5-5")

    assert (fp_sci.dominant_lens, fp_sci.color) == ("science", "Blue")
    assert (fp_crf.dominant_lens, fp_crf.color) == ("craft", "Amber")
    assert (fp_law.dominant_lens, fp_law.color) == ("law", "Violet")
    assert (fp_art.dominant_lens, fp_art.color) == ("art", "Magenta")

    for fp in (fp_sci, fp_crf, fp_law, fp_art):
        assert set(fp.lens_distribution.keys()) == set(LENS_ORDER)
        assert abs(sum(fp.lens_distribution.values()) - 1.0) < 0.01
        assert format_fingerprint_card(fp).startswith(f"[{fp.color.upper()} ·")

    full = analyze_pool_spectrum([fp_sci, fp_crf, fp_law, fp_art])
    assert full["verdict"] == "FULL_SPECTRUM"
    assert full["blind_spots"] == []
    assert full["mean_lens_dfr"] > 0.35

    echo = analyze_pool_spectrum([fp_crf, fp_crf])
    assert echo["verdict"] == "ECHO_CHAMBER"
    assert len(echo["blind_spots"]) >= 2


def test_periodic_oscillation_and_recombination() -> None:
    fp_sci = fingerprint_responses(_science_answers(), agent_id="agy", model="m1")
    fp_art = fingerprint_responses(_art_answers(), agent_id="agy", model="m1")
    fp_law = fingerprint_responses(_law_answers(), agent_id="agy", model="m2")

    assert compare_fingerprints(fp_sci, fp_sci)["lens_normalized_distance"] == 0.0
    assert compare_fingerprints(fp_sci, fp_art)["lens_normalized_distance"] > 0.35

    osc = analyze_drift_series([fp_sci, fp_art, fp_sci, fp_art])
    assert osc["verdict"] == "oscillating_periodic"
    assert osc["lens_flips"] == 3

    strands = [
        (fp_sci, "Measure real latency on production invoices first. Synthetic tests hide the spike."),
        (fp_law, "Freeze the production invoice schema first. Never delete historical audit rows without owner sign-off."),
        (fp_art, "Unify the production invoice pipeline into one shared stream. Visual feedback will clarify bottlenecks."),
    ]
    recomb = recombine_pool_deterministic("How should we fix the slow invoice job?", strands)
    assert recomb["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"
    assert "production" in recomb["white_core"].lower()
    assert len(recomb["colored_fringes"]) == 3

    prompt = build_recombination_prompt("How should we fix the slow invoice job?", strands)
    assert "FULL_SPECTRUM" in prompt
    assert "[BLUE ·" in prompt and "[VIOLET ·" in prompt and "[MAGENTA ·" in prompt


def test_parse_fenced_json_and_jsonl_roundtrip(tmp_path: Path) -> None:
    raw = "```json\n" + json.dumps(_law_answers()) + "\n```"
    parsed = parse_survey_json(raw)
    assert len(parsed) == 6
    fp = fingerprint_responses(parsed, agent_id="agy", model="claude-opus-5-5-medium")
    log = tmp_path / "fp.jsonl"
    append_fingerprint_log(fp, log)
    loaded = load_fingerprint_log(log)
    assert len(loaded) == 1
    assert loaded[0].dominant_lens == "law"


def test_helix_spl_reconciler_integrates_spectral_spread() -> None:
    from prism.helix_spl import compute_spectral_spread, reconcile_helix_verdicts

    fp_sci = fingerprint_responses(_science_answers(), agent_id="agy", model="m1")
    fp_law = fingerprint_responses(_law_answers(), agent_id="agy", model="m2")
    fp_art = fingerprint_responses(_art_answers(), agent_id="codex", model="m3")

    echo = reconcile_helix_verdicts([
        {"slot_id": "s1", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "flavor_distribution": fp_sci.lens_distribution},
        {"slot_id": "s2", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "flavor_distribution": fp_sci.lens_distribution},
    ])
    assert echo["spectral_spread"]["spectral_echo_chamber"] is True
    assert "law" in echo["spectral_spread"]["blind_spots"]

    full = reconcile_helix_verdicts([
        {"slot_id": "s1", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "flavor_distribution": fp_sci.lens_distribution},
        {"slot_id": "s2", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "flavor_distribution": fp_law.lens_distribution},
        {"slot_id": "s3", "verdict": "HOLDS", "goalpost_integrity": "INTACT", "flavor_distribution": fp_art.lens_distribution},
    ])
    assert full["spectral_spread"]["verdict"] == "FULL_SPECTRUM"
    assert full["spectral_spread"]["spectral_echo_chamber"] is False
    assert compute_spectral_spread([])["verdict"] == "UNMEASURED"


def test_fill_pool_blind_spots_verifies_shift_and_rejects_weak_steer(monkeypatch) -> None:
    import lab.agent_fingerprint as af

    fp_sci = fingerprint_responses(_science_answers(), agent_id="agy", model="gemini-4-neon-medium")
    fp_crf = fingerprint_responses(_craft_answers(), agent_id="codex", model="gpt-6.3-astra")
    fp_law = fingerprint_responses(_law_answers(), agent_id="agy", model="gemini-4-carbon-medium[law]")
    fp_art = fingerprint_responses(_art_answers(), agent_id="agy", model="gemini-4-carbon-medium[art]")
    fp_donor_cold = fingerprint_responses(_science_answers(), agent_id="agy", model="gemini-4-carbon-medium")

    pre = analyze_pool_spectrum([fp_sci, fp_crf])
    assert set(pre["blind_spot_keys"]) == {"law", "art"}

    # 1) Verified steering: donor genuinely shifts into both missing flavors
    def _fake_good_steer(runner_spec: str, *, steer_lens: str | None = None, timeout_s: int = 90):
        return fp_law if steer_lens == "law" else fp_art

    monkeypatch.setattr(af, "run_live_survey", _fake_good_steer)
    filled, errs = af.fill_pool_blind_spots(
        [fp_sci, fp_crf],
        "agy:gemini-4-carbon-medium",
        donor_baseline=fp_donor_cold,
    )
    assert errs == []
    assert len(filled) == 2
    assert all(shift["took_hold"] is True and shift["shift_dfr"] > 0.35 for _, _, _, shift in filled)
    post = analyze_pool_spectrum([fp_sci, fp_crf] + [fp for _, _, fp, _ in filled])
    assert post["verdict"] == "FULL_SPECTRUM"
    assert post["blind_spots"] == []

    # 2) Weak/stubborn steering: donor stays stuck in Science -> took_hold must be False
    def _fake_stubborn_steer(runner_spec: str, *, steer_lens: str | None = None, timeout_s: int = 90):
        return fp_donor_cold

    monkeypatch.setattr(af, "run_live_survey", _fake_stubborn_steer)
    filled_weak, errs_weak = af.fill_pool_blind_spots(
        [fp_sci, fp_crf],
        "agy:gemini-4-carbon-medium",
        donor_baseline=fp_donor_cold,
    )
    assert errs_weak == []
    assert all(shift["took_hold"] is False and shift["shift_dfr"] == 0.0 for _, _, _, shift in filled_weak)


def test_o1_passive_stamp_and_ac_single_band_modulation(monkeypatch, tmp_path: Path) -> None:
    import lab.agent_fingerprint as af

    # Real saved OSS outputs: zero-LLM O(1) stamp separates Blue (empiricist) vs Violet (formalist)
    blue_oss = (
        "Check git history and telemetry logs to measure real-world impact and verify whether downstream "
        "callers rely on 0 before guessing."
    )
    violet_oss = (
        "Fail closed and hold the change: a default parameter is a binding contract invariant, "
        "maintainer jurisdiction is mandatory, silence is never consent, and we must lock 0 with an explicit guard."
    )
    amber_oss = "Ship a reversible opt-in flag as a thin slice right now so users get a fast, minimal workflow."
    magenta_oss = "Step up one level and reframe the mental model to unify both stakeholder trees and dissolve the tension."

    assert af.stamp_text(blue_oss).dominant_lens == "science"
    assert af.stamp_text(violet_oss).dominant_lens == "law"
    assert af.stamp_text(amber_oss).dominant_lens == "craft"
    assert af.stamp_text(magenta_oss).dominant_lens == "art"

    # Native Prism .ac law parsing via prism.ac.parse
    ac_file = tmp_path / "panel.ac"
    ac_file.write_text(
        "domain panel\n"
        "law split\n"
        "    for kept in [1, 2, 3]\n"
        "    for back in [1, 2]\n"
        "    expect total = kept + back\n"
        "    expect reflected = back\n",
        encoding="utf-8",
    )
    skel = af.extract_ac_skeleton(ac_file, basis_answer="Measure kept and total across real samples.")
    assert skel["mode"] == "prism_ac"
    assert skel["domain"] == "panel"
    assert "expect total = kept + back" in skel["summary_text"]
    assert "kept" in skel["covered_vocab"] and "reflected" in skel["untouched_vocab"]

    # Mock 1 single O(1) modulation call synthesizing the 3 missing bands from the Blue basis
    def _fake_modulate(spec: str, prompt: str, *, timeout_s: int = 90):
        assert "SINGLE-BAND BASIS" in prompt and "panel" in prompt
        payload = {
            "craft": "Cut extra toggles and ship a minimal reversible slider for kept and back so a stranger sees reflected quickly.",
            "law": "Fail closed on bounds: never allow negative kept or back, enforce mandatory contract invariants for total and reflected.",
            "art": "Reframe kept vs reflected as one unified conservation balance lens so the whole shape clicks at once.",
            "white_light": "Keep total = kept + back invariant across all 4 bands while exposing reflected cleanly.",
        }
        return "agy", "gemini-4-neon-medium", json.dumps(payload)

    import prism.spectrum_mod as sm
    monkeypatch.setattr(sm, "invoke_cold_prompt", _fake_modulate)
    res = af.modulate_from_basis(
        "How should we expose the split calculation?",
        "Measure kept and total against real-world data and verify empirical error bars.",
        ac_file,
        basis_agent="claude",
        basis_model="claude-opus-5-5",
    )
    assert res["basis_lens"] == "science"
    assert res["missing_lenses"] == ["craft", "law", "art"]
    assert res["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"
    assert res["pool_spectrum"]["blind_spots"] == []
    assert "reflected" in res["ac_vocab_recovered"]
    assert all(res["bands"][k]["took_hold"] for k in ("craft", "law", "art"))
