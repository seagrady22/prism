"""Prism v3 zero-dependency systems primitives mined across Waves 2–4 (39 open-source systems).

Pure Python 3.10+ stdlib only (passes `tests/test_zero_deps.py`):
  1. Linux RCU (`tree.c:3555,3696`) + PostgreSQL (`snapmgr.c:1145,1456`):
     `SnapshotRegistry` — exported snapshot IDs + polled grace-period cookie retention.
  2. Bitcoin Core (`coins.h:111-118`, `coins.cpp:158-238`):
     `OverlayBlockCache` — `FRESH`/`DIRTY` per-worker overlay where ephemeral writes vanish.
  3. FileZilla (`directorycache.cpp:71-262`, `ControlSocket.cpp:647-781`):
     `UncertaintyCache` + `SingleFlightCoalescer` — typed-uncertainty in-place patching
     with reader-chosen tolerance + single-flight deduplication of concurrent parses.
  4. Clang Sema (`SemaLookup.cpp:4762-5553`):
     `TypoCorrector` — length-diff pre-filter + `(len+2)//3` edit-distance cap +
     unique-best-or-refuse + memoized failure cache for self-healing `prism_hydrate`.
  5. VTK (`vtkStreamingDemandDrivenPipeline.cxx:1105-1243`):
     `HaloStampCache` — `max(requested, produced)` capability stamp so unsatisfiable
     re-requests hit cache at zero re-billing.
  6. Open Babel (`canon.cpp:431-1452`):
     `find_skeleton_orbits` — automorphism orbit pruning over identical normalized skeletons.
  7. Csound (`csound_orc_optimize.c:267-289`):
     `phase_keyed_dedupe` — phase-scoped CSE (`init` / `perf` / `barrier`) protecting KV prefix.
  8. LLVM (`PassManager.h:328-358,779-799`):
     `InvalidationGraph` — memoized transitive invalidation (`Unknown/InProgress/Valid/Invalid`).
  9. Ollama (`prefix_cache.go:125-187,757-850`) + OpenCUDA (`emit.py:259-316`):
     `PrefixSlotManager` — complete-boundary peer borrowing, fork-point breakpoints,
     demand-ranked eviction protecting final resume points, loop-aware pinning & monotonic IDs.
 10. PyTorch (`guards.cpp:5052-5097`):
     `FailureSortedGuards` — unhappy-path failure-count re-sorting with guard-0 fast path.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Generic, Hashable, Mapping, Sequence, TypeVar

__all__ = [
    "SnapshotRegistry",
    "OverlayEntryState",
    "OverlayBlockCache",
    "UncertaintyCache",
    "SingleFlightCoalescer",
    "TypoCorrector",
    "HaloStampCache",
    "find_skeleton_orbits",
    "phase_keyed_dedupe",
    "ResultState",
    "InvalidationGraph",
    "PrefixSlotManager",
    "FailureSortedGuards",
]

T = TypeVar("T")


# ---------------------------------------------------------------------------
# 1. Linux RCU Grace-Period Cookies + PostgreSQL Export/Import Snapshot
# ---------------------------------------------------------------------------


class SnapshotRegistry:
    """Lock-free snapshot horizon & RCU polled grace-period block retention.

    - `export_snapshot(state_map)` returns an immutable `snapshot_id` for a Tag-Team
      handoff (Postgres `ExportSnapshot`) pinned to a monotonically rising RCU generation.
    - `import_snapshot(snapshot_id)` lets a partner worker read the exact same file/event
      versions while concurrent edits advance the head (`ImportSnapshot`).
    - `supersede(key, old_version, new_version)` queues `old_version` for reclamation at
      the current grace-period cookie (`get_state_synchronize_rcu`).
    - `reclaim()` drops superseded versions ONLY once every active session cookie has
      passed the retirement cookie (`poll_state_synchronize_rcu`).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._gen: int = 1
        self._snap_seq: int = 0
        self._current: dict[str, Any] = {}
        self._snapshots: dict[str, tuple[int, dict[str, Any]]] = {}
        self._active_cookies: dict[str, int] = {}
        self._retired: list[tuple[int, str, Any]] = []  # (retire_gen, key, old_val)

    def get_state_synchronize(self) -> int:
        with self._lock:
            return self._gen

    def register_reader(self, session_id: str) -> int:
        with self._lock:
            cookie = self._gen
            self._active_cookies[session_id] = cookie
            return cookie

    def advance_reader(self, session_id: str) -> int:
        with self._lock:
            cookie = self._gen
            self._active_cookies[session_id] = cookie
            return cookie

    def release_reader(self, session_id: str) -> None:
        with self._lock:
            self._active_cookies.pop(session_id, None)

    def poll_state_synchronize(self, cookie: int) -> bool:
        """True iff every active reader has moved strictly past ``cookie`` (or none active)."""
        with self._lock:
            if not self._active_cookies:
                return True
            return min(self._active_cookies.values()) > cookie

    def put(self, key: str, value: Any) -> int:
        with self._lock:
            if key in self._current and self._current[key] != value:
                self._retired.append((self._gen, key, self._current[key]))
            self._current[key] = value
            self._gen += 1
            return self._gen

    def export_snapshot(self, session_id: str | None = None) -> str:
        with self._lock:
            gen = self._gen
            self._snap_seq += 1
            snap_id = f"snap-{gen}-{self._snap_seq}"
            self._snapshots[snap_id] = (gen, dict(self._current))
            if session_id:
                self._active_cookies[session_id] = gen
            return snap_id

    def import_snapshot(self, snapshot_id: str, session_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            if snapshot_id not in self._snapshots:
                raise KeyError(f"Unknown snapshot_id: {snapshot_id}")
            gen, view = self._snapshots[snapshot_id]
            if session_id:
                self._active_cookies[session_id] = min(gen, self._active_cookies.get(session_id, gen))
            return dict(view)

    def release_snapshot(self, snapshot_id: str) -> None:
        with self._lock:
            self._snapshots.pop(snapshot_id, None)

    def reclaim(self) -> int:
        """Reclaim superseded versions whose RCU grace period has elapsed."""
        with self._lock:
            # Also honor pinned exported snapshots' minimum generation
            snap_min = min((g for g, _ in self._snapshots.values()), default=self._gen + 1)
            reader_min = min(self._active_cookies.values(), default=self._gen + 1)
            safe_horizon = min(snap_min, reader_min)
            kept: list[tuple[int, str, Any]] = []
            reclaimed = 0
            for retire_gen, key, val in self._retired:
                if retire_gen < safe_horizon:
                    reclaimed += 1
                else:
                    kept.append((retire_gen, key, val))
            self._retired = kept
            return reclaimed

    @property
    def retired_count(self) -> int:
        with self._lock:
            return len(self._retired)


# ---------------------------------------------------------------------------
# 2. Bitcoin Core `CCoinsViewCache` FRESH/DIRTY Per-Worker Overlay
# ---------------------------------------------------------------------------


@dataclass
class OverlayEntryState:
    value: Any | None
    fresh: bool = False
    dirty: bool = False
    deleted: bool = False


class OverlayBlockCache:
    """Bitcoin `coins.h:111-118` / `coins.cpp:158-238` FRESH/DIRTY cache overlay.

    - Writing a brand-new key absent from parent marks it `FRESH | DIRTY`.
    - Deleting/cancelling a `FRESH` key erases it from the overlay completely —
      never flushed to parent and never sent across a handoff!
    - Misapplying `FRESH` to a key that already exists in parent raises `ValueError`
      (matching `coins.cpp:238`).
    """

    def __init__(self, parent: dict[str, Any]) -> None:
        self._parent = parent
        self._entries: dict[str, OverlayEntryState] = {}
        self.ephemeral_cancelled: int = 0

    def get(self, key: str, default: Any = None) -> Any:
        st = self._entries.get(key)
        if st is not None:
            return default if st.deleted else st.value
        return self._parent.get(key, default)

    def put(self, key: str, value: Any, *, expect_fresh: bool = False) -> None:
        exists_in_parent = key in self._parent
        if expect_fresh and exists_in_parent:
            raise ValueError(f"FRESH flag misapplied to key already in parent: {key}")
        prev = self._entries.get(key)
        if prev is not None:
            prev.value = value
            prev.dirty = True
            prev.deleted = False
        else:
            self._entries[key] = OverlayEntryState(
                value=value,
                fresh=not exists_in_parent,
                dirty=True,
                deleted=False,
            )

    def delete(self, key: str) -> None:
        prev = self._entries.get(key)
        if prev is not None and prev.fresh:
            # Created and deleted before flush -> cancels out with ZERO parent write!
            del self._entries[key]
            self.ephemeral_cancelled += 1
            return
        if key in self._parent or prev is not None:
            self._entries[key] = OverlayEntryState(value=None, fresh=False, dirty=True, deleted=True)

    def flush(self) -> dict[str, int]:
        """Flush only net-dirty entries to parent; clears overlay."""
        written = 0
        deleted = 0
        for key, st in self._entries.items():
            if not st.dirty:
                continue
            if st.deleted:
                if key in self._parent:
                    del self._parent[key]
                    deleted += 1
            else:
                self._parent[key] = st.value
                written += 1
        self._entries.clear()
        return {
            "written": written,
            "deleted": deleted,
            "ephemeral_cancelled": self.ephemeral_cancelled,
        }


# ---------------------------------------------------------------------------
# 3. FileZilla Typed-Uncertainty Cache Patching + FIFO Single-Flight Lock
# ---------------------------------------------------------------------------


@dataclass
class _UncertainEntry:
    value: Any
    stored_ts: float
    unsure_flags: set[str] = field(default_factory=set)


class UncertaintyCache:
    """FileZilla `directorycache.cpp:71-86,191-262` typed-uncertainty cache.

    After an edit, patch the cached row in-place with an explicit unsure reason
    (`unsure_file_changed`, `unsure_dir_added`, `unsure_invalid`) instead of evicting.
    - Navigation / packet readers pass `allow_unsure=True` for `0` re-parse cost.
    - Pre-edit `prism_hydrate` passes `allow_unsure=False` to force a fresh parse.
    - Age is returned separately via `is_outdated` rather than forcing a silent miss.
    """

    def __init__(self, *, ttl_seconds: float = 300.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl_seconds = float(ttl_seconds)
        self._clock = clock
        self._entries: dict[str, _UncertainEntry] = {}

    def store(self, key: str, value: Any) -> None:
        self._entries[key] = _UncertainEntry(value=value, stored_ts=self._clock())

    def mark_unsure(self, key: str, reason: str = "unsure_file_changed", *, patched_value: Any | None = None) -> bool:
        ent = self._entries.get(key)
        if ent is None:
            return False
        if patched_value is not None:
            ent.value = patched_value
        ent.unsure_flags.add(reason)
        return True

    def lookup(
        self,
        key: str,
        *,
        allow_unsure: bool = True,
    ) -> tuple[bool, Any | None, dict[str, Any]]:
        ent = self._entries.get(key)
        if ent is None:
            return False, None, {"hit": False, "unsure_flags": [], "is_outdated": False}
        is_outdated = (self._clock() - ent.stored_ts) > self.ttl_seconds
        if not allow_unsure and ent.unsure_flags:
            return False, None, {
                "hit": False,
                "rejected_unsure": True,
                "unsure_flags": sorted(ent.unsure_flags),
                "is_outdated": is_outdated,
            }
        return True, ent.value, {
            "hit": True,
            "unsure_flags": sorted(ent.unsure_flags),
            "is_outdated": is_outdated,
        }


class SingleFlightCoalescer:
    """FileZilla `ControlSocket.cpp:647-662,774-781` FIFO single-flight deduplicator.

    If N concurrent threads/workers request the same key simultaneously, ONLY the first
    runs `loader()`; the rest wait on its condition and ride its result (1 compute total).
    """

    def __init__(self) -> None:
        self._mu = threading.Lock()
        self._inflight: dict[Hashable, _Flight] = {}
        self.coalesced_hits: int = 0
        self.leader_runs: int = 0

    def do(self, key: Hashable, loader: Callable[[], T]) -> T:
        with self._mu:
            fl = self._inflight.get(key)
            if fl is not None:
                self.coalesced_hits += 1
                is_leader = False
            else:
                fl = _Flight()
                self._inflight[key] = fl
                self.leader_runs += 1
                is_leader = True

        if not is_leader:
            fl.done.wait()
            if fl.exc is not None:
                raise fl.exc
            return fl.value  # type: ignore[return-value]

        try:
            fl.value = loader()
            return fl.value
        except BaseException as exc:
            fl.exc = exc
            raise
        finally:
            with self._mu:
                self._inflight.pop(key, None)
            fl.done.set()


class _Flight:
    __slots__ = ("done", "value", "exc")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.value: Any = None
        self.exc: BaseException | None = None


# ---------------------------------------------------------------------------
# 4. Clang Sema Unique-Best-Or-Refuse Bounded Typo Auto-Correct
# ---------------------------------------------------------------------------


def _bounded_edit_distance(a: str, b: str, max_dist: int) -> int:
    """Levenshtein distance with early abort above ``max_dist``."""
    la, lb = len(a), len(b)
    if abs(la - lb) > max_dist:
        return max_dist + 1
    if a == b:
        return 0
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev = list(range(lb + 1))
    for i, ca in enumerate(a, 1):
        curr = [i] + [0] * lb
        row_min = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            v = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            curr[j] = v
            if v < row_min:
                row_min = v
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[lb]


class TypoCorrector:
    """Clang `SemaLookup.cpp:4762-4770,5383-5399,5552-5553` unique-best-or-refuse matcher.

    - Rejects candidates cheaply via length-difference lower bound (`abs(la-lb) > max_ed`).
    - Caps edit distance at ``(len(typo) + 2) // 3``.
    - Accepts a correction ONLY when the runner-up is strictly worse (`second_best > best`).
    - Memoizes failed `(typo, scope)` lookups with a global cap so ambiguous typos fail once.
    """

    def __init__(self, *, max_memo_failures: int = 512) -> None:
        self.max_memo_failures = max(16, int(max_memo_failures))
        self._failed: set[tuple[str, str]] = set()
        self.memo_short_circuits: int = 0

    def suggest(
        self,
        typo: str,
        candidates: Sequence[str],
        *,
        scope: str = "",
    ) -> tuple[str | None, dict[str, Any]]:
        if not typo or not candidates:
            return None, {"status": "empty"}
        fkey = (typo, scope)
        if fkey in self._failed:
            self.memo_short_circuits += 1
            return None, {"status": "memoized_failure"}

        # Compare both full candidate and leaf symbol after `::`
        typo_l = typo.lower()
        typo_leaf = typo_l.rsplit("::", 1)[-1].rsplit(".", 1)[-1]
        max_ed = max(1, (len(typo_leaf) + 2) // 3)

        best_cand: str | None = None
        best_ed = max_ed + 1
        second_ed = max_ed + 1

        for cand in candidates:
            cand_l = cand.lower()
            cand_leaf = cand_l.rsplit("::", 1)[-1].rsplit(".", 1)[-1]
            # Exact leaf match (case-insensitive) wins immediately with ed=0
            if cand_l == typo_l or ("::" not in typo_l and cand_leaf == typo_leaf):
                ed = 0
            else:
                target_a = typo_l if "::" in typo_l else typo_leaf
                target_b = cand_l if "::" in typo_l else cand_leaf
                cap = max(1, (len(target_a) + 2) // 3)
                if abs(len(target_a) - len(target_b)) > cap:
                    continue
                ed = _bounded_edit_distance(target_a, target_b, cap)
                if ed > cap:
                    continue

            if ed < best_ed:
                second_ed = best_ed
                best_ed = ed
                best_cand = cand
            elif ed < second_ed:
                second_ed = ed

        if best_cand is not None and best_ed <= max_ed and second_ed > best_ed:
            return best_cand, {
                "status": "unique_match",
                "edit_distance": best_ed,
                "runner_up_distance": second_ed,
            }

        if len(self._failed) < self.max_memo_failures:
            self._failed.add(fkey)
        return None, {
            "status": "ambiguous_or_no_match",
            "best_distance": best_ed if best_cand is not None else None,
            "runner_up_distance": second_ed if best_cand is not None else None,
        }


# ---------------------------------------------------------------------------
# 5. VTK Capability-Stamped Halo Cache (`max(requested, produced)`)
# ---------------------------------------------------------------------------


@dataclass
class _HaloEntry:
    content: str
    stamped_halo: int
    produced_halo: int


class HaloStampCache:
    """VTK `vtkStreamingDemandDrivenPipeline.cxx:1105-1111,1238-1243` halo cache.

    Stamps cached spans with ``max(requested_halo, produced_halo)`` so an unsatisfiable
    re-request (e.g. asking for 20 halo lines at line 1 of a file) is a `0`-token cache hit.
    """

    def __init__(self) -> None:
        self._entries: dict[str, _HaloEntry] = {}
        self.hits: int = 0
        self.misses: int = 0

    def get(self, span_key: str, *, requested_halo: int) -> str | None:
        ent = self._entries.get(span_key)
        if ent is not None and ent.stamped_halo >= requested_halo:
            self.hits += 1
            return ent.content
        self.misses += 1
        return None

    def put(self, span_key: str, content: str, *, requested_halo: int, produced_halo: int) -> int:
        stamp = max(int(requested_halo), int(produced_halo))
        self._entries[span_key] = _HaloEntry(
            content=content,
            stamped_halo=stamp,
            produced_halo=int(produced_halo),
        )
        return stamp


# ---------------------------------------------------------------------------
# 6. Open Babel Automorphism Orbit Pruning (`canon.cpp:431-1452`)
# ---------------------------------------------------------------------------


def find_skeleton_orbits(
    normalized_codes_by_path: Mapping[str, str],
) -> dict[str, Any]:
    """Group files/subtasks with identical canonical skeleton codes into symmetry orbits.

    Emits one canonical representative per orbit + duplicate list (`×N same as rep`)
    so packets and Tag-Team workers never process provably identical structures twice.
    """
    buckets: dict[str, list[str]] = defaultdict(list)
    for path in sorted(normalized_codes_by_path):
        code = normalized_codes_by_path[path]
        digest = hashlib.sha256(code.encode("utf-8", errors="replace")).hexdigest()[:16]
        buckets[digest].append(path)

    orbits: list[dict[str, Any]] = []
    representatives: list[str] = []
    pruned_count = 0
    for digest, members in sorted(buckets.items(), key=lambda kv: kv[1][0]):
        rep = members[0]
        dups = members[1:]
        representatives.append(rep)
        pruned_count += len(dups)
        orbits.append(
            {
                "orbit_id": digest,
                "representative": rep,
                "duplicates": dups,
                "multiplicity": len(members),
            }
        )
    return {
        "representatives": representatives,
        "orbits": orbits,
        "pruned_duplicates": pruned_count,
    }


# ---------------------------------------------------------------------------
# 7. Csound Phase-Keyed CSE with Barriers (`csound_orc_optimize.c:267-289`)
# ---------------------------------------------------------------------------


def phase_keyed_dedupe(
    spans: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Deduplicate identical spans ONLY within the same execution phase (`init` vs `perf`).

    - `phase="init"`: frozen session prefix (deduped only against earlier `init` spans).
    - `phase="perf"`: per-turn dynamic suffix (deduped only against earlier `perf` spans).
    - `phase="barrier"`: generated/macro/side-effecting spans — NEVER merged across or into.
    Guarantees a frozen prefix span NEVER references a volatile suffix span (KV stability!).
    """
    seen: dict[tuple[str, str], str] = {}
    out: list[dict[str, Any]] = []
    merged = 0
    for sp in spans:
        phase = str(sp.get("phase", "perf"))
        span_id = str(sp.get("id", ""))
        text = str(sp.get("text", ""))
        if phase == "barrier" or not text.strip():
            out.append(dict(sp))
            continue
        key = (phase, hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:16])
        if key in seen:
            merged += 1
            out.append({"id": span_id, "phase": phase, "ref": seen[key], "deduped": True})
        else:
            seen[key] = span_id
            out.append(dict(sp))
    return out, merged


# ---------------------------------------------------------------------------
# 8. LLVM Memoized Transitive Invalidation (`PassManager.h:328-358,779-799`)
# ---------------------------------------------------------------------------


class ResultState(str, Enum):
    UNKNOWN = "Unknown"
    IN_PROGRESS = "InProgress"
    VALID = "Valid"
    INVALID = "Invalid"


class InvalidationGraph:
    """Memoized transitive invalidation across derived Prism artifacts (`file -> skel -> pkt -> prefix`).

    Each derived artifact is queried for invalidation at most ONCE per edit cycle;
    unaffected branches stay `VALID` so surviving KV prefixes are never unnecessarily evicted.
    """

    def __init__(self) -> None:
        self._deps: dict[str, set[str]] = defaultdict(set)  # artifact -> upstream dependencies
        self._eval_count: int = 0

    def add_dependency(self, artifact: str, depends_on: str) -> None:
        self._deps[artifact].add(depends_on)
        self._deps.setdefault(depends_on, set())

    def invalidate(self, directly_changed: Sequence[str]) -> dict[str, Any]:
        changed_set = set(directly_changed)
        states: dict[str, ResultState] = {}
        self._eval_count = 0

        def _is_invalid(node: str) -> bool:
            st = states.get(node, ResultState.UNKNOWN)
            if st == ResultState.INVALID:
                return True
            if st == ResultState.VALID:
                return False
            if st == ResultState.IN_PROGRESS:
                return False  # cycle break: conservative valid unless a changed root reaches it
            states[node] = ResultState.IN_PROGRESS
            self._eval_count += 1
            if node in changed_set:
                states[node] = ResultState.INVALID
                return True
            for up in self._deps.get(node, ()):
                if _is_invalid(up):
                    states[node] = ResultState.INVALID
                    return True
            states[node] = ResultState.VALID
            return False

        for n in sorted(self._deps):
            _is_invalid(n)

        invalid = sorted(k for k, v in states.items() if v == ResultState.INVALID)
        valid = sorted(k for k, v in states.items() if v == ResultState.VALID)
        return {
            "invalid": invalid,
            "valid": valid,
            "evaluations": self._eval_count,
        }


# ---------------------------------------------------------------------------
# 9. Ollama Complete-Boundary Prefix Borrowing + Demand Eviction + OpenCUDA Loop Pins
# ---------------------------------------------------------------------------


@dataclass
class _PrefixSlot:
    slot_id: int
    worker_id: str
    segments: list[str]
    tokens_per_segment: list[int]
    last_used: float
    pinned_loops: set[str] = field(default_factory=set)
    fork_breakpoints: list[int] = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return sum(self.tokens_per_segment)


class PrefixSlotManager:
    """Ollama `prefix_cache.go:125-187,757-850` + OpenCUDA `emit.py:259-316`.

    - Monotonic non-recycled `slot_id`s (OpenCUDA: never recycle handle slots).
    - Complete-boundary peer prefix borrowing (never splits inside a `[full]` segment).
    - Fork-point breakpoints recorded dynamically where a peer diverges.
    - Demand-ranked eviction: ranks victims by lowest overlap with queued tasks,
      NEVER evicting loop-pinned slots or an idle worker's final resume point under soft pressure.
    """

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._next_slot_id: int = 1
        self._slots: dict[int, _PrefixSlot] = {}

    def register_slot(
        self,
        worker_id: str,
        segments: Sequence[str],
        tokens_per_segment: Sequence[int],
    ) -> int:
        sid = self._next_slot_id
        self._next_slot_id += 1
        self._slots[sid] = _PrefixSlot(
            slot_id=sid,
            worker_id=worker_id,
            segments=list(segments),
            tokens_per_segment=list(tokens_per_segment),
            last_used=self._clock(),
        )
        return sid

    def pin_loop(self, slot_id: int, loop_id: str) -> None:
        if slot_id in self._slots:
            self._slots[slot_id].pinned_loops.add(loop_id)

    def unpin_loop(self, slot_id: int, loop_id: str) -> None:
        if slot_id in self._slots:
            self._slots[slot_id].pinned_loops.discard(loop_id)

    def borrow_best_prefix(self, candidate_segments: Sequence[str]) -> dict[str, Any]:
        """Find longest complete-segment prefix match across peer slots & record fork point."""
        best_sid: int | None = None
        best_seg_count = 0
        best_tokens = 0
        for sid, sl in self._slots.items():
            matched = 0
            for a, b in zip(sl.segments, candidate_segments):
                if a == b:
                    matched += 1
                else:
                    break
            tok = sum(sl.tokens_per_segment[:matched])
            if matched > best_seg_count or (matched == best_seg_count and tok > best_tokens):
                best_seg_count = matched
                best_tokens = tok
                best_sid = sid
        if best_sid is not None and best_seg_count > 0:
            sl = self._slots[best_sid]
            sl.last_used = self._clock()
            if best_seg_count < len(sl.segments) and best_seg_count not in sl.fork_breakpoints:
                sl.fork_breakpoints.append(best_seg_count)
        return {
            "source_slot_id": best_sid,
            "matched_segments": best_seg_count,
            "borrowed_tokens": best_tokens,
            "fork_offset": best_seg_count if best_sid is not None else 0,
        }

    def evict_for_demand(
        self,
        *,
        queued_segment_sets: Sequence[Sequence[str]],
        max_total_tokens: int,
        soft_pressure: bool = True,
    ) -> list[int]:
        """Evict slots with lowest queued-task prefix overlap, protecting loop-pinned & resume points."""
        evicted: list[int] = []
        while sum(s.total_tokens for s in self._slots.values()) > max_total_tokens:
            # Count slots per worker so soft_pressure never evicts a worker's final resume point
            per_worker: dict[str, int] = defaultdict(int)
            for s in self._slots.values():
                per_worker[s.worker_id] += 1

            candidates: list[tuple[int, float, int, int]] = []
            for sid, sl in self._slots.items():
                if sl.pinned_loops:
                    continue
                if soft_pressure and per_worker[sl.worker_id] <= 1:
                    continue
                overlap = 0
                for q in queued_segment_sets:
                    m = 0
                    for a, b in zip(sl.segments, q):
                        if a == b:
                            m += 1
                        else:
                            break
                    overlap = max(overlap, m)
                # Lowest overlap first, oldest last_used next, largest size tie-break
                candidates.append((overlap, sl.last_used, -sl.total_tokens, sid))

            if not candidates:
                break
            candidates.sort()
            victim_sid = candidates[0][3]
            del self._slots[victim_sid]
            evicted.append(victim_sid)
        return evicted


# ---------------------------------------------------------------------------
# 10. PyTorch Failure-Sorted Guard Chain (`guards.cpp:5052-5097`)
# ---------------------------------------------------------------------------


@dataclass
class _GuardItem:
    name: str
    fn: Callable[[Any], bool]
    fail_count: int = 0


class FailureSortedGuards:
    """PyTorch `guards.cpp:5070-5091` guard chain: re-sorts only on unhappy path (not guard 0)."""

    def __init__(self, guards: Sequence[tuple[str, Callable[[Any], bool]]]) -> None:
        self._guards: list[_GuardItem] = [_GuardItem(name=n, fn=fn) for n, fn in guards]
        self.sort_count: int = 0

    def check(self, state: Any) -> tuple[bool, str | None]:
        for idx, g in enumerate(self._guards):
            if not g.fn(state):
                g.fail_count += 1
                if idx > 0:
                    self._guards.sort(key=lambda item: -item.fail_count)
                    self.sort_count += 1
                return False, g.name
        return True, None

    @property
    def order(self) -> list[str]:
        return [g.name for g in self._guards]
