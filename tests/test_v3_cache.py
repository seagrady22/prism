"""Tests for Prism v3 zero-dep cache/RCU/Sema/Ollama/LLVM/OpenBabel/Csound/PyTorch module."""

from __future__ import annotations

import threading
import time

import pytest

from prism.v3_cache import (
    FailureSortedGuards,
    HaloStampCache,
    InvalidationGraph,
    OverlayBlockCache,
    PrefixSlotManager,
    SingleFlightCoalescer,
    SnapshotRegistry,
    TypoCorrector,
    UncertaintyCache,
    find_skeleton_orbits,
    phase_keyed_dedupe,
)


def test_linux_rcu_and_postgres_export_import_snapshot() -> None:
    reg = SnapshotRegistry()
    reg.put("a.py", "v1")
    snap1 = reg.export_snapshot(session_id="fable-1")

    # Concurrent edit advances head while fable-1 still holds snap1
    reg.put("a.py", "v2")
    assert reg.retired_count == 1
    assert reg.reclaim() == 0  # blocked by active reader + snap1!

    # Partner imports exact v1 view
    view = reg.import_snapshot(snap1, session_id="neon-1")
    assert view["a.py"] == "v1"

    # Once snapshot & readers advance past retirement gen, RCU reclaims cleanly
    reg.release_snapshot(snap1)
    reg.advance_reader("fable-1")
    reg.advance_reader("neon-1")
    assert reg.reclaim() == 1
    assert reg.retired_count == 0


def test_bitcoin_fresh_dirty_overlay_cancels_ephemeral_writes() -> None:
    parent = {"existing.py": "v1"}
    ov = OverlayBlockCache(parent)

    # Misapplying FRESH on existing parent key throws (coins.cpp:238)
    with pytest.raises(ValueError, match="FRESH flag misapplied"):
        ov.put("existing.py", "v2", expect_fresh=True)

    # Create + delete ephemeral scratch file -> cancels completely, never hits parent!
    ov.put("tmp_scratch.py", "draft", expect_fresh=True)
    assert ov.get("tmp_scratch.py") == "draft"
    ov.delete("tmp_scratch.py")
    assert ov.get("tmp_scratch.py") is None

    # Modify existing key
    ov.put("existing.py", "v2")
    stats = ov.flush()
    assert stats["ephemeral_cancelled"] == 1
    assert stats["written"] == 1
    assert parent == {"existing.py": "v2"}


