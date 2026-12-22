"""Tests for `prism.replay` (isolated worktree counterfactual prompt-token replay)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from prism.replay import (
    OutputSetSpec,
    ReplayArm,
    _parse_agy_stream_line,
    _parse_claude_stream_line,
    _parse_codex_stream_line,
    _typed_command,
    build_prism_context_block,
    format_comparison_table,
    run_replay_suite,
    sanitized_replay_env,
)
from prism.watchdog import TrajectoryWatchdog, WatchdogConfig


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
        verify_cmd=f'"{sys.executable}" -c "from calc import add_fee; assert add_fee(10) == 12"',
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


def test_a_replay_leaves_nothing_in_the_temp_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its git objects are read-only. On Windows the clean-up left them there, with the source in them."""
    import os
    import stat
    import tempfile
    from prism.replay import _remove_tree

    repo, base_sha, _ = _init_mini_repo(tmp_path)
    temp = tmp_path / "temp"
    temp.mkdir()
    created: list[str] = []
    real_mkdtemp = tempfile.mkdtemp

    def spy_mkdtemp(*args, **kwargs):
        d = real_mkdtemp(*args, **kwargs)
        created.append(d)
        return d

    monkeypatch.setattr("tempfile.tempdir", str(temp))
    monkeypatch.setattr("prism.replay.tempfile.mkdtemp", spy_mkdtemp)
    run_replay_suite(repo, base_sha, [ReplayArm(name="a", prompt="p")], verify_cmd="exit 0", dry_run=True, verbose=False)
    assert created and all(Path(d).parent == temp for d in created)
    assert list(temp.iterdir()) == []

    # _remove_tree removes read-only dirs/files and never chmods an external symlink target
    victim = tmp_path / "victim.txt"
    victim.write_text("keep", encoding="utf-8")
    os.chmod(victim, 0o444)
    victim_mode = stat.S_IMODE(victim.stat().st_mode)
    box = tmp_path / "ro_box"
    inner = box / "ro_dir"
    inner.mkdir(parents=True)
    ro_file = inner / "obj"
    ro_file.write_text("data", encoding="utf-8")
    os.chmod(ro_file, 0o444)
    try:
        os.symlink(victim, box / "link.txt")
    except OSError:
        pass  # Windows without symlink privileges
    if os.name != "nt":
        os.chmod(inner, 0o500)
    try:
        _remove_tree(box)
        assert not box.exists()
        assert stat.S_IMODE(victim.stat().st_mode) == victim_mode
    finally:
        os.chmod(victim, 0o644)


