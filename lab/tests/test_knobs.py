"""Tests for Prism Agent Knob Deck, Telemetry Ledger & Optimization Pattern Analyzer."""
from __future__ import annotations

import os
import json
import subprocess
import sys
from pathlib import Path

import pytest

from lab.knobs import (
    REWORK_KNOB_PRESETS,
    KnobSession,
    analyze_knob_telemetry,
    compare_rework_knob_strategies,
    load_telemetry,
    recommend_expert,
    render_optimization_report,
    render_rework_strategy_report,
    render_session_leaderboard,
    sort_sessions,
)

PRISM_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_FILES = (
    "lab/envelope.py",
    "lab/spectrum.py",
    "notes/07-skeletons-sidechaining-and-multiband.md",
)


def test_knob_session_validation_clamping_and_metadata_only_telemetry(tmp_path):
    log = tmp_path / "telemetry" / "knobs.jsonl"
    sess = KnobSession("S1", PRISM_ROOT, SAMPLE_FILES, agent="claude", log_path=log)
    start_tokens = sess.current_tokens
    assert sess.raw_tokens > start_tokens

    with pytest.raises(ValueError, match="MODEL"):
        sess.set_eq("NOT_A_BAND", 0.5)
    with pytest.raises(ValueError, match="attack"):
        sess.set_phase("warp_speed")

    ev_phase = sess.set_phase("attack", reason="start lean")
    assert ev_phase.knob == "phase" and ev_phase.after == "attack"

    ev_mute = sess.mute_band("ARCH", reason="mute notes while reading core")
    assert ev_mute.knob == "mute_band" and ev_mute.band_affected == "ARCH"
    assert ev_mute.after == 0.0

    ev_duck = sess.sidechain_duck(["lab/envelope.py::sidechain_compress_signal"], reason="focus transient")
    assert ev_duck.tokens_after < start_tokens
    assert ev_duck.compression_ratio >= 3.0

    spans, hyd_events = sess.hydrate(["lab/envelope.py::sidechain_duck_bands"], reason="need helper body")
    assert len(spans) == 1 and "def sidechain_duck_bands" in spans[0].source
    assert len(hyd_events) == 1 and hyd_events[0].knob == "hydrate" and hyd_events[0].band_affected == "MODEL"

    ev_cue = sess.visual_cue(["MODEL:1"], ["lab/envelope.py::sample_adsr"])
    assert ev_cue.actor == "human" and ev_cue.knob == "visual_cue" and ev_cue.reason == "visual_cue:focus_only"

    sess.record_outcome("done", note="clean pass")

    # Verify JSONL persists metadata only (never raw source bodies)
    raw_log = log.read_text(encoding="utf-8")
    assert "def sidechain_duck_bands" not in raw_log
    loaded = load_telemetry(log)
    assert len(loaded) == 6


def test_analyzer_surfaces_band_tuning_suggestions_trajectories_and_harness_split(tmp_path):
    log = tmp_path / "knobs.jsonl"

    # Two Claude sessions + one Antigravity session sharing an optimization pattern:
    # phase:attack -> mute_band:ARCH -> sidechain_duck -> hydrate(MODEL) -> done
    for sid, ag in (("N1", "claude"), ("N2", "claude"), ("N3", "ag")):
        s = KnobSession(sid, PRISM_ROOT, SAMPLE_FILES, agent=ag, log_path=log)
        s.set_phase("attack")
        s.mute_band("ARCH", reason="notes not needed during coding")
        s.sidechain_duck(["lab/envelope.py::sidechain_compress_signal"])
        s.hydrate(["lab/envelope.py::sidechain_duck_bands"])
        s.record_outcome("done")

    report = analyze_knob_telemetry(load_telemetry(log))
    assert report.total_sessions == 3
    assert report.completed_sessions == 3

    by_band = {b.band: b for b in report.band_stats}
    assert by_band["ARCH"].mute_count == 3
    assert by_band["ARCH"].hydration_misses == 0
    assert by_band["ARCH"].suggestion == "tighten_default"

    assert by_band["MODEL"].hydration_misses == 3
    assert by_band["MODEL"].suggestion == "loosen_default"

    top_seqs = [t.sequence for t in report.top_trajectories]
    assert ("phase:attack", "mute_band:ARCH", "sidechain_duck") in top_seqs
    by_agent = {a.agent: a for a in report.by_agent}
    assert set(by_agent.keys()) == {"ag", "claude"}
    assert by_agent["claude"].sessions == 2
    assert by_agent["ag"].sessions == 1

    rendered = render_optimization_report(report)
    assert "PRISM KNOB OPTIMIZATION TELEMETRY" in rendered
    assert "tighten_default" in rendered
    assert "loosen_default" in rendered
    assert "phase:attack -> mute_band:ARCH -> sidechain_duck" in rendered


