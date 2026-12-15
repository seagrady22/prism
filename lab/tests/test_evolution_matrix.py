"""Tests for lab.evolution_matrix (v0 -> vN & skeptic combination matrix harness)."""
from __future__ import annotations

from pathlib import Path
from lab.evolution_matrix import (
    EpochSpec,
    STRATIFIED_CORPUS,
    compute_factorial_2x2,
    evaluate_epoch,
    render_markdown_report,
    run_pipeline_ablation,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_evaluate_current_head_reaches_100pct_hardening_and_zero_cycles() -> None:
    row = evaluate_epoch(
        REPO_ROOT,
        EpochSpec("head_check", "HEAD", "Tier-244 + Triad", "triad-skeptic"),
    )
    assert row["available"] is True
    assert row["dependency_cycles"] == 0
    assert row["supported_suffixes"] >= 5000
    assert row["corpus_parsed"] == len(STRATIFIED_CORPUS)
    assert row["security_passed"] == row["security_total"]
    assert row["scanner_passed"] == row["scanner_total"]
    assert row["invariant_passed"] == row["invariant_total"]
    assert row["overall_hardening_pct"] == 100.0
    assert row["tag_team_runners"] == ["claude", "gemini", "codex"]


def test_pipeline_ablation_and_factorial_rendering() -> None:
    ablation = run_pipeline_ablation()
    assert len(ablation) >= 5
    raw = ablation[0]
    addr = ablation[1]
    assert raw["ratio_vs_raw"] == 1.0
    assert addr["ratio_vs_raw"] > 1.2

    # Synthetic 2x2 factorial delta verification
    fake_rows = [
        {"available": True, "label": "v6_v031_post_opus", "sha": "43f0306", "date": "2026-12-15", "skeptic_stage": "opus", "prism_modules": 144, "lang_tier_files": 107, "supported_suffixes": 2000, "dependency_cycles": 0, "corpus_parsed": 10, "corpus_total": 16, "corpus_parsed_pct": 62.5, "multiband_tokens": 300, "multiband_ratio": 2.0, "frozen_5turn_ratio": 4.0, "security_passed": 3, "security_total": 12, "scanner_passed": 1, "scanner_total": 7, "invariant_passed": 1, "invariant_total": 7, "overall_hardening_pct": 19.2, "tag_team_runners": ["claude", "gemini"]},
        {"available": True, "label": "v7_tier244_pre_triad", "sha": "fec1c31", "date": "2026-12-15", "skeptic_stage": "pre-triad", "prism_modules": 272, "lang_tier_files": 235, "supported_suffixes": 5700, "dependency_cycles": 1, "corpus_parsed": 16, "corpus_total": 16, "corpus_parsed_pct": 100.0, "multiband_tokens": 400, "multiband_ratio": 2.2, "frozen_5turn_ratio": 4.2, "security_passed": 3, "security_total": 12, "scanner_passed": 1, "scanner_total": 7, "invariant_passed": 1, "invariant_total": 7, "overall_hardening_pct": 19.2, "tag_team_runners": ["claude", "gemini"]},
        {"available": True, "label": "v8_tier116_post_triad", "sha": "56b1432", "date": "2026-12-15", "skeptic_stage": "triad", "prism_modules": 144, "lang_tier_files": 107, "supported_suffixes": 2000, "dependency_cycles": 0, "corpus_parsed": 10, "corpus_total": 16, "corpus_parsed_pct": 62.5, "multiband_tokens": 300, "multiband_ratio": 2.0, "frozen_5turn_ratio": 4.0, "security_passed": 12, "security_total": 12, "scanner_passed": 7, "scanner_total": 7, "invariant_passed": 7, "invariant_total": 7, "overall_hardening_pct": 100.0, "tag_team_runners": ["claude", "gemini", "codex"]},
        {"available": True, "label": "v9_united_main", "sha": "829f756", "date": "2026-12-15", "skeptic_stage": "triad", "prism_modules": 272, "lang_tier_files": 235, "supported_suffixes": 5700, "dependency_cycles": 0, "corpus_parsed": 16, "corpus_total": 16, "corpus_parsed_pct": 100.0, "multiband_tokens": 400, "multiband_ratio": 2.2, "frozen_5turn_ratio": 4.2, "security_passed": 12, "security_total": 12, "scanner_passed": 7, "scanner_total": 7, "invariant_passed": 7, "invariant_total": 7, "overall_hardening_pct": 100.0, "tag_team_runners": ["claude", "gemini", "codex"]},
    ]
    fact = compute_factorial_2x2(fake_rows)
    assert fact["available"] is True
    assert fact["deltas"]["languages_only_cycles_delta"] == 1
    assert fact["deltas"]["combined_cycles_delta"] == 0
    assert fact["deltas"]["combined_hardening_delta"] == 80.8

    md = render_markdown_report({"epochs": fake_rows, "factorial_2x2": fact, "pipeline_ablation": ablation})
    assert "2×2 Factorial Matrix" in md
    assert "Feature Combination Ablation Matrix" in md
