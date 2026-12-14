"""Tests for Prism v4 Wave-5 primitives + MCP directory expansion, negative cache & bounded-slack reuse."""
from __future__ import annotations

from pathlib import Path
import threading
import pytest

from prism.mcp_server import PrismMCPServer
from prism.v4_primitives import (
    BloomState,
    BoundedSlackPacketCache,
    NegativeLookupCache,
    ReentrantDeadlineQueue,
    StaleJobError,
    StubBloomFilter,
    SubtreeFitHint,
    admit_kv_delta,
    prune_dangling_refs,
    resolve_weak_demand,
)


def test_negative_lookup_cache_two_hit_promotion_ratio_cap_and_invalidation() -> None:
    nc = NegativeLookupCache(max_entries=100, promotion_threshold=2, neg_factor=5, min_cap=2)
    r1 = nc.record_miss("a.c", "missing_fn", positive_count=10)
    assert r1["tier"] == "cold" and r1["promoted"] is False
    assert nc.is_known_absent("a.c", "missing_fn") is True
    assert nc.stats()["hot_entries"] == 1 and nc.stats()["promotions"] == 1

    # Add two cold misses under cap=2 (10//5=2): hot entry survives while older cold entry evicts
    nc.record_miss("a.c", "cold_1", positive_count=10)
    nc.record_miss("a.c", "cold_2", positive_count=10)
    assert nc.stats()["total_entries"] == 2
    assert nc.is_known_absent("a.c", "missing_fn") is True
    assert nc.is_known_absent("a.c", "cold_1") is False

    # Path invalidation clears only that file
    nc.record_miss("b.c", "other_miss", positive_count=20)
    removed = nc.invalidate_path("a.c")
    assert removed >= 1
    assert nc.is_known_absent("a.c", "missing_fn") is False
    assert nc.is_known_absent("b.c", "other_miss") is True


def test_reentrant_deadline_queue_stale_abandon_and_nested_no_deadlock() -> None:
    now = [100.0]
    q = ReentrantDeadlineQueue(concurrency=1, stale_after_s=5.0, clock=lambda: now[0])

    # Nested re-entrant submission on concurrency=1 runs inside parent slot (no deadlock!)
    def parent_job() -> str:
        return "parent+" + q.run(lambda: "child")

    assert q.run(parent_job) == "parent+child"
    assert q.reentrant_runs == 1 and q.completed_runs == 1

    # Stale-at-dequeue abandons BEFORE invoking fn
    called = False
    now[0] = 110.0
    with pytest.raises(StaleJobError):
        q.run(lambda: (_ for _ in ()).throw(AssertionError("should not run")), enqueued_at=100.0)
    assert not called and q.abandoned_stale == 1


def test_stub_bloom_filter_three_states() -> None:
    empty = StubBloomFilter.from_identifiers([])
    assert empty.state is BloomState.BLOOM_TRUNC_EMPTY
    assert empty.might_contain("anything") is False

    normal = StubBloomFilter.from_source("int parse_header(const char *buf) { return verify_crc(buf); }")
    assert normal.state is BloomState.BLOOM_NORMAL
    assert normal.might_contain("parse_header") is True
    assert normal.might_contain("verify_crc") is True
    assert normal.might_contain("definitely_not_present_xyz_999") is False

    large = StubBloomFilter.from_identifiers([f"sym_{i}" for i in range(600)], max_identifiers=512)
    assert large.state is BloomState.BLOOM_TRUNC_LARGE
    assert large.might_contain("totally_unknown_symbol") is True


def test_bounded_slack_packet_cache_exact_slack_and_reject() -> None:
    pc = BoundedSlackPacketCache(slack_ratio=0.125, slack_floor_tokens=100)
    pc.put(("repo", "task"), budget_tokens=2000, packet_tokens=1850, payload={"p": 2000})

    # Exact fit
    hit, val, meta = pc.get(("repo", "task"), 2000)
    assert hit and val == {"p": 2000} and meta["kind"] == "exact"

    # Within 12.5% slack (1800 * 0.125 = 225 >= 200 oversize) -> reuse!
    hit2, val2, meta2 = pc.get(("repo", "task"), 1800)
    assert hit2 and val2 == {"p": 2000} and meta2["kind"] == "bounded_slack"

    # Outside slack (1200 * 0.125 = 150 < 800 oversize) -> miss!
    hit3, _, meta3 = pc.get(("repo", "task"), 1200)
    assert not hit3 and meta3["reason"] == "slack_exceeded"


