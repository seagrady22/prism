"""Tests for `prism-swarm` CLI orchestrator and Ch. 10 Eq. 10.16/10.25 Doppler collisions."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import pytest

from prism.dsp_fx import doppler_trajectory_shift, update_session_envelope
from prism.mcp_server import SecurityError
from prism.tag_team import (
    DEFAULT_CODEX_MODEL,
    _add_worktree,
    build_claude_argv,
    build_codex_argv,
    build_prism_codex_mcp_toml,
    build_prism_mcp_config,
    build_relay_baton,
    inspect_tag_team_status,
    main as swarm_main,
    parse_claude_json_output,
    parse_codex_jsonl_output,
    plan_swarm,
    resolve_codex_model,
    run_swarm,
    validate_worktree_base,
)

CORE_A = '''\
import os
import ctypes

def compute_billing_rate(hours: float, rate: float) -> float:
    if hours <= 0:
        return 0.0
    return round(hours * rate, 2)

def commit_billing_rows(rows: list[dict], handle: object) -> int:
    if not rows:
        raise ValueError("empty")
    if handle is None:
        return -1
    count = 0
    for row in rows:
        if row.get("amt", 0) < 0:
            raise ValueError("neg")
        if os.environ.get("DRY"):
            continue
        assert row.get("job_id")
        if ctypes.c_void_p(0).value is None:
            # UPDATE COMMIT
            count += 1
    return count
'''

CORE_B = '''\
import os
import ctypes

def flush_gps_cache(fixes: list[dict], force: bool = False) -> int:
    if not fixes:
        raise ValueError("no fixes")
    if not force and os.environ.get("LOCK_GPS"):
        return -1
    written = 0
    for fx in fixes:
        if fx.get("lat", 0) == 0:
            raise ValueError("zero lat")
        assert fx.get("truck_id")
        if ctypes.c_void_p(0).value is None:
            # DELETE INSERT ROLLBACK
            written += 1
    return written
'''

NATIVE_SHIM = '''\
import ctypes

def native_compute_rate(hours: float, rate: float) -> float:
    if hours <= 0:
        return 0.0
    return hours * rate
'''

TEST_ORACLE = '''\
from core_a import compute_billing_rate

def test_compute_billing_rate():
    assert compute_billing_rate(8.0, 100.0) == 800.0
'''


def test_swarm_plan_spatial_sharding_disjoint_ownership_and_imd_split(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "pkg" / "core_a.py").write_text(CORE_A, encoding="utf-8")
    (repo / "pkg" / "core_b.py").write_text(CORE_B, encoding="utf-8")
    (repo / "pkg" / "_native_rate.py").write_text(NATIVE_SHIM, encoding="utf-8")
    (repo / "tests" / "test_rate.py").write_text(TEST_ORACLE, encoding="utf-8")
    # Sensitive .env file in same folder must NEVER be discovered by directory walk
    (repo / "pkg" / ".env").write_text("SECRET=should_never_load\n", encoding="utf-8")

    plan = plan_swarm(
        root=repo,
        targets=["pkg", "tests"],
        task="audit compute_billing_rate, flush_gps_cache, native shim, and test oracle",
        workers=3,
        budget_per_worker=1200,
    )
    assert plan.total_files == 4
    assert plan.delay_lines_required == min(plan.total_files, len(plan.workers))
    assert plan.brief_tokens_total > 0

    # Strictly disjoint write ownership across ALL workers (Ch. 10 p. 247 non-overlapping write pointers)
    all_owned = [p for w in plan.workers for p in w.owned_paths]
    assert len(all_owned) == len(set(all_owned)) == 4
    assert not any(".env" in p for p in all_owned)

    # Spatial axes separated cleanly (+Z tests vs -Z native vs domain)
    roles = {w.role for w in plan.workers}
    assert "contracts-tests" in roles
    assert "ffi-native" in roles
    # Ch. 7 IMD Guard isolated high-slew non-harmonic pair (core_a x core_b) into separate shards!
    owner_a = next(w.worker_id for w in plan.workers if "pkg/core_a.py" in w.owned_paths)
    owner_b = next(w.worker_id for w in plan.workers if "pkg/core_b.py" in w.owned_paths)
    assert owner_a != owner_b
    for w in plan.workers:
        assert w.imd_severity != "high"
        assert "# OWNED FILES (exclusive write scope):" in w.brief_text
        assert "@repo_ir[" in w.brief_text


def _use_tools(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """Make the scripts in ``folder`` the AI tools. Windows does not start a script by its first line, so name Python."""
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ.get('PATH', '')}")
    if os.name == "nt":
        monkeypatch.setattr("prism.tag_team.resolve_argv", lambda argv: [sys.executable, str(folder / argv[0]), *argv[1:]])


def test_swarm_refuses_volatile_tmp_worktree_base() -> None:
    unix_only = ["/tmp", "/private/tmp"] if os.name != "nt" else []  # ordinary folders on Windows
    for volatile in [tempfile.gettempdir(), *unix_only]:
        with pytest.raises(SecurityError, match="volatile worktree base"):
            validate_worktree_base(f"{volatile}/prism-swarm-wt")


def test_swarm_dry_run_default_and_exec_cmd_runner_with_board_jsonl(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text(CORE_A, encoding="utf-8")
    (repo / "test_a.py").write_text(TEST_ORACLE, encoding="utf-8")

    plan = plan_swarm(
        root=repo,
        targets=["a.py", "test_a.py"],
        task="verify compute_billing_rate",
        workers=2,
        budget_per_worker=1000,
    )

    # Default run_swarm is strictly dry-run (spawns zero subprocesses)
    dry = run_swarm(plan, runner="claude", execute=False)
    assert dry["ok"] is True
    assert dry["mode"] == "dry_run"
    assert len(dry["workers"]) == 2

    # Explicit execute=True with deterministic stdlib python runner echoes stdin length & logs board.jsonl
    state_dir = tmp_path / "swarm_state"
    cmd = f"\"{sys.executable}\" -c \"import sys; data = sys.stdin.read(); print('OK brief_chars=' + str(len(data)))\""
    executed = run_swarm(
        plan,
        runner="cmd",
        cmd_template=cmd,
        execute=True,
        concurrency=2,
        state_dir=state_dir,
    )
    assert executed["ok"] is True
    assert executed["mode"] == "exec"
    assert len(executed["results"]) == 2
    assert all(r["ok"] and "OK brief_chars=" in r["compressed_log"] for r in executed["results"])

    board = Path(executed["board_path"])
    assert board.is_file()
    events = [json.loads(ln) for ln in board.read_text(encoding="utf-8").splitlines() if ln.strip()]
    kinds = [e["event"] for e in events]
    assert kinds[0] == "plan" and kinds[-1] == "summary"
    assert kinds.count("worker_done") == 2

    # CLI entry point `plan --json` smoke check
    rc = swarm_main(
        [
            "plan",
            "--root", str(repo),
            "--paths", "a.py", "test_a.py",
            "--task", "verify compute_billing_rate",
            "--workers", "2",
            "--json",
        ]
    )
    assert rc == 0


def test_ch10_general_vector_doppler_moving_source_collision() -> None:
    # Eq. 10.16 & 10.25: approaching agent + mutated source file on disk => sonic_boom_collisions!
    state: dict[str, int] = {"app/hours.py::paid_hours": 1}
    res = doppler_trajectory_shift(
        turn_index=2,
        active_ids=["app/hours.py::paid_hours"],
        event_last_turn=state,
        stale_paths=["app/hours.py"],
    )
    assert "sonic_boom_collisions" in res
    col = res["sonic_boom_collisions"][0]
    assert col["event_id"] == "app/hours.py::paid_hours"
    # w_l / w_s = (c + v_ls) / (c - v_sl) >> 1.0 and dD/dt < -1.0 when both move toward each other!
    assert col["shift_factor"] > 3.0
    assert col["delay_growth_rate"] < -1.0
    assert res["blue_shifted"][0]["action"] == "rehydrate_conflict"


def test_tag_team_claude_mcp_config_telemetry_relay_and_status(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text(CORE_A, encoding="utf-8")
    (repo / "test_a.py").write_text(TEST_ORACLE, encoding="utf-8")

    # 1. Hardened per-worker prism-mcp JSON config & exact Claude CLI argv
    cfg = build_prism_mcp_config([repo])
    srv_cfg = cfg["mcpServers"]["prism"]
    assert "-m" in srv_cfg["args"] and "prism.mcp_server" in srv_cfg["args"]
    assert str(repo.resolve()) in srv_cfg["args"]
    assert "PYTHONPATH" in srv_cfg["env"]

    argv = build_claude_argv(
        mcp_config_path="/tmp/fake.mcp.json",
        strict_mcp=True,
        session_name="tagteam:w1",
        model="sonnet",
        effort="high",
        permission_mode="acceptEdits",
        max_budget_usd=1.5,
    )
    assert "--mcp-config" in argv and "--strict-mcp-config" in argv
    assert "--exclude-dynamic-system-prompt-sections" in argv
    assert "--output-format" in argv and "json" in argv
    assert "--model" in argv and "sonnet" in argv

    # 2. Parse structured Claude JSON telemetry (session_id, cache hit %, cost, result)
    fake_claude_json = json.dumps(
        {
            "type": "result",
            "session_id": "sess-abc-123",
            "is_error": False,
            "num_turns": 2,
            "total_cost_usd": 0.0425,
            "usage": {
                "input_tokens": 200,
                "cache_read_input_tokens": 1800,
                "cache_creation_input_tokens": 0,
                "output_tokens": 150,
            },
            "result": "HOLDS: verified compute_billing_rate via prism_hydrate.",
        }
    )
    parsed = parse_claude_json_output(fake_claude_json)
    assert parsed is not None
    assert parsed["session_id"] == "sess-abc-123"
    assert parsed["cache_hit_pct"] == 90.0
    assert parsed["total_cost_usd"] == 0.0425
    assert "HOLDS:" in parsed["result_text"]

    # 3. Relay baton + status inspector + mcp-config CLI subcommand
    plan = plan_swarm(root=repo, targets=["a.py", "test_a.py"], task="audit rate", workers=2, budget_per_worker=1000)
    state_dir = tmp_path / "tt_state"
    cmd = f"\"{sys.executable}\" -c \"import sys; _ = sys.stdin.read(); print('VERDICT: HOLDS')\""
    executed = run_swarm(plan, runner="cmd", cmd_template=cmd, execute=True, state_dir=state_dir)
    assert executed["ok"] is True
    assert Path(executed["baton_path"]).is_file()

    baton = build_relay_baton(state_dir)
    assert baton["ok"] is True
    assert baton["overlapping_writes"] == {}
    assert baton["baton_tokens"] < 600
    assert "CH.10 DISJOINT CHECK: CLEAN" in baton["baton_md"]

    st = inspect_tag_team_status(state_dir)
    assert st["finished"] is True and st["all_ok"] is True
    assert len(st["workers"]) == 2

    cfg_out = tmp_path / "prism.mcp.json"
    assert swarm_main(["mcp-config", "--root", str(repo), "--out", str(cfg_out)]) == 0
    assert "prism" in json.loads(cfg_out.read_text(encoding="utf-8"))["mcpServers"]


def test_ch6_branching_envelope_follower_and_ssl_dual_release() -> None:
    state: dict = {}
    # Sudden attack transient (960 tok vs 320 turn budget => x_L = 3.0)
    e1 = update_session_envelope(state, delta_tokens=960, turn_budget_tokens=320)
    assert e1["phase"] == "attack"
    assert e1["level"] > 1.5
    assert e1["gain_reduction_db"] > 0.0
    assert e1["recommended_budget_scale"] < 1.0
    assert e1["tau_release_turns"] == 3.0

    # Sustained hot turn -> SSL auto-release lengthens tau_R from 3.0 -> 6.0 turns!
    e2 = update_session_envelope(state, delta_tokens=960, turn_budget_tokens=320)
    assert e2["tau_release_turns"] == 6.0
    assert e2["sustained_hot"] == 2

    # Quiet turn -> smooth release without jumping instantaneously to 0!
    e3 = update_session_envelope(state, delta_tokens=40, turn_budget_tokens=320)
    assert e3["phase"] == "release"
    assert 0.5 < e3["level"] < e2["level"]


def test_worktrees_of_a_folder_stay_outside_its_whole_repository(monkeypatch: pytest.MonkeyPatch) -> None:
    anchor = Path(os.path.realpath(str(Path(Path.home().anchor))))
    top = anchor / ".prism_test_nonexistent_repo"  # not in the temp folder, which is refused anyway
    with monkeypatch.context() as patch:
        patch.setattr(Path, "exists", lambda path: path == top / ".git")
        with pytest.raises(SecurityError, match="nested inside repo root"):
            validate_worktree_base(top / "services" / "trees", repo_root=top / "services" / "pay")
        validate_worktree_base(top.parent / "trees", repo_root=top / "services" / "pay")
        # Case-alias / filesystem-identity containment (e.g. macOS APFS / Windows NTFS)
        alias_top = anchor / ".PRISM_TEST_NONEXISTENT_REPO"
        patch.setattr(Path, "samefile", lambda self, other: self == alias_top and other == top)
        with pytest.raises(SecurityError, match="nested inside repo root"):
            validate_worktree_base(alias_top / "services" / "trees", repo_root=top / "services" / "pay")


def test_add_worktree_rejects_escaping_symlink_subfolder_and_cleans_up(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    top = tmp_path / "repo"
    top.mkdir()
    git = ("git", "-C", str(top), "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false")
    subprocess.run([*git, "init", "-q"], check=True)
    oid = subprocess.run([*git, "hash-object", "-w", "--stdin"], input=str(outside), text=True, capture_output=True, check=True).stdout.strip()
    subprocess.run([*git, "update-index", "--add", "--cacheinfo", f"120000,{oid},services/escape"], check=True)
    subprocess.run([*git, "commit", "-qm", "symlink subfolder"], check=True)
    wt_before = subprocess.run([*git, "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout
    br_before = subprocess.run([*git, "branch", "--list"], capture_output=True, text=True, check=True).stdout

    wt_dir = tmp_path / "wt_escape"
    res = _add_worktree(str(top), wt_dir, "tag-team/test-escape", folder="services/escape/", timeout=30)
    assert res.returncode != 0
    assert not wt_dir.exists()
    assert subprocess.run([*git, "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True).stdout == wt_before
    assert subprocess.run([*git, "branch", "--list"], capture_output=True, text=True, check=True).stdout == br_before


def test_subfolder_baton_catches_committed_rename_and_prefix_boundary(tmp_path: Path) -> None:
    top = tmp_path / "repo"
    sub = top / "services" / "pay"
    sib = top / "services" / "pay2"
    sub.mkdir(parents=True)
    sib.mkdir(parents=True)
    git = ("git", "-C", str(top), "-c", "user.name=t", "-c", "user.email=t@t.local", "-c", "commit.gpgsign=false")
    subprocess.run([*git, "init", "-q"], check=True)
    (top / "other.py").write_text("secret = 42\n" * 20, encoding="utf-8")
    (sub / "pay.py").write_text("pay = 0\n", encoding="utf-8")
    (sib / "extra.py").write_text("x = 0\n", encoding="utf-8")
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    base_sha = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()

    subprocess.run([*git, "mv", "other.py", "services/pay/moved.py"], check=True)
    subprocess.run([*git, "commit", "-qm", "rename"], check=True)
    (sib / "extra.py").write_text("x = 1\n", encoding="utf-8")

    state = tmp_path / "state"
    state.mkdir()
    (state / "board.jsonl").write_text(
        json.dumps({"event": "plan", "run_id": "r1", "readonly": False, "workers": 1}) + "\n"
        + json.dumps({
            "event": "worker_done",
            "worker_id": "w1",
            "stage": 1,
            "owned_paths": ["moved.py"],
            "base_sha": base_sha,
            "folder": "services/pay",  # missing trailing slash must not match services/pay2/
            "worktree": str(top),
            "ok": True,
            "exit_code": 0,
            "duration_s": 0.1,
        }) + "\n",
        encoding="utf-8",
    )
    baton = build_relay_baton(state)
    assert not baton["ok"]
    assert set(baton["out_of_scope_writes"]["w1"]) == {"../../other.py", "../../services/pay2/extra.py"}


def test_tag_team_security_weighted_cache_ownership_and_stage_gating(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "core_a.py").write_text(CORE_A, encoding="utf-8")
    (repo / "pkg" / "core_b.py").write_text(CORE_B, encoding="utf-8")

    # 1. build_claude_argv rejects bypassPermissions & verifies adjacent flag/value pairs + budget floor
    with pytest.raises(SecurityError, match="permission_mode"):
        build_claude_argv(permission_mode="bypassPermissions")

    argv = build_claude_argv(permission_mode="plan", max_budget_usd=0.001, model="sonnet")
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--permission-prompts") + 1] == "none"
    assert argv[argv.index("--max-budget-usd") + 1] == "0.01"
    allowed_val = argv[argv.index("--allowedTools") + 1]
    assert "mcp__prism__prism_skeleton" in allowed_val and "Edit" not in allowed_val

    # 2. validate_worktree_base refuses /var/tmp and nested repo_root paths (use non-temp path for nesting check)
    with pytest.raises(SecurityError, match="volatile worktree base"):
        validate_worktree_base(f"{tempfile.gettempdir() if os.name == 'nt' else '/var/tmp'}/prism-wt")
    non_temp_repo = Path.home() / ".prism_test_nonexistent_repo"
    with pytest.raises(SecurityError, match="nested inside repo root"):
        validate_worktree_base(non_temp_repo / "wt_inside", repo_root=non_temp_repo)

    # 3. build_relay_baton computes true weighted cache_hit_pct (incl. cache_creation_tokens) + out_of_scope_writes
    sdir = tmp_path / "fake_board"
    sdir.mkdir()
    board_lines = [
        {"event": "plan", "run_id": "r1", "raw_tokens": 2000, "brief_tokens": 200},
        {
            "event": "worker_done",
            "worker_id": "w1",
            "owned_paths": ["pkg/core_a.py"],
            "changed_files": ["pkg/core_a.py", "pkg/core_b.py"],
            "ok": True,
            "duration_s": 1.2,
            "summary_excerpt": "done",
            "claude_telemetry": {
                "session_id": "sess-1",
                "input_tokens": 50,
                "cache_creation_tokens": 150,
                "cache_read_tokens": 800,
                "output_tokens": 100,
                "total_cost_usd": 0.05,
            },
        },
        {
            "event": "worker_done",
            "worker_id": "w2",
            "owned_paths": ["pkg/core_b.py"],
            "changed_files": ["pkg/core_b.py"],
            "ok": True,
            "duration_s": 1.0,
            "summary_excerpt": "done",
        },
    ]
    (sdir / "board.jsonl").write_text("\n".join(json.dumps(x) for x in board_lines) + "\n", encoding="utf-8")
    baton = build_relay_baton(sdir)
    assert baton["telemetry"]["cache_creation_tokens"] == 150
    assert baton["telemetry"]["cache_hit_pct"] == 80.0
    assert baton["overlapping_writes"] == {"pkg/core_b.py": ["w1", "w2"]}
    assert baton["out_of_scope_writes"] == {"w1": ["pkg/core_b.py"]}
    assert baton["ok"] is False
    assert "OWNERSHIP SCOPE VIOLATION" in baton["baton_md"]

    # 4. Stage gating: Stage 1 failure halts Stage 2 (enforcing depends_on) and writes summary + baton
    hot_a = CORE_A + "\n" + CORE_A.replace("commit_billing_rows", "reconcile_billing_ledger")
    hot_b = CORE_B + "\n" + CORE_B.replace("flush_gps_cache", "purge_gps_staging")
    (repo / "pkg" / "core_a.py").write_text(hot_a, encoding="utf-8")
    (repo / "pkg" / "core_b.py").write_text(hot_b, encoding="utf-8")
    plan = plan_swarm(
        root=repo,
        targets=["pkg/core_a.py", "pkg/core_b.py"],
        task="audit both high-slew modules",
        workers=1,
        budget_per_worker=1000,
    )
    assert plan.imd_splits_applied >= 1
    assert any(w.stage == 2 for w in plan.workers)
    gate_dir = tmp_path / "gate_state"
    fail_cmd = f"\"{sys.executable}\" -c \"import sys; sys.stdin.read(); sys.exit(2)\""
    res = run_swarm(plan, runner="cmd", cmd_template=fail_cmd, execute=True, state_dir=gate_dir)
    assert res["ok"] is False
    assert res["halted_stage"] == 1
    assert all(r["stage"] == 1 for r in res["results"])
    assert Path(res["baton_path"]).is_file()


def test_codex_astra_argv_toml_security_and_jsonl_telemetry(tmp_path: Path) -> None:
    try:
        import tomllib  # Python 3.11+ stdlib
    except ImportError:
        tomllib = None

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text(CORE_A, encoding="utf-8")

    # 1. Model alias resolution defaults cleanly to GPT-6.3 Astra without locking out custom models
    assert DEFAULT_CODEX_MODEL == "gpt-6.3-astra"
    assert resolve_codex_model(None) == "gpt-6.3-astra"
    assert resolve_codex_model("astra") == "gpt-6.3-astra"
    assert resolve_codex_model("sol") == "gpt-6.2-sol"
    assert resolve_codex_model("gpt-6.4-preview") == "gpt-6.4-preview"

    # 2. Hardened TOML config parses cleanly with stdlib tomllib (3.11+) and confines --root to repo
    toml_txt = build_prism_codex_mcp_toml([repo])
    if tomllib is not None:
        parsed_toml = tomllib.loads(toml_txt)
        srv = parsed_toml["mcp_servers"]["prism"]
        assert srv["enabled"] is True
        assert "-m" in srv["args"] and "prism.mcp_server" in srv["args"]
        assert str(repo.resolve()) in srv["args"]
        assert "PYTHONPATH" in srv["env"]
    else:
        assert "[mcp_servers.prism]" in toml_txt
        assert "prism.mcp_server" in toml_txt
        assert json.dumps(str(repo.resolve()), ensure_ascii=False) in toml_txt

    # 3. build_codex_argv enforces sandbox security & wires prism-mcp + strict server disables
    with pytest.raises(SecurityError, match="sandbox"):
        build_codex_argv(sandbox="danger-full-access")
    with pytest.raises(SecurityError, match="permission_mode"):
        build_codex_argv(permission_mode="bypassPermissions")

    ro_argv = build_codex_argv(
        allowed_roots=[repo],
        model="astra",
        effort="max",
        permission_mode="plan",
        disable_mcp_servers=["noisy_db", "prism"],
        ephemeral=True,
        output_schema_path=tmp_path / "handoff.schema.json",
        skip_git_repo_check=True,
    )
    assert ro_argv[:5] == ["codex", "exec", "--json", "--color", "never"]
    assert "--ignore-user-config" in ro_argv
    assert ro_argv[ro_argv.index("--sandbox") + 1] == "read-only"
    assert ro_argv[ro_argv.index("-m") + 1] == "gpt-6.3-astra"
    assert 'approval_policy="never"' in ro_argv
    assert 'model_reasoning_effort="xhigh"' in ro_argv
    assert "--ephemeral" in ro_argv
    assert "--skip-git-repo-check" in ro_argv
    assert ro_argv[ro_argv.index("--output-schema") + 1] == str(tmp_path / "handoff.schema.json")
    assert "mcp_servers.prism.enabled=true" in ro_argv
    assert "mcp_servers.noisy_db.enabled=false" in ro_argv
    assert "mcp_servers.prism.enabled=false" not in ro_argv
    assert ro_argv[-1] == "-"

    rw_argv = build_codex_argv(allowed_roots=[repo], permission_mode="acceptEdits")
    assert rw_argv[rw_argv.index("--sandbox") + 1] == "workspace-write"

    # 4. JSONL telemetry parser: cumulative multi-turn usage + phase filtering + prism MCP count
    jsonl_ok = "\n".join(
        [
            "preflight diagnostic line (ignored)",
            json.dumps({"type": "thread.started", "thread_id": "0199a213-81c0-7800-8aa1-bbab2a035a53"}),
            json.dumps({"type": "turn.started"}),
            json.dumps({"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "Checking via Prism...", "phase": "commentary"}}),
            json.dumps({"type": "item.completed", "item": {"id": "item_1", "type": "mcp_tool_call", "server": "prism", "tool": "prism_hydrate", "status": "completed"}}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10000, "cached_input_tokens": 8000, "cache_write_input_tokens": 0, "output_tokens": 50, "reasoning_output_tokens": 10}}),
            json.dumps({"type": "turn.started"}),
            json.dumps({"type": "item.completed", "item": {"id": "item_3", "type": "agent_message", "text": "VERDICT: HOLDS via prism_hydrate", "phase": "final_answer"}}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 24763, "cached_input_tokens": 24448, "cache_write_input_tokens": 15, "output_tokens": 122, "reasoning_output_tokens": 42}}),
        ]
    )
    tel = parse_codex_jsonl_output(jsonl_ok, model="astra")
    assert tel is not None
    assert tel["is_error"] is False
    assert tel["thread_id"] == "0199a213-81c0-7800-8aa1-bbab2a035a53"
    assert tel["session_id"] == tel["thread_id"]
    assert tel["num_turns"] == 2
    assert tel["prism_mcp_calls"] == 1
    # Cumulative (not 10000+24763) and normalized (uncached = 24763 - 24448 - 15 = 300)
    assert tel["raw_input_tokens"] == 24763
    assert tel["cache_read_tokens"] == 24448
    assert tel["cache_creation_tokens"] == 15
    assert tel["input_tokens"] == 300
    assert tel["output_tokens"] == 122
    assert tel["reasoning_output_tokens"] == 42
    assert tel["cache_hit_pct"] == 98.7
    expected_cost = round(((300 + 15) * 8.0 + 24448 * 0.40 + 122 * 40.0) / 1_000_000.0, 6)
    assert tel["total_cost_usd"] == expected_cost
    assert tel["cost_estimated"] is True
    # Prefers final_answer over commentary preamble so baton excerpt leads with the verdict
    assert tel["result_text"] == "VERDICT: HOLDS via prism_hydrate"

    # Unknown model does not fabricate pricing
    tel_unknown = parse_codex_jsonl_output(jsonl_ok, model="custom-future-model")
    assert tel_unknown is not None and tel_unknown["total_cost_usd"] == 0.0 and tel_unknown["cost_estimated"] is False

    # turn.failed + duplicate error event deduplicate cleanly and flip is_error=True
    jsonl_fail = "\n".join(
        [
            json.dumps({"type": "thread.started", "thread_id": "t-fail"}),
            json.dumps({"type": "turn.started"}),
            json.dumps({"type": "error", "message": "stream ended unexpectedly"}),
            json.dumps({"type": "turn.failed", "error": {"message": "stream ended unexpectedly"}}),
        ]
    )
    tel_fail = parse_codex_jsonl_output(jsonl_fail, model="astra")
    assert tel_fail is not None and tel_fail["is_error"] is True
    assert tel_fail["error_message"] == "stream ended unexpectedly"

    jsonl_trunc = json.dumps({"type": "thread.started", "thread_id": "t-trunc"}) + "\n" + json.dumps({"type": "turn.started"})
    tel_trunc = parse_codex_jsonl_output(jsonl_trunc, model="astra")
    assert tel_trunc is not None and tel_trunc["is_error"] is True

    # 5. CLI `tag-team mcp-config --format toml` emits valid TOML
    toml_out = tmp_path / "codex.prism.toml"
    assert swarm_main(["mcp-config", "--root", str(repo), "--format", "toml", "--out", str(toml_out)]) == 0
    if tomllib is not None:
        assert "prism" in tomllib.loads(toml_out.read_text(encoding="utf-8"))["mcp_servers"]
    else:
        assert "[mcp_servers.prism]" in toml_out.read_text(encoding="utf-8")


def test_gemini_gets_a_value_for_its_prompt_option(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gemini's `-p` takes one value and stops without it. The brief comes on stdin."""
    (tmp_path / "a.py").write_text(CORE_A, encoding="utf-8")
    plan = plan_swarm(root=tmp_path, targets=["a.py"], task="audit billing rate", workers=1, budget_per_worker=1000)
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_gemini = fake_bin / "gemini"
    fake_gemini.write_text(
        f"#!{sys.executable}\n"
        "import argparse, sys\n"
        "parser = argparse.ArgumentParser()\n"
        "parser.add_argument('-p', required=True)\n"
        "assert parser.parse_args().p.strip() and 'audit billing rate' in sys.stdin.read()\n"
        "print('VERDICT: HOLDS')\n",
        encoding="utf-8",
    )
    fake_gemini.chmod(0o755)
    _use_tools(monkeypatch, fake_bin)
    executed = run_swarm(plan, runner="gemini", execute=True, state_dir=tmp_path / "state")
    assert [r["ok"] for r in executed["results"]] == [True], executed