@pytest.mark.parametrize("backend", ["claude", "codex", "agy"])
def test_a_long_prompt_reaches_the_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backend: str) -> None:
    """Windows takes no command line over 32,767 characters, and Linux no argument over 128 KiB."""
    repo, base_sha, _ = _init_mini_repo(tmp_path)
    got = tmp_path / "got"
    got_argv = tmp_path / "argv"
    tool = tmp_path / "tool.py"
    tool.write_text(
        f"import json, pathlib, sys\n"
        f"pathlib.Path({str(got)!r}).write_bytes(sys.stdin.buffer.read())\n"
        f"pathlib.Path({str(got_argv)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("prism.replay.find_program", lambda name: name)
    monkeypatch.setattr("prism.replay.resolve_argv", lambda argv: [sys.executable, str(tool), *argv])
    prompt = "start é " + "x" * 200_000 + " end"
    run_replay_suite(repo, base_sha, [ReplayArm(name="a", prompt=prompt)], verify_cmd="exit 0", agent_backend=backend, verbose=False)
    assert got.read_text(encoding="utf-8") == prompt
    assert all(len(a) < 1000 for a in json.loads(got_argv.read_text(encoding="utf-8")))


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
        verify_cmd=f'"{sys.executable}" -c "from calc import add_fee; assert add_fee(10) == 12"',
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
        OutputSetSpec(name="O1_v1", commit=v1_sha, inject_files=("test_calc.py",), verify_cmd=f'"{sys.executable}" -m pytest -q test_calc.py'),
        OutputSetSpec(name="O2_skeptic", commit=v2_sha, inject_files=("test_calc.py",), verify_cmd=f'"{sys.executable}" -m pytest -q test_calc.py'),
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


def test_live_usage_accumulation_without_result_event() -> None:
    """Usage emitted on assistant chunks must persist even when a run aborts before `result`."""
    wd = TrajectoryWatchdog(WatchdogConfig(max_assistant_turns=10), goal="fix")
    usage: dict[str, object] = {}
    seen: set[str] = set()
    per_msg: dict[str, dict[str, int]] = {}

    # Two chunks for the same message id m1 (output_tokens grows on chunk 2, input stays constant)
    ev1 = json.dumps({
        "type": "assistant",
        "message": {
            "id": "m1",
            "usage": {"input_tokens": 100, "cache_creation_input_tokens": 500, "cache_read_input_tokens": 2000, "output_tokens": 20},
            "content": [{"type": "text", "text": "Inspecting module"}],
        },
    })
    ev2 = json.dumps({
        "type": "assistant",
        "message": {
            "id": "m1",
            "usage": {"input_tokens": 100, "cache_creation_input_tokens": 500, "cache_read_input_tokens": 2000, "output_tokens": 75},
            "content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "a.py"}}],
        },
    })
    ev3 = json.dumps({
        "type": "assistant",
        "message": {
            "id": "m2",
            "usage": {"input_tokens": 50, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 3000, "output_tokens": 60},
            "content": [{"type": "text", "text": "Editing module"}],
        },
    })
    for ev in (ev1, ev2, ev3):
        _parse_claude_stream_line(ev, wd, "arm", usage, seen, per_msg, verbose=False)

    assert usage["input_tokens"] == 150
    assert usage["cache_creation_input_tokens"] == 500
    assert usage["cache_read_input_tokens"] == 5000
    assert usage["output_tokens"] == 135
    assert usage["peak_context_tokens"] == 3050
    assert usage["usage_source"] == "assistant_stream"


def test_parse_agy_stream_line_normalizes_usage_and_tools() -> None:
    wd = TrajectoryWatchdog(WatchdogConfig(max_assistant_turns=10), goal="fix")
    usage: dict[str, object] = {}
    state: dict[str, object] = {}
    per_msg: dict[str, dict[str, int]] = {}

    lines = [
        json.dumps({"event": "init", "init": {"model": "gemini-4-carbon-low"}}),
        json.dumps({
            "event": "step_update",
            "step_update": {"step_index": 1, "state": "ACTIVE", "step_type": "agent_response", "text_delta": "Checking "},
        }),
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "state": "DONE",
                "step_type": "agent_response",
                "text_delta": "calc.py",
                "usage": {"input_tokens": 1200, "output_tokens": 30, "thinking_tokens": 10, "cache_read_tokens": 400},
            },
        }),
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 2,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "edit_file",
                "tool_info": {"parameters": {"Path": "calc.py"}, "output": "Applied 1 edit"},
            },
        }),
        json.dumps({
            "event": "step_update",
            "step_update": {
                "step_index": 3,
                "state": "DONE",
                "step_type": "tool",
                "tool_name": "edit_file",
                "tool_info": {"parameters": {"Path": "calc.py"}, "output": "Applied 1 edit"},
            },
        }),
    ]
    for ln in lines:
        _parse_agy_stream_line(ln, wd, "agy_arm", usage, state, per_msg, verbose=False)

    assert usage["resolved_model"] == "gemini-4-carbon-low"
    assert usage["input_tokens"] == 1200
    assert usage["cache_read_input_tokens"] == 400
    assert usage["output_tokens"] == 30
    assert usage["thinking_tokens"] == 10
    assert usage["peak_context_tokens"] == 1600
    # Consecutive edit success receipts must NOT trigger false stuck_tool_loops
    assert wd.verdict().stuck_tool_loops == 0
    assert wd.verdict().assistant_turns == 1
    assert wd.verdict().tool_turns == 2


