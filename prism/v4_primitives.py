"""Prism v4 zero-dependency systems primitives mined from Wave 5 (Git, FreeBSD Unix, IBM z/OS Zowe, OpenMatrix, OpenCV, Compiler Explorer).

Pure Python 3.10+ stdlib only (passes `tests/test_zero_deps.py`):
  1. FreeBSD Unix (`vfs_cache.c:365,539,1345,1664`) + OpenMatrix (`Evaluator.cpp:4059,8785`):
     `NegativeLookupCache` — caches "symbol/path absent" misses with 2-hit cold->hot
     promotion (`CACHE_NEG_PROMOTION_THRESH`), ratio cap (`ncnegfactor`), and path-scoped invalidation.
  2. Compiler Explorer (`compilation-queue.ts:82,90`):
     `ReentrantDeadlineQueue` — stale-at-dequeue abandonment BEFORE spending compute/tokens,
     plus re-entrant slot inheritance so nested sub-spawns never deadlock on their parent.
  3. Git (`commit-graph.c:373,1872-1875`):
     `StubBloomFilter` — per-stub identifier Bloom filter with explicit 3-state truncation
     (`BLOOM_TRUNC_EMPTY`, `BLOOM_NORMAL`, `BLOOM_TRUNC_LARGE`) so large stubs never false-negative.
  4. OpenCV (`ocl.cpp:5000-5007`):
     `BoundedSlackPacketCache` — exact-fit short-circuit or reuse oversized cached packet ONLY
     when waste <= `max(floor_tokens, requested_budget // 8)` (12.5% slack ceiling).
  5. Compiler Explorer (`label-processor.ts:184-194,213-224`, `asm-parser.ts:708-712`):
     `resolve_weak_demand` + `prune_dangling_refs` — typed weak references (data/vtables/jump
     tables survive ONLY if their owning strong root survives) + post-truncation ref cleanup.
  6. Git (`builtin/pack-objects.c:2834-2854`) + FreeBSD Unix (`subr_blist.c:694-697,766-771`):
     `admit_kv_delta` (depth-scaled delta admission) & `SubtreeFitHint` (failure-memoised
     `bm_bighint` upper-bound skipping for budget packing).
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Hashable, Iterable, Mapping, Sequence, TypeVar

__all__ = [
    "NegativeLookupCache",
    "StaleJobError",
    "ReentrantDeadlineQueue",
    "BloomState",
    "StubBloomFilter",
    "BoundedSlackPacketCache",
    "resolve_weak_demand",
    "prune_dangling_refs",
    "admit_kv_delta",
    "SubtreeFitHint",
]

T = TypeVar("T")
_IDENT_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


# ---------------------------------------------------------------------------
# 1. FreeBSD Unix + OpenMatrix: Shared Negative-Lookup Cache (2-Hit Hot Promotion)
# ---------------------------------------------------------------------------


@dataclass
class _NegEntry:
    path: str
    symbol: str
    hits: int = 1
    hot: bool = False
    created_at: float = 0.0
    last_hit_at: float = 0.0


class NegativeLookupCache:
    """FreeBSD `vfs_cache.c:365,539,1345,1664` + OpenMatrix `Evaluator.cpp:4059,8785`.

    Caches proved "absent" lookups `(path, symbol)` across agents/calls:
    - First miss enters the **cold** negative list (`hits=1, hot=False`).
    - Only on the `promotion_threshold`-th hit (default 2: `CACHE_NEG_PROMOTION_THRESH`)
      does the entry promote to the **hot** negative list.
    - Total negative entries are bounded by `max_entries` AND optionally ratio-capped
      against positive cache entries (`max(min_cap, positive_count // neg_factor)` like
      `ncnegfactor = 5`); eviction drains cold entries first before touching hot ones.
    - Path edits (`invalidate_path(path)`) clear ONLY that path's misses cleanly.
    """

    def __init__(
        self,
        *,
        max_entries: int = 1024,
        promotion_threshold: int = 2,
        neg_factor: int = 5,
        min_cap: int = 32,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_entries = max(1, int(max_entries))
        self.promotion_threshold = max(1, int(promotion_threshold))
        self.neg_factor = max(1, int(neg_factor))
        self.min_cap = max(1, int(min_cap))
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._cold: OrderedDict[tuple[str, str], _NegEntry] = OrderedDict()
        self._hot: OrderedDict[tuple[str, str], _NegEntry] = OrderedDict()
        self.hits_served: int = 0
        self.promotions: int = 0
        self.evictions: int = 0

    def _effective_cap(self, positive_count: int | None) -> int:
        if positive_count is None:
            return self.max_entries
        ratio_cap = max(self.min_cap, int(positive_count) // self.neg_factor)
        return min(self.max_entries, ratio_cap)

    def _evict_to_cap(self, cap: int) -> None:
        while (len(self._cold) + len(self._hot)) > cap:
            if self._cold:
                self._cold.popitem(last=False)
                self.evictions += 1
            elif self._hot:
                self._hot.popitem(last=False)
                self.evictions += 1
            else:
                break

    def record_miss(self, path: str, symbol: str, *, positive_count: int | None = None) -> dict[str, Any]:
        key = (path, symbol)
        now = self._clock()
        with self._lock:
            if key in self._hot:
                ent = self._hot[key]
                ent.hits += 1
                ent.last_hit_at = now
                self._hot.move_to_end(key)
                return {"tier": "hot", "hits": ent.hits, "promoted": False}
            if key in self._cold:
                ent = self._cold[key]
                ent.hits += 1
                ent.last_hit_at = now
                promoted = False
                if ent.hits >= self.promotion_threshold:
                    self._cold.pop(key)
                    ent.hot = True
                    self._hot[key] = ent
                    self.promotions += 1
                    promoted = True
                else:
                    self._cold.move_to_end(key)
                return {"tier": "hot" if ent.hot else "cold", "hits": ent.hits, "promoted": promoted}
            ent = _NegEntry(path=path, symbol=symbol, hits=1, hot=(self.promotion_threshold <= 1), created_at=now, last_hit_at=now)
            if ent.hot:
                self._hot[key] = ent
                self.promotions += 1
            else:
                self._cold[key] = ent
            self._evict_to_cap(self._effective_cap(positive_count))
            return {"tier": "hot" if ent.hot else "cold", "hits": ent.hits, "promoted": ent.hot}

    def is_known_absent(self, path: str, symbol: str) -> bool:
        key = (path, symbol)
        now = self._clock()
        with self._lock:
            if key in self._hot:
                ent = self._hot[key]
                ent.hits += 1
                ent.last_hit_at = now
                self._hot.move_to_end(key)
                self.hits_served += 1
                return True
            if key in self._cold:
                ent = self._cold[key]
                ent.hits += 1
                ent.last_hit_at = now
                self.hits_served += 1
                if ent.hits >= self.promotion_threshold:
                    self._cold.pop(key)
                    ent.hot = True
                    self._hot[key] = ent
                    self.promotions += 1
                else:
                    self._cold.move_to_end(key)
                return True
            return False

    def invalidate_path(self, path: str) -> int:
        removed = 0
        with self._lock:
            for store in (self._cold, self._hot):
                doomed = [k for k in store if k[0] == path]
                for k in doomed:
                    store.pop(k, None)
                    removed += 1
        return removed

    def clear(self) -> None:
        with self._lock:
            self._cold.clear()
            self._hot.clear()

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "cold_entries": len(self._cold),
                "hot_entries": len(self._hot),
                "total_entries": len(self._cold) + len(self._hot),
                "hits_served": self.hits_served,
                "promotions": self.promotions,
                "evictions": self.evictions,
            }


# ---------------------------------------------------------------------------
# 2. Compiler Explorer: Stale-at-Dequeue Abandonment + Re-entrant Slot Queue
# ---------------------------------------------------------------------------


class StaleJobError(TimeoutError):
    """Raised when a queued job exceeded its staleness deadline before acquiring a slot."""


class ReentrantDeadlineQueue:
    """Compiler Explorer `compilation-queue.ts:82,90` bounded concurrency queue.

    - Checks `dequeued_at > enqueued_at + stale_after_s` AT DEQUEUE before invoking `fn`,
      abandoning stale agent briefs before billing a single token!
    - Tracks active owner thread/token IDs: if a running job re-entrantly submits a child
      job on the same owner key (`owner_id in _running`), the child executes immediately
      inside the parent's slot instead of deadlocking waiting for a slot the parent holds.
    """

    def __init__(
        self,
        *,
        concurrency: int = 2,
        stale_after_s: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.concurrency = max(1, int(concurrency))
        self.stale_after_s = max(0.0, float(stale_after_s))
        self._clock = clock or time.monotonic
        self._sem = threading.BoundedSemaphore(self.concurrency)
        self._lock = threading.Lock()
        self._running: set[Hashable] = set()
        self.abandoned_stale: int = 0
        self.reentrant_runs: int = 0
        self.completed_runs: int = 0

    def run(
        self,
        fn: Callable[[], T],
        *,
        enqueued_at: float | None = None,
        stale_after_s: float | None = None,
        abandon_if_stale: bool = True,
        owner_id: Hashable | None = None,
    ) -> T:
        owner = threading.get_ident() if owner_id is None else owner_id
        with self._lock:
            is_reentrant = owner in self._running
        if is_reentrant:
            with self._lock:
                self.reentrant_runs += 1
            return fn()

        enq_ts = self._clock() if enqueued_at is None else float(enqueued_at)
        limit_s = self.stale_after_s if stale_after_s is None else max(0.0, float(stale_after_s))

        self._sem.acquire()
        try:
            dequeued_at = self._clock()
            if abandon_if_stale and (dequeued_at - enq_ts) > limit_s:
                with self._lock:
                    self.abandoned_stale += 1
                raise StaleJobError(
                    f"Job abandoned at dequeue: waited {dequeued_at - enq_ts:.3f}s > {limit_s:.3f}s"
                )
            with self._lock:
                self._running.add(owner)
            try:
                out = fn()
                with self._lock:
                    self.completed_runs += 1
                return out
            finally:
                with self._lock:
                    self._running.discard(owner)
        finally:
            self._sem.release()


# ---------------------------------------------------------------------------
# 3. Git `commit-graph.c:373,1872-1875`: 3-State Truncated Per-Stub Bloom Filter
# ---------------------------------------------------------------------------


class BloomState(str, Enum):
    BLOOM_TRUNC_EMPTY = "BLOOM_TRUNC_EMPTY"  # Definitely zero identifiers -> definitely absent
    BLOOM_NORMAL = "BLOOM_NORMAL"            # Valid Bloom bitset -> False is 100% absent
    BLOOM_TRUNC_LARGE = "BLOOM_TRUNC_LARGE"  # Identifier cap exceeded -> unknown, MUST hydrate


@dataclass(frozen=True)
class StubBloomFilter:
    """Git changed-path Bloom filter adapted to per-stub identifier membership.

    Eliminates false negatives on huge stubs by distinguishing:
    - `BLOOM_TRUNC_EMPTY`: stub body had 0 identifiers -> `might_contain(sym)` is False.
    - `BLOOM_NORMAL`: compact bitset (`bits_per_entry`, `num_hashes`) -> `False` proves
      100% absence (skip `prism_hydrate`!), `True` means maybe present.
    - `BLOOM_TRUNC_LARGE`: stub exceeded `max_identifiers` -> `might_contain(sym)` ALWAYS
      returns `True` (forcing safe hydration instead of a silent miss).
    """

    state: BloomState
    bit_count: int
    num_hashes: int
    bits: int
    identifier_count: int

    @staticmethod
    def _hashes(token: str, bit_count: int, num_hashes: int) -> tuple[int, ...]:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
        h1 = int.from_bytes(digest[:8], "little")
        h2 = int.from_bytes(digest[8:], "little") | 1
        return tuple((h1 + i * h2) % bit_count for i in range(num_hashes))

    @classmethod
    def from_identifiers(
        cls,
        identifiers: Iterable[str],
        *,
        max_identifiers: int = 512,
        bits_per_entry: int = 10,
        num_hashes: int = 5,
    ) -> "StubBloomFilter":
        uniq: set[str] = set()
        for ident in identifiers:
            tok = ident.strip()
            if not tok:
                continue
            uniq.add(tok)
            if len(uniq) > max_identifiers:
                return cls(
                    state=BloomState.BLOOM_TRUNC_LARGE,
                    bit_count=0,
                    num_hashes=num_hashes,
                    bits=0,
                    identifier_count=len(uniq),
                )
        if not uniq:
            return cls(
                state=BloomState.BLOOM_TRUNC_EMPTY,
                bit_count=0,
                num_hashes=num_hashes,
                bits=0,
                identifier_count=0,
            )
        bit_count = max(64, len(uniq) * max(4, bits_per_entry))
        bits = 0
        for tok in uniq:
            for pos in cls._hashes(tok, bit_count, num_hashes):
                bits |= 1 << pos
        return cls(
            state=BloomState.BLOOM_NORMAL,
            bit_count=bit_count,
            num_hashes=num_hashes,
            bits=bits,
            identifier_count=len(uniq),
        )

    @classmethod
    def from_source(
        cls,
        source: str,
        *,
        max_identifiers: int = 512,
        bits_per_entry: int = 10,
        num_hashes: int = 5,
    ) -> "StubBloomFilter":
        return cls.from_identifiers(
            _IDENT_RX.findall(source),
            max_identifiers=max_identifiers,
            bits_per_entry=bits_per_entry,
            num_hashes=num_hashes,
        )

    def might_contain(self, identifier: str) -> bool:
        if self.state is BloomState.BLOOM_TRUNC_EMPTY:
            return False
        if self.state is BloomState.BLOOM_TRUNC_LARGE:
            return True
        tok = identifier.strip()
        if not tok:
            return False
        for pos in self._hashes(tok, self.bit_count, self.num_hashes):
            if not (self.bits & (1 << pos)):
                return False
        return True

    def to_summary(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "identifiers": self.identifier_count,
            "bytes": (self.bit_count + 7) // 8 if self.state is BloomState.BLOOM_NORMAL else 0,
        }


# ---------------------------------------------------------------------------
# 4. OpenCV `ocl.cpp:5000-5007`: Bounded-Slack Best-Fit Packet Cache Reuse
# ---------------------------------------------------------------------------


@dataclass
class _PacketCacheEntry:
    budget_tokens: int
    packet_tokens: int
    payload: Any
    stored_at: float


class BoundedSlackPacketCache:
    """OpenCV `ocl.cpp:5000-5007` bounded-slack best-fit cache reuse.

    Given a cache key `(corpus_sha, task_key, mode_flags)` and `requested_budget`:
    - Exact budget match short-circuits immediately (`diff == 0`).
    - Otherwise picks the smallest cached entry with `entry.budget_tokens >= requested_budget`
      (and `entry.packet_tokens <= requested_budget + slack`) ONLY IF the oversize slack
      `entry.budget_tokens - requested_budget <= max(slack_floor_tokens, int(requested_budget * slack_ratio))`
      (default `1/8 = 12.5%` like OpenCV's `max(4096, size/8)`).
    - Never reuses a vastly oversized cached packet that would silently over-bill context!
    """

    def __init__(
        self,
        *,
        max_keys: int = 64,
        slack_ratio: float = 0.125,
        slack_floor_tokens: int = 128,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_keys = max(1, int(max_keys))
        self.slack_ratio = max(0.0, float(slack_ratio))
        self.slack_floor_tokens = max(0, int(slack_floor_tokens))
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._buckets: OrderedDict[Hashable, list[_PacketCacheEntry]] = OrderedDict()
        self.exact_hits: int = 0
        self.slack_hits: int = 0
        self.misses: int = 0

    def put(self, key: Hashable, budget_tokens: int, packet_tokens: int, payload: Any) -> None:
        b = int(budget_tokens)
        p = int(packet_tokens)
        now = self._clock()
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = []
                self._buckets[key] = bucket
            else:
                bucket[:] = [e for e in bucket if e.budget_tokens != b]
            bucket.append(_PacketCacheEntry(budget_tokens=b, packet_tokens=p, payload=payload, stored_at=now))
            # Keep at most 8 budget variants per logical key
            if len(bucket) > 8:
                bucket.sort(key=lambda e: e.stored_at)
                del bucket[:-8]
            self._buckets.move_to_end(key)
            while len(self._buckets) > self.max_keys:
                self._buckets.popitem(last=False)

    def get(self, key: Hashable, requested_budget: int) -> tuple[bool, Any, dict[str, Any]]:
        req = int(requested_budget)
        max_slack = max(self.slack_floor_tokens, int(req * self.slack_ratio))
        with self._lock:
            bucket = self._buckets.get(key)
            if not bucket:
                self.misses += 1
                return False, None, {"hit": False, "reason": "miss"}

            best: _PacketCacheEntry | None = None
            best_diff: int | None = None
            for ent in bucket:
                if ent.budget_tokens == req:
                    self._buckets.move_to_end(key)
                    self.exact_hits += 1
                    return True, ent.payload, {"hit": True, "kind": "exact", "slack_tokens": 0}
                if ent.budget_tokens > req:
                    diff = ent.budget_tokens - req
                    if (
                        diff <= max_slack
                        and ent.packet_tokens <= req + max_slack
                        and (best_diff is None or diff < best_diff)
                    ):
                        best = ent
                        best_diff = diff

            if best is not None and best_diff is not None:
                self._buckets.move_to_end(key)
                self.slack_hits += 1
                return True, best.payload, {
                    "hit": True,
                    "kind": "bounded_slack",
                    "cached_budget": best.budget_tokens,
                    "slack_tokens": best_diff,
                    "max_slack": max_slack,
                }
            self.misses += 1
            return False, None, {"hit": False, "reason": "slack_exceeded", "max_slack": max_slack}


# ---------------------------------------------------------------------------
# 5. Compiler Explorer `label-processor.ts:184-224` + `asm-parser.ts:708-712`:
#    Typed Weak References in Demand DCE + Post-Truncation Ref Pruning
# ---------------------------------------------------------------------------


def resolve_weak_demand(
    strong_roots: Iterable[str],
    strong_edges: Mapping[str, Iterable[str]],
    weak_edges: Mapping[str, Iterable[str]],
) -> set[str]:
    """Resolve live symbols when data/jump-table/vtable edges are **weak**.

    - `strong_roots`: live roots (e.g. task anchors / opcode-referenced labels).
    - `strong_edges[u]`: symbols unconditionally required when `u` is live.
    - `weak_edges[owner]`: metadata/data/jump-table labels owned by `owner`; they become
      live ONLY IF `owner` itself becomes live (transitively, mirroring Compiler Explorer's
      `resolveWeakUsages` fixpoint at `label-processor.ts:213-224`).
    """
    live: set[str] = set(strong_roots)
    worklist: list[str] = list(live)
    while worklist:
        cur = worklist.pop()
        for nxt in strong_edges.get(cur, ()):
            if nxt not in live:
                live.add(nxt)
                worklist.append(nxt)
        for wnxt in weak_edges.get(cur, ()):
            if wnxt not in live:
                live.add(wnxt)
                worklist.append(wnxt)
    return live


def prune_dangling_refs(
    kept_ids: Iterable[str],
    ref_map: Mapping[str, Sequence[str]],
) -> dict[str, list[str]]:
    """Compiler Explorer `asm-parser.ts:708-712` + `label-processor.ts:123` post-truncation cleanup.

    After budget truncation drops events past the ceiling, prune any outgoing references
    pointing to dropped definitions so downstream agents never chase ghost IDs.
    """
    kept_set = set(kept_ids)
    return {
        eid: [ref for ref in refs if ref in kept_set]
        for eid, refs in ref_map.items()
        if eid in kept_set
    }


# ---------------------------------------------------------------------------
# 6. Git `pack-objects.c:2834-2854` Depth-Scaled Delta Admission +
#    FreeBSD `subr_blist.c:694-697,766-771` Failure-Memoised Subtree Fit Hint
# ---------------------------------------------------------------------------


def admit_kv_delta(
    *,
    raw_tokens: int,
    delta_tokens: int,
    chain_depth: int,
    max_depth: int = 4,
    base_max_ratio: float = 0.50,
) -> tuple[bool, dict[str, Any]]:
    """Git `pack-objects.c:2834-2854` depth-scaled delta admission policy.

    Admits a delta re-hydration against an already-in-KV span ONLY IF:
    - `chain_depth < max_depth`
    - `delta_tokens <= raw_tokens * base_max_ratio * ((max_depth - chain_depth) / max_depth)`
    (allowance shrinks linearly as delta chain depth approaches `max_depth`).
    """
    raw = max(0, int(raw_tokens))
    delta = max(0, int(delta_tokens))
    depth = max(0, int(chain_depth))
    mdepth = max(1, int(max_depth))
    if depth >= mdepth:
        return False, {"admitted": False, "reason": "max_depth_reached", "max_delta_tokens": 0}
    scale = (mdepth - depth) / float(mdepth)
    max_delta = int(raw * float(base_max_ratio) * scale)
    admitted = delta > 0 and delta <= max_delta
    return admitted, {
        "admitted": admitted,
        "reason": "ok" if admitted else ("empty_delta" if delta == 0 else "delta_too_large"),
        "max_delta_tokens": max_delta,
        "depth_scale": round(scale, 3),
    }


class SubtreeFitHint:
    """FreeBSD `subr_blist.c:278-288,694-697,766-771` failure-memoised subtree upper bound.

    Tracks `bighint[subtree]` = tightest known upper bound on the largest item that can fit
    inside `subtree` (or smallest item that still fits within `remaining_budget`).
    When a scan for `need` tokens fails in `subtree`, `record_failure(subtree, need)` lowers
    `bighint[subtree] = min(prev, need - 1)` so subsequent queries needing `>= need` skip
    the entire subtree in O(1) until `invalidate(subtree)` resets it!
    """

    def __init__(self) -> None:
        self._bighint: dict[str, int] = {}
        self.skipped_subtrees: int = 0

    def can_fit(self, subtree: str, need_tokens: int) -> bool:
        hint = self._bighint.get(subtree)
        if hint is not None and int(need_tokens) > hint:
            self.skipped_subtrees += 1
            return False
        return True

    def record_failure(self, subtree: str, failed_need_tokens: int) -> int:
        bound = max(0, int(failed_need_tokens) - 1)
        prev = self._bighint.get(subtree)
        new_val = bound if prev is None else min(prev, bound)
        self._bighint[subtree] = new_val
        return new_val

    def invalidate(self, subtree: str) -> None:
        self._bighint.pop(subtree, None)

    def clear(self) -> None:
        self._bighint.clear()
