"""Tests for `prism-swarm` CLI orchestrator and Ch. 10 Eq. 10.16/10.25 Doppler collisions."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

from prism.dsp_fx import doppler_trajectory_shift
from prism.mcp_server import SecurityError
from prism.swarm import (
    main as swarm_main,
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
    # Ch. 7 IMD Guard isolated high-slew non-harmonic pair (core_a x core_b) into Stage 2 or separate shards!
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