def test_watchdog_stage2_state_packet_reset_recovers(tmp_path: Path) -> None:
    """When Stage 1 trips the watchdog, Stage 2 starts fresh with the 6-line State Packet and passes."""
    repo, base_sha, gold_sha = _init_mini_repo(tmp_path)

    # Mock agent: Stage 1 stalls without fixing calc.py; Stage 2 sees FRESH CONTEXT CONTINUATION and fixes it!
    two_stage_agent = tmp_path / "two_stage_agent.py"
    two_stage_agent.write_text(
        "import json, os, pathlib\n"
        "p = os.environ['PRISM_REPLAY_PROMPT']\n"
        "if 'FRESH CONTEXT CONTINUATION' not in p:\n"
        "    for i in range(4):\n"
        "        print(json.dumps({'type':'assistant','message':{'id':f's1_{i}','usage':{'input_tokens':100,'output_tokens':15},'content':[{'type':'text','text':f'wandering turn {i}'}]}}), flush=True)\n"
        "else:\n"
        "    pathlib.Path('calc.py').write_text('def add_fee(x: int) -> int:\\n    return x + 2\\n')\n"
        "    print(json.dumps({'type':'assistant','message':{'id':'s2_1','usage':{'input_tokens':80,'output_tokens':25},'content':[{'type':'text','text':'Fixed calc.py from reset packet'}]}}), flush=True)\n"
        "    print(json.dumps({'type':'result','usage':{'input_tokens':80,'output_tokens':25,'cache_read_input_tokens':0}}), flush=True)\n",
        encoding="utf-8",
    )

    arm = ReplayArm(
        name="reset_recovery",
        prompt="Fix add_fee in calc.py to return x + 2. Never edit test_calc.py.",
        max_turns=2,
        watchdog_abort=True,
        watchdog_config=WatchdogConfig(max_assistant_turns=2),
        reset_on_watchdog_trip=True,
        watchdog_checkpoint_gate=False,
        stage2_max_turns=4,
    )
    res = run_replay_suite(
        repo,
        base_sha,
        [arm],
        verify_cmd=f'"{sys.executable}" -c "from calc import add_fee; assert add_fee(10) == 12"',
        gold_commit=gold_sha,
        custom_agent_cmd=[sys.executable, str(two_stage_agent)],
        verbose=False,
    )[0]
    assert res.verify_passed is True
    assert res.agent_usage["reset_triggered"] is True
    assert res.agent_usage["stage1_turns"] == 2
    assert res.agent_usage["stage2_turns"] == 1
    assert res.assistant_turns == 3
    # Combined usage from Stage 1 (2*100=200 in, 2*15=30 out) + Stage 2 (80 in, 25 out)
    assert res.agent_usage["input_tokens"] == 280
    assert res.agent_usage["output_tokens"] == 55
    assert "reset_stage2_completed" in res.watchdog_reasons
    assert "1. Goal:" in res.state_packet_reset and "6. Next:" in res.state_packet_reset


def test_the_second_worker_learns_which_files_the_first_one_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, base_sha, gold_sha = _init_mini_repo(tmp_path)
    agent = tmp_path / "agent.py"
    agent.write_text(
        "import json, os, pathlib\n"
        "calc, prompt = os.path.abspath('calc.py'), os.environ['PRISM_REPLAY_PROMPT']\n"
        "if 'FRESH CONTEXT CONTINUATION' in prompt:\n"
        "    pathlib.Path(__file__).with_name('second.txt').write_text(prompt, encoding='utf-8')\n"
        "for n in range(2):\n"
        "    use = {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': calc}}\n"
        "    print(json.dumps({'type': 'assistant', 'message': {'id': f'm{n}', 'content': [use]}}), flush=True)\n",
        encoding="utf-8",
    )
    arm = ReplayArm(
        name="reset",
        prompt="Raise the fee.",
        watchdog_config=WatchdogConfig(max_assistant_turns=2),
        reset_on_watchdog_trip=True,
        watchdog_checkpoint_gate=False,
    )
    command = [sys.executable, str(agent)]
    run_replay_suite(repo, base_sha, [arm], verify_cmd="exit 0", gold_commit=gold_sha, custom_agent_cmd=command)
    second = (tmp_path / "second.txt").read_text(encoding="utf-8")
    assert "3. Files: calc.py\n" in second and "## calc.py" in second
    assert capsys.readouterr().out.count(f"Read(.{os.sep}calc.py)") == 4