def test_knobs_cli_turn_hydrate_outcome_and_analyze_round_trip(tmp_path):
    log = tmp_path / "cli_knobs.jsonl"
    base = [sys.executable, "-m", "lab.knobs", "--repo", str(PRISM_ROOT), "--log", str(log)]

    p1 = subprocess.run(
        [
            *base,
            "turn",
            "--session", "CLI-1",
            "--agent", "claude",
            "--files", *SAMPLE_FILES,
            "--phase", "attack",
            "--eq", "ARCH=0.0",
            "--duck", "lab/envelope.py::sidechain_compress_signal",
            "--json",
        ],
        text=True,
        capture_output=True,
    )
    assert p1.returncode == 0, p1.stderr
    d1 = json.loads(p1.stdout)
    assert d1["compression_ratio"] >= 3.0 and len(d1["events"]) == 3

    p2 = subprocess.run(
        [
            *base,
            "hydrate",
            "--session", "CLI-1",
            "--agent", "claude",
            "--files", *SAMPLE_FILES,
            "--ids", "lab/envelope.py::sidechain_duck_bands",
            "--json",
        ],
        text=True,
        capture_output=True,
    )
    assert p2.returncode == 0, p2.stderr
    assert len(json.loads(p2.stdout)["spans"]) == 1

    p3 = subprocess.run(
        [*base, "outcome", "--session", "CLI-1", "--agent", "claude", "--status", "done"],
        text=True,
        capture_output=True,
    )
    assert p3.returncode == 0, p3.stderr

    p4 = subprocess.run([*base, "analyze", "--json"], text=True, capture_output=True)
    assert p4.returncode == 0, p4.stderr
    rep = json.loads(p4.stdout)
    assert rep["completed_sessions"] == 1
    assert rep["total_events"] == 5


def test_sortable_problem_solution_and_human_intuition_review(tmp_path):
    log = tmp_path / "review.jsonl"

    # Session A: agent-only, modest files, 1 hydration
    s_a = KnobSession("A-AGENT", PRISM_ROOT, ("lab/envelope.py",), agent="claude", log_path=log)
    s_a.record_problem("Verify ADSR sample boundaries")
    s_a.set_phase("sustain")
    s_a.hydrate(["lab/envelope.py::sample_adsr"])
    s_a.record_outcome("done", solution="Checked attack/decay/release clamps")

    # Session B: larger slice + human intuition visual cue -> biggest savings & intuition top rank
    s_b = KnobSession("B-INTUITION", PRISM_ROOT, SAMPLE_FILES, agent="ag", log_path=log)
    s_b.record_problem("Why is sidechain floor holding background energy?")
    s_b.mute_band("ARCH")
    s_b.visual_cue(
        ["MODEL:4"],
        ["lab/envelope.py::sidechain_compress_signal"],
        intuition="Spotted bright flux spike at MODEL:4 without priming a bug guess",
    )
    s_b.record_outcome(
        "done",
        solution="Confirmed floor=0.12 release curve held; fixed caller threshold",
        intuition="Pure positional cue isolated root function in 1 hop",
    )

    events = load_telemetry(log)
    by_saved = sort_sessions(events, sort_by="saved")
    assert [r.session_id for r in by_saved] == ["B-INTUITION", "A-AGENT"]
    assert by_saved[0].problem == "Why is sidechain floor holding background energy?"
    assert "Confirmed floor=0.12" in by_saved[0].solution
    assert "Pure positional cue" in by_saved[0].human_intuition

    by_intuition = sort_sessions(events, sort_by="intuition", only_human=True)
    assert [r.session_id for r in by_intuition] == ["B-INTUITION"]
    assert by_intuition[0].human_cues >= 1

    by_hyd = sort_sessions(events, sort_by="hydrations")
    assert by_hyd[0].session_id == "A-AGENT" and by_hyd[0].hydration_misses == 1

    with pytest.raises(ValueError, match="intuition"):
        sort_sessions(events, sort_by="bad_key")

    board = render_session_leaderboard(by_saved, sort_by="saved")
    assert "Problem:   Why is sidechain floor holding background energy?" in board
    assert "Solution:  Confirmed floor=0.12" in board
    assert "Intuition:" in board

    proc = subprocess.run(
        [sys.executable, "-m", "lab.knobs", "review", "--log", str(log), "--sort", "intuition", "--only-human", "--json"],
        text=True,
        capture_output=True,
    )
    assert proc.returncode == 0, proc.stderr
    rows = json.loads(proc.stdout)
    assert len(rows) == 1 and rows[0]["session_id"] == "B-INTUITION"