def test_codex_astra_end_to_end_exec_baton_and_mixed_runner_telemetry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text(CORE_A, encoding="utf-8")
    (repo / "test_a.py").write_text(TEST_ORACLE, encoding="utf-8")

    plan = plan_swarm(root=repo, targets=["a.py", "test_a.py"], task="audit billing rate", workers=2, budget_per_worker=1000)

    # Dry-run preview includes gpt-6.3-astra argv and TOML snippet
    dry = run_swarm(plan, runner="codex", execute=False)
    assert dry["ok"] is True and dry["mode"] == "dry_run"
    assert dry["model"] == "gpt-6.3-astra"
    assert dry["runner_argv_preview"][:3] == ["codex", "exec", "--json"]
    assert "[mcp_servers.prism]" in dry["codex_mcp_toml_preview"]

    # Fake `codex` binary on PATH verifies end-to-end exec, per-worker TOML, JSONL telemetry, and baton
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir()
    fake_codex = fake_bin / "codex"
    fake_codex.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "brief = sys.stdin.read()\n"
        "assert 'PRISM TAG-TEAM SHARED PREFIX' in brief\n"
        "assert 'gpt-6.3-astra' in sys.argv\n"
        "assert any('mcp_servers.prism.command=' in a for a in sys.argv)\n"
        "if os.environ.get('FAKE_CODEX_FAIL') == '1':\n"
        "    print(json.dumps({'type': 'thread.started', 'thread_id': 'codex-fail-01'}))\n"
        "    print(json.dumps({'type': 'turn.started'}))\n"
        "    print(json.dumps({'type': 'turn.failed', 'error': {'message': 'simulated turn failure'}}))\n"
        "    sys.exit(0)\n"
        "print(json.dumps({'type': 'thread.started', 'thread_id': 'codex-thr-123456'}))\n"
        "print(json.dumps({'type': 'turn.started'}))\n"
        "print(json.dumps({'type': 'item.completed', 'item': {'id': 'm1', 'type': 'agent_message', 'text': 'VERDICT: HOLDS (astra)'}}))\n"
        "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 20000, 'cached_input_tokens': 18000, 'output_tokens': 100}}))\n",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    _use_tools(monkeypatch, fake_bin)

    state_dir = tmp_path / "codex_state"
    executed = run_swarm(plan, runner="codex", model="astra", effort="high", execute=True, state_dir=state_dir)
    assert executed["ok"] is True
    assert len(executed["results"]) == 2
    for r in executed["results"]:
        assert r["ok"] is True
        assert r["mcp_config"] and Path(r["mcp_config"]).name.endswith(".codex.mcp.toml")
        assert r["codex_telemetry"]["cache_hit_pct"] == 90.0
        assert r["runner_telemetry"]["input_tokens"] == 2000
        assert r["runner_telemetry"]["cache_read_tokens"] == 18000

    baton = build_relay_baton(state_dir)
    assert baton["ok"] is True
    assert "# CODEX TELEMETRY:" in baton["baton_md"]
    assert "resume=codex-thr-12" in baton["baton_md"]
    assert baton["telemetry"]["input_tokens"] == 4000
    assert baton["telemetry"]["cache_read_tokens"] == 36000
    assert baton["telemetry"]["cache_hit_pct"] == 90.0

    st = inspect_tag_team_status(state_dir)
    assert st["finished"] is True and st["all_ok"] is True
    assert all(w["codex_telemetry"]["thread_id"] == "codex-thr-123456" for w in st["workers"])

    # turn.failed with exit code 0 MUST still fail the worker & run
    monkeypatch.setenv("FAKE_CODEX_FAIL", "1")
    fail_dir = tmp_path / "codex_fail_state"
    failed = run_swarm(plan, runner="codex", execute=True, state_dir=fail_dir)
    assert failed["ok"] is False
    assert all(r["ok"] is False for r in failed["results"])

    # Mixed Claude + Codex board aggregates accurately under # RUNNER TELEMETRY:
    mix_dir = tmp_path / "mixed_board"
    mix_dir.mkdir()
    mixed_events = [
        {"event": "plan", "run_id": "mix-1", "workers": 2, "raw_tokens": 5000, "brief_tokens": 500},
        {
            "event": "worker_done",
            "worker_id": "w1-claude",
            "stage": 1,
            "owned_paths": ["a.py"],
            "changed_files": ["a.py"],
            "ok": True,
            "exit_code": 0,
            "duration_s": 1.0,
            "summary_excerpt": "claude ok",
            "claude_telemetry": {
                "runner": "claude",
                "session_id": "claude-s1",
                "input_tokens": 100,
                "cache_creation_tokens": 100,
                "cache_read_tokens": 800,
                "output_tokens": 50,
                "total_cost_usd": 0.02,
            },
        },
        {
            "event": "worker_done",
            "worker_id": "w2-codex",
            "stage": 1,
            "owned_paths": ["test_a.py"],
            "changed_files": ["test_a.py"],
            "ok": True,
            "exit_code": 0,
            "duration_s": 1.2,
            "summary_excerpt": "codex ok",
            "codex_telemetry": {
                "runner": "codex",
                "session_id": "codex-t2",
                "input_tokens": 100,
                "cache_creation_tokens": 0,
                "cache_read_tokens": 900,
                "output_tokens": 50,
                "total_cost_usd": 0.01,
            },
        },
    ]
    (mix_dir / "board.jsonl").write_text("\n".join(json.dumps(e) for e in mixed_events) + "\n", encoding="utf-8")
    mix_baton = build_relay_baton(mix_dir)
    assert mix_baton["ok"] is True
    assert "# RUNNER TELEMETRY:" in mix_baton["baton_md"]
    # Total denom = (100+100+800) + (100+0+900) = 2000; cache_read = 1700 => 85.0%
    assert mix_baton["telemetry"]["cache_hit_pct"] == 85.0
    assert mix_baton["telemetry"]["total_cost_usd"] == 0.03


