"""Tests for `prism-swarm` CLI orchestrator and Ch. 10 Eq. 10.16/10.25 Doppler collisions."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

from prism.dsp_fx import doppler_trajectory_shift, update_session_envelope
from prism.mcp_server import SecurityError
from prism.tag_team import (
    build_claude_argv,
    build_prism_mcp_config,
    build_relay_baton,
    inspect_tag_team_status,
    main as swarm_main,
    parse_claude_json_output,
    plan_swarm,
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


def test_swarm_refuses_volatile_tmp_worktree_base() -> None:
    with pytest.raises(SecurityError, match="volatile worktree base"):
        validate_worktree_base("/tmp/prism-swarm-wt")
    with pytest.raises(SecurityError, match="volatile worktree base"):
        validate_worktree_base("/private/tmp/prism-swarm-wt")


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
    cmd = f"{sys.executable} -c \"import sys; data = sys.stdin.read(); print('OK brief_chars=' + str(len(data)))\""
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
    state: dict[str, int] = {"gex/hours.py::paid_hours": 1}
    res = doppler_trajectory_shift(
        turn_index=2,
        active_ids=["gex/hours.py::paid_hours"],
        event_last_turn=state,
        stale_paths=["gex/hours.py"],
    )
    assert "sonic_boom_collisions" in res
    col = res["sonic_boom_collisions"][0]
    assert col["event_id"] == "gex/hours.py::paid_hours"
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
    cmd = f"{sys.executable} -c \"import sys; _ = sys.stdin.read(); print('VERDICT: HOLDS')\""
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
        validate_worktree_base("/var/tmp/prism-wt")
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
    fail_cmd = f"{sys.executable} -c \"import sys; sys.stdin.read(); sys.exit(2)\""
    res = run_swarm(plan, runner="cmd", cmd_template=fail_cmd, execute=True, state_dir=gate_dir)
    assert res["ok"] is False
    assert res["halted_stage"] == 1
    assert all(r["stage"] == 1 for r in res["results"])
    assert Path(res["baton_path"]).is_file()