@pytest.mark.parametrize("tool", ["claude", "agy", "codex"])
def test_files_are_found_in_a_worktree_with_a_long_path(tmp_path: Path, tool: str) -> None:
    folder = tmp_path / ("long" * 20) / "wt"
    file = str(folder / "src" / "pay.py")
    wd = TrajectoryWatchdog(folder=folder)
    if tool == "claude":
        use = {"type": "tool_use", "name": "Read", "input": {"file_path": file}}
        event = {"type": "assistant", "message": {"id": "m1", "content": [use]}}
        _parse_claude_stream_line(json.dumps(event), wd, "arm", {}, set(), {}, verbose=False)
    elif tool == "agy":
        info = {"parameters": {"Path": file}, "output": "Applied 1 edit"}
        step = {"step_index": 1, "state": "DONE", "step_type": "tool", "tool_name": "edit_file", "tool_info": info}
        _parse_agy_stream_line(json.dumps({"event": "step_update", "step_update": step}), wd, "arm", {}, {}, {}, verbose=False)
    else:
        item = {"type": "file_change", "changes": [{"path": file}]}
        _parse_codex_stream_line(json.dumps({"type": "item.completed", "item": item}), wd, "arm", {}, {}, verbose=False)
    assert wd.verdict().touched_files == ("src/pay.py",)


def test_proportional_prism_budget_preserves_all_files(tmp_path: Path) -> None:
    """Tight multi-file budgets allocate proportionally per file instead of amputating tail files."""
    files = []
    for idx in range(5):
        rp = f"mod_{idx}.py"
        body = "\n".join(
            f"def fn_{idx}_{j}(x: int) -> int:\n    '''Docstring {idx}_{j}.'''\n    return x + {j}\n"
            for j in range(25)
        )
        (tmp_path / rp).write_text(body, encoding="utf-8")
        files.append(rp)

    block, raw_t, comp_t = build_prism_context_block(
        tmp_path, files, task="Fix fn_4_0 and fn_0_0", budget_tokens=450
    )
    assert raw_t > comp_t > 0
    assert "5 files balanced" in block
    # Every single one of the 5 files (including the tail file mod_4.py!) must be represented
    for rp in files:
        assert rp in block, f"Spatial aliasing dropped {rp} from tight Prism map!"


def test_replay_checkpoint_gate_defers_clean_read_so_agent_lands_edit(tmp_path: Path) -> None:
    """With checkpoint_gate=True, a zero-diff read turn at turn_cap is deferred so turn 3 lands the edit."""
    repo, base_sha, gold_sha = _init_mini_repo(tmp_path)
    reader_then_editor = tmp_path / "reader_then_editor.py"
    reader_then_editor.write_text(
        "import json, pathlib, time\n"
        "for i in range(2):\n"
        "    print(json.dumps({'type':'assistant','message':{'id':f'r_{i}','usage':{'input_tokens':50,'output_tokens':10},'content':[{'type':'text','text':f'Reading distinct file section_{i} alpha_{i}'}]}}), flush=True)\n"
        "time.sleep(0.25)\n"
        "pathlib.Path('calc.py').write_text('def add_fee(x: int) -> int:\\n    return x + 2\\n')\n"
        "print(json.dumps({'type':'assistant','message':{'id':'e_1','usage':{'input_tokens':50,'output_tokens':20},'content':[{'type':'text','text':'Applied edit to calc.py'}]}}), flush=True)\n"
        "print(json.dumps({'type':'result','usage':{'input_tokens':150,'output_tokens':40,'cache_read_input_tokens':0}}), flush=True)\n",
        encoding="utf-8",
    )
    arm = ReplayArm(
        name="checkpoint_deferred",
        prompt="Fix add_fee in calc.py to return x + 2.",
        max_turns=2,
        watchdog_abort=True,
        watchdog_config=WatchdogConfig(max_assistant_turns=2),
        watchdog_checkpoint_gate=True,
    )
    res = run_replay_suite(
        repo,
        base_sha,
        [arm],
        verify_cmd=f'"{sys.executable}" -c "from calc import add_fee; assert add_fee(10) == 12"',
        gold_commit=gold_sha,
        custom_agent_cmd=[sys.executable, str(reader_then_editor)],
        verbose=False,
    )[0]
    assert res.verify_passed is True
    assert res.agent_usage.get("checkpoint_gate_deferred") is True