def test_u_curve_expert_routing_release_floor_escalation_and_compute_comparison(tmp_path):
    # 1. Pure recommender checks (small slice, U-curve, cross-family skeptic, FrugalGPT cascade)
    small = recommend_expert("attack", raw_tokens=2_500, primary_agent="ag")
    assert small.single_pass is True and small.tier == "mid"

    atk = recommend_expert("attack", raw_tokens=20_000, primary_agent="ag")
    sus = recommend_expert("sustain", raw_tokens=20_000, primary_agent="ag")
    rel = recommend_expert("release", raw_tokens=20_000, primary_agent="ag")
    assert (atk.tier, atk.agent, atk.cross_family) == ("high", "ag", False)
    assert (sus.tier, sus.agent, sus.cross_family) == ("fast", "ag", False)
    assert (rel.tier, rel.agent, rel.cross_family) == ("high", "claude", True)

    esc1 = recommend_expert("sustain", raw_tokens=20_000, primary_agent="ag", consecutive_failures=1)
    esc2 = recommend_expert("sustain", raw_tokens=20_000, primary_agent="ag", consecutive_failures=2)
    assert esc1.tier == "mid" and esc2.tier == "high"

    # 2. Live telemetry comparison: U-curve (High -> Fast -> High cross-family) vs All-High
    log = tmp_path / "ucurve.jsonl"

    # Session U1: U-curve (attack=high -> sustain=fast with 3 moves -> release=high cross-family)
    u1 = KnobSession("U1", PRISM_ROOT, SAMPLE_FILES, agent="ag", log_path=log)
    u1.record_problem("Multi-file feature using U-curve routing")
    u1.set_phase("attack")   # auto -> ag:high
    u1.set_phase("sustain")  # auto -> ag:fast
    u1.mute_band("ARCH")
    u1.sidechain_duck(["lab/envelope.py::sidechain_compress_signal"])
    u1.set_phase("release")  # auto -> claude:high (cross-family skeptic!)
    # Anti-reward-hacking floor: cannot mute UNIT or CONTRACT to 0 during release
    ev_floor = u1.mute_band("UNIT", reason="attempt mute at release")
    assert ev_floor.after == 0.2 and "release floor" in ev_floor.reason
    u1.record_outcome("done", solution="Built fast, accepted by cross-family skeptic")

    # Session H1: All-High baseline doing the exact same moves at tier="high"
    h1 = KnobSession("H1", PRISM_ROOT, SAMPLE_FILES, agent="ag", tier="high", log_path=log)
    h1.record_problem("Same multi-file feature kept on high tier throughout")
    h1.set_phase("attack", auto_route_tier=False)
    h1.set_phase("sustain", auto_route_tier=False)
    h1.mute_band("ARCH")
    h1.sidechain_duck(["lab/envelope.py::sidechain_compress_signal"])
    h1.set_phase("release", auto_route_tier=False)
    h1.record_outcome("done", solution="Built and accepted on high tier only")

    # Session E1: Fast worker hits failure and triggers FrugalGPT sidechain auto-escalation
    e1 = KnobSession("E1", PRISM_ROOT, SAMPLE_FILES, agent="claude", log_path=log)
    e1.set_phase("attack")
    e1.set_phase("sustain")
    ev_esc = e1.escalate(["lab/envelope.py::sidechain_duck_bands"], reason="test failed twice")
    assert ev_esc.knob == "escalate" and ev_esc.before == "fast" and ev_esc.after == "high"
    e1.record_outcome("done", solution="Auto-escalated on failure transient and fixed")

    events = load_telemetry(log)
    rep = analyze_knob_telemetry(events)
    by_strat = {s.strategy: s for s in rep.by_strategy}
    assert "u_curve" in by_strat and "all_high" in by_strat
    assert by_strat["u_curve"].avg_compute_units < by_strat["all_high"].avg_compute_units
    assert by_strat["u_curve"].cross_family_reviews >= 1
    assert by_strat["u_curve"].escalations == 1

    cheapest = sort_sessions(events, sort_by="compute", descending=False)
    assert cheapest[0].strategy == "u_curve"
    assert cheapest[-1].session_id == "H1"

    rendered = render_optimization_report(rep)
    assert "By Expert-Routing Strategy" in rendered
    assert "u_curve" in rendered and "all_high" in rendered


