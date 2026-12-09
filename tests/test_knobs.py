"""Tests for Prism Agent Knob Deck, Telemetry Ledger & Optimization Pattern Analyzer."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from prism.knobs import (
    KnobSession,
    analyze_knob_telemetry,
    load_telemetry,
    render_optimization_report,
    render_session_leaderboard,
    sort_sessions,
)

PRISM_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_FILES = (
    "prism/envelope.py",
    "prism/spectrum.py",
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

    ev_duck = sess.sidechain_duck(["prism/envelope.py::sidechain_compress_signal"], reason="focus transient")
    assert ev_duck.tokens_after < start_tokens
    assert ev_duck.compression_ratio >= 3.0

    spans, hyd_events = sess.hydrate(["prism/envelope.py::sidechain_duck_bands"], reason="need helper body")
    assert len(spans) == 1 and "def sidechain_duck_bands" in spans[0].source
    assert len(hyd_events) == 1 and hyd_events[0].knob == "hydrate" and hyd_events[0].band_affected == "MODEL"

    ev_cue = sess.visual_cue(["MODEL:1"], ["prism/envelope.py::multiband_compress_bands"])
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
        s.sidechain_duck(["prism/envelope.py::sidechain_compress_signal"])
        s.hydrate(["prism/envelope.py::sidechain_duck_bands"])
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
    base = [sys.executable, "-m", "prism.knobs", "--repo", str(PRISM_ROOT), "--log", str(log)]

    p1 = subprocess.run(
        [
            *base,
            "turn",
            "--session", "CLI-1",
            "--agent", "claude",
            "--files", *SAMPLE_FILES,
            "--phase", "attack",
            "--eq", "ARCH=0.0",
            "--duck", "prism/envelope.py::sidechain_compress_signal",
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
            "--ids", "prism/envelope.py::sidechain_duck_bands",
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
    s_a = KnobSession("A-AGENT", PRISM_ROOT, ("prism/envelope.py",), agent="claude", log_path=log)
    s_a.record_problem("Verify ADSR sample boundaries")
    s_a.set_phase("sustain")
    s_a.hydrate(["prism/envelope.py::sample_adsr"])
    s_a.record_outcome("done", solution="Checked attack/decay/release clamps")

    # Session B: larger slice + human intuition visual cue -> biggest savings & intuition top rank
    s_b = KnobSession("B-INTUITION", PRISM_ROOT, SAMPLE_FILES, agent="ag", log_path=log)
    s_b.record_problem("Why is sidechain floor holding background energy?")
    s_b.mute_band("ARCH")
    s_b.visual_cue(
        ["MODEL:4"],
        ["prism/envelope.py::sidechain_compress_signal"],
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
        [sys.executable, "-m", "prism.knobs", "review", "--log", str(log), "--sort", "intuition", "--only-human", "--json"],
        text=True,
        capture_output=True,
    )
    assert proc.returncode == 0, proc.stderr
    rows = json.loads(proc.stdout)
    assert len(rows) == 1 and rows[0]["session_id"] == "B-INTUITION"
