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


def test_evaluate_current_head_reaches_100pct_hardening_and_zero_cycles(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.write_text("", encoding="utf-8")
    (tmp_path / "link").symlink_to(target)  # one of the checks makes a file symlink too
    row = evaluate_epoch(
        REPO_ROOT,
        EpochSpec("head_check", "HEAD", "Tier-253 + Frontier", "triad+focus"),
    )
    assert row["available"] is True
    assert row["dependency_cycles"] == 0
    assert row["supported_suffixes"] >= 5900
    assert row["corpus_parsed"] == len(STRATIFIED_CORPUS)
    assert row["security_passed"] == row["security_total"]
    assert row["scanner_passed"] == row["scanner_total"]
    assert row["invariant_passed"] == row["invariant_total"]
    assert row["frontier_passed"] == row["frontier_total"] == 10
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
    assert "Production Verification Lessons Learned" in md


def test_billing_benchmark_repo_and_mock_replay_matrix(tmp_path: Path) -> None:
    """Base billing benchmark fails O0+O1; gold passes O0+O1; mock replay matrix runs cleanly."""
    import json
    import subprocess
    import sys
    from lab.evolution_matrix import (
        BILLING_BENCHMARK_GOLD_OVERRIDES,
        materialize_billing_benchmark_repo,
        run_live_replay_matrix,
    )

    repo_dir, base_sha, gold_sha = materialize_billing_benchmark_repo(tmp_path / "b")
    # Base fails public O0 tests
    subprocess.run(["git", "checkout", "-q", base_sha], cwd=repo_dir, check=True)
    r_base = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_billing_public.py"], cwd=repo_dir)
    assert r_base.returncode != 0
    # Gold passes BOTH public O0 and holdout O1 tests
    subprocess.run(["git", "checkout", "-q", gold_sha], cwd=repo_dir, check=True)
    r_gold = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_billing_public.py", "tests/test_billing_holdout.py"],
        cwd=repo_dir,
    )
    assert r_gold.returncode == 0

    # Deterministic mock agent applies the gold fix and emits stream-json usage
    mock_script = tmp_path / "mock_agent.py"
    fixes_json = json.dumps({k: v for k, v in BILLING_BENCHMARK_GOLD_OVERRIDES.items() if k.startswith("billing/")})
    mock_script.write_text(
        "import json, pathlib\n"
        f"fixes = json.loads({fixes_json!r})\n"
        "for rel, txt in fixes.items():\n"
        "    pathlib.Path(rel).write_text(txt, encoding='utf-8')\n"
        "print(json.dumps({'type':'assistant','message':{'id':'m1','usage':{'input_tokens':100,'cache_read_input_tokens':400,'output_tokens':50},'content':[{'type':'text','text':'Fixed all 3 billing bugs.'}]}}), flush=True)\n"
        "print(json.dumps({'type':'result','usage':{'input_tokens':100,'cache_read_input_tokens':400,'output_tokens':50}}), flush=True)\n",
        encoding="utf-8",
    )
    rows = run_live_replay_matrix(
        REPO_ROOT,
        backends=("claude",),
        context_refs=(("raw", None), ("v9_united", "HEAD")),
        max_turns=4,
        timeout_seconds=30,
        custom_agent_cmd=[sys.executable, str(mock_script)],
        verbose=False,
    )
    assert len(rows) == 2
    for row in rows:
        assert row["o0_public_pass"] is True
        assert row["o1_holdout_pass"] is True
        assert row["cache_hit_pct"] == 80.0
    # Prism v9 arm carries pre-compressed context metadata
    assert rows[1]["prism_raw_tokens"] > 0 and rows[1]["prism_comp_tokens"] > 0


def test_haystack_benchmark_v9_vs_v14_lambdaphone_and_polyglot(tmp_path: Path) -> None:
    """50-file haystack isolates 3/3 hidden targets, cuts context >4x vs v9, and extracts 6/6 Tier-253/Core-Heal files."""
    import subprocess
    import sys
    from lab.haystack_benchmark import (
        HAYSTACK_TASK,
        build_haystack_context,
        materialize_haystack_benchmark_repo,
    )

    repo_dir, base_sha, gold_sha, file_cnt = materialize_haystack_benchmark_repo(tmp_path / "haystack")
    assert file_cnt == 50

    # Base fails public O0; gold passes both O0 public and O1 holdout
    subprocess.run(["git", "checkout", "-q", base_sha], cwd=repo_dir, check=True)
    r_base = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_ops_public.py"], cwd=repo_dir)
    assert r_base.returncode != 0

    subprocess.run(["git", "checkout", "-q", gold_sha], cwd=repo_dir, check=True)
    r_gold = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_ops_public.py", "tests/test_ops_holdout.py"],
        cwd=repo_dir,
    )
    assert r_gold.returncode == 0

    # Evaluate context builders strictly against base_sha (no gold history leak)
    subprocess.run(["git", "checkout", "-q", base_sha], cwd=repo_dir, check=True)
    # Shallow CI checkouts (GitHub Actions) lack historical sha 829f756: fall back to HEAD (no lambdaphone).
    v9_ref = "829f756"
    has_v9 = subprocess.run(
        ["git", "cat-file", "-e", f"{v9_ref}^{{commit}}"], cwd=REPO_ROOT, capture_output=True
    ).returncode == 0
    if not has_v9:
        v9_ref = "HEAD"
    ctx_v9 = build_haystack_context(REPO_ROOT, repo_dir, v9_ref, task=HAYSTACK_TASK, use_lambdaphone=False)
    ctx_v14 = build_haystack_context(REPO_ROOT, repo_dir, "HEAD", task=HAYSTACK_TASK, use_lambdaphone=True, top_k=8)

    assert ctx_v14["focus_meta"]["used_lambdaphone"] is True
    assert ctx_v14["target_recall"] == ctx_v14["target_total"] == 3
    assert ctx_v14["files_included"] < ctx_v9["files_included"]
    assert ctx_v14["comp_tokens"] * 4 < ctx_v9["comp_tokens"]
    assert ctx_v14["poly_extracted"] == ctx_v14["poly_total"] == 6
    if has_v9:
        assert ctx_v9["poly_extracted"] < ctx_v14["poly_extracted"]
    else:  # HEAD-vs-HEAD fallback: same extractor on both sides
        assert ctx_v9["poly_extracted"] <= ctx_v14["poly_extracted"]