def test_mechanical_gate_over_compression_tax_and_live_event_sink(tmp_path):
    log = tmp_path / "gate_tax.jsonl"
    streamed = []

    # 1. Clean verified session with live `on_event` sink
    clean = KnobSession("CLEAN-1", PRISM_ROOT, SAMPLE_FILES, agent="claude", log_path=log, on_event=streamed.append)
    clean.record_problem("Verify mechanical gate wiring")
    clean.set_phase("sustain")
    ok, ev_gate = clean.run_gate([sys.executable, "-c", "print('ok')"])
    assert ok is True and ev_gate.knob == "gate" and ev_gate.target == "passed"
    clean.record_outcome("done", solution="Passed mechanical check cleanly")
    assert len(streamed) == 4

    # 2. Thrashing session that triggers failing gates, repeated prefix busts, and escalations -> OVER_COMP_TAX
    thrash = KnobSession("THRASH-1", PRISM_ROOT, ("lab/envelope.py",), agent="claude", tier="high", log_path=log)
    thrash.record_problem("Over-compressed slice causing retry thrash")
    thrash.set_phase("attack", auto_route_tier=False)
    for _ in range(2):
        ok_fail, _ = thrash.run_gate([sys.executable, "-c", "import sys; sys.exit(1)"])
        assert ok_fail is False
        thrash.escalate(["lab/envelope.py::sidechain_compress_signal"], reason="retry after miss")
        thrash.clear_sidechain(reason="reset")
    thrash.record_outcome("done", solution="Eventually fixed after costly churn", gate_passed=True)

    events = load_telemetry(log)
    cards = {c.session_id: c for c in sort_sessions(events, sort_by="recent")}
    assert cards["CLEAN-1"].verified_done is True
    assert cards["CLEAN-1"].over_compression_tax is False
    assert cards["THRASH-1"].retry_count == 2
    assert cards["THRASH-1"].over_compression_tax is True

    rep = analyze_knob_telemetry(events)
    assert rep.verified_sessions == 2
    assert rep.over_compression_tax_sessions == 1
    assert "OVER_COMP_TAX!" in render_session_leaderboard(list(cards.values()), sort_by="compute")