def test_triad_default_runner_fans_out_claude_and_codex_astra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Default runner='triad' must coordinate BOTH Claude and Codex (GPT-6.3 Astra) —
    alternating across multi-worker shards and fanning out 1-worker readonly audits to BOTH."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text(CORE_A, encoding="utf-8")
    (repo / "test_a.py").write_text(TEST_ORACLE, encoding="utf-8")
    plan2 = plan_swarm(root=repo, targets=["a.py", "test_a.py"], task="Triad review", workers=2, budget_per_worker=1000)

    # 1. Default runner is triad (never silently drops Astra!)
    dry2 = run_swarm(plan2, model="opus,astra", execute=False)
    assert dry2["runner"] == "triad"
    assert dry2["triad_runners"] == ["claude", "codex"]
    assert dry2["model"] == {"claude": "opus", "codex": "gpt-6.3-astra"}
    assert "claude" in dry2["runner_argv_preview"] and "codex" in dry2["runner_argv_preview"]
    assert "codex_mcp_toml_preview" in dry2
    assert [w["runner"] for w in dry2["workers"]] == ["claude", "codex"]

    # 2. Single-shard readonly plan fans out to BOTH Claude and Codex Astra!
    plan1 = plan_swarm(root=repo, targets=["a.py"], task="Single-shard audit", workers=1, budget_per_worker=1000)
    dry1 = run_swarm(plan1, runner="triad", readonly=True, execute=False)
    assert len(dry1["workers"]) == 2
    assert {w["runner"] for w in dry1["workers"]} == {"claude", "codex"}
    assert dry1["workers"][0]["worker_id"].endswith("-claude")
    assert dry1["workers"][1]["worker_id"].endswith("-codex")

    # 3. End-to-end Triad execution with fake claude + fake codex scripts in PATH
    fake_bin = tmp_path / "fake_triad_bin"
    fake_bin.mkdir()
    fake_claude = fake_bin / "claude"
    fake_claude.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "_ = sys.stdin.read()\n"
        "print(json.dumps({\n"
        "  'type': 'result', 'subtype': 'success', 'is_error': False,\n"
        "  'result': 'VERDICT: HOLDS (claude opus)', 'session_id': 'cl-triad-1',\n"
        "  'total_cost_usd': 0.04,\n"
        "  'usage': {'input_tokens': 1000, 'cache_creation_input_tokens': 200, 'cache_read_input_tokens': 8800, 'output_tokens': 250}\n"
        "}))\n",
        encoding="utf-8",
    )
    fake_claude.chmod(0o755)
    fake_codex = fake_bin / "codex"
    fake_codex.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "_ = sys.stdin.read()\n"
        "assert 'gpt-6.3-astra' in sys.argv\n"
        "print(json.dumps({'type': 'thread.started', 'thread_id': 'cx-triad-1'}))\n"
        "print(json.dumps({'type': 'item.completed', 'item': {'id': 'm1', 'type': 'agent_message', 'text': 'VERDICT: HOLDS (astra)'}}))\n"
        "print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 10000, 'cached_input_tokens': 9000, 'output_tokens': 200}}))\n",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    _use_tools(monkeypatch, fake_bin)

    state_dir = tmp_path / "triad_state"
    executed = run_swarm(plan1, runner="triad", claude_model="opus", codex_model="astra", readonly=True, execute=True, state_dir=state_dir)
    assert executed["ok"] is True
    assert {r["runner"] for r in executed["results"]} == {"claude", "codex"}
    baton_txt = Path(executed["baton_path"]).read_text(encoding="utf-8")
    assert "# TRIAD TELEMETRY (claude+codex):" in baton_txt
    assert "VERDICT: HOLDS (claude opus)" in baton_txt
    assert "VERDICT: HOLDS (astra)" in baton_txt


