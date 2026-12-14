"""Tests for `prism.prompt_lint` (Signal-Dense Prompt Linter + Prose Vocoder audit)."""
from __future__ import annotations

import json
from pathlib import Path

from prism.prompt_lint import format_lint_report, lint_prompt, main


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