def test_knobs_security_confinement_session_id_and_gate_timeout(tmp_path):
    import stat

    repo = tmp_path / "repo"
    (repo / ".github").mkdir(parents=True)
    (repo / ".github" / "notes.md").write_text("# Kept\n\nok\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 'nope'\n", encoding="utf-8")
    link = repo / "escape.py"
    link.symlink_to(outside)

    log = tmp_path / "telemetry" / "knobs.jsonl"
    # Dotted repo paths still load; path traversal, symlinks, sensitive files, and bad session IDs are refused.
    ok = KnobSession("S-OK", repo, ["./.github/notes.md"], log_path=log)
    assert ".github/notes.md" in ok.sources

    with pytest.raises(ValueError, match="outside the repo"):
        KnobSession("S-ESC1", repo, ["../outside.py"], log_path=log)
    with pytest.raises(ValueError, match="outside the repo"):
        KnobSession("S-ESC2", repo, ["escape.py"], log_path=log)
    with pytest.raises(ValueError, match="sensitive"):
        KnobSession("S-ENV", repo, [".env"], log_path=log)
    for bad_sid in ("../evil", "a/b", "-lead", ""):
        with pytest.raises(ValueError, match="session_id"):
            KnobSession(bad_sid, repo, (), log_path=log)

    # Gate command timeout cleanly marks failed instead of hanging forever; empty cmd refused.
    with pytest.raises(ValueError, match="non-empty"):
        ok.run_gate([])
    passed, ev_to = ok.run_gate([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.15)
    assert passed is False and ev_to.after["returncode"] == -1
    if os.name != "nt":  # Windows has no file modes
        assert stat.S_IMODE(log.stat().st_mode) == 0o600


def test_rework_risk_presets_comparator_and_cli_risk_command(tmp_path):
    assert set(REWORK_KNOB_PRESETS.keys()) == {"lean_pocket", "seam_shield", "decompressed_focus", "surgical_duck"}

    comp = compare_rework_knob_strategies(PRISM_ROOT, SAMPLE_FILES, rework_multiplier=7.0)
    by_name = {s.preset: s for s in comp.strategies}
    assert set(by_name.keys()) == set(REWORK_KNOB_PRESETS.keys())
    # Decompressed Focus genuinely compresses less than Lean Pocket; Surgical Duck compresses more via sidechain!
    assert by_name["decompressed_focus"].first_pass_tokens > by_name["lean_pocket"].first_pass_tokens
    assert by_name["surgical_duck"].first_pass_tokens < by_name["lean_pocket"].first_pass_tokens
    # On high-risk slice under 7x rework, adaptive presets beat blind lean_pocket on expected total tokens
    assert by_name["surgical_duck"].expected_total_tokens < by_name["lean_pocket"].expected_total_tokens
    assert "REWORK RISK & KNOB STRATEGY SIMULATOR" in render_rework_strategy_report(comp)

    # Apply preset inside a live KnobSession and verify telemetry persistence
    log = tmp_path / "risk_knobs.jsonl"
    sess = KnobSession("RISK-1", PRISM_ROOT, SAMPLE_FILES, agent="claude", log_path=log)
    risk, ev = sess.apply_risk_preset("seam_shield", reason="high rework slice")
    assert risk.rework_ratio > 0.5
    assert ev.knob == "risk_preset" and ev.target == "seam_shield"
    assert sess.state.eq_gains["TYPES"] >= 1.5 and sess.state.eq_gains["PROCESS"] <= 0.1
    assert sess.state.tier == "mid"

    # Ringing auto-preset selects surgical_duck and locks a sidechain key
    risk_ring, ev_ring = sess.apply_risk_preset("auto", ringing=True)
    assert risk_ring.recommended_preset == "surgical_duck"
    assert ev_ring.target == "surgical_duck" and sess.state.sidechain_keys and sess.state.tier == "high"

    # CLI `risk` subcommand JSON round-trip
    proc = subprocess.run(
        [sys.executable, "-m", "lab.knobs", "--repo", str(PRISM_ROOT), "risk", "--files", *SAMPLE_FILES, "--json"],
        text=True,
        capture_output=True,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["best_by_compute"] in REWORK_KNOB_PRESETS
    assert len(payload["strategies"]) == 4