def test_codex_auto_skip_git_repo_check_only_on_readonly_nongit_root(tmp_path: Path) -> None:
    """Read-only Codex audits on non-git scratch dirs auto-pass --skip-git-repo-check; writable runs keep it off."""
    nongit = tmp_path / "scratch_patches"
    nongit.mkdir()
    (nongit / "fix.patch").write_text("--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n", encoding="utf-8")

    plan = plan_swarm(nongit, ["fix.patch"], task="Audit patch", workers=1)
    ro_dry = run_swarm(plan, runner="triad", readonly=True, execute=False)
    assert "--skip-git-repo-check" in ro_dry["runner_argv_preview"]["codex"]

    rw_dry = run_swarm(plan, runner="codex", permission_mode="acceptEdits", readonly=False, execute=False)
    assert "--skip-git-repo-check" not in rw_dry["runner_argv_preview"]

    # Inside a git repo, even read-only omits --skip-git-repo-check unless explicitly requested
    gitdir = tmp_path / "real_repo"
    gitdir.mkdir()
    (gitdir / ".git").mkdir()
    (gitdir / "a.py").write_text("x = 1\n", encoding="utf-8")
    plan_git = plan_swarm(gitdir, ["a.py"], task="Audit git file", workers=1)
    ro_git_dry = run_swarm(plan_git, runner="triad", readonly=True, execute=False)
    assert "--skip-git-repo-check" not in ro_git_dry["runner_argv_preview"]["codex"]


