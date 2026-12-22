"""Tests for `prism.prompt_lint` (Signal-Dense Prompt Linter + Prose Vocoder audit)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from prism.prompt_lint import format_lint_report, lint_decision_card, lint_prompt, main


def test_ultra_short_unanchored_prompt_flags_all_missing_slots() -> None:
    res = lint_prompt("fix the equipment column on time review")
    assert res["grade"] == "D"
    assert res["score"] < 30
    assert res["slots"]["anchor"]["present"] is False
    assert res["slots"]["passband"]["present"] is False
    assert res["slots"]["stopband"]["present"] is False
    assert res["slots"]["deesser"]["present"] is False
    assert len(res["warnings"]) >= 4


def test_signal_dense_four_part_prompt_scores_a() -> None:
    prompt = (
        "In repo worktree, fix `compute_equipment_col` in api/routers/time_review.py "
        "and ui/app/time-review/page.tsx. Done when: fixture renders unit class with pytest passing. "
        "Never touch billing_engine.py and never re-add passkey guard on /api/time-review. "
        "Reply in <=8 lines; if gated, give 3 options (Approve/No/Refine) + recommended pick."
    )
    res = lint_prompt(prompt)
    assert res["grade"] == "A"
    assert res["score"] == 100
    assert res["warnings"] == []
    assert res["slots"]["anchor"]["present"] is True
    assert "api/routers/time_review.py" in res["slots"]["anchor"]["anchors"]
    assert res["slots"]["stopband"]["count"] >= 2
    report = format_lint_report(res)
    assert "PROMPT LINT: A (100/100)" in report


@pytest.mark.parametrize("file", [r"src\Pay\Rates.cs", r"C:\proj\src\Pay\Rates.cs", "/proj/src/Pay/Rates.cs"])
def test_a_windows_path_is_an_anchor_like_any_other(file: str, tmp_path: Path, capsys) -> None:
    prompt = "Raise the day rate in {} to 42. Only touch that file. Done when: dotnet test passes."
    res = lint_prompt(prompt.format(file))
    assert (res["score"], res["warnings"]) == (85, lint_prompt(prompt.format("src/Pay/Rates.cs"))["warnings"])
    assert res["slots"]["anchor"]["anchors"] == [file.replace("\\", "/")]

    diff = tmp_path / "change.diff"
    diff.write_text("--- a/src/Pay/Rates.cs\n+++ b/src/Pay/Rates.cs\n@@ -1 +1 @@\n-40\n+42\n", encoding="utf-8")
    assert main([prompt.format(file), "--diff", str(diff), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["vocoder_audit"]["prompt_excitation_pct"] == 100.0


def test_lint_prompt_with_diff_runs_prose_vocoder_audit(tmp_path: Path, capsys) -> None:
    p_file = tmp_path / "ticket.md"
    d_file = tmp_path / "change.diff"
    p_file.write_text(
        "# Ticket\n\n## Scope\nUpdate `api/routers/time_review.py` (`compute_equipment_col`). "
        "Done when: pytest passes. Never mutate billing_engine.py. Reply <=8 lines.\n",
        encoding="utf-8",
    )
    d_file.write_text(
        "--- a/api/routers/time_review.py\n+++ b/api/routers/time_review.py\n"
        "@@ -1,2 +1,4 @@\n+def compute_equipment_col(r): return r\n"
        "--- a/api/services/unmentioned.py\n+++ b/api/services/unmentioned.py\n"
        "@@ -1,1 +1,3 @@\n+def secret_helper(): return 1\n",
        encoding="utf-8",
    )
    rc = main(["--file", str(p_file), "--diff", str(d_file), "--json", "--strict"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["grade"] == "A"
    assert out["vocoder_audit"]["prompt_excitation_pct"] > 0
    assert any("unmentioned.py" in bs for bs in out["vocoder_audit"]["prompt_blind_spots"])

    # Strict exit code 2 on weak prompt
    rc_bad = main(["do the thing", "--strict"])
    assert rc_bad == 2


def test_deesser_matches_le_caps_and_decision_cards_without_leading_word_boundary() -> None:
    """Bug 2c: `<=65 lines`, `<=55 tok`, `≤55 tok`, and Approve/Reject/Refine + Pick cards match De-Esser."""
    for cap_phrase in (
        "Keep reply <=65 lines.",
        "Keep card <=55 tok.",
        "Keep under ≤55 tok.",
        "Approve: ship it\nReject: hold\nRefine: split\nPick: Approve",
    ):
        res = lint_prompt(
            f"Update `api/foo.py`. Verify: pytest. Never touch `api/bar.py`. {cap_phrase}"
        )
        assert res["slots"]["passband"]["present"] is True, f"Passband failed on Verify: pytest"
        assert res["slots"]["deesser"]["present"] is True, f"De-Esser failed on {cap_phrase!r}"
        assert res["score"] >= 85

    # Code comparisons like `if n <= 10 and` MUST NOT falsely trigger De-Esser without a cap unit
    cmp_prompt = "Update `api/foo.py` to handle `if n <= 10 and x <= 5`. Verify: pytest. Never touch `api/bar.py`."
    cmp_res = lint_prompt(cmp_prompt)
    assert cmp_res["slots"]["passband"]["present"] is True
    assert cmp_res["slots"]["deesser"]["present"] is False


def test_passband_and_surface_tightening_scores_story_without_done_when_below_65() -> None:
    """Bug 2c: bare `returns `/`pass`/`expected` and generic `in <word>` must not inflate score >=65."""
    story_no_done_when = (
        "Update `api/routers/time_review.py` so the endpoint returns JSON in the morning "
        "when we pass the shift payload with expected fields. "
        "Never touch `api/billing.py` and never mutate prod tables. "
        "Keep reply <=65 lines."
    )
    res = lint_prompt(story_no_done_when)
    assert res["slots"]["deesser"]["present"] is True
    assert res["slots"]["passband"]["present"] is False
    assert res["score"] < 65

    # Generic `in <word>` must not award surface anchor
    generic = lint_prompt("fix the bug in production where it returns expected pass values")
    assert generic["slots"]["anchor"]["surface"] is False
    assert generic["slots"]["anchor"]["present"] is False
    assert generic["slots"]["passband"]["present"] is False


def test_lint_decision_card_helper_and_cli(capsys) -> None:
    """Bug 2c: `lint_decision_card` validates <=55 tok, 3 options, and recommended pick."""
    good_card = (
        "Deploy payroll fix?\n"
        "Approve: merge & deploy now\n"
        "Reject: hold until Monday\n"
        "Refine: stage dry-run first\n"
        "Pick: Approve"
    )
    ok_res = lint_decision_card(good_card)
    assert ok_res["ok"] is True
    assert ok_res["score"] == 100
    assert ok_res["within_budget"] is True
    assert ok_res["has_three_options"] is True
    assert ok_res["has_recommended_pick"] is True

    bad_card = "Should we deploy this change? " + ("extra filler detail " * 30)
    bad_res = lint_decision_card(bad_card)
    assert bad_res["ok"] is False
    assert bad_res["within_budget"] is False
    assert bad_res["has_three_options"] is False
    assert bad_res["has_recommended_pick"] is False

    rc = main(["--card", "--json", "--strict", good_card])
    assert rc == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["ok"] is True
    assert main(["--card", "--strict", bad_card]) == 2


def test_positive_boundary_invariants_score_a_without_negative_words() -> None:
    """Explicit boundary semantics written in positive phrasing earn full Stopband credit."""
    prompt = (
        "In repo worktree, update `reconcile_rows` in pkg/ledger.py. "
        "Done when: pytest passes for all ledger cases. "
        "Preserve every unticketed row unchanged and count each set-aside item once; "
        "restrict edits to Python code and tests. Reply in <=6 lines."
    )
    res = lint_prompt(prompt)
    assert res["grade"] == "A"
    assert res["score"] == 100
    assert res["slots"]["stopband"]["present"] is True
    assert res["slots"]["stopband"]["count"] >= 2
    assert res["warnings"] == []


def test_kolmogorov_floor_warns_on_overcompressed_multifile_prompt() -> None:
    prompt = (
        "Fix overlap in pkg/a.py, pkg/b.py, pkg/c.py, pkg/d.py. "
        "Done when pytest passes. Never edit docs. Reply <=4 lines."
    )
    res = lint_prompt(prompt)
    assert any("Kolmogorov compression risk" in w for w in res["warnings"])
