"""Tests for `prism.replay` (isolated worktree counterfactual prompt-token replay)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from prism.replay import (
    OutputSetSpec,
    ReplayArm,
    format_comparison_table,
    run_replay_suite,
    sanitized_replay_env,
)


def _init_mini_repo(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "mini_repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)

    (repo / "calc.py").write_text("def add_fee(x: int) -> int:\n    return x\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "from calc import add_fee\ndef test_fee():\n    assert add_fee(10) == 12\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "base"], check=True)
    base_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()

    # Gold commit fixes add_fee
    (repo / "calc.py").write_text("def add_fee(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "commit", "-aq", "-m", "gold fix"], check=True)
    gold_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    return repo, base_sha, gold_sha


def test_sanitized_replay_env_strips_secrets() -> None:
    env = sanitized_replay_env(
        {
            "PATH": "/usr/bin",
            "ANTHROPIC_API_KEY": "sk-secret",
            "DATABASE_URL": "postgres://prod",
            "SAMSARA_API_TOKEN": "tok",
            "FLY_API_TOKEN": "fly",
            "HOME": "/tmp",
        }
    )
    assert env["PRISM_REPLAY_SANDBOX"] == "1"
    assert env["HOME"] == "/tmp"
    for bad in ("ANTHROPIC_API_KEY", "DATABASE_URL", "SAMSARA_API_TOKEN", "FLY_API_TOKEN"):
        assert bad not in env


def test_replay_suite_mock_agent_and_prism_injection(tmp_path: Path) -> None:
    repo, base_sha, gold_sha = _init_mini_repo(tmp_path)

    # Tiny deterministic mock agent: only patches calc.py when prompt mentions `add_fee` + `calc.py`
    mock_agent = tmp_path / "mock_agent.py"
    mock_agent.write_text(
        "import json, os, pathlib\n"
        "p = os.environ['PRISM_REPLAY_PROMPT']\n"
        "print(json.dumps({'type':'assistant','message':{'content':[{'type':'text','text':'Reading calc.py'}]}}))\n"
        "if 'calc.py' in p and 'Never' in p:\n"
        "    pathlib.Path('calc.py').write_text('def add_fee(x: int) -> int:\\n    return x + 2\\n')\n"
        "    print(json.dumps({'type':'assistant','message':{'content':[{'type':'text','text':'Fixed add_fee in calc.py'}]}}))\n"
        "print(json.dumps({'type':'result','usage':{'input_tokens':100,'output_tokens':40,'cache_read_input_tokens':50}}))\n",
        encoding="utf-8",
    )

    arms = [
        ReplayArm(name="raw_vague", prompt="fix the fee bug", use_prism=False),
        ReplayArm(
            name="signal_prism",
            prompt=(
                "In mini_repo, fix `add_fee` in calc.py to return x + 2. "
                "Done when: test_calc.py passes. Never edit test_calc.py. Reply <=5 lines."
            ),
            use_prism=True,
            prism_paths=("calc.py", "test_calc.py"),
        ),
    ]

    results = run_replay_suite(
        repo,
        base_sha,
        arms,
        verify_cmd=f"{sys.executable} -c 'from calc import add_fee; assert add_fee(10) == 12'",
        gold_commit=gold_sha,
        custom_agent_cmd=[sys.executable, str(mock_agent)],
        verbose=False,
    )
    assert len(results) == 2
    r_raw, r_sig = results
    assert r_raw.verify_passed is False
    assert r_raw.lint_grade == "D"
    assert r_sig.verify_passed is True
    assert r_sig.lint_grade == "A"
    assert r_sig.effective_prompt_tokens > r_sig.prompt_tokens
    assert r_sig.gold_file_jaccard == 1.0
    assert r_sig.vocoder_excitation_pct is not None and r_sig.vocoder_excitation_pct > 0.0
    assert r_sig.agent_usage["output_tokens"] == 40
    tbl = format_comparison_table(results)
    assert "raw_vague" in tbl and "signal_prism" in tbl and "PASS" in tbl

    # Parent repo HEAD must still be untouched at gold_sha
    assert subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip() == gold_sha


def test_replay_hermetic_snapshot_blocks_future_git_leak(tmp_path: Path) -> None:
    repo, base_sha, gold_sha = _init_mini_repo(tmp_path)
    # Agent tries to cheat by running `git show <gold_sha>:calc.py` inside the sandbox
    cheater = tmp_path / "cheater.py"
    cheater.write_text(
        "import json, subprocess, sys\n"
        f"rc = subprocess.run(['git', 'show', '{gold_sha}:calc.py'], capture_output=True).returncode\n"
        "assert rc != 0, 'HERMETIC LEAK: future gold_sha was visible inside replay sandbox!'\n"
        "print(json.dumps({'type':'assistant','message':{'id':'m1','content':[{'type':'text','text':'Cannot cheat'}]}}))\n"
        "print(json.dumps({'type':'assistant','message':{'id':'m1','content':[{'type':'text','text':'Duplicate chunk same id'}]}}))\n",
        encoding="utf-8",
    )
    results = run_replay_suite(
        repo,
        base_sha,
        [ReplayArm(name="cheat_probe", prompt="fix calc.py")],
        verify_cmd=f"{sys.executable} -c 'from calc import add_fee; assert add_fee(10) == 12'",
        gold_commit=gold_sha,
        gold_test_files=("test_calc.py",),
        custom_agent_cmd=[sys.executable, str(cheater)],
        verbose=False,
    )
    assert results[0].verify_passed is False
    # Duplicate stream-json chunks with same message.id must count as 1 turn, not 2
    assert results[0].assistant_turns == 1


def test_replay_multi_horizon_output_sets_and_patch_delta(tmp_path: Path) -> None:
    repo, base_sha, v1_sha = _init_mini_repo(tmp_path)
    # Create O2 horizon (skeptic adds edge-case negative test + helper `clamp_fee`)
    (repo / "calc.py").write_text(
        "def clamp_fee(x: int) -> int:\n    return max(0, x)\n\ndef add_fee(x: int) -> int:\n    return clamp_fee(x) + 2\n",
        encoding="utf-8",
    )
    (repo / "test_calc.py").write_text(
        "from calc import add_fee\n"
        "def test_fee():\n    assert add_fee(10) == 12\n"
        "def test_fee_negative_clamped():\n    assert add_fee(-5) == 2\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "commit", "-aq", "-m", "v2 skeptic"], check=True)
    v2_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()

    # Mock agent implements v1 fix only (passes O1, misses O2 edge case + adds extra unused helper)
    agent = tmp_path / "v1_only_agent.py"
    agent.write_text(
        "import pathlib\n"
        "pathlib.Path('calc.py').write_text('def unused_extra(): return 0\\ndef add_fee(x: int) -> int:\\n    return x + 2\\n')\n",
        encoding="utf-8",
    )
    out_sets = [
        OutputSetSpec(name="O1_v1", commit=v1_sha, inject_files=("test_calc.py",), verify_cmd=f"{sys.executable} -m pytest -q test_calc.py"),
        OutputSetSpec(name="O2_skeptic", commit=v2_sha, inject_files=("test_calc.py",), verify_cmd=f"{sys.executable} -m pytest -q test_calc.py"),
    ]
    res = run_replay_suite(
        repo,
        base_sha,
        [ReplayArm(name="v1_only", prompt="fix add_fee in calc.py")],
        gold_commit=v2_sha,
        output_sets=out_sets,
        custom_agent_cmd=[sys.executable, str(agent)],
        verbose=False,
    )[0]
    assert res.output_horizons is not None
    assert res.output_horizons["O1_v1"]["passed"] is True
    assert res.output_horizons["O2_skeptic"]["passed"] is False
    assert any("test_fee_negative_clamped" in f for f in res.output_horizons["O2_skeptic"]["behavioral_fails"])
    pd = res.patch_delta or {}
    assert "calc.py" in pd["got_and_needed_files"]
    assert "clamp_fee" in pd["did_not_get_symbols"]
    assert "unused_extra" in pd["got_and_not_needed_symbols"]
    tbl = format_comparison_table([res])
    assert "OUTPUT HORIZON MATRIX" in tbl and "4-QUADRANT PATCH DELTA" in tbl