@pytest.mark.parametrize(
    "shell",
    [
        r"'C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe' -Command",
        r"'C:\Program Files\PowerShell\7\pwsh.exe' -NoProfile -Command",
        r"'C:\WINDOWS\system32\cmd.exe' /c",
        "/bin/bash -lc",
        "/bin/sh -c",
    ],
)
def test_codex_commands_are_told_apart_by_what_was_typed(shell: str) -> None:
    wd = TrajectoryWatchdog(folder=Path.cwd())
    file = Path.cwd() / "src" / "pay.py"
    for command in (f"type {file}", "copy rates.csv build", "mkdir reports"):
        assert _typed_command(f"{shell} '{command}'") == command
        item = {"type": "command_execution", "command": f"{shell} '{command}'", "aggregated_output": ""}
        _parse_codex_stream_line(json.dumps({"type": "item.completed", "item": item}), wd, "arm", {}, {}, verbose=False)
    verdict = wd.verdict()
    assert (verdict.stuck_tool_loops, verdict.touched_files) == (0, ("src/pay.py",))
    for other in ("ls", "git log -1", "echo 'not closed", "git commit -c HEAD", "pytest -c pyproject.toml", "wc -c file.py", "grep -c pat"):
        assert _typed_command(other) == other
    assert _typed_command(r"'C:\WINDOWS\system32\cmd.exe' /C 'dir'") == "dir"
    assert _typed_command(r"'C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe' -command 'ls'") == "ls"
    assert _typed_command(r"cmd.exe /c .\run.cmd") == r".\run.cmd"
    assert _typed_command(r"cmd.exe /c type src\pay.py") == r"type src\pay.py"


@pytest.mark.parametrize("quoted, typed", [  # as the library quotes them that Codex uses, shlex 1.3 for Rust
    (r'"type src\\pay.py"', r"type src\pay.py"),
    (r"""'$text = type src'"\\pay.py; "'$text.Length'""", r"$text = type src\pay.py; $text.Length"),
    (r''''type "$dir'"\\pay.py\""''', r'type "$dir\pay.py"'),
    (r'''"type \"src\\pay.py\" | Select-String 'rate'"''', r"""type "src\pay.py" | Select-String 'rate'"""),
    (r'''"'src\\run me.cmd'"''', r"'src\run me.cmd'"),
])
def test_a_command_is_read_the_way_codex_quotes_it_on_windows(quoted: str, typed: str) -> None:
    shell = r'''"C:\\WINDOWS\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -Command '''
    assert _typed_command(shell + quoted) == typed
    bare_shell = r"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe -Command "
    assert _typed_command(bare_shell + quoted) == typed


def test_typed_command_handles_posix_escapes_and_unterminated_payload() -> None:
    assert _typed_command(r"bash -c echo\ hi") == "echo hi"
    assert _typed_command(r"bash -c e\cho") == "echo"
    unterminated = r'C:\Windows\powershell.exe -Command "echo \"'
    assert _typed_command(unterminated) == unterminated


def test_parse_codex_stream_line_tracks_usage_and_watchdog() -> None:
    """Codex JSONL streaming feeds Watchdog and normalizes cumulative/cached token usage."""
    wd = TrajectoryWatchdog(goal="fix billing bug")
    usage: dict[str, object] = {"backend": "codex"}
    state: dict[str, object] = {}

    _parse_codex_stream_line(json.dumps({"type": "thread.started", "thread_id": "th-42"}), wd, "codex_arm", usage, state, verbose=False)
    _parse_codex_stream_line(json.dumps({"type": "turn.started"}), wd, "codex_arm", usage, state, verbose=False)
    _parse_codex_stream_line(
        json.dumps({"type": "item.completed", "item": {"type": "agent_message", "phase": "commentary", "text": "Inspecting billing/fuel.py"}}),
        wd, "codex_arm", usage, state, verbose=False,
    )
    _parse_codex_stream_line(
        json.dumps({"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "billing/fuel.py"}]}}),
        wd, "codex_arm", usage, state, verbose=False,
    )
    _parse_codex_stream_line(
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1000, "cached_input_tokens": 800, "output_tokens": 120}}),
        wd, "codex_arm", usage, state, verbose=False,
    )
    assert usage["thread_id"] == "th-42"
    assert usage["input_tokens"] == 200
    assert usage["cache_read_input_tokens"] == 800
    assert usage["output_tokens"] == 120
    assert usage["num_turns"] == 1
    assert wd.verdict().assistant_turns == 1
    assert wd.verdict().tool_turns == 1
