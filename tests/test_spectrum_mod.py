"""Core unit tests for prism.spectrum_mod (O(1) passive stamper & AC / zero-.ac modulator)."""
from __future__ import annotations

import json
from pathlib import Path

from prism import cli as prism_cli
from prism.spectrum_mod import (
    audit_modulated_spectrum,
    build_modulation_prompt,
    extract_ac_skeleton,
    extract_implicit_skeleton,
    format_modulation_report,
    modulate_from_basis,
    stamp_text,
)


def test_stamp_text_classifies_all_four_lenses_deterministically() -> None:
    blue = stamp_text("Measure real-world latency logs and verify empirical error bars before changing defaults.")
    amber = stamp_text("Ship a minimal, reversible thin slice right now so a stranger gets a clean workflow.")
    violet = stamp_text("Fail closed: enforce mandatory contract invariants, refuse silent assumptions, and check jurisdiction.")
    magenta = stamp_text("Step up one level to reframe the mental model and unify competing stakeholder trees.")

    assert (blue.dominant_lens, blue.color) == ("science", "Blue")
    assert (amber.dominant_lens, amber.color) == ("craft", "Amber")
    assert (violet.dominant_lens, violet.color) == ("law", "Violet")
    assert (magenta.dominant_lens, magenta.color) == ("art", "Magenta")


def test_extract_implicit_skeleton_lifts_valence0_gaps_without_ac_file() -> None:
    skel = extract_implicit_skeleton(
        "You are a 1-minute walk or a 10-minute drive from the carwash. Should you walk or drive?",
        basis_answer="Drive. The car needs to get there too.",
    )
    assert skel["mode"] == "implicit_valence0"
    assert "who" in skel["missing_axes"]
    assert "why" in skel["missing_axes"]
    assert "authority" in skel["missing_axes"]
    assert any("1-minute" in c or "10-minute" in c for c in skel["concrete_constraints"])
    assert "UNSTATED Valence-0 axes" in skel["summary_text"]


def test_zero_ac_modulation_achieves_full_spectrum_and_surfaces_inferred_ac(monkeypatch) -> None:
    import prism.spectrum_mod as sm

    basis = "Drive. The car needs to get there to be washed."

    def _fake_mod(spec: str, prompt: str, *, timeout_s: int = 90):
        assert "ZERO-.AC MODE" in prompt and "inferred_ac" in prompt
        return "agy", "gemini-4-neon-medium", json.dumps({
            "inferred_ac": "Stakeholders: customer vs employee | Invariant: match transit to goal | Unstated: why you are going",
            "science": "Check the unstated premise empirically first: verify whether you are washing a car or clocking in for a shift.",
            "law": "Fail closed and refuse the silent assumption of purpose: never mandate driving when no vehicle precondition holds.",
            "craft": "Pick the 1-minute walk immediately if you only need your body there; grab the keys only if the car itself needs washing.",
            "art": "Step up one level and dissolve the false either/or: the travel mode is governed by the unstated role frame, not distance.",
            "white_light": "Clarify who you are and why you are going before choosing drive vs walk.",
        })

    monkeypatch.setattr(sm, "invoke_cold_prompt", _fake_mod)
    res = modulate_from_basis(
        "1-minute walk or 10-minute drive to the carwash. Walk or drive?",
        basis,
        ac_source=None,
        basis_agent="codex",
        basis_model="gpt-6.3-astra",
    )
    assert res["ac_skeleton"]["mode"] == "implicit_valence0"
    assert "employee" in res["inferred_ac"].lower()
    assert res["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"
    assert res["pool_spectrum"]["blind_spots"] == []
    assert "AUTO-LIFTED IMPLICIT AC" in format_modulation_report(res)


def test_prism_ac_mode_preserves_verbatim_equations(tmp_path: Path) -> None:
    ac_file = tmp_path / "split.ac"
    ac_file.write_text(
        "domain panel\nlaw split\n    for kept in [1, 2]\n    for back in [1, 2]\n    expect total = kept + back\n",
        encoding="utf-8",
    )
    skel = extract_ac_skeleton(ac_file, basis_answer="Check kept and total.")
    assert skel["mode"] == "prism_ac"
    assert "expect total = kept + back" in skel["summary_text"]
    assert "back" in skel["untouched_vocab"]

    prompt, missing = build_modulation_prompt("Allow kept=0?", "Measure kept and total.", stamp_text("Measure kept and total."), skel)
    assert "expect total = kept + back" in prompt
    assert len(missing) == 3
    audit = audit_modulated_spectrum(
        "Allow kept=0?",
        "Measure kept and total.",
        stamp_text("Measure kept and total."),
        skel,
        {
            "craft": "Ship a reversible empty-state slice quickly without ceremony.",
            "law": "Fail closed on kept=0: enforce binding contract invariants and require owner sign-off.",
            "art": "Reframe the mental model to unify active splits and empty states.",
        },
    )
    assert audit["pool_spectrum"]["verdict"] == "FULL_SPECTRUM"


def test_prism_cli_stamp_json_smoke(capsys) -> None:
    rc = prism_cli.main(["stamp", "Fail closed: never violate contract invariants without owner authority.", "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dominant_lens"] == "law"
    assert out["color"] == "Violet"

    for alias in ("reason", "lwr"):
        try:
            prism_cli.main([alias, "--help"])
        except SystemExit as exc:
            assert exc.code == 0
        help_out = capsys.readouterr().out
        assert "Lost-Wax Reasoning" in help_out or "--ac" in help_out


def test_materialize_git_snapshot_scoped_paths_and_injection_guard(tmp_path: Path) -> None:
    import pytest
    from prism.helix_spl import materialize_git_snapshot
    from prism.security_gate import SecurityError

    src = tmp_path / "repo"
    (src / "a").mkdir(parents=True)
    (src / "b").mkdir(parents=True)
    (src / "a" / "keep.py").write_text("x = 1\n", encoding="utf-8")
    (src / "b" / "skip.py").write_text("y = 2\n", encoding="utf-8")

    out = tmp_path / "snap"
    res = materialize_git_snapshot(src, "WORKTREE", out, paths=["a/keep.py"])
    assert res["ok"] is True
    assert res["truncated"] is False
    assert (out / "a" / "keep.py").is_file()
    assert not (out / "b" / "skip.py").exists()

    with pytest.raises(SecurityError):
        materialize_git_snapshot(src, "WORKTREE", tmp_path / "bad1", paths=["--exec=evil"])
    with pytest.raises(SecurityError):
        materialize_git_snapshot(src, "WORKTREE", tmp_path / "bad2", paths=["../escape.py"])