def test_weak_demand_dce_prune_delta_admission_and_subtree_hint() -> None:
    # Weak jump-table/vtable labels survive ONLY when owning strong root survives
    live = resolve_weak_demand(
        strong_roots=["main"],
        strong_edges={"main": ["helper"]},
        weak_edges={"helper": ["jtbl_helper"], "dead_fn": ["jtbl_dead"]},
    )
    assert live == {"main", "helper", "jtbl_helper"}
    assert "jtbl_dead" not in live

    pruned = prune_dangling_refs(["main", "helper"], {"main": ["helper", "dropped_fn"], "dropped_fn": ["main"]})
    assert pruned == {"main": ["helper"]}

    # Git depth-scaled delta admission
    ok0, _ = admit_kv_delta(raw_tokens=1000, delta_tokens=450, chain_depth=0, max_depth=4)
    ok3, _ = admit_kv_delta(raw_tokens=1000, delta_tokens=200, chain_depth=3, max_depth=4)  # max=125 at depth 3
    ok4, info4 = admit_kv_delta(raw_tokens=1000, delta_tokens=10, chain_depth=4, max_depth=4)
    assert ok0 is True and ok3 is False and ok4 is False and info4["reason"] == "max_depth_reached"

    # FreeBSD failure-memoised subtree hint
    sh = SubtreeFitHint()
    assert sh.can_fit("dir/a", 500) is True
    assert sh.record_failure("dir/a", 500) == 499
    assert sh.can_fit("dir/a", 500) is False and sh.skipped_subtrees == 1
    assert sh.can_fit("dir/a", 400) is True
    sh.invalidate("dir/a")
    assert sh.can_fit("dir/a", 500) is True


def test_mcp_v4_directory_expansion_negative_cache_and_bounded_slack(tmp_path: Path) -> None:
    sub = tmp_path / "pkg"
    sub.mkdir()
    (sub / ".env").write_text("SECRET_KEY=do_not_read\n", encoding="utf-8")
    (sub / "alpha.py").write_text(
        "def alpha_work(x: int) -> int:\n    return x + 1\n\n"
        "def alpha_extra(x: int) -> int:\n    return x * 2\n",
        encoding="utf-8",
    )
    (sub / "beta.py").write_text(
        "def beta_work(y: int) -> int:\n    return y - 1\n",
        encoding="utf-8",
    )

    srv = PrismMCPServer(allowed_roots=[str(tmp_path)])

    # 1. Directory auto-expansion succeeds cleanly and skips .env
    p1 = srv.tool_prism_packet({"paths": ["pkg"], "task": "alpha_work beta_work", "budget_tokens": 2000})
    assert p1["ok"] is True
    assert sorted(p1["files"]) == ["pkg/alpha.py", "pkg/beta.py"]
    assert all(".env" not in f for f in p1["files"])

    # 2. Bounded-slack packet reuse: 1850 budget reuses cached 2000 packet (<=12.5% slack)
    p2 = srv.tool_prism_packet({"paths": ["pkg"], "task": "alpha_work beta_work", "budget_tokens": 1850})
    assert p2["ok"] is True
    assert p2["packet_cache"]["hit"] is True and p2["packet_cache"]["kind"] == "bounded_slack"

    # 3. Negative-lookup cache in prism_hydrate remembers miss and invalidates on file edit
    h1 = srv.tool_prism_hydrate({"path": "pkg/alpha.py", "event_ids": ["totally_nonexistent_xyz"]})
    assert h1["ok"] is False and "negative_cache_hits" not in h1
    h2 = srv.tool_prism_hydrate({"path": "pkg/alpha.py", "event_ids": ["totally_nonexistent_xyz"]})
    assert h2["ok"] is False and h2["negative_cache_hits"] == ["totally_nonexistent_xyz"]

    # Adding the function invalidates the negative cache automatically!
    (sub / "alpha.py").write_text(
        (sub / "alpha.py").read_text(encoding="utf-8") + "\ndef totally_nonexistent_xyz() -> int:\n    return 42\n",
        encoding="utf-8",
    )
    h3 = srv.tool_prism_hydrate({"path": "pkg/alpha.py", "event_ids": ["totally_nonexistent_xyz"]})
    assert h3["ok"] is True and "return 42" in h3["spans"][0]["source"]