def test_filezilla_uncertainty_cache_and_single_flight_coalescer() -> None:
    now = [100.0]
    uc = UncertaintyCache(ttl_seconds=60.0, clock=lambda: now[0])
    uc.store("foo.py", "skel-v1")
    uc.mark_unsure("foo.py", "unsure_file_changed")

    # Navigation accepts unsure entry at 0 re-parse cost
    hit_nav, val_nav, meta_nav = uc.lookup("foo.py", allow_unsure=True)
    assert hit_nav is True and val_nav == "skel-v1"
    assert meta_nav["unsure_flags"] == ["unsure_file_changed"]
    assert meta_nav["is_outdated"] is False

    # Pre-edit hydrate refuses unsure entry
    hit_edit, _, meta_edit = uc.lookup("foo.py", allow_unsure=False)
    assert hit_edit is False and meta_edit["rejected_unsure"] is True

    # Age reported separately as is_outdated without deleting entry
    now[0] += 120.0
    hit_old, _, meta_old = uc.lookup("foo.py", allow_unsure=True)
    assert hit_old is True and meta_old["is_outdated"] is True

    # Single-flight coalescer: 6 concurrent callers execute loader ONCE
    sf = SingleFlightCoalescer()
    calls = [0]

    def slow_parse() -> str:
        calls[0] += 1
        time.sleep(0.03)
        return "parsed-once"

    outs: list[str] = []
    threads = [threading.Thread(target=lambda: outs.append(sf.do("k", slow_parse))) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outs == ["parsed-once"] * 6
    assert calls[0] == 1
    assert sf.leader_runs == 1
    assert sf.coalesced_hits == 5


def test_clang_sema_unique_best_or_refuse_typo_corrector() -> None:
    tc = TypoCorrector()
    cands = [
        "gps.py::compute_distance",
        "gps.py::compute_route",
        "billing.py::sum_in_one_unit",
    ]
    # Unambiguous 1-char typo self-heals!
    best, meta = tc.suggest("gps.py::compute_distnace", cands, scope="s1")
    assert best == "gps.py::compute_distance"
    assert meta["status"] == "unique_match"

    # Ambiguous tie (same distance to two candidates) refuses and memoizes!
    amb_cands = ["a.py::foo_bar_1", "a.py::foo_bar_2"]
    m1, meta1 = tc.suggest("a.py::foo_bar_3", amb_cands, scope="s1")
    assert m1 is None and meta1["status"] == "ambiguous_or_no_match"
    m2, meta2 = tc.suggest("a.py::foo_bar_3", amb_cands, scope="s1")
    assert m2 is None and meta2["status"] == "memoized_failure"
    assert tc.memo_short_circuits == 1


def test_vtk_halo_stamp_openbabel_orbits_and_csound_phase_cse() -> None:
    hc = HaloStampCache()
    # Requested 20 halo lines at file start, only 3 existed -> stamped with max(20, 3) = 20
    hc.put("a.py::top", "lines", requested_halo=20, produced_halo=3)
    assert hc.get("a.py::top", requested_halo=15) == "lines"
    assert hc.get("a.py::top", requested_halo=20) == "lines"
    assert hc.get("a.py::top", requested_halo=25) is None
    assert hc.hits == 2 and hc.misses == 1

    # Open Babel orbit pruning
    orbits = find_skeleton_orbits({"a.py": "def f(): pass", "b.py": "def f(): pass", "c.py": "def g(): pass"})
    assert orbits["pruned_duplicates"] == 1
    assert orbits["representatives"] == ["a.py", "c.py"]

    # Csound phase-keyed CSE: init never merges with perf; barriers never merge
    spans = [
        {"id": "s1", "phase": "init", "text": "shared block"},
        {"id": "s2", "phase": "perf", "text": "shared block"},
        {"id": "s3", "phase": "init", "text": "shared block"},
        {"id": "s4", "phase": "barrier", "text": "shared block"},
    ]
    deduped, merged = phase_keyed_dedupe(spans)
    assert merged == 1
    assert deduped[1].get("deduped") is None  # perf did NOT point at init!
    assert deduped[2]["ref"] == "s1"          # init merged with init
    assert deduped[3].get("deduped") is None  # barrier untouched


def test_llvm_invalidation_ollama_prefix_slots_and_pytorch_guards() -> None:
    ig = InvalidationGraph()
    ig.add_dependency("pkt_a", "skel_a")
    ig.add_dependency("skel_a", "file_a")
    ig.add_dependency("pkt_b", "skel_b")
    ig.add_dependency("skel_b", "file_b")
    res = ig.invalidate(["file_a"])
    assert set(res["invalid"]) == {"file_a", "skel_a", "pkt_a"}
    assert set(res["valid"]) == {"file_b", "skel_b", "pkt_b"}
    assert res["evaluations"] == 6  # each node evaluated strictly once

    # Ollama prefix borrowing + fork point + demand-ranked eviction + OpenCUDA loop pin
    now = [1.0]
    pm = PrefixSlotManager(clock=lambda: now[0])
    s1 = pm.register_slot("w1", ["sys", "repo", "file_a"], [100, 200, 150])
    now[0] = 2.0
    s2 = pm.register_slot("w1", ["sys", "repo", "file_b"], [100, 200, 150])
    now[0] = 3.0
    s3 = pm.register_slot("w2", ["sys", "other"], [100, 150])

    # Peer borrows longest complete boundary ("sys", "repo") and schedules fork point at 2
    br = pm.borrow_best_prefix(["sys", "repo", "file_c"])
    assert br["matched_segments"] == 2 and br["borrowed_tokens"] == 300

    # Pin s1 in an edit-test loop; soft pressure protects s3 (w2's only resume point) and evicts s2!
    pm.pin_loop(s1, "edit-loop-1")
    evicted = pm.evict_for_demand(queued_segment_sets=[["sys", "repo", "file_a"]], max_total_tokens=750, soft_pressure=True)
    assert evicted == [s2]

    # PyTorch failure-sorted guards: unhappy path re-sorts, guard-0 miss does not sort
    fg = FailureSortedGuards(
        [
            ("g_rare", lambda x: x != "rare"),
            ("g_hot", lambda x: x != "hot"),
        ]
    )
    ok, fail = fg.check("hot")
    assert not ok and fail == "g_hot"
    assert fg.order == ["g_hot", "g_rare"] and fg.sort_count == 1
    ok2, fail2 = fg.check("hot")
    assert not ok2 and fail2 == "g_hot"
    assert fg.sort_count == 1  # no re-sort when guard 0 caught it!
