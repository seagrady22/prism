"""Tests for Track 2: Mesa NIR backward demand pass, Pure Data switch~/bang Gut Feeling,
Tracktion nodeID deltas, PoCL+Audacity MinMaxRMS SQLite cache, and OpenCL/Godot/Audacity
Tag-Team contracts."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import threading
from pathlib import Path

import pytest

from prism.demand_cache import (
    SummaryBlockCache,
    backward_demand_pass,
    compute_node_ids,
    diff_node_states,
    encode_negative_gap_runs,
    evaluate_gut_feeling,
)
from prism.skeleton import extract_skeleton
from prism.tag_team import (
    CL_MEM_HOST_NO_ACCESS,
    CL_MEM_READ_ONLY,
    CL_MEM_WRITE_ONLY,
    WorkerKernelContract,
    WorktreeTransactionScope,
    build_relay_baton,
    read_new_board_events,
    render_worker_brief,
    validate_resource_hazards,
)


def _sample_cycle_source() -> str:
    return (
        "def live_sink(x):\n"
        "    return helper_live(x) + 1\n\n"
        "def helper_live(x):\n"
        "    assert x >= 0\n"
        "    return x * 2\n\n"
        "def dead_cycle_a(n):\n"
        "    if n <= 0:\n"
        "        return 0\n"
        "    return dead_cycle_b(n - 1)\n\n"
        "def dead_cycle_b(n):\n"
        "    if n <= 0:\n"
        "        return 1\n"
        "    return dead_cycle_a(n - 1)\n"
    )


def test_nir_backward_demand_eliminates_dead_mutual_cycle() -> None:
    src = _sample_cycle_source()
    evs = extract_skeleton(src, "mod.py")
    res = backward_demand_pass(
        evs,
        {"mod.py": src},
        anchor_ids=["mod.py::live_sink"],
    )
    assert res.anchors_live is True
    assert "mod.py::live_sink" in res.live_ids
    assert "mod.py::helper_live" in res.live_ids
    assert "mod.py::dead_cycle_a" in res.dead_ids
    assert "mod.py::dead_cycle_b" in res.dead_ids
    assert "mod.py::dead_cycle_a" in res.dead_cycle_ids
    assert "mod.py::dead_cycle_b" in res.dead_cycle_ids


def test_nir_conservative_fallback_and_strict_anchor_guard() -> None:
    src = _sample_cycle_source()
    evs = extract_skeleton(src, "mod.py")
    # Empty anchor_ids -> Blender conservative non-empty fallback
    fb = backward_demand_pass(evs, {"mod.py": src}, anchor_ids=[], task="helper_live")
    assert fb.used_conservative_fallback is True
    assert len(fb.live_ids) >= 1
    assert "mod.py::helper_live" in fb.live_ids

    # Missing anchor with strict_anchors=True raises (NIR assert_inputs_not_dead)
    with pytest.raises(ValueError, match="assert_anchors_not_dead"):
        backward_demand_pass(
            evs,
            {"mod.py": src},
            anchor_ids=["mod.py::nonexistent_fn"],
            strict_anchors=True,
        )


def test_pure_data_switch_bang_gut_feeling() -> None:
    src = _sample_cycle_source()
    evs = extract_skeleton(src, "mod.py")
    # Dormant when switch is OFF (0 work)
    off = evaluate_gut_feeling(evs, {"mod.py": src}, full_ids=["mod.py::live_sink"], enabled=False)
    assert off.switch_on is False
    assert off.bang_fired is False
    assert off.closure_ids == ()

    # Armed: live_sink calls helper_live (which has an `assert` obligation and is NOT full)
    on = evaluate_gut_feeling(
        evs,
        {"mod.py": src},
        full_ids=["mod.py::live_sink"],
        elided_ids=["mod.py::helper_live"],
        threshold=0.35,
        max_closure=2,
    )
    assert on.switch_on is True
    assert on.bang_fired is True
    assert on.gut_score >= 0.35
    assert "mod.py::helper_live" in on.closure_ids

    # Closed prime (both live_sink and helper_live already full) -> no bang!
    closed = evaluate_gut_feeling(
        evs,
        {"mod.py": src},
        full_ids=["mod.py::live_sink", "mod.py::helper_live"],
        threshold=0.35,
    )
    assert closed.bang_fired is False
    assert closed.closure_ids == ()


def test_tracktion_node_id_state_transfer_delta() -> None:
    src1 = _sample_cycle_source()
    # Edit only helper_live; leave live_sink and dead_cycle_* untouched (comment-only edit on live_sink)
    src2 = src1.replace("return x * 2", "return x * 3").replace(
        "def live_sink(x):\n",
        "def live_sink(x):\n    # harmless comment\n",
    )
    evs1 = extract_skeleton(src1, "mod.py")
    evs2 = extract_skeleton(src2, "mod.py")
    n1, sub1 = compute_node_ids(evs1, {"mod.py": src1})
    n2, sub2 = compute_node_ids(evs2, {"mod.py": src2})

    delta = diff_node_states(n1, n2)
    assert "mod.py::helper_live" in delta.changed_ids
    assert "mod.py::live_sink" in delta.unchanged_ids  # comment-insensitive!
    assert "mod.py::dead_cycle_a" in delta.unchanged_ids
    assert sub1["mod.py"] != sub2["mod.py"]
    assert delta.warm_hit_ratio >= 0.75


def test_summary_cache_closes_its_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Left open, each lookup holds the file until a garbage collection, and Windows cannot delete an open file."""
    opened: list[sqlite3.Connection] = []
    connect = sqlite3.connect

    def note(*args, **kwargs):
        opened.append(connect(*args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(sqlite3, "connect", note)
    cache = SummaryBlockCache(tmp_path / "summary.sqlite3")
    for _ in range(2):
        cache.get_or_extract(_sample_cycle_source(), "a/mod.py")
    assert cache.stats()["session_hits"] == 1
    assert len(opened) >= 4
    for conn in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            conn.execute("SELECT 1")

    # Connection also rolls back and closes if an exception occurs inside the block
    with pytest.raises(RuntimeError, match="boom"):
        with cache._connect() as conn:
            conn.execute("CREATE TEMP TABLE probe (x INT)")
            raise RuntimeError("boom")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[-1].execute("SELECT 1")


def test_a_cache_that_another_prism_is_just_creating_opens(tmp_path: Path) -> None:
    """SQLite does not wait when it switches to its write-ahead log, so the second of two servers did not start."""
    db = tmp_path / "summary.sqlite3"
    other = sqlite3.connect(db, check_same_thread=False)
    done = threading.Timer(0.5, other.rollback)
    try:
        other.execute("BEGIN IMMEDIATE")
        done.start()
        SummaryBlockCache(db)
        assert not other.in_transaction
    finally:
        done.cancel()
        done.join()
        other.close()


def test_cache_connect_does_not_swallow_non_lock_operational_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "summary.sqlite3"
    real_connect = sqlite3.connect

    class _InterruptedConn:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def __enter__(self) -> "_InterruptedConn":
            self._inner.__enter__()
            return self

        def __exit__(self, *exc: object) -> None:
            self._inner.__exit__(*exc)

        def execute(self, sql: str, *args: object) -> object:
            if "journal_mode=WAL" in sql:
                raise sqlite3.OperationalError("interrupted")
            return self._inner.execute(sql, *args)

        def close(self) -> None:
            self._inner.close()

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: _InterruptedConn(real_connect(*a, **kw)))
    with pytest.raises(sqlite3.OperationalError, match="interrupted"):
        SummaryBlockCache(db)


def test_pocl_audacity_sqlite_minmaxrms_cache_and_negative_gap_runs(tmp_path: Path) -> None:
    db = tmp_path / "summary.sqlite3"
    cache = SummaryBlockCache(db)
    src = _sample_cycle_source()

    evs1, env1 = cache.get_or_extract(src, "a/mod.py")
    assert env1.cache_hit is False
    assert env1.fn_count == 4
    assert env1.parsed_cov > 0.8
    assert env1.obligation_count >= 1  # `assert`

    # Second call with identical content (even at another path) hits SQLite cache!
    evs2, env2 = cache.get_or_extract(src, "b/mod.py")
    assert env2.cache_hit is True
    assert len(evs2) == len(evs1)
    assert all(e.path == "b/mod.py" for e in evs2)

    # O(1) envelope-only lookup works without deserializing events
    env_only = cache.get_envelope_only(src.encode("utf-8"), "a/mod.py")
    assert env_only is not None
    assert env_only.content_sha256 == env1.content_sha256
    assert cache.stats()["session_hits"] == 1

    # Negative-ID virtual silent block encoding for elided runs
    runs = encode_negative_gap_runs(evs1[:1], evs1)
    assert len(runs) == 1
    assert runs[0]["gap_id"] < 0
    assert runs[0]["elided_count"] == len(evs1) - 1


def test_opencl_shared_first_brief_and_godot_resource_hazards() -> None:
    b1 = render_worker_brief(
        "w1", "auditor", 0, [], ["a.py"], "Audit engine", "# IR: shared", "pkt1"
    )
    b2 = render_worker_brief(
        "w2", "auditor", 0, [], ["b.py"], "Audit engine", "# IR: shared", "pkt2"
    )
    # Identical byte-0 shared __constant prefix across sibling workers!
    shared_end = b1.index("# WORKER KERNEL ARGS")
    assert shared_end > 80
    assert b1[:shared_end] == b2[:shared_end]
    assert CL_MEM_READ_ONLY in b1
    assert CL_MEM_HOST_NO_ACCESS in b1
    assert "# OWNED FILES (exclusive write scope): a.py" in b1

    # Parallel reads are hazard-free; overlapping same-stage writes or RAW/WAR fail mechanically
    ok_check = validate_resource_hazards(
        [
            WorkerKernelContract("w1", 0, read_only_paths=("shared.h",), write_only_paths=("a.cpp",)),
            WorkerKernelContract("w2", 0, read_only_paths=("shared.h",), write_only_paths=("b.cpp",)),
        ]
    )
    assert ok_check["ok"] is True
    assert ok_check["barriers_required"] == 0

    bad_check = validate_resource_hazards(
        [
            WorkerKernelContract("w1", 0, read_only_paths=("a.cpp",), write_only_paths=("shared.cpp",)),
            WorkerKernelContract("w2", 0, read_only_paths=("shared.cpp",), write_only_paths=("shared.cpp",)),
            WorkerKernelContract("w3", 0, read_only_paths=("shared.cpp",), write_only_paths=("c.cpp",)),
        ]
    )
    assert bad_check["ok"] is False
    assert len(bad_check["waw_hazards"]) == 1
    assert len(bad_check["raw_war_hazards"]) == 1
    assert sorted(bad_check["raw_war_hazards"][0]["readers"]) == ["w2", "w3"]
    assert CL_MEM_WRITE_ONLY == "CL_MEM_WRITE_ONLY"


def test_audacity_transaction_scope_rollback_and_consolidate_baton(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.local"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    f = repo / "x.txt"
    f.write_text("clean\n")
    subprocess.run(["git", "add", "x.txt"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    # Uncommitted TransactionScope rolls back dirty edits & untracked files on exit
    with WorktreeTransactionScope(repo, enabled=True) as tx:
        f.write_text("dirty\n")
        (repo / "stray.tmp").write_text("trash")
    assert tx.rolled_back is True
    assert f.read_text() == "clean\n"
    assert not (repo / "stray.tmp").exists()

    # Committed TransactionScope preserves edits
    with WorktreeTransactionScope(repo, enabled=True) as tx2:
        f.write_text("kept\n")
        tx2.commit()
    assert tx2.rolled_back is False
    assert f.read_text() == "kept\n"

    # UndoPush::CONSOLIDATE folds retries on same worker_id + PacketView cursor reads incrementally
    sdir = tmp_path / "state"
    sdir.mkdir()
    board = sdir / "board.jsonl"
    rows = [
        {"event": "plan", "run_id": "r1", "raw_tokens": 1000, "brief_tokens": 100},
        {"event": "worker_done", "worker_id": "w1", "ok": False, "exit_code": 1, "duration_s": 5.0,
         "owned_paths": ["a.py"], "changed_files": [], "summary_excerpt": "attempt 1 failed",
         "claude_telemetry": {"input_tokens": 100, "cache_read_tokens": 0, "cache_creation_tokens": 0, "output_tokens": 50, "total_cost_usd": 0.1}},
        {"event": "worker_done", "worker_id": "w1", "ok": True, "exit_code": 0, "duration_s": 4.0,
         "owned_paths": ["a.py"], "changed_files": ["a.py"], "summary_excerpt": "attempt 2 passed",
         "claude_telemetry": {"input_tokens": 50, "cache_read_tokens": 200, "cache_creation_tokens": 0, "output_tokens": 40, "total_cost_usd": 0.05}},
    ]
    board.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    evs_a, seq1 = read_new_board_events(sdir, since_seq=0)
    assert len(evs_a) == 3 and seq1 == 3
    evs_b, seq2 = read_new_board_events(sdir, since_seq=seq1)
    assert evs_b == [] and seq2 == 3

    baton = build_relay_baton(sdir)
    assert baton["ok"] is True
    assert baton["consolidated_retries"] == 1
    assert len(baton["workers"]) == 1
    assert baton["workers"][0]["attempts"] == 2
    assert baton["telemetry"]["total_cost_usd"] == pytest.approx(0.15)


def test_mcp_server_chain_c_frame_stats_demand_and_sqlite_cache(tmp_path: Path) -> None:
    from prism.mcp_server import PrismMCPServer

    repo = tmp_path / "repo"
    repo.mkdir()
    c_lines = [
        "#include <stdint.h>",
        "G_DEFINE_TYPE_WITH_CODE (MyNode, my_node, G_TYPE_OBJECT, G_ADD_PRIVATE (MyNode))",
    ]
    for i in range(18):
        c_lines.extend(
            [
                f"CL_API_ENTRY int CL_API_CALL helper_{i}(int x)",
                "{",
                f"    if (x < {i}) return -1;",
                f"    return x + {i};",
                "}",
            ]
        )
    c_lines.extend(
        [
            "int target_entry(int x)",
            "{",
            "    assert(x >= 0);",
            "    return helper_0(x) + helper_1(x);",
            "}",
        ]
    )
    (repo / "engine.c").write_text("\n".join(c_lines) + "\n")
    (repo / "other.py").write_text(_sample_cycle_source())

    cache_db = tmp_path / "cache.sqlite3"
    srv = PrismMCPServer([str(repo)], env={"PRISM_SUMMARY_CACHE_DB": str(cache_db)})
    pkt1 = srv.tool_prism_packet(
        {
            "paths": ["engine.c", "other.py"],
            "task": "audit target_entry and live_sink",
            "budget_tokens": 900,
        }
    )
    assert pkt1["ok"] is True
    assert pkt1["preset"] in ("S", "M", "L")
    assert pkt1["frame_stats"]["unparsed_raw_tokens"] == 0
    assert pkt1["frame_stats"]["full_kept"] >= 1
    assert pkt1["demand"]["live_count"] >= 1
    assert pkt1["gut_feeling"]["switch_on"] is True
    assert pkt1.get("node_delta") is None  # first call establishes baseline

    # Second call hits SQLite/mem cache + emits Tracktion node_delta with warm_hit_ratio == 1.0!
    pkt2 = srv.tool_prism_packet(
        {
            "paths": ["engine.c", "other.py"],
            "task": "audit target_entry and live_sink",
            "budget_tokens": 900,
        }
    )
    assert pkt2["node_delta"]["warm_hit_ratio"] == pytest.approx(1.0)
    assert cache_db.is_file()