def test_build_relay_baton_live_worktree_fallback_without_changed_files(tmp_path: Path) -> None:
    """When worker_done omits changed_files but carries a live worktree, build_relay_baton diffs it cleanly."""
    import subprocess

    wt = tmp_path / "wt_live"
    wt.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=wt, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.local"], cwd=wt, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=wt, check=True)
    (wt / "owned.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "owned.py"], cwd=wt, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=wt, check=True)
    (wt / "owned.py").write_text("x = 2\n", encoding="utf-8")

    state_dir = tmp_path / "state_fallback"
    state_dir.mkdir()
    board = state_dir / "board.jsonl"
    board.write_text(
        json.dumps({"event": "plan", "run_id": "run-wt-fb", "workers": 1, "delay_lines": 1, "raw_tokens": 100, "brief_tokens": 40})
        + "\n"
        + json.dumps(
            {
                "event": "worker_done",
                "run_id": "run-wt-fb",
                "worker_id": "w1",
                "ok": True,
                "owned_paths": ["owned.py"],
                "worktree": str(wt),
                "summary_excerpt": "VERDICT: HOLDS",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    baton = build_relay_baton(state_dir)
    assert baton["overlapping_writes"] == {}
    assert baton["out_of_scope_writes"] == {}
    assert baton["workers"][0]["worker_id"] == "w1"


def test_build_agy_argv_and_parse_agy_jsonl_detects_denied_actions_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fix 5: build_agy_argv avoids self-canceling flags and parse_agy_jsonl_output fails closed on denied_actions."""
    from prism._tag_team_runners import build_agy_argv, parse_agy_jsonl_output

    # 1. Readonly mode uses --mode plan WITHOUT self-canceling --disable-slash-commands, non-empty -p, and Prism MCP allow rule
    argv_ro = build_agy_argv(
        prompt="Audit prism/cli.py",
        model="gemini-4-neon-medium",
        effort="medium",
        readonly=True,
        add_dirs=[tmp_path],
    )
    assert argv_ro[0] == "agy"
    assert argv_ro[argv_ro.index("-p") + 1] == "Audit prism/cli.py"
    assert argv_ro[argv_ro.index("--output-format") + 1] == "stream-json"
    assert argv_ro[argv_ro.index("--mode") + 1] == "plan"
    assert "--sandbox" in argv_ro
    assert "--disable-slash-commands" not in argv_ro
    assert argv_ro[argv_ro.index("--model") + 1] == "gemini-4-neon-medium"
    assert argv_ro[argv_ro.index("--add-dir") + 1] == str(tmp_path)
    settings_json = json.loads(argv_ro[argv_ro.index("--settings") + 1])
    assert "mcp(prism/*)" in settings_json["permissions"]["allow"]

    # 2. Writable mode uses --mode auto + --disable-slash-commands; empty prompt falls back to stdin note; mcpServers stripped
    argv_rw = build_agy_argv(
        prompt=None,
        readonly=False,
        settings={"permissions": {"allow": ["mcp(prism/*)"]}, "mcpServers": {"prism": {}}},
    )
    assert argv_rw[argv_rw.index("--mode") + 1] == "auto"
    assert "--disable-slash-commands" in argv_rw
    assert argv_rw[argv_rw.index("-p") + 1].strip() != ""
    assert "mcpServers" not in json.loads(argv_rw[argv_rw.index("--settings") + 1])

    # 3. parse_agy_jsonl_output: clean SUCCESS vs exit-0 denied_actions vs incomplete stream
    ok_stream = "\n".join([
        json.dumps({"event": "init", "conversation_id": "c-ok", "init": {"model": "gemini-4-neon-medium"}}),
        json.dumps({"event": "step_update", "step_update": {"step_index": 1, "state": "DONE", "step_type": "tool", "tool_name": "call_mcp_tool", "tool_info": {"parameters": {"ServerName": "prism", "ToolName": "prism_skeleton"}}}}),
        json.dumps({"event": "step_update", "step_update": {"step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "mcp_prism_prism_spectrum", "tool_info": {"parameters": {"paths": ["a.py"]}}}}),
        json.dumps({"event": "result", "result": {"conversation_id": "c-ok", "status": "SUCCESS", "response": "verdict: HOLDS", "num_turns": 2, "usage": {"input_tokens": 1000, "cache_read_tokens": 3000, "output_tokens": 100}, "denied_actions": []}}),
    ])
    t_ok = parse_agy_jsonl_output(ok_stream)
    assert t_ok is not None and t_ok["is_error"] is False
    assert t_ok["prism_mcp_calls"] == 2 and t_ok["cache_hit_pct"] == 75.0

    denied_stream = "\n".join([
        json.dumps({"event": "init", "conversation_id": "c-deny", "init": {"model": "claude-sonnet-5-5-medium"}}),
        json.dumps({"event": "result", "result": {"conversation_id": "c-deny", "status": "SUCCESS", "response": "", "denied_actions": [{"action": "mcp", "display_name": "McpTool"}]}}),
    ])
    t_deny = parse_agy_jsonl_output(denied_stream)
    assert t_deny is not None and t_deny["is_error"] is True
    assert "denied_actions" in t_deny["error_message"]

    trunc_stream = json.dumps({"event": "init", "conversation_id": "c-tr", "init": {"model": "gemini-helium-medium"}})
    t_tr = parse_agy_jsonl_output(trunc_stream)
    assert t_tr is not None and t_tr["is_error"] is True

    # Missing/empty result.status MUST fail closed (never treated as clean SUCCESS!)
    missing_status_stream = "\n".join([
        json.dumps({"event": "init", "conversation_id": "c-ms", "init": {"model": "gemini-4-neon-medium"}}),
        json.dumps({"event": "result", "result": {"conversation_id": "c-ms", "status": "", "response": ""}}),
    ])
    t_ms = parse_agy_jsonl_output(missing_status_stream)
    assert t_ms is not None and t_ms["is_error"] is True
    assert "status=MISSING" in t_ms["error_message"]

    # 4. End-to-end run_swarm(runner="agy") treats exit-0 denied_actions stream as ok=False!
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text(CORE_A, encoding="utf-8")
    plan = plan_swarm(root=repo, targets=["a.py"], task="Audit billing rate", workers=1, budget_per_worker=1000)

    fake_bin = tmp_path / "fake_agy_bin"
    fake_bin.mkdir()
    fake_agy = fake_bin / "agy"
    fake_agy.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "assert '--disable-slash-commands' not in sys.argv\n"
        "# Brief already passed via -p <prompt>; stdin MUST NOT duplicate the brief!\n"
        "assert sys.stdin.read() == ''\n"
        "if os.environ.get('FAKE_AGY_DENY') == '1':\n"
        "    print(json.dumps({'event': 'init', 'conversation_id': 'c-1', 'init': {'model': 'claude-sonnet-5-5-medium'}}))\n"
        "    print(json.dumps({'event': 'result', 'result': {'conversation_id': 'c-1', 'status': 'SUCCESS', 'response': '', 'denied_actions': [{'action': 'mcp'}]}}))\n"
        "    sys.exit(0)\n"
        "print(json.dumps({'event': 'init', 'conversation_id': 'c-2', 'init': {'model': 'gemini-4-neon-medium'}}))\n"
        "print(json.dumps({'event': 'result', 'result': {'conversation_id': 'c-2', 'status': 'SUCCESS', 'response': 'verdict: HOLDS', 'denied_actions': []}}))\n",
        encoding="utf-8",
    )
    fake_agy.chmod(0o755)
    _use_tools(monkeypatch, fake_bin)

    ok_run = run_swarm(plan, runner="agy", readonly=True, execute=True, state_dir=tmp_path / "agy_ok")
    assert ok_run["ok"] is True
    assert ok_run["results"][0]["agy_telemetry"]["is_error"] is False

    monkeypatch.setenv("FAKE_AGY_DENY", "1")
    deny_run = run_swarm(plan, runner="agy", readonly=True, execute=True, state_dir=tmp_path / "agy_deny")
    assert deny_run["ok"] is False
    assert deny_run["results"][0]["ok"] is False
    assert deny_run["results"][0]["agy_telemetry"]["is_error"] is True

    # v0.24.0: run_swarm(runner="agy", readonly=True) injects the sandbox rule + git context into the saved brief & -p prompt (idempotently!)
    saved_brief = (tmp_path / "agy_ok" / f"{plan.workers[0].worker_id}.brief.md").read_text(encoding="utf-8")
    assert saved_brief.count("# AGY READ-ONLY SANDBOX:") == 1
    assert "do NOT call Bash/shell or write plan files" in saved_brief
    assert "# GIT CONTEXT (pre-resolved; do NOT run git/shell): branch=" in saved_brief

    # v0.24.0: workers=1, readonly=True with explicit small <=4 files skips IMD splitting into sequential stages,
    # whereas readonly=False still preserves IMD splitting on high-slew pairs.
    imd_repo = tmp_path / "imd_ro_repo"
    imd_repo.mkdir()
    shared_ops = "\n".join(
        f"def mutate_state_{i}(cfg: dict, key: str, val: int) -> dict:\n"
        f"    if not key or val < 0:\n"
        f"        raise ValueError('bad')\n"
        f"    cfg[key] = val + {i}\n"
        f"    return cfg\n"
        for i in range(14)
    )
    (imd_repo / "alpha.py").write_text(shared_ops, encoding="utf-8")
    (imd_repo / "beta.py").write_text(shared_ops.replace("mutate_state_", "update_state_"), encoding="utf-8")
    ro_plan = plan_swarm(
        root=imd_repo,
        targets=["alpha.py", "beta.py"],
        task="Read-only audit alpha and beta",
        workers=1,
        budget_per_worker=1400,
        readonly=True,
        runner="agy",
    )
    assert ro_plan.imd_splits_applied == 0
    assert len(ro_plan.workers) == 1
    assert ro_plan.workers[0].stage == 1
    assert set(ro_plan.workers[0].owned_paths) == {"alpha.py", "beta.py"}
    assert ro_plan.workers[0].brief_text.count("# AGY READ-ONLY SANDBOX:") == 1
