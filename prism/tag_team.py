"""Zero-dependency DSP-grounded Tag-Team CLI Orchestrator (`tag-team` / `prism-tag-team`).

Coordinates Gemini <-> Claude <-> Codex (GPT-6.3 Astra) Tag-Team sessions over `prism-mcp`
using Reiss & McPherson DSP primitives from `prism.dsp_fx` and `prism.log_filter` with
100% Python stdlib:

  1. **Auto-Wired Claude & Codex + `prism-mcp`**:
     - Claude (`--mcp-config` + `--strict-mcp-config`): generates a hardened, per-worker
       `prism-mcp` JSON config confined strictly to that worker's isolated worktree/root
       (`3,860 B` / `965` est tok schema — zero third-party MCP bloat), passes
       `--output-format json` + `--exclude-dynamic-system-prompt-sections`, and records exact
       live token usage, cache hit %, cost, and `session_id` (for `claude --resume`) into
       `board.jsonl`.
     - Codex / GPT-6.3 Astra (`codex exec --json`): injects per-worker confined `prism-mcp`
       via inline `-c mcp_servers.prism.*` TOML overrides (saving a companion
       `<worker>.codex.mcp.toml` audit file and disabling extraneous `~/.codex/config.toml`
       servers under `strict_mcp`), enforces `--sandbox read-only|workspace-write` (refusing
       `danger-full-access`), and normalizes cumulative OpenAI JSONL telemetry
       (`thread_id`, uncached vs `cached_input_tokens`, cache hit %, estimated cost) into
       `board.jsonl` and `baton.md`.
  2. **Ch. 9 Ambisonics B-Format + 3D VBAP (`solve_vbap_3d`, `ambisonic_bformat_encode`)**:
     Decomposes target files into a shared omnidirectional `W` core (`@repo_ir`) plus
     orthogonal worker shards (`+Z` Contracts/Tests, `+X` Core Domain, `-Z` FFI/Native,
     `Y` Parity/Diffs) with constant-power weights (`sum g^2 = 1.0`).
  3. **Ch. 7 IMD Cross-Talk Isolation (`measure_imd_crosstalk`, Eq. 7.12-7.15)**:
     Detects non-harmonic high-slew mutation pairs landing in one worker shard and splits
     them into sequential DAG stages to prevent cross-file rule bleed.
  4. **Ch. 10 Multi-Agent Delay-Line Theorem (`p. 247`, Fig. 10.3)**:
     Enforces strictly disjoint write ownership across parallel workers (`min(M, N)`
     isolated zero-`.env` git worktrees, hard-refusing volatile `/tmp/`), plus a
     `tag-team relay` baton generator verifying zero overlapping edits across workers.
  5. **Safe by Default**:
     `plan`, `brief`, `status`, `relay`, and `mcp-config` are strictly read-only.
     `run` defaults to dry-run and only spawns subprocesses when `--exec` is explicitly set.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field, replace
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Mapping, Protocol, Sequence

from prism.audit_ledger import summarize_audit_log
from prism.dsp_fx import (
    ambisonic_bformat_encode,
    build_repo_ir,
    measure_imd_crosstalk,
)
from prism.lambdaphone import build_git_cochange, focus_lambdaphones
from prism.log_filter import compress_log
from prism.mcp_server import PrismMCPServer
from prism.security_gate import SecurityError, _matches_deny_list
from prism.skeleton import estimate_tokens

__all__ = [
    "CL_MEM_READ_ONLY",
    "CL_MEM_WRITE_ONLY",
    "CL_MEM_HOST_NO_ACCESS",
    "WorkerKernelContract",
    "WorktreeTransactionScope",
    "validate_resource_hazards",
    "read_new_board_events",
    "TagTeamWorkerPlan",
    "TagTeamPlan",
    "SwarmWorkerPlan",
    "SwarmPlan",
    "DEFAULT_CODEX_MODEL",
    "resolve_codex_model",
    "build_prism_mcp_config",
    "build_prism_codex_mcp_toml",
    "build_claude_argv",
    "build_codex_argv",
    "parse_claude_json_output",
    "parse_codex_jsonl_output",
    "validate_worktree_base",
    "discover_target_paths",
    "plan_tag_team",
    "plan_swarm",
    "render_worker_brief",
    "run_tag_team",
    "run_swarm",
    "build_relay_baton",
    "inspect_tag_team_status",
    "main",
    "GovernorClock",
    "SystemGovernorClock",
    "GovernorDecision",
    "RateGovernor",
    "FenceTracker",
    "should_cache_verdict",
    "LineageSplitBudget",
    "front_load_shard_weights",
    "binpack_clusters",
    "should_run_inline",
    "Fixup",
    "KillerCaseRegistry",
]

# OpenCL-inspired explicit memory-tier access flags (PoCL `clCreateBuffer.c:71-100`)
CL_MEM_READ_ONLY = "CL_MEM_READ_ONLY"
CL_MEM_WRITE_ONLY = "CL_MEM_WRITE_ONLY"
CL_MEM_HOST_NO_ACCESS = "CL_MEM_HOST_NO_ACCESS"


@dataclass(frozen=True)
class WorkerKernelContract:
    """Stateless OpenCL-style kernel argument & memory-tier binding for a worker."""

    worker_id: str
    stage: int
    read_only_paths: tuple[str, ...] = ()      # CL_MEM_READ_ONLY (__constant / parallel-safe)
    write_only_paths: tuple[str, ...] = ()     # CL_MEM_WRITE_ONLY (exclusive write slice)
    host_no_access_globs: tuple[str, ...] = ("*.raw.log", "test_*.log")  # stays worker-local


def validate_resource_hazards(
    contracts: Sequence[WorkerKernelContract],
) -> dict[str, Any]:
    """Godot `RenderingDeviceGraph::ResourceTracker`-style read/write hazard check.

    - Multiple `CL_MEM_READ_ONLY` slices on the same stage are parallel-safe (0 barriers).
    - Overlapping `CL_MEM_WRITE_ONLY` on the same stage is a write-write (WAW) hazard.
    - A `CL_MEM_WRITE_ONLY` overlapping a peer's `CL_MEM_READ_ONLY` on the same stage
      is a read/write (RAW/WAR) hazard requiring a stage transition barrier.
    """
    by_stage: dict[int, list[WorkerKernelContract]] = {}
    for c in contracts:
        by_stage.setdefault(c.stage, []).append(c)

    waw_hazards: list[dict[str, Any]] = []
    raw_war_hazards: list[dict[str, Any]] = []
    for stage, group in sorted(by_stage.items()):
        writers: dict[str, list[str]] = {}
        readers: dict[str, list[str]] = {}
        for c in group:
            for p in c.write_only_paths:
                norm = p.replace("\\", "/").lstrip("./")
                writers.setdefault(norm, []).append(c.worker_id)
            for p in c.read_only_paths:
                norm = p.replace("\\", "/").lstrip("./")
                readers.setdefault(norm, []).append(c.worker_id)
        for p, ws in sorted(writers.items()):
            if len(ws) >= 2:
                waw_hazards.append({"stage": stage, "path": p, "workers": sorted(ws), "kind": "WAW"})
            peer_readers = [r for r in readers.get(p, ()) if any(w != r for w in ws)]
            if peer_readers:
                raw_war_hazards.append(
                    {"stage": stage, "path": p, "writers": sorted(ws), "readers": sorted(peer_readers), "kind": "RAW_WAR"}
                )

    return {
        "ok": not waw_hazards and not raw_war_hazards,
        "waw_hazards": waw_hazards,
        "raw_war_hazards": raw_war_hazards,
        "barriers_required": len(waw_hazards) + len(raw_war_hazards),
    }


class WorktreeTransactionScope:
    """Audacity `TransactionScope.h`-style RAII rollback-by-default worktree guard.

    Records ``base_sha`` on enter. Unless ``commit()`` is explicitly called before
    exit, automatically restores the worktree to ``base_sha`` (`git reset --hard`
    + `git clean -fd`) on failure/timeout so half-edited trees never leak.
    """

    def __init__(self, worktree_path: str | Path, *, base_sha: str = "", enabled: bool = True) -> None:
        self.worktree_path = Path(worktree_path)
        self.base_sha = base_sha
        self.enabled = enabled
        self.committed = False
        self.rolled_back = False

    def __enter__(self) -> "WorktreeTransactionScope":
        if self.enabled and not self.base_sha and self.worktree_path.is_dir():
            p = subprocess.run(
                ["git", "-C", str(self.worktree_path), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if p.returncode == 0:
                self.base_sha = p.stdout.strip()
        return self

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> bool:
        if not self.enabled or not self.worktree_path.is_dir():
            return False
        target = self.base_sha or "HEAD"
        r1 = subprocess.run(
            ["git", "-C", str(self.worktree_path), "reset", "--hard", target],
            capture_output=True,
            text=True,
            timeout=15,
        )
        r2 = subprocess.run(
            ["git", "-C", str(self.worktree_path), "clean", "-fd"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.rolled_back = r1.returncode == 0 and r2.returncode == 0
        return self.rolled_back

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.enabled and not self.committed:
            self.rollback()


def read_new_board_events(
    state_dir: str | Path,
    *,
    since_seq: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Audacity `DynamicRangeProcessorHistory::GetViewOnNewPackets` cursor reader.

    Returns ``(new_events, next_seq)`` reading only board lines after ``since_seq``
    so the coordinator never re-ingests old board entries.
    """
    board_path = Path(state_dir) / "board.jsonl"
    if not board_path.is_file():
        return [], since_seq
    lines = [ln for ln in board_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    start = max(0, int(since_seq))
    new_evs: list[dict[str, Any]] = []
    for idx in range(start, len(lines)):
        rec = json.loads(lines[idx])
        rec["_seq"] = idx + 1
        new_evs.append(rec)
    return new_evs, len(lines)

# ---------------------------------------------------------------------------
# v3: RateGovernor, fences, sharding helpers, Fixup & killer cases (pure stdlib)
# ---------------------------------------------------------------------------


class GovernorClock(Protocol):
    """Injected time source: the governor never touches `time` directly."""

    def now(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemGovernorClock:
    """Real-time `GovernorClock` for production use (tests inject a synthetic clock)."""

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


@dataclass(frozen=True)
class GovernorDecision:
    """Outcome of `RateGovernor.acquire`; pass `probe` (and `probe_token`) back into `record(...)`."""

    allowed: bool
    reason: str
    wait_s: float = 0.0
    probe: bool = False
    bucket: str = ""
    probe_token: int = 0


@dataclass
class _GovernorGate:
    state: str = "closed"  # closed | open | half_open
    open_until: float = 0.0
    consecutive_opens: int = 0
    probe_in_flight: bool = False
    probe_started: float = 0.0
    probe_token: int = 0
    remaining: int | None = None
    reset_at: float = 0.0


_GATE_SEVERITY = {"closed": 0, "half_open": 1, "open": 2}
_PERMANENT_FAILURE_STATUSES = frozenset({400, 401, 403})


class RateGovernor:
    """Clock-injected rate-limit governor: shared buckets, single half-open probe, forbidden cache.

    * Routes `(provider, model)` start on a provisional bucket; `learn_bucket` (or
      `record(..., bucket_hash=...)`) merges them onto the learned upstream bucket so every
      route sharing one upstream quota shares one limit state.
    * A `429` opens the bucket gate (or the global gate with `global_scope=True`). Once the
      pause expires the gate is half-open and exactly ONE probe request is let through; its
      outcome closes or re-opens the gate. A probe whose outcome is never recorded is
      re-issued after `probe_timeout_s`.
    * `essential=False` traffic is shed first: it never passes an open gate, may only take
      the probe slot `nonessential_probe_delay_s` after the pause expired, and is refused
      while a bucket's known `remaining` quota is at or below `essential_reserve`.
    * `400`/`401`/`403` are remembered per `subject_key` for `forbidden_ttl_s`.
    """

    def __init__(
        self,
        clock: GovernorClock | None = None,
        *,
        forbidden_ttl_s: float = 900.0,
        base_pause_s: float = 5.0,
        max_pause_s: float = 300.0,
        probe_timeout_s: float = 60.0,
        probe_poll_s: float = 1.0,
        nonessential_probe_delay_s: float = 5.0,
        essential_reserve: int = 0,
    ) -> None:
        self.clock: GovernorClock = clock if clock is not None else SystemGovernorClock()
        self.forbidden_ttl_s = float(forbidden_ttl_s)
        self.base_pause_s = float(base_pause_s)
        self.max_pause_s = float(max_pause_s)
        self.probe_timeout_s = float(probe_timeout_s)
        self.probe_poll_s = float(probe_poll_s)
        self.nonessential_probe_delay_s = float(nonessential_probe_delay_s)
        self.essential_reserve = int(essential_reserve)
        self._lock = threading.Lock()
        self._routes: dict[tuple[str, str], str] = {}
        self._gates: dict[str, _GovernorGate] = {}
        self._global = _GovernorGate()
        self._forbidden: dict[str, tuple[float, int]] = {}

    # -- bucket mapping -----------------------------------------------------
    @staticmethod
    def _provisional_key(provider: str, model: str) -> str:
        return f"provisional:{provider}:{model}"

    def _bucket_key_locked(self, provider: str, model: str) -> str:
        route = (str(provider), str(model))
        key = self._routes.get(route)
        if key is None:
            key = self._provisional_key(*route)
            self._routes[route] = key
        self._gates.setdefault(key, _GovernorGate())
        return key

    def bucket_key(self, provider: str, model: str) -> str:
        with self._lock:
            return self._bucket_key_locked(provider, model)

    def _learn_locked(self, provider: str, model: str, bucket_hash: str) -> str:
        old_key = self._bucket_key_locked(provider, model)
        new_key = f"bucket:{bucket_hash}"
        if old_key == new_key:
            return new_key
        old = self._gates[old_key]
        new = self._gates.get(new_key)
        if new is None:
            new = self._gates[new_key] = _GovernorGate()
            fresh = True
        else:
            fresh = False
        # Merge most-restrictive state so a learned mapping can never loosen a limit.
        if fresh or _GATE_SEVERITY[old.state] > _GATE_SEVERITY[new.state]:
            new.state = old.state
            new.probe_in_flight = old.probe_in_flight
            new.probe_started = old.probe_started
        new.open_until = max(new.open_until, old.open_until)
        new.consecutive_opens = max(new.consecutive_opens, old.consecutive_opens)
        if old.remaining is not None:
            new.remaining = old.remaining if new.remaining is None else min(new.remaining, old.remaining)
            new.reset_at = max(new.reset_at, old.reset_at)
        self._routes[(str(provider), str(model))] = new_key
        if old_key not in self._routes.values():
            del self._gates[old_key]
        return new_key

    def learn_bucket(self, provider: str, model: str, bucket_hash: str) -> str:
        """Map a provisional route onto its learned upstream bucket; returns the bucket key."""
        with self._lock:
            return self._learn_locked(provider, model, str(bucket_hash))

    # -- gate mechanics -----------------------------------------------------
    def _check_gate_locked(self, gate: _GovernorGate, now: float, essential: bool) -> tuple[bool, bool, float, str]:
        """Return `(allowed, takes_probe, wait_s, reason)` for one gate."""
        if gate.state == "closed":
            return True, False, 0.0, "ok"
        if gate.state == "open":
            if now < gate.open_until:
                return False, False, gate.open_until - now, "open"
            gate.state = "half_open"
            gate.probe_in_flight = False
        # half_open
        if gate.probe_in_flight and now - gate.probe_started >= self.probe_timeout_s:
            gate.probe_in_flight = False  # lost probe: allow a replacement
        if gate.probe_in_flight:
            return False, False, self.probe_poll_s, "probe_in_flight"
        if not essential:
            ready_at = gate.open_until + self.nonessential_probe_delay_s
            if now < ready_at:
                return False, False, ready_at - now, "non_essential_shed"
        return True, True, 0.0, "probe"

    def _open_gate_locked(self, gate: _GovernorGate, now: float, retry_after_s: float | None) -> None:
        gate.consecutive_opens += 1
        if retry_after_s is not None and retry_after_s > 0:
            pause = float(retry_after_s)
        else:
            pause = min(self.max_pause_s, self.base_pause_s * (2 ** (gate.consecutive_opens - 1)))
        gate.state = "open"
        gate.open_until = max(gate.open_until, now + pause)
        gate.probe_in_flight = False

    @staticmethod
    def _close_gate_locked(gate: _GovernorGate) -> None:
        gate.state = "closed"
        gate.consecutive_opens = 0
        gate.probe_in_flight = False

    # -- public API ---------------------------------------------------------
    def acquire(self, provider: str, model: str, *, subject_key: str = "", essential: bool = True) -> GovernorDecision:
        """Non-blocking admission check. Never sleeps and never performs IO."""
        with self._lock:
            now = self.clock.now()
            key = self._bucket_key_locked(provider, model)
            if subject_key:
                hit = self._forbidden.get(subject_key)
                if hit is not None:
                    if now < hit[0]:
                        return GovernorDecision(False, f"forbidden_{hit[1]}", hit[0] - now, False, key)
                    del self._forbidden[subject_key]
            gate = self._gates[key]
            g_ok, g_probe, g_wait, g_reason = self._check_gate_locked(self._global, now, essential)
            if not g_ok:
                return GovernorDecision(False, f"global_{g_reason}", g_wait, False, key)
            b_ok, b_probe, b_wait, b_reason = self._check_gate_locked(gate, now, essential)
            if not b_ok:
                return GovernorDecision(False, b_reason, b_wait, False, key)
            if not essential and not (g_probe or b_probe) and gate.remaining is not None:
                if now >= gate.reset_at:
                    gate.remaining = None
                elif gate.remaining <= self.essential_reserve:
                    return GovernorDecision(False, "non_essential_shed", gate.reset_at - now, False, key)
            probe_tok = 0
            for g, takes in ((self._global, g_probe), (gate, b_probe)):
                if takes:
                    g.probe_in_flight = True
                    g.probe_started = now
                    g.probe_token += 1
                    probe_tok = max(probe_tok, g.probe_token)
            probe = g_probe or b_probe
            return GovernorDecision(True, "probe" if probe else "ok", 0.0, probe, key, probe_tok)

    def acquire_blocking(
        self,
        provider: str,
        model: str,
        *,
        subject_key: str = "",
        essential: bool = True,
        max_wait_s: float = 600.0,
    ) -> GovernorDecision:
        """Wait on the injected clock until admitted, forbidden, or `max_wait_s` is exhausted."""
        deadline = self.clock.now() + max_wait_s
        while True:
            dec = self.acquire(provider, model, subject_key=subject_key, essential=essential)
            if dec.allowed or dec.reason.startswith("forbidden"):
                return dec
            left = deadline - self.clock.now()
            if left <= 0:
                return dec
            self.clock.sleep(max(0.001, min(dec.wait_s, left)))

    def record(
        self,
        provider: str,
        model: str,
        status: int,
        *,
        subject_key: str = "",
        retry_after_s: float | None = None,
        bucket_hash: str | None = None,
        probe: bool = False,
        probe_token: int | None = None,
        global_scope: bool = False,
        remaining: int | None = None,
        reset_after_s: float | None = None,
    ) -> str:
        """Record a response; returns the resulting bucket state (`closed`/`open`/`half_open`)."""
        status = int(status)
        with self._lock:
            now = self.clock.now()
            key = self._learn_locked(provider, model, str(bucket_hash)) if bucket_hash else self._bucket_key_locked(provider, model)
            gate = self._gates[key]
            if remaining is not None:
                gate.remaining = int(remaining)
                gate.reset_at = now + float(reset_after_s) if reset_after_s is not None else float("inf")
            if status in _PERMANENT_FAILURE_STATUSES and subject_key:
                self._forbidden[subject_key] = (now + self.forbidden_ttl_s, status)
            if status == 429:
                target_g = self._global if global_scope else gate
                if not (probe and probe_token is not None and probe_token != target_g.probe_token):
                    self._open_gate_locked(target_g, now, retry_after_s)
                if probe:
                    other = gate if global_scope else self._global
                    if other.state == "half_open" and (probe_token is None or probe_token == other.probe_token):
                        other.probe_in_flight = False
            elif probe:
                for g in (self._global, gate):
                    if g.state == "half_open" and g.probe_in_flight:
                        if probe_token is not None and probe_token != g.probe_token:
                            continue  # stale probe superseded by a replacement probe
                        if status >= 500:
                            self._open_gate_locked(g, now, None)  # inconclusive: stay protected
                        else:
                            self._close_gate_locked(g)
            return gate.state

    def state(self, provider: str, model: str) -> str:
        """Current bucket state (lazily promotes an expired `open` to `half_open`)."""
        with self._lock:
            gate = self._gates[self._bucket_key_locked(provider, model)]
            if gate.state == "open" and self.clock.now() >= gate.open_until:
                return "half_open"
            return gate.state

    def global_state(self) -> str:
        with self._lock:
            if self._global.state == "open" and self.clock.now() >= self._global.open_until:
                return "half_open"
            return self._global.state

    def is_forbidden(self, subject_key: str) -> bool:
        with self._lock:
            hit = self._forbidden.get(subject_key)
            return hit is not None and self.clock.now() < hit[0]


class FenceTracker:
    """Capture-then-compare write fence: a writer captures `seq`, works, then must still match."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self.refusals_by_writer: dict[str, int] = {}
        self.exceptions_by_writer: dict[str, int] = {}
        self.accepts_by_writer: dict[str, int] = {}

    @property
    def seq(self) -> int:
        return self._seq

    def capture(self) -> int:
        with self._lock:
            return self._seq

    def bump(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def try_accept(self, captured_seq: int, *, writer_id: str) -> bool:
        """True when the write is still current; a stale write is refused and tallied."""
        with self._lock:
            if captured_seq != self._seq:
                self.refusals_by_writer[writer_id] = self.refusals_by_writer.get(writer_id, 0) + 1
                return False
            self.accepts_by_writer[writer_id] = self.accepts_by_writer.get(writer_id, 0) + 1
            return True

    def record_exception(self, writer_id: str) -> int:
        """Tally a writer crash separately from fence refusals."""
        with self._lock:
            n = self.exceptions_by_writer.get(writer_id, 0) + 1
            self.exceptions_by_writer[writer_id] = n
            return n


def should_cache_verdict(
    *,
    truncated: bool = False,
    budget_hit: bool = False,
    sharded_partial: bool = False,
    findings_count: int = 0,
) -> bool:
    """ClamAV `dont_cache_flag`: never cache a clean verdict from an incomplete scan."""
    incomplete = bool(truncated or budget_hit or sharded_partial)
    return not (int(findings_count) == 0 and incomplete)


@dataclass
class LineageSplitBudget:
    """Cumulative fan-out cap shared by a whole spawn lineage (parent + all descendants)."""

    max_splits: int = 8
    used: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    @property
    def remaining(self) -> int:
        return max(0, self.max_splits - self.used)

    def try_spawn(self, count: int = 1) -> bool:
        """Reserve `count` splits atomically; all-or-nothing."""
        if count < 0:
            raise ValueError("count must be >= 0")
        with self._lock:
            if self.used + count > self.max_splits:
                return False
            self.used += count
            return True


def front_load_shard_weights(total_items: int, n_shards: int) -> list[int]:
    """GROMACS-style front-loaded shard sizes: first ~3/2 of the mean, tail ~1/2, exact sum.

    Sizes fall linearly, are non-increasing, and always sum to `total_items`.
    """
    if n_shards <= 0:
        raise ValueError("n_shards must be >= 1")
    if total_items < 0:
        raise ValueError("total_items must be >= 0")
    if n_shards == 1:
        return [total_items]
    # weight_i = 3/2 - i/(n-1); exact integer arithmetic over denominator 2n(n-1).
    denom = 2 * n_shards * (n_shards - 1)
    sizes: list[int] = []
    fracs: list[tuple[int, int]] = []
    for i in range(n_shards):
        q, r = divmod(total_items * (3 * (n_shards - 1) - 2 * i), denom)
        sizes.append(q)
        fracs.append((-r, i))
    for _, i in sorted(fracs)[: total_items - sum(sizes)]:
        sizes[i] += 1
    return sizes


def binpack_clusters(clusters: Sequence[tuple[str, int]], max_bin_tokens: int) -> list[list[str]]:
    """Spinach-style first-fit-decreasing packing of `(cluster_id, tokens)` into budget bins.

    Deterministic (ties broken by id). A cluster larger than the budget gets its own bin.
    """
    if max_bin_tokens <= 0:
        raise ValueError("max_bin_tokens must be >= 1")
    bins: list[list[str]] = []
    loads: list[int] = []
    for name, tokens in sorted(clusters, key=lambda c: (-int(c[1]), str(c[0]))):
        tokens = max(0, int(tokens))
        for i, load in enumerate(loads):
            if load + tokens <= max_bin_tokens:
                bins[i].append(name)
                loads[i] = load + tokens
                break
        else:
            bins.append([name])
            loads.append(tokens)
    return bins


def should_run_inline(event_count: int, raw_tokens: int, *, min_events: int = 100, min_tokens: int = 1500) -> bool:
    """OSM `<100` floor: work under either minimum is not worth a worker spawn; run it inline."""
    return event_count < min_events or raw_tokens < min_tokens


@dataclass(frozen=True)
class Fixup:
    """`strop`-style structured skip-ahead: at `offset`, skip `advance` units and resume."""

    offset: int
    advance: int
    reason: str
    symbol_id: str = ""

    def __post_init__(self) -> None:
        if self.offset < 0:
            raise ValueError("Fixup.offset must be >= 0")
        if self.advance < 1:
            raise ValueError("Fixup.advance must be >= 1 (a fixup must make progress)")

    @property
    def resume_offset(self) -> int:
        return self.offset + self.advance


class KillerCaseRegistry:
    """Remembers failing cases per task so they run first, before expensive full gates."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tick = 0
        self._cases: dict[str, dict[str, dict[str, Any]]] = {}

    def record_failure(self, case_id: str, payload: Any = None, *, task_id: str = "") -> int:
        """Store/refresh a killer case; returns its cumulative failure count."""
        with self._lock:
            self._tick += 1
            rec = self._cases.setdefault(task_id, {}).setdefault(case_id, {"case_id": case_id, "failures": 0})
            rec["failures"] += 1
            rec["payload"] = payload
            rec["last_seen"] = self._tick
            return rec["failures"]

    def forget(self, case_id: str, *, task_id: str = "") -> bool:
        with self._lock:
            return self._cases.get(task_id, {}).pop(case_id, None) is not None

    def ordered_cases(self, *, task_id: str = "") -> list[dict[str, Any]]:
        """Killer cases for `task_id`: most failures first, then most recently seen."""
        with self._lock:
            recs = [dict(r) for r in self._cases.get(task_id, {}).values()]
        recs.sort(key=lambda r: (-r["failures"], -r["last_seen"], r["case_id"]))
        return [{"case_id": r["case_id"], "payload": r["payload"], "failures": r["failures"]} for r in recs]

    def prioritize(self, case_ids: Sequence[str], *, task_id: str = "") -> list[str]:
        """Full run order: every remembered killer case first, then the rest in given order."""
        killers = [r["case_id"] for r in self.ordered_cases(task_id=task_id)]
        seen = set(killers)
        return killers + [c for c in case_ids if c not in seen and not seen.add(c)]


_PRISM_PACKAGE_ROOT = str(Path(__file__).resolve().parents[1])

_CODE_EXTS: frozenset[str] = frozenset(
    {
        ".py", ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx",
        ".ts", ".tsx", ".js", ".jsx", ".mjs", ".rs", ".sql", ".md", ".sh",
        ".s", ".asm", ".ld", ".lds", ".mk", ".kconfig", ".config",
        ".dts", ".dtsi", ".dtso", ".nix", ".bb", ".bbclass", ".spec",
        ".ebuild", ".patch", ".diff", ".go", ".swift", ".scm", ".yaml", ".yml", ".toml", ".json",
    }
)
_EXACT_TARGET_NAMES: frozenset[str] = frozenset(
    {
        "Makefile", "GNUmakefile", "makefile", "Kbuild",
        "Kconfig", "Config.in", "defconfig", ".config",
        "PKGBUILD", "APKBUILD", "Dockerfile", "Containerfile",
    }
)


def _is_eligible_target_name(filename: str) -> bool:
    low = filename.lower()
    if filename in _EXACT_TARGET_NAMES or low in (".config", "defconfig"):
        return True
    if filename.startswith("Kconfig.") or low.endswith(("_defconfig", "-defconfig")) or low.startswith("config-"):
        return True
    return Path(filename).suffix.lower() in _CODE_EXTS
_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", "__pycache__", ".pytest_cache", ".mypy_cache",
        ".ruff_cache", "node_modules", ".venv", "venv", "dist", "build",
        ".prism_swarm", ".prism_tag_team", ".prism_hub", ".claude",
    }
)

_TAG_TEAM_SYSTEM_PROMPT = (
    "TAG-TEAM PRISM PROTOCOL: prism-mcp is attached strictly to your workspace root. "
    "Use mcp__prism__prism_hydrate (exact event_ids/line ranges), mcp__prism__prism_packet "
    "(skeleton|granular|mid_side|vocoder|ambisonic), and mcp__prism__prism_log before raw full-file reads. "
    "Stay strictly inside OWNED FILES; respect max_rounds=2; end with one compact handoff: "
    "branch, head_sha, diff_stat, oracle_cmd+exit, unchecked, verdict(HOLDS|FAULT)."
)

_CODEX_TAG_TEAM_INSTRUCTIONS = (
    "TAG-TEAM PRISM PROTOCOL: the `prism` MCP server is attached strictly to your workspace root. "
    "Use `prism_hydrate` (exact event_ids/line ranges), `prism_packet` "
    "(skeleton|granular|mid_side|vocoder|ambisonic), and `prism_log` before raw full-file reads. "
    "Stay strictly inside OWNED FILES; respect max_rounds=2; end with one compact handoff: "
    "branch, head_sha, diff_stat, oracle_cmd+exit, unchecked, verdict(HOLDS|FAULT)."
)

DEFAULT_CODEX_MODEL = "gpt-6.3-astra"

_CODEX_MODEL_ALIASES: dict[str, str] = {
    "astra": "gpt-6.3-astra",
    "gpt-6.3-astra": "gpt-6.3-astra",
    "sol": "gpt-6.2-sol",
    "gpt-6.2-sol": "gpt-6.2-sol",
}

# List API rates (USD per 1M tokens): (uncached_input, cached_input, output).
# Used only when Codex CLI JSONL omits an explicit cost figure; unknown models stay 0.0.
_CODEX_MODEL_PRICING_PER_1M: dict[str, tuple[float, float, float]] = {
    "gpt-6.3-astra": (8.0, 0.40, 40.0),
    "gpt-6.2-sol": (8.0, 0.40, 40.0),
}

_ALLOWED_CODEX_SANDBOX_MODES: frozenset[str] = frozenset({"read-only", "workspace-write"})
_TOML_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_CODEX_MCP_TABLE_RE = re.compile(r"^\s*\[mcp_servers\.([A-Za-z0-9_-]+)\]\s*$")
_WORKER_FAULT_RE = re.compile(r"(?im)^\s*(?:[-*]\s*)?verdict\s*[:=]\s*\*{0,2}FAULT\b")


def _norm_rel_path(path: str) -> str:
    """Normalize a repo-relative path without stripping leading dots from dotfiles (e.g. `.config/x`)."""
    s = str(path).replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s

_ROLE_SPECS: tuple[tuple[str, str, float, float], ...] = (
    ("core-domain", "+X(front-focus)+0Z(domain)", 0.0, 0.0),
    ("contracts-tests", "+X(front-focus)++Z(contracts/tests)", 0.0, 45.0),
    ("ffi-native", "+X(front-focus)+-Z(ffi/native)", 0.0, -45.0),
    ("parity-siblings", "Y(lateral-diff)+0Z(domain)", 60.0, 0.0),
)


@dataclass
class TagTeamWorkerPlan:
    worker_id: str
    role: str
    axis: str
    stage: int
    depends_on: list[str]
    owned_paths: list[str]
    steer_azimuth_deg: float
    steer_elevation_deg: float
    vbap_power_pct: float
    raw_tokens: int
    brief_tokens: int
    compression_ratio: float
    savings_pct: float
    imd_risk: float
    imd_severity: str
    max_rounds: int = 2
    brief_text: str = ""


@dataclass
class TagTeamPlan:
    run_id: str
    root: str
    task: str
    total_files: int
    workers_requested: int
    delay_lines_required: int
    budget_per_worker: int
    raw_tokens_total: int
    brief_tokens_total: int
    compression_ratio: float
    savings_pct: float
    imd_splits_applied: int
    repo_ir: dict[str, Any]
    bformat_summary: dict[str, Any]
    workers: list[TagTeamWorkerPlan] = field(default_factory=list)
    hinge_contracts: list[dict[str, Any]] = field(default_factory=list)
    evolutionary_ms: dict[str, Any] = field(default_factory=dict)
    lambdaphone_focus: dict[str, Any] = field(default_factory=dict)
    topology: dict[str, Any] = field(default_factory=dict)
    thermo: dict[str, Any] = field(default_factory=dict)
    isomers: dict[str, Any] = field(default_factory=dict)
    kinetics: dict[str, Any] = field(default_factory=dict)
    stoich: dict[str, Any] = field(default_factory=dict)
    psycho: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, *, include_briefs: bool = False) -> dict[str, Any]:
        workers_out = []
        for w in self.workers:
            d = asdict(w)
            if not include_briefs:
                d.pop("brief_text", None)
            workers_out.append(d)
        out = {
            "run_id": self.run_id,
            "root": self.root,
            "task": self.task,
            "total_files": self.total_files,
            "workers_requested": self.workers_requested,
            "delay_lines_required": self.delay_lines_required,
            "budget_per_worker": self.budget_per_worker,
            "raw_tokens_total": self.raw_tokens_total,
            "brief_tokens_total": self.brief_tokens_total,
            "compression_ratio": self.compression_ratio,
            "savings_pct": self.savings_pct,
            "imd_splits_applied": self.imd_splits_applied,
            "repo_ir": self.repo_ir,
            "bformat_summary": self.bformat_summary,
            "hinge_contracts": self.hinge_contracts,
            "evolutionary_ms": self.evolutionary_ms,
            "topology": self.topology,
            "thermo": self.thermo,
            "isomers": self.isomers,
            "kinetics": self.kinetics,
            "stoich": self.stoich,
            "psycho": self.psycho,
            "workers": workers_out,
        }
        if self.lambdaphone_focus:
            out["lambdaphone_focus"] = self.lambdaphone_focus
        return out


# Backwards-compatible aliases
SwarmWorkerPlan = TagTeamWorkerPlan
SwarmPlan = TagTeamPlan


def build_prism_mcp_config(
    allowed_roots: Sequence[str | Path],
    *,
    python_exe: str | None = None,
    prism_repo_dir: str | Path | None = None,
    audit_log: str | Path | None = None,
    audit_model: str = "",
    audit_agent: str = "",
    audit_session: str = "",
) -> dict[str, Any]:
    """Generate a hardened `--mcp-config` JSON object confining `prism-mcp` strictly to `allowed_roots`."""
    py = python_exe or sys.executable
    pkg_dir = os.path.realpath(str(prism_repo_dir or _PRISM_PACKAGE_ROOT))
    # Python 3.11+ `-P` prevents placing untrusted target repo `cwd` ahead of PYTHONPATH on sys.path.
    args = (["-P"] if sys.version_info >= (3, 11) else []) + ["-m", "prism.mcp_server"]
    base_len = len(args)
    seen: set[str] = set()
    for r in allowed_roots:
        real_r = os.path.realpath(os.path.expanduser(str(r)))
        if real_r not in seen:
            seen.add(real_r)
            args.extend(["--root", real_r])
    if len(args) == base_len:
        raise ValueError("build_prism_mcp_config requires at least one allowed root.")
    env_map: dict[str, str] = {"PYTHONPATH": pkg_dir}
    if audit_log is not None and str(audit_log).strip():
        env_map["PRISM_AUDIT_LOG"] = str(Path(str(audit_log)).expanduser())
    if audit_model:
        env_map["PRISM_AUDIT_MODEL"] = str(audit_model).strip()
    if audit_agent:
        env_map["PRISM_AUDIT_AGENT"] = str(audit_agent).strip()
    if audit_session:
        env_map["PRISM_AUDIT_SESSION"] = str(audit_session).strip()
    return {
        "mcpServers": {
            "prism": {
                "command": py,
                "args": args,
                "env": env_map,
            }
        }
    }


def _toml_str(value: str) -> str:
    """Serialize a Python string as a valid, injection-safe TOML 1.0 basic string."""
    return json.dumps(str(value), ensure_ascii=False)


def _toml_key(key: str) -> str:
    k = str(key)
    return k if _TOML_BARE_KEY_RE.match(k) else _toml_str(k)


def _toml_str_array(items: Sequence[str]) -> str:
    return "[" + ", ".join(_toml_str(x) for x in items) + "]"


def _toml_inline_table(mapping: Mapping[str, str]) -> str:
    pairs = ", ".join(f"{_toml_key(k)} = {_toml_str(v)}" for k, v in mapping.items())
    return "{ " + pairs + " }" if pairs else "{}"


def resolve_codex_model(model: str | None = None) -> str:
    """Resolve friendly Codex model aliases (defaulting to `gpt-6.3-astra`)."""
    cleaned = (model or "").strip()
    if not cleaned:
        return DEFAULT_CODEX_MODEL
    return _CODEX_MODEL_ALIASES.get(cleaned.lower(), cleaned)


def build_prism_codex_mcp_toml(
    allowed_roots: Sequence[str | Path],
    *,
    python_exe: str | None = None,
    prism_repo_dir: str | Path | None = None,
    audit_log: str | Path | None = None,
    audit_model: str = "",
    audit_agent: str = "",
    audit_session: str = "",
) -> str:
    """Generate a hardened `[mcp_servers.prism]` TOML block confined strictly to `allowed_roots`."""
    srv_cfg = build_prism_mcp_config(
        allowed_roots,
        python_exe=python_exe,
        prism_repo_dir=prism_repo_dir,
        audit_log=audit_log,
        audit_model=audit_model,
        audit_agent=audit_agent,
        audit_session=audit_session,
    )["mcpServers"]["prism"]
    lines = [
        "[mcp_servers.prism]",
        f"command = {_toml_str(srv_cfg['command'])}",
        f"args = {_toml_str_array(srv_cfg['args'])}",
        f"env = {_toml_inline_table(srv_cfg['env'])}",
        "enabled = true",
    ]
    return "\n".join(lines) + "\n"


def _discover_codex_other_mcp_servers(config_path: str | Path | None = None) -> tuple[str, ...]:
    """Read non-`prism` `[mcp_servers.<name>]` names from `~/.codex/config.toml` for strict isolation."""
    cfg_path = Path(config_path) if config_path is not None else (Path.home() / ".codex" / "config.toml")
    if not cfg_path.is_file():
        return ()
    try:
        raw_bytes = cfg_path.read_bytes()
    except OSError:
        return ()
    names: list[str] = []
    try:
        import tomllib  # Python 3.11+ stdlib

        parsed = tomllib.loads(raw_bytes.decode("utf-8", errors="replace"))
        mcp_tbl = parsed.get("mcp_servers")
        if isinstance(mcp_tbl, dict):
            for k in sorted(mcp_tbl):
                if isinstance(k, str) and k != "prism" and _TOML_BARE_KEY_RE.match(k):
                    names.append(k)
        return tuple(names)
    except Exception:
        # Python 3.10 fallback or non-strict TOML
        seen: set[str] = set()
        for line in raw_bytes.decode("utf-8", errors="replace").splitlines():
            m = _CODEX_MCP_TABLE_RE.match(line)
            if m:
                name = m.group(1)
                if name != "prism" and name not in seen:
                    seen.add(name)
                    names.append(name)
        return tuple(sorted(names))


_PRISM_MCP_READONLY_TOOLS: str = (
    "mcp__prism__prism_skeleton,"
    "mcp__prism__prism_hydrate,"
    "mcp__prism__prism_session,"
    "mcp__prism__prism_spectrum,"
    "mcp__prism__prism_packet,"
    "mcp__prism__prism_log,"
    "mcp__prism__prism_binary"
)


_ALLOWED_PERMISSION_MODES: frozenset[str] = frozenset({"plan", "acceptEdits", "auto", "dontAsk"})


def build_claude_argv(
    *,
    mcp_config_path: str | Path | None = None,
    strict_mcp: bool = True,
    session_name: str = "",
    model: str | None = None,
    effort: str | None = None,
    permission_mode: str = "plan",
    readonly: bool = False,
    max_budget_usd: float | None = None,
    output_format: str = "json",
    append_system_prompt: str = _TAG_TEAM_SYSTEM_PROMPT,
) -> list[str]:
    """Construct exact `claude -p` argv wired to `prism-mcp` with prompt-cache & telemetry flags."""
    if permission_mode not in _ALLOWED_PERMISSION_MODES:
        raise SecurityError(
            f"Refusing unsupported/unsafe permission_mode {permission_mode!r}; "
            f"allowed: {', '.join(sorted(_ALLOWED_PERMISSION_MODES))}."
        )
    if readonly or permission_mode == "plan":
        allowed = f"{_PRISM_MCP_READONLY_TOOLS},Read,Grep,Glob"
    else:
        allowed = f"{_PRISM_MCP_READONLY_TOOLS},Read,Grep,Glob,Edit,Write,Bash"
    argv: list[str] = [
        "claude",
        "-p",
        "--output-format", output_format,
        "--permission-mode", permission_mode,
        "--permission-prompts", "none",
        "--allowedTools", allowed,
        "--exclude-dynamic-system-prompt-sections",
    ]
    if session_name:
        argv.extend(["--name", session_name])
    if model:
        argv.extend(["--model", model])
    if effort:
        argv.extend(["--effort", effort])
    if max_budget_usd is not None and max_budget_usd > 0:
        argv.extend(["--max-budget-usd", f"{max(0.01, float(max_budget_usd)):.2f}"])
    if mcp_config_path is not None:
        argv.extend(["--mcp-config", str(mcp_config_path)])
        if strict_mcp:
            argv.append("--strict-mcp-config")
    if append_system_prompt:
        argv.extend(["--append-system-prompt", append_system_prompt])
    return argv


def build_codex_argv(
    *,
    allowed_roots: Sequence[str | Path] | None = None,
    python_exe: str | None = None,
    prism_repo_dir: str | Path | None = None,
    model: str | None = DEFAULT_CODEX_MODEL,
    effort: str | None = None,
    permission_mode: str = "plan",
    readonly: bool = False,
    sandbox: str | None = None,
    strict_mcp: bool = True,
    disable_mcp_servers: Sequence[str] = (),
    ephemeral: bool = False,
    output_schema_path: str | Path | None = None,
    skip_git_repo_check: bool = False,
    developer_instructions: str = _CODEX_TAG_TEAM_INSTRUCTIONS,
    audit_log: str | Path | None = None,
    audit_agent: str = "codex",
    audit_session: str = "",
) -> list[str]:
    """Construct hardened `codex exec --json` argv wired to `prism-mcp` for GPT-6.3 Astra."""
    if permission_mode not in _ALLOWED_PERMISSION_MODES:
        raise SecurityError(
            f"Refusing unsupported/unsafe permission_mode {permission_mode!r}; "
            f"allowed: {', '.join(sorted(_ALLOWED_PERMISSION_MODES))}."
        )
    if sandbox is not None:
        if sandbox not in _ALLOWED_CODEX_SANDBOX_MODES:
            raise SecurityError(
                f"Refusing unsupported/unsafe Codex sandbox mode {sandbox!r}; "
                f"allowed: {', '.join(sorted(_ALLOWED_CODEX_SANDBOX_MODES))}."
            )
        eff_sandbox = sandbox
    elif readonly or permission_mode in ("plan", "dontAsk"):
        eff_sandbox = "read-only"
    else:
        eff_sandbox = "workspace-write"

    resolved_model = resolve_codex_model(model)
    argv: list[str] = [
        "codex",
        "exec",
        "--json",
        "--color", "never",
        "--sandbox", eff_sandbox,
        "-c", 'approval_policy="never"',
        "-m", resolved_model,
    ]
    if strict_mcp:
        # Codex CLI 0.177+: ignore $CODEX_HOME/config.toml (strips unrelated user MCPs) while keeping auth.
        argv.append("--ignore-user-config")
    if effort:
        codex_effort = "xhigh" if effort == "max" else str(effort)
        argv.extend(["-c", f"model_reasoning_effort={_toml_str(codex_effort)}"])
    if ephemeral:
        argv.append("--ephemeral")
    if skip_git_repo_check:
        argv.append("--skip-git-repo-check")
    if output_schema_path is not None:
        argv.extend(["--output-schema", str(output_schema_path)])
    if allowed_roots:
        srv_cfg = build_prism_mcp_config(
            allowed_roots,
            python_exe=python_exe,
            prism_repo_dir=prism_repo_dir,
            audit_log=audit_log,
            audit_model=resolved_model,
            audit_agent=audit_agent if audit_log is not None else "",
            audit_session=audit_session if audit_log is not None else "",
        )["mcpServers"]["prism"]
        argv.extend(
            [
                "-c", f"mcp_servers.prism.command={_toml_str(srv_cfg['command'])}",
                "-c", f"mcp_servers.prism.args={_toml_str_array(srv_cfg['args'])}",
                "-c", f"mcp_servers.prism.env={_toml_inline_table(srv_cfg['env'])}",
                "-c", "mcp_servers.prism.enabled=true",
            ]
        )
    for srv_name in disable_mcp_servers:
        clean_name = str(srv_name).strip()
        if clean_name and clean_name != "prism" and _TOML_BARE_KEY_RE.match(clean_name):
            argv.extend(["-c", f"mcp_servers.{clean_name}.enabled=false"])
    if developer_instructions:
        argv.extend(["-c", f"developer_instructions={_toml_str(developer_instructions)}"])
    argv.append("-")
    return argv


def _extract_codex_item_text(item: Mapping[str, Any]) -> str:
    txt = item.get("text")
    if isinstance(txt, str) and txt.strip():
        return txt.strip()
    content = item.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if isinstance(blk, dict):
                t = blk.get("text")
                if isinstance(t, str) and t.strip():
                    parts.append(t.strip())
        if parts:
            return "\n".join(parts)
    return ""


def parse_codex_jsonl_output(
    raw_stdout: str,
    *,
    model: str | None = None,
) -> dict[str, Any] | None:
    """Parse `codex exec --json` JSONL stream into normalized Prism Tag-Team telemetry.

    Important OpenAI/Codex protocol invariants preserved here:
      1. `turn.completed.usage` is cumulative across turns in a session (take final/max,
         never sum across turns).
      2. `cached_input_tokens` is a subset of `input_tokens`; we normalize `input_tokens`
         to **uncached input tokens** so `input_tokens + cache_read_tokens == raw_input_tokens`
         and `build_relay_baton()` never double-counts cached tokens.
      3. `turn.failed`, `error`, or a started session with zero `turn.completed` events sets
         `is_error = True`.
    """
    text = (raw_stdout or "").strip()
    if not text:
        return None

    events: list[dict[str, Any]] = []
    for ln in text.splitlines():
        s = ln.strip()
        if not (s.startswith("{") and s.endswith("}")):
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("type"), str):
            events.append(obj)

    if not events:
        return None

    recognized = {
        "thread.started",
        "turn.started",
        "turn.completed",
        "turn.failed",
        "item.started",
        "item.updated",
        "item.completed",
        "error",
    }
    if not any(ev.get("type") in recognized for ev in events):
        return None

    thread_id = ""
    turns_started = 0
    turns_completed = 0
    raw_in_tok = 0
    cached_in_tok = 0
    cache_write_tok = 0
    out_tok = 0
    reasoning_out_tok = 0
    prism_mcp_calls = 0
    mcp_tool_events: list[dict[str, Any]] = []
    agent_messages: list[str] = []
    final_messages: list[str] = []
    error_messages: list[str] = []
    saw_failure = False

    for ev in events:
        etype = ev.get("type", "")
        if etype == "thread.started":
            tid = ev.get("thread_id")
            if isinstance(tid, str) and tid:
                thread_id = tid
        elif etype == "turn.started":
            turns_started += 1
        elif etype == "item.completed":
            item = ev.get("item")
            if isinstance(item, dict):
                itype = item.get("type")
                if itype == "agent_message":
                    msg = _extract_codex_item_text(item)
                    if msg:
                        agent_messages.append(msg)
                        if item.get("phase") == "final_answer":
                            final_messages.append(msg)
                elif itype == "mcp_tool_call":
                    srv_name = str(item.get("server") or "")
                    tool_name = str(item.get("tool") or "")
                    status_s = str(item.get("status") or "")
                    raw_arg = item.get("arguments")
                    arg_keys = sorted(str(k) for k in raw_arg.keys())[:16] if isinstance(raw_arg, Mapping) else []
                    mcp_tool_events.append(
                        {
                            "server": srv_name,
                            "tool": tool_name,
                            "status": status_s,
                            "arg_keys": arg_keys,
                        }
                    )
                    if srv_name == "prism" and status_s == "completed":
                        prism_mcp_calls += 1
        elif etype == "turn.completed":
            turns_completed += 1
            usage = ev.get("usage")
            if isinstance(usage, dict):
                # Cumulative session usage: keep latest/monotonic maximum, never sum across turns
                cur_in = int(usage.get("input_tokens", 0) or 0)
                cur_cached = int(usage.get("cached_input_tokens", 0) or 0)
                cur_write = int(usage.get("cache_write_input_tokens", 0) or 0)
                cur_out = int(usage.get("output_tokens", 0) or 0)
                cur_reason = int(usage.get("reasoning_output_tokens", 0) or 0)
                raw_in_tok = max(raw_in_tok, cur_in)
                cached_in_tok = max(cached_in_tok, cur_cached)
                cache_write_tok = max(cache_write_tok, cur_write)
                out_tok = max(out_tok, cur_out)
                reasoning_out_tok = max(reasoning_out_tok, cur_reason)
        elif etype == "turn.failed":
            saw_failure = True
            err = ev.get("error")
            msg_s = ""
            if isinstance(err, dict) and err.get("message"):
                msg_s = str(err["message"])
            elif isinstance(err, str) and err:
                msg_s = err
            if msg_s and msg_s not in error_messages:
                error_messages.append(msg_s)
        elif etype == "error":
            saw_failure = True
            msg_s = str(ev["message"]) if ev.get("message") else ""
            if msg_s and msg_s not in error_messages:
                error_messages.append(msg_s)

    # Normalize cached_input_tokens (subset of input_tokens) -> uncached input + cache_read + cache_create
    cache_read = min(max(0, cached_in_tok), max(0, raw_in_tok))
    cache_create = min(max(0, cache_write_tok), max(0, raw_in_tok - cache_read))
    uncached_in = max(0, raw_in_tok - cache_read - cache_create)
    cache_hit_pct = round(100.0 * cache_read / raw_in_tok, 1) if raw_in_tok > 0 else 0.0

    resolved_model = resolve_codex_model(model) if model is not None else ""
    rates = _CODEX_MODEL_PRICING_PER_1M.get(resolved_model)
    if rates is not None:
        in_rate, cache_rate, out_rate = rates
        cost_usd = round(
            ((uncached_in + cache_create) * in_rate + cache_read * cache_rate + out_tok * out_rate) / 1_000_000.0,
            6,
        )
        cost_estimated = True
    else:
        cost_usd = 0.0
        cost_estimated = False

    incomplete_stream = (turns_started > turns_completed) or (
        (turns_started > 0 or bool(thread_id)) and turns_completed == 0
    )
    is_error = saw_failure or incomplete_stream
    err_msg = "; ".join(error_messages) if error_messages else (
        "Codex stream ended before turn.completed" if incomplete_stream else ""
    )
    chosen_msgs = final_messages if final_messages else agent_messages
    result_text = "\n\n".join(chosen_msgs) if chosen_msgs else err_msg

    return {
        "runner": "codex",
        "provider": "openai",
        "model": resolved_model,
        "thread_id": thread_id,
        "session_id": thread_id,
        "is_error": is_error,
        "error_message": err_msg,
        "num_turns": turns_completed or turns_started,
        "prism_mcp_calls": prism_mcp_calls,
        "mcp_tool_events": mcp_tool_events,
        "raw_input_tokens": raw_in_tok,
        "input_tokens": uncached_in,
        "cache_read_tokens": cache_read,
        "cache_creation_tokens": cache_create,
        "output_tokens": out_tok,
        "reasoning_output_tokens": reasoning_out_tok,
        "cache_hit_pct": cache_hit_pct,
        "total_cost_usd": cost_usd,
        "cost_estimated": cost_estimated,
        "result_text": result_text,
    }


def parse_claude_json_output(raw_stdout: str) -> dict[str, Any] | None:
    """Parse `claude -p --output-format json` telemetry (session_id, usage, cache hit %, cost, result)."""
    text = (raw_stdout or "").strip()
    if not text:
        return None
    # Handle either single JSON object or trailing JSON object line
    obj: Any = None
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        for ln in reversed(text.splitlines()):
            s = ln.strip()
            if s.startswith("{") and s.endswith("}"):
                try:
                    obj = json.loads(s)
                    break
                except json.JSONDecodeError:
                    continue
    if not isinstance(obj, dict):
        return None
    if "result" not in obj and "session_id" not in obj and "usage" not in obj:
        return None

    usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
    in_tok = int(usage.get("input_tokens", 0) or 0)
    cache_read = int(usage.get("cache_read_input_tokens", 0) or 0)
    cache_create = int(usage.get("cache_creation_input_tokens", 0) or 0)
    out_tok = int(usage.get("output_tokens", 0) or 0)
    denom = in_tok + cache_read + cache_create
    cache_hit_pct = round(100.0 * cache_read / denom, 1) if denom > 0 else 0.0

    cost_raw = obj.get("total_cost_usd", obj.get("cost_usd", 0.0))
    try:
        cost_usd = round(float(cost_raw or 0.0), 6)
    except (TypeError, ValueError):
        cost_usd = 0.0

    model_usage = obj.get("modelUsage") if isinstance(obj.get("modelUsage"), dict) else {}
    models_seen = sorted(str(k) for k in model_usage.keys() if isinstance(k, str) and k.strip())
    primary_model = models_seen[0] if models_seen else ""

    return {
        "runner": "claude",
        "provider": "anthropic",
        "model": primary_model,
        "models": models_seen,
        "session_id": str(obj.get("session_id", "")),
        "is_error": bool(obj.get("is_error", False)),
        "num_turns": int(obj.get("num_turns", 0) or 0),
        "input_tokens": in_tok,
        "cache_read_tokens": cache_read,
        "cache_creation_tokens": cache_create,
        "output_tokens": out_tok,
        "cache_hit_pct": cache_hit_pct,
        "total_cost_usd": cost_usd,
        "result_text": str(obj.get("result", "")),
    }


def validate_worktree_base(
    worktree_base: str | Path,
    *,
    repo_root: str | Path | None = None,
) -> Path:
    """Refuse volatile temporary directories (`/tmp`, `/var/tmp`) and paths nested inside `repo_root`."""
    resolved = Path(os.path.realpath(os.path.expanduser(str(worktree_base))))
    volatile_roots = {
        Path("/tmp"),
        Path("/private/tmp"),
        Path("/var/tmp"),
        Path("/private/var/tmp"),
        Path(os.path.realpath(tempfile.gettempdir())),
    }
    for vroot in volatile_roots:
        if resolved == vroot or vroot in resolved.parents:
            raise SecurityError(
                f"Refusing volatile worktree base {str(resolved)!r}: "
                "use a persistent sibling directory (never /tmp or system tempdir)."
            )
    if repo_root is not None:
        real_repo = Path(os.path.realpath(os.path.expanduser(str(repo_root))))
        if resolved == real_repo or real_repo in resolved.parents:
            raise SecurityError(
                f"Refusing worktree base nested inside repo root {str(real_repo)!r}: "
                "use a persistent sibling directory outside the repository."
            )
    return resolved


def discover_target_paths(
    root: str | Path,
    raw_targets: Sequence[str],
    *,
    max_files: int = 20,
) -> list[str]:
    """Safely expand files or directories within `root` respecting Blue-Team deny-list and file cap."""
    real_root = os.path.realpath(os.path.expanduser(str(root)))
    if not os.path.isdir(real_root):
        raise ValueError(f"Root directory does not exist: {root!r}")

    found: list[str] = []
    seen: set[str] = set()

    def _add_file(real_f: str) -> None:
        if len(found) >= max_files:
            return
        try:
            if os.path.commonpath([real_f, real_root]) != real_root:
                raise SecurityError(f"Access denied: path escapes root: {real_f!r}")
        except ValueError as exc:
            raise SecurityError(f"Access denied: path escapes root: {real_f!r}") from exc
        if _matches_deny_list(real_f):
            return
        if not os.path.isfile(real_f):
            return
        rel = os.path.relpath(real_f, real_root).replace("\\", "/")
        if rel not in seen:
            seen.add(rel)
            found.append(rel)

    for raw in raw_targets:
        cleaned = str(raw).strip()
        if not cleaned:
            continue
        cand = cleaned if os.path.isabs(cleaned) else os.path.join(real_root, cleaned)
        real_c = os.path.realpath(cand)
        try:
            if os.path.commonpath([real_c, real_root]) != real_root:
                raise SecurityError(f"Access denied: path escapes root: {cleaned!r}")
        except ValueError as exc:
            raise SecurityError(f"Access denied: path escapes root: {cleaned!r}") from exc
        if _matches_deny_list(real_c):
            raise SecurityError(f"Access denied: path matches security deny-list: {cleaned!r}")

        if os.path.isfile(real_c):
            _add_file(real_c)
        elif os.path.isdir(real_c):
            for dirpath, dirnames, filenames in os.walk(real_c):
                if len(found) >= max_files:
                    break
                dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIR_NAMES and not d.startswith("."))
                for fn in sorted(filenames):
                    if len(found) >= max_files:
                        break
                    if not _is_eligible_target_name(fn):
                        continue
                    real_fn = os.path.realpath(os.path.join(dirpath, fn))
                    try:
                        if os.path.commonpath([real_fn, real_root]) != real_root:
                            continue
                    except ValueError:
                        continue
                    _add_file(real_fn)
        else:
            raise FileNotFoundError(f"Target path not found within root: {cleaned!r}")

    if not found:
        raise ValueError("No eligible source files discovered in target paths.")
    return found


def _classify_file_axis(ring_entry: Mapping[str, Any], path: str) -> str:
    """Assign a file's primary spatial axis from its Ch. 9 B-Format (X, Y, Z) vector."""
    low = Path(path).name.lower()
    if low.startswith("test_") or low.endswith("_test.py") or "/tests/" in f"/{path.lower()}":
        return "contracts-tests"
    if low.startswith("_native") or low.endswith((".c", ".cc", ".cpp", ".h", ".hpp")):
        return "ffi-native"
    w = max(1e-6, float(ring_entry.get("W", 1.0)))
    z_norm = float(ring_entry.get("Z", 0.0)) / w
    if z_norm >= 0.35:
        return "contracts-tests"
    if z_norm <= -0.35:
        return "ffi-native"
    return "core-domain"


def render_worker_brief(
    worker_id: str,
    role: str,
    stage: int,
    depends_on: Sequence[str],
    owned_paths: Sequence[str],
    task: str,
    repo_ir_prompt: str,
    packet_text: str,
    *,
    max_rounds: int = 2,
    imd_note: str = "",
) -> str:
    """Build a shared-first (`__constant` KV-cache-warm) stateless kernel Tag-Team brief.

    Places the immutable shared task/MCP/repo-IR prefix FIRST (identical across sibling
    workers so prompt caching hits on byte 0 — OpenGL `GL_MAP_PERSISTENT_BIT` / OpenCL
    `__constant`), followed by the worker-specific kernel arguments (`CL_MEM_WRITE_ONLY`
    slice + `CL_MEM_HOST_NO_ACCESS` raw-log rule).
    """
    dep_line = f" | depends_on={','.join(depends_on)}" if depends_on else ""
    owned_s = ", ".join(p.replace("\r", "\\r").replace("\n", "\\n") for p in owned_paths)
    imd_line = f"\n# IMD GUARD: {imd_note}" if imd_note else ""
    return (
        f"# PRISM TAG-TEAM SHARED PREFIX (__constant | CL_MEM_READ_ONLY)\n"
        f"# TASK: {task}\n"
        f"# PRISM-MCP: use mcp__prism__prism_hydrate / prism_packet / prism_log before raw reads | max_rounds={max_rounds}\n"
        f"# MEMORY TIER (CL_MEM_HOST_NO_ACCESS): keep verbose test/compiler logs worker-local; return compact handoff only\n"
        f"{repo_ir_prompt}\n\n"
        f"# WORKER KERNEL ARGS | id={worker_id} | role={role} | stage={stage}{dep_line}\n"
        f"# OWNED FILES (exclusive write scope): {owned_s}{imd_line}\n\n"
        f"{packet_text.rstrip()}\n\n"
        f"# TAG-TEAM HANDOFF (report ONCE when landed/held/stuck):\n"
        f"# return: branch, head_sha, diff_stat, oracle_cmd+exit, unchecked, verdict(HOLDS|FAULT)\n"
    )


def _select_tag_team_files(
    real_root: str,
    targets: Sequence[str],
    task: str,
    *,
    max_files: int,
    focus: bool | None = None,
    focus_scan_limit: int = 600,
) -> tuple[list[str], dict[str, Any]]:
    """Discover target files and focus large directories via N-Lambdaphone when appropriate."""
    has_dir = False
    explicit_rels: list[str] = []
    for raw in targets:
        cleaned = str(raw).strip()
        if not cleaned:
            continue
        cand = cleaned if os.path.isabs(cleaned) else os.path.join(real_root, cleaned)
        real_c = os.path.realpath(cand)
        if os.path.isdir(real_c):
            has_dir = True
        elif os.path.isfile(real_c):
            try:
                if os.path.commonpath([real_c, real_root]) == real_root:
                    explicit_rels.append(os.path.relpath(real_c, real_root).replace("\\", "/"))
            except ValueError:
                pass

    if focus is False or (focus is None and not has_dir):
        return discover_target_paths(real_root, targets, max_files=max_files), {}

    scan_cap = max(max_files, focus_scan_limit)
    candidates = discover_target_paths(real_root, targets, max_files=scan_cap)
    if focus is None and len(candidates) <= max_files:
        return candidates, {}

    rel_sources: dict[str, str] = {}
    total_bytes = 0
    max_scan_bytes = 16_000_000
    for rel in candidates:
        if total_bytes >= max_scan_bytes:
            break
        fp = os.path.join(real_root, rel)
        try:
            with open(fp, "rb") as fh:
                raw_b = fh.read(min(1_048_576, max_scan_bytes - total_bytes))
            if b"\x00" in raw_b[:8192]:
                continue
            total_bytes += len(raw_b)
            rel_sources[rel] = raw_b.decode("utf-8", errors="replace")
        except OSError:
            continue

    if not rel_sources:
        return candidates[:max_files], {}

    cochange = build_git_cochange(
        Path(real_root),
        max_commits=120,
        allowed_paths=frozenset(rel_sources.keys()),
    )
    focus_res = focus_lambdaphones(task.strip(), rel_sources, cochange=cochange, top_k=max_files)

    selected: list[str] = []
    seen: set[str] = set()
    if has_dir and focus is None:
        for rel in explicit_rels:
            if rel in rel_sources and rel not in seen:
                seen.add(rel)
                selected.append(rel)
    for hit in focus_res.hits:
        if len(selected) >= max_files:
            break
        if hit.path not in seen:
            seen.add(hit.path)
            selected.append(hit.path)

    fallback_reason: str | None = None
    if not selected:
        fallback_reason = "no_lexical_hits"
        selected = candidates[:max_files]

    meta: dict[str, Any] = {
        "active": True,
        "scanned_files": len(rel_sources),
        "selected_files": len(selected),
        "top_k": max_files,
        "channels": list(focus_res.active_channels),
        "cochange_commits": focus_res.cochange_commits_scanned,
        "hits": [
            {"path": h.path, "score": round(h.score, 4), "channels": {k: round(v, 3) for k, v in h.channel_scores.items()}}
            for h in focus_res.hits[:12]
        ],
    }
    if fallback_reason:
        meta["fallback"] = fallback_reason
    return selected, meta


def plan_tag_team(
    root: str | Path,
    targets: Sequence[str],
    task: str,
    *,
    workers: int = 3,
    budget_per_worker: int = 1_600,
    max_rounds: int = 2,
    max_files: int = 20,
    focus: bool | None = None,
    focus_scan_limit: int = 600,
) -> TagTeamPlan:
    """Spatially partition target files into orthogonal, IMD-isolated Tag-Team shards."""
    if not task or not task.strip():
        raise ValueError("'task' must be a non-empty string.")
    if workers < 1 or workers > 8:
        raise ValueError("'workers' must be between 1 and 8.")
    if budget_per_worker < 256 or budget_per_worker > 16_000:
        raise ValueError("'budget_per_worker' must be between 256 and 16,000.")

    real_root = os.path.realpath(os.path.expanduser(str(root)))
    files, lambdaphone_focus = _select_tag_team_files(
        real_root,
        targets,
        task,
        max_files=max_files,
        focus=focus,
        focus_scan_limit=focus_scan_limit,
    )
    srv = PrismMCPServer(allowed_roots=[real_root])
    (
        canon_files,
        event_labels,
        sources_by_canonical,
        sources_by_ev,
        events_by_canonical,
        all_events,
        _,
    ) = srv._load_paths_detailed(files)

    ev_by_ev_lbl = {event_labels[lbl]: events_by_canonical[lbl] for lbl in canon_files}
    ev_to_canon = {event_labels[lbl]: lbl for lbl in canon_files}

    # Step 1: Global Ch. 9 Ambisonics B-Format + 3D VBAP + Ch. 11 Norris-Eyring Repo IR
    repo_ir = build_repo_ir(sources_by_ev, ev_by_ev_lbl)
    global_amb = ambisonic_bformat_encode(
        sources_by_ev,
        ev_by_ev_lbl,
        task=task.strip(),
        budget_tokens=min(2_400, budget_per_worker),
    )
    bf = global_amb["bformat"]
    ring_by_ev = {r["file"]: r for r in bf["speaker_ring"]}
    vbap_power = {r["file"]: float(r["power_pct"]) for r in bf.get("vbap_triplet", ())}

    # Step 2: Initial Spatial Axis Sharding (+Z contracts/tests, -Z ffi/native, +X core-domain)
    effective_n = min(workers, len(canon_files))
    axis_buckets: dict[str, list[str]] = {"core-domain": [], "contracts-tests": [], "ffi-native": []}
    for ev_lbl in sources_by_ev:
        ax = _classify_file_axis(ring_by_ev.get(ev_lbl, {}), ev_lbl)
        axis_buckets[ax].append(ev_lbl)

    shards: list[dict[str, Any]] = []
    role_meta = {r[0]: r for r in _ROLE_SPECS}
    for role_name in ("core-domain", "contracts-tests", "ffi-native"):
        bucket = axis_buckets[role_name]
        if bucket:
            _, axis_lbl, az, el = role_meta[role_name]
            shards.append(
                {
                    "role": role_name,
                    "axis": axis_lbl,
                    "az": az,
                    "el": el,
                    "files": list(bucket),
                    "stage": 1,
                    "depends_on": [],
                }
            )

    while len(shards) > effective_n:
        shards.sort(key=lambda s: len(s["files"]))
        smallest = shards.pop(0)
        shards[0]["files"].extend(smallest["files"])

    while len(shards) < effective_n:
        splittable = [s for s in shards if len(s["files"]) >= 2]
        if not splittable:
            break
        biggest = max(splittable, key=lambda s: sum(estimate_tokens(sources_by_ev[f]) for f in s["files"]))
        ordered = sorted(biggest["files"], key=lambda f: -estimate_tokens(sources_by_ev[f]))
        left, right = ordered[0::2], ordered[1::2]
        biggest["files"] = left
        shards.append(
            {
                "role": "parity-siblings" if biggest["role"] == "core-domain" else f"{biggest['role']}-b",
                "axis": "Y(lateral-diff)+0Z(domain)",
                "az": 60.0,
                "el": biggest["el"],
                "files": right,
                "stage": 1,
                "depends_on": [],
            }
        )

    # Step 3: Ch. 7 IMD Cross-Talk Isolation Gate (Eq. 7.12-7.15)
    imd_splits = 0
    final_shards: list[dict[str, Any]] = []
    for sh in shards:
        if len(sh["files"]) >= 2:
            sh_evs = [ev for f in sh["files"] for ev in ev_by_ev_lbl[f]]
            sh_srcs = {f: sources_by_ev[f] for f in sh["files"]}
            imd = measure_imd_crosstalk(sh_evs, sh_srcs)
            if imd["severity"] == "high" and imd["non_harmonic_pairs"] and (len(final_shards) + len(shards)) < 8:
                offender_counts: dict[str, float] = {}
                for pr in imd["non_harmonic_pairs"]:
                    fa = pr["a"].split("::", 1)[0]
                    fb = pr["b"].split("::", 1)[0]
                    offender_counts[fa] = offender_counts.get(fa, 0.0) + float(pr["imd_product"])
                    offender_counts[fb] = offender_counts.get(fb, 0.0) + float(pr["imd_product"])
                worst_f = max(offender_counts, key=lambda f: offender_counts[f])
                if worst_f in sh["files"] and len(sh["files"]) >= 2:
                    sh["files"] = [f for f in sh["files"] if f != worst_f]
                    parent_idx = len(final_shards) + 1
                    parent_wid = f"w{parent_idx}-{sh['role']}"
                    sh["_preset_id"] = parent_wid
                    final_shards.append(sh)
                    final_shards.append(
                        {
                            "role": f"imd-isolated-{Path(worst_f).stem[:14]}",
                            "axis": sh["axis"],
                            "az": sh["az"],
                            "el": sh["el"],
                            "files": [worst_f],
                            "stage": 2,
                            "depends_on": [parent_wid],
                        }
                    )
                    imd_splits += 1
                    continue
        final_shards.append(sh)

    # Step 4: Compile compressed per-worker Prism Packets & verify disjoint write ownership
    seen_owned: set[str] = set()
    worker_plans: list[TagTeamWorkerPlan] = []
    raw_total = sum(estimate_tokens(t) for t in sources_by_ev.values())

    for idx, sh in enumerate(final_shards, start=1):
        wid = sh.get("_preset_id") or f"w{idx}-{sh['role']}"
        sh_files = sh["files"]
        for f in sh_files:
            assert f not in seen_owned, f"Invariant violation: overlapping write ownership on {f}"
            seen_owned.add(f)

        sh_srcs = {f: sources_by_ev[f] for f in sh_files}
        sh_evs_by_p = {f: ev_by_ev_lbl[f] for f in sh_files}
        sh_all_evs = [ev for f in sh_files for ev in ev_by_ev_lbl[f]]
        sh_raw = sum(estimate_tokens(t) for t in sh_srcs.values())
        sh_imd = measure_imd_crosstalk(sh_all_evs, sh_srcs)

        pkt_budget = max(256, budget_per_worker - repo_ir["ir_tokens"] - 96)
        if len(sh_files) >= 2:
            pkt_res = ambisonic_bformat_encode(
                sh_srcs,
                sh_evs_by_p,
                task=task.strip(),
                budget_tokens=pkt_budget,
                steer_azimuth_deg=sh["az"],
                steer_elevation_deg=sh["el"],
            )
            pkt_txt = pkt_res["packet"]
        else:
            canon_one = ev_to_canon[sh_files[0]]
            pkt_res = srv.tool_prism_packet(
                {
                    "paths": [canon_one],
                    "task": task.strip(),
                    "budget_tokens": pkt_budget,
                    "mode": "skeleton",
                }
            )
            pkt_txt = pkt_res["packet"]

        brief = render_worker_brief(
            worker_id=wid,
            role=sh["role"],
            stage=int(sh["stage"]),
            depends_on=list(sh["depends_on"]),
            owned_paths=[ev_to_canon[f] for f in sh_files],
            task=task.strip(),
            repo_ir_prompt=repo_ir["ir_prompt"],
            packet_text=pkt_txt,
            max_rounds=max_rounds,
            imd_note=sh_imd.get("warning", ""),
        )
        brief_tok = estimate_tokens(brief)
        ratio = round(sh_raw / max(1, brief_tok), 2) if sh_raw else 1.0
        saved = round(100.0 * (1.0 - brief_tok / max(1, sh_raw)), 1) if sh_raw else 0.0
        sh_power = round(sum(vbap_power.get(f, 0.0) for f in sh_files), 1)

        worker_plans.append(
            TagTeamWorkerPlan(
                worker_id=wid,
                role=sh["role"],
                axis=sh["axis"],
                stage=int(sh["stage"]),
                depends_on=list(sh["depends_on"]),
                owned_paths=[ev_to_canon[f] for f in sh_files],
                steer_azimuth_deg=float(sh["az"]),
                steer_elevation_deg=float(sh["el"]),
                vbap_power_pct=sh_power,
                raw_tokens=sh_raw,
                brief_tokens=brief_tok,
                compression_ratio=ratio,
                savings_pct=saved,
                imd_risk=float(sh_imd["imd_risk"]),
                imd_severity=str(sh_imd["severity"]),
                max_rounds=max_rounds,
                brief_text=brief,
            )
        )

    from prism.bio_primitives import compute_git_evolutionary_ms, find_fiedler_hinge_scissors
    from prism.eidophone import build_code_graph_from_sources
    from prism.harmonics import analyze_graph_topology

    hinge_info = find_fiedler_hinge_scissors(sources_by_ev, ev_by_ev_lbl, top_k=6)
    hinge_contracts = hinge_info.get("hinge_scissors", [])
    cg_evo = build_code_graph_from_sources(sources_by_ev, events_by_path=ev_by_ev_lbl)
    file_edges: dict[str, list[str]] = {ev_to_canon.get(fn, fn): [] for fn in cg_evo.nodes}
    for src_i, dst_i, _ in cg_evo.directed_edges:
        src_canon = ev_to_canon.get(cg_evo.nodes[src_i], cg_evo.nodes[src_i])
        dst_canon = ev_to_canon.get(cg_evo.nodes[dst_i], cg_evo.nodes[dst_i])
        file_edges[src_canon].append(dst_canon)
    topo = analyze_graph_topology(file_edges)
    from prism.thermo import compute_cross_language_mi, evaluate_gibbs_refactor

    gibbs = evaluate_gibbs_refactor(file_edges, {wp.worker_id: wp.owned_paths for wp in worker_plans})
    _NON_WIRE_EXTS = frozenset({".toml", ".json", ".yaml", ".yml", ".md", ".rst", ".txt", ".cfg", ".ini", ".lock"})
    canon_sources = {
        ev_to_canon.get(k, k): v
        for k, v in sources_by_ev.items()
        if Path(ev_to_canon.get(k, k)).suffix.lower() not in _NON_WIRE_EXTS
    }
    # Compute full cross-language candidate pool so same-worker pairs never starve cross-worker wire guards
    cross_mi_all = compute_cross_language_mi(
        canon_sources,
        cross_language_only=True,
        min_shared_tokens=3,
        top_k=max(32, len(canon_sources) * 4),
    )
    thermo_summary = {
        "gibbs": gibbs.to_dict(),
        "cross_language_couplings": [c.to_dict() for c in cross_mi_all[:6]],
    }

    from prism.isomers import detect_structural_isomers

    all_ev_list = [ev for evs in ev_by_ev_lbl.values() for ev in evs]
    ev_id_to_canon_path: dict[str, str] = {
        ev.event_id: ev_to_canon.get(ev.path, ev.path) for ev in all_ev_list
    }
    ev_id_to_canon_id: dict[str, str] = {}
    for ev in all_ev_list:
        cpath = ev_to_canon.get(ev.path, ev.path)
        prefix = f"{ev.path}::"
        if ev.event_id.startswith(prefix):
            ev_id_to_canon_id[ev.event_id] = cpath + "::" + ev.event_id[len(prefix) :]
        else:
            ev_id_to_canon_id[ev.event_id] = ev.event_id

    try:
        iso_rep = detect_structural_isomers(all_ev_list, sources_by_ev, min_ops=6, top_k=None)
    except Exception:
        iso_rep = None

    if iso_rep is not None:
        clone_groups_raw = [
            (
                group,
                [(m, ev_id_to_canon_id.get(m, m), ev_id_to_canon_path.get(m, m.rsplit("::", 1)[0])) for m in group.members],
            )
            for group in iso_rep.gauge_clone_groups
        ]
        clone_groups = [
            {**group.to_dict(), "members": [cid for _, cid, _ in mem_info]}
            for group, mem_info in clone_groups_raw
        ]
        inversions = [
            {
                **inv.to_dict(),
                "event_id": ev_id_to_canon_id.get(inv.event_id, inv.event_id),
                "path": ev_to_canon.get(inv.path, inv.path),
            }
            for inv in iso_rep.chiral_inversions
        ]
        isomers_summary = {
            "clone_group_count": iso_rep.clone_group_count,
            "clone_member_count": iso_rep.clone_member_count,
            "isomer_group_count": iso_rep.isomer_group_count,
            "chiral_inversion_count": iso_rep.chiral_inversion_count,
            "gauge_clone_groups": clone_groups[:6],
            "chiral_inversions": inversions[:6],
        }
    else:
        clone_groups_raw = []
        inversions = []
        isomers_summary = {
            "clone_group_count": 0,
            "clone_member_count": 0,
            "isomer_group_count": 0,
            "chiral_inversion_count": 0,
            "gauge_clone_groups": [],
            "chiral_inversions": [],
        }

    from prism.kinetics import analyze_catalysis_and_bottlenecks, compute_impulse_response

    kinetics_summary: dict[str, Any] = {
        "catalysts": [],
        "bottlenecks": [],
        "top_catalyst_betweenness": 0.0,
        "max_saturation": 0.0,
        "impulse": None,
    }
    catalyst_guards: dict[str, str] = {}
    try:
        # Keep the full ranking for worker guards, even when the manifest is capped.
        kin_rep = analyze_catalysis_and_bottlenecks(file_edges, top_k=len(file_edges) or 1)
        catalyst_guards = {
            c.node: f"CATALYST_HUB(betw={c.betweenness:.2f}): {c.node}"
            for c in kin_rep.catalysts
            if c.role in ("CATALYST", "CATALYST_BOTTLENECK")
        }
        top_cat_seed = next(
            (c.node for c in kin_rep.catalysts if c.role in ("CATALYST", "CATALYST_BOTTLENECK")),
            None,
        )
        imp_dict: dict[str, Any] | None = None
        if top_cat_seed is not None:
            try:
                imp_rep = compute_impulse_response(
                    file_edges, [top_cat_seed], gain=0.85, steps=24, top_k=6
                )
                imp_dict = imp_rep.to_dict()
            except Exception:
                imp_dict = None
        kinetics_summary = {
            "catalysts": [c.to_dict() for c in kin_rep.catalysts[:6]],
            "bottlenecks": [b.to_dict() for b in kin_rep.bottlenecks[:6]],
            "top_catalyst_betweenness": kin_rep.top_catalyst_betweenness,
            "max_saturation": kin_rep.max_saturation,
            "impulse": imp_dict,
        }
    except Exception:
        pass

    stoich_summary: dict[str, Any] = {
        "status": "ok",
        "balance_ratio": 1.0,
        "rank": 0,
        "conserved_moieties": 0,
        "unbalanced_species": [],
        "leak_files": [],
    }
    try:
        from prism.stoich import audit_resource_stoichiometry

        audit = audit_resource_stoichiometry(sources_by_canonical)
        stoich_summary = {
            "status": "partial" if audit.parse_errors else "ok",
            "balance_ratio": audit.stoichiometry.balance_ratio,
            "rank": audit.stoichiometry.rank,
            "conserved_moieties": len(audit.stoichiometry.conservation_laws),
            "unbalanced_species": list(audit.unbalanced_species),
            "leak_files": sorted({
                function.rsplit("::", 1)[0]
                for function, _, _delta in audit.positive_leaks
            }),
        }
    except Exception as exc:
        stoich_summary = {
            "status": "error",
            "error": type(exc).__name__,
            "balance_ratio": None,
            "rank": 0,
            "conserved_moieties": 0,
            "unbalanced_species": [],
            "leak_files": [],
        }

    masked_paths: set[str] = set()
    psycho_summary: dict[str, Any] = {
        "status": "ok",
        "active_band_count": 0,
        "masked_bands": [],
        "dominant_masker": None,
        "min_smr_db": None,
        "crest_factor_db": None,
        "regime": None,
    }
    try:
        from math import isfinite as _isfinite
        from prism.psycho import analyze_loudness_dynamics, analyze_psychoacoustic_masking
        from prism.skeleton_types import infer_se_band

        band_by_path = {path: infer_se_band(path) for path in sources_by_canonical}
        band_tokens: dict[str, int] = {}
        for path, band in band_by_path.items():
            band_tokens[band] = band_tokens.get(band, 0) + estimate_tokens(sources_by_canonical[path])

        mask_err: str | None = None
        try:
            mask_rep = analyze_psychoacoustic_masking(band_tokens)
            if not _isfinite(mask_rep.min_smr_db):
                raise ValueError("non-finite min_smr_db")
            psycho_summary["active_band_count"] = mask_rep.active_band_count
            psycho_summary["masked_bands"] = list(mask_rep.masked_bands)
            psycho_summary["dominant_masker"] = mask_rep.dominant_masker
            psycho_summary["min_smr_db"] = mask_rep.min_smr_db
            masked_paths = {path for path, band in band_by_path.items() if band in mask_rep.masked_bands}
        except Exception as exc_m:
            mask_err = type(exc_m).__name__

        loud_err: str | None = None
        try:
            loud_rep = analyze_loudness_dynamics([ev.raw_tokens for ev in all_events])
            if not _isfinite(loud_rep.crest_factor_db):
                raise ValueError("non-finite crest_factor_db")
            psycho_summary["crest_factor_db"] = loud_rep.crest_factor_db
            psycho_summary["regime"] = loud_rep.regime
        except Exception as exc_l:
            loud_err = type(exc_l).__name__

        if mask_err and loud_err:
            psycho_summary["status"] = "error"
            psycho_summary["error"] = mask_err
        elif mask_err or loud_err:
            psycho_summary["status"] = "partial"
            psycho_summary["error"] = mask_err or loud_err
    except Exception as exc:
        psycho_summary = {
            "status": "error",
            "error": type(exc).__name__,
            "crest_factor_db": None,
        }

    topo_summary: dict[str, Any] = {
        "betti_0": topo.betti_0,
        "betti_1": topo.betti_1,
        "euler_characteristic": topo.euler_characteristic,
        "articulation_points": list(topo.articulation_points[:8]),
        "bridges": [list(b) for b in topo.bridges[:8]],
    }
    fan_in_map: dict[str, int] = {}
    for _, dst_i, _ in cg_evo.directed_edges:
        fn_dst = cg_evo.nodes[dst_i]
        fan_in_map[fn_dst] = fan_in_map.get(fn_dst, 0) + 1
    evo_ms = compute_git_evolutionary_ms(
        real_root,
        list(sources_by_ev.keys()),
        max_commits=80,
        call_fan_in=fan_in_map,
    )
    heme_set = {ev_to_canon.get(r["file"], r["file"]) for r in evo_ms.get("heme_core", ())}

    owner_by_path = {p: wp.worker_id for wp in worker_plans for p in wp.owned_paths}
    clones_by_worker: dict[str, list[str]] = {}
    for _, mem_info in clone_groups_raw:
        owners = [(cid, owner_by_path.get(cpath)) for _, cid, cpath in mem_info]
        distinct_owners = sorted({ow for _, ow in owners if ow is not None})
        if len(distinct_owners) < 2:
            continue
        for owner in distinct_owners:
            peers = clones_by_worker.setdefault(owner, [])
            for cid, other in owners:
                if len(peers) >= 2:
                    break
                if other and other != owner and cid not in peers:
                    peers.append(cid)

    chiral_by_worker: dict[str, list[str]] = {}
    for inv in inversions:
        owner = owner_by_path.get(inv["path"])
        if owner is None:
            continue
        guards = chiral_by_worker.setdefault(owner, [])
        guard = f"CHIRAL_ORDER({inv['rule_id']}): {inv['path']}:L{inv['sink_line']}"
        if len(guards) < 2 and guard not in guards:
            guards.append(guard)

    wires_by_worker: dict[str, dict[str, str]] = {}
    for c in cross_mi_all:
        owner_a = owner_by_path.get(c.file_a)
        owner_b = owner_by_path.get(c.file_b)
        if not owner_a or not owner_b or owner_a == owner_b:
            continue
        # Require BOTH meaningful shared information AND overlap (or very strong polyglot wire density)
        if not ((c.shared_info_bits >= 8.0 and c.nmi >= 0.15) or (c.shared_info_bits >= 40.0 and c.nmi >= 0.08)):
            continue
        tokens = ",".join(c.shared_tokens[:2])
        for owner, other in ((owner_a, c.file_b), (owner_b, c.file_a)):
            per_owner = wires_by_worker.setdefault(owner, {})
            if other not in per_owner:
                per_owner[other] = f"WIRE_CONTRACT(cross-lang): {other}({tokens})"

    # Annotate worker briefs with any owned Heme-Core / Fiedler hinge / Topology cut-set seams
    hinge_by_file: dict[str, list[str]] = {}
    for hc in hinge_contracts:
        hinge_by_file.setdefault(ev_to_canon.get(hc["file"], hc["file"]), []).append(hc["event_id"])
    art_set_topo = set(topo.articulation_points)
    bridge_by_file: dict[str, list[str]] = {}
    for a_f, b_f in topo.bridges:
        seam_lbl = f"{a_f}<->{b_f}"
        bridge_by_file.setdefault(a_f, []).append(seam_lbl)
        bridge_by_file.setdefault(b_f, []).append(seam_lbl)
    for wp in worker_plans:
        guards_extra: list[str] = []
        owned_heme = [p for p in wp.owned_paths if p in heme_set]
        if owned_heme:
            guards_extra.append(f"HEME_CORE(low-churn/high-fan-in): {', '.join(owned_heme[:3])}")
        owned_hinges = [eid for p in wp.owned_paths for eid in hinge_by_file.get(p, ())][:3]
        if owned_hinges:
            guards_extra.append(f"FIEDLER_HINGE(preserve ABI): {', '.join(owned_hinges)}")
        owned_chokes = [p for p in wp.owned_paths if p in art_set_topo]
        if owned_chokes:
            guards_extra.append(f"TOPO_CHOKEPOINT(cut-vertex): {', '.join(owned_chokes[:3])}")
        owned_bridges = list(dict.fromkeys(b for p in wp.owned_paths for b in bridge_by_file.get(p, ())))[:2]
        if owned_bridges:
            guards_extra.append(f"BRIDGE_SEAM(single-wire): {', '.join(owned_bridges)}")
        guards_extra.extend(list(wires_by_worker.get(wp.worker_id, {}).values())[:2])
        guards_extra.extend(f"ISOMER_CLONE(sync): {m}" for m in clones_by_worker.get(wp.worker_id, ()))
        guards_extra.extend(chiral_by_worker.get(wp.worker_id, ()))
        guards_extra.extend([g for path, g in catalyst_guards.items() if path in wp.owned_paths][:2])
        owned_leaks = [
            p.replace("\r", "\\r").replace("\n", "\\n")
            for p in wp.owned_paths
            if p in stoich_summary["leak_files"]
        ][:3]
        if owned_leaks:
            guards_extra.append(f"STOICH_LEAK(check resource release): {', '.join(owned_leaks)}")
        owned_masked = [json.dumps(p) for p in wp.owned_paths if p in masked_paths]
        if owned_masked:
            guards_extra.append(f"MASKED_BAND(review quiet files): {', '.join(owned_masked[:3])}")
        if guards_extra:
            guard_line = "# BIO-GUARD: " + " | ".join(guards_extra) + "\n"
            head, sep, tail = wp.brief_text.rpartition("# TAG-TEAM HANDOFF")
            if sep:
                wp.brief_text = head + guard_line + sep + tail
            else:
                wp.brief_text = wp.brief_text + "\n" + guard_line
            wp.brief_tokens = estimate_tokens(wp.brief_text)
            wp.compression_ratio = round(wp.raw_tokens / max(1, wp.brief_tokens), 2) if wp.raw_tokens else 1.0
            wp.savings_pct = round(100.0 * (1.0 - wp.brief_tokens / max(1, wp.raw_tokens)), 1) if wp.raw_tokens else 0.0

    brief_total = sum(w.brief_tokens for w in worker_plans)
    total_ratio = round(raw_total / max(1, brief_total), 2) if raw_total else 1.0
    total_saved = round(100.0 * (1.0 - brief_total / max(1, raw_total)), 1) if raw_total else 0.0

    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha256(f"{real_root}|{task}|{','.join(files)}".encode("utf-8")).hexdigest()[:6]
    nonce = secrets.token_hex(2)
    run_id = f"tagteam-{ts}-{digest}-{nonce}"

    return TagTeamPlan(
        run_id=run_id,
        root=real_root,
        task=task.strip(),
        total_files=len(canon_files),
        workers_requested=workers,
        delay_lines_required=min(len(canon_files), len(worker_plans)),
        budget_per_worker=budget_per_worker,
        raw_tokens_total=raw_total,
        brief_tokens_total=brief_total,
        compression_ratio=total_ratio,
        savings_pct=total_saved,
        imd_splits_applied=imd_splits,
        repo_ir=repo_ir,
        bformat_summary={
            "W": bf["W"],
            "X": bf["X"],
            "Y": bf["Y"],
            "Z": bf["Z"],
            "diffuseness": bf["diffuseness"],
            "steer_mode": bf["steer_mode"],
            "vbap_triplet": bf.get("vbap_triplet", []),
        },
        workers=worker_plans,
        hinge_contracts=hinge_contracts,
        evolutionary_ms={
            "git_available": evo_ms.get("git_available", False),
            "commits_scanned": evo_ms.get("commits_scanned", 0),
            "heme_core": evo_ms.get("heme_core", [])[:8],
            "outer_shell": evo_ms.get("outer_shell", [])[:8],
        },
        topology=topo_summary,
        thermo=thermo_summary,
        isomers=isomers_summary,
        kinetics=kinetics_summary,
        stoich=stoich_summary,
        psycho=psycho_summary,
        lambdaphone_focus=lambdaphone_focus,
    )


plan_swarm = plan_tag_team


def _is_inside_git_repo(path: str | Path) -> bool:
    cur = Path(path).resolve()
    for p in (cur, *cur.parents):
        if (p / ".git").exists():
            return True
    return False


def _resolve_runner_argv(
    runner: str,
    *,
    cmd_template: str | None = None,
    mcp_config_path: str | Path | None = None,
    allowed_roots: Sequence[str | Path] | None = None,
    strict_mcp: bool = True,
    disable_mcp_servers: Sequence[str] = (),
    session_name: str = "",
    model: str | None = None,
    effort: str | None = None,
    permission_mode: str = "plan",
    readonly: bool = False,
    max_budget_usd: float | None = None,
    ephemeral: bool = False,
    output_schema_path: str | Path | None = None,
    skip_git_repo_check: bool = False,
    audit_log: str | Path | None = None,
) -> list[str]:
    if runner == "claude":
        return build_claude_argv(
            mcp_config_path=mcp_config_path,
            strict_mcp=strict_mcp,
            session_name=session_name,
            model=model,
            effort=effort,
            permission_mode=permission_mode,
            readonly=readonly,
            max_budget_usd=max_budget_usd,
        )
    if runner == "gemini":
        return ["gemini", "-p"]
    if runner == "codex":
        return build_codex_argv(
            allowed_roots=allowed_roots,
            model=model or DEFAULT_CODEX_MODEL,
            effort=effort,
            permission_mode=permission_mode,
            readonly=readonly,
            strict_mcp=strict_mcp,
            disable_mcp_servers=disable_mcp_servers if strict_mcp else (),
            ephemeral=ephemeral,
            output_schema_path=output_schema_path,
            skip_git_repo_check=skip_git_repo_check,
            audit_log=audit_log,
            audit_agent="codex",
            audit_session=session_name,
        )
    if runner == "cmd":
        if not cmd_template or not cmd_template.strip():
            raise ValueError("--cmd-template is required when --runner=cmd.")
        argv = shlex.split(cmd_template)
        if not argv:
            raise ValueError("--cmd-template parsed to empty command.")
        return argv
    raise ValueError(f"Unsupported runner {runner!r}; choose from: claude, gemini, codex, cmd.")


_BOARD_LOCK = threading.Lock()
_GIT_WORKTREE_LOCK = threading.Lock()


def _append_board(board_path: Path, event: Mapping[str, Any]) -> None:
    line = json.dumps(dict(event), separators=(",", ":"), ensure_ascii=False) + "\n"
    with _BOARD_LOCK:
        board_path.parent.mkdir(parents=True, exist_ok=True)
        with open(board_path, "a", encoding="utf-8") as fh:
            fh.write(line)


def _git_worktree_changed_files(cwd: str, *, base_ref: str = "") -> list[str]:
    """Return uncommitted (porcelain v1 -z) and optional branch-committed changed files."""
    changed: list[str] = []
    seen: set[str] = set()

    def _add(p: str) -> None:
        norm = _norm_rel_path(p)
        if norm and norm not in seen:
            seen.add(norm)
            changed.append(norm)

    try:
        p1 = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain=v1", "-z"],
            capture_output=True,
            text=False,
            timeout=10,
        )
        if p1.returncode == 0 and p1.stdout:
            tokens = p1.stdout.split(b"\x00")
            i = 0
            while i < len(tokens):
                rec = tokens[i]
                if len(rec) >= 4:
                    xy = rec[:2].decode("ascii", errors="replace")
                    path_str = rec[3:].decode("utf-8", errors="replace")
                    _add(path_str)
                    # Renames/copies emit an extra NUL-terminated source path right after
                    if ("R" in xy or "C" in xy) and (i + 1) < len(tokens):
                        _add(tokens[i + 1].decode("utf-8", errors="replace"))
                        i += 1
                i += 1
        if base_ref:
            p2 = subprocess.run(
                ["git", "-C", cwd, "diff", "--name-only", "-z", f"{base_ref}..HEAD"],
                capture_output=True,
                text=False,
                timeout=10,
            )
            if p2.returncode == 0 and p2.stdout:
                for raw_p in p2.stdout.split(b"\x00"):
                    if raw_p:
                        _add(raw_p.decode("utf-8", errors="replace"))
    except (OSError, subprocess.SubprocessError):
        return changed
    return changed


def _extract_worker_telemetry(ev: Mapping[str, Any]) -> dict[str, Any]:
    """Return normalized per-worker telemetry dict across Claude, Codex, and legacy boards."""
    for key in ("runner_telemetry", "claude_telemetry", "codex_telemetry"):
        val = ev.get(key)
        if isinstance(val, dict) and val:
            return val
    return {}


def _slice_latest_run_events(events: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return events belonging to the latest `plan` run in `board.jsonl` (preserving legacy boards)."""
    last_plan_idx = -1
    for idx, ev in enumerate(events):
        if ev.get("event") == "plan":
            last_plan_idx = idx
    if last_plan_idx <= 0:
        return list(events)
    return list(events[last_plan_idx:])


def build_relay_baton(state_dir: str | Path) -> dict[str, Any]:
    """Aggregate a Tag-Team run's `board.jsonl` into a compact `<600`-tok handoff baton.

    Checks Ch. 10 disjoint write integrity AND post-run write-scope compliance against each
    worker's `owned_paths`, sums live Claude/Codex token/cache/cost telemetry accurately
    (including `cache_creation_tokens` in denominator and normalized Codex uncached vs
    cached input tokens), and writes `baton.md` + `baton.json`.
    """
    sdir = Path(state_dir)
    board_path = sdir / "board.jsonl"
    if not board_path.is_file():
        raise FileNotFoundError(f"Tag-Team board not found: {board_path}")

    all_events = [json.loads(ln) for ln in board_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    events = _slice_latest_run_events(all_events)
    plan_ev = next((e for e in events if e.get("event") == "plan"), {})
    raw_done_evs = [e for e in events if e.get("event") == "worker_done"]

    # Audacity `UndoPush::CONSOLIDATE`: sum telemetry across all attempts while folding
    # consecutive retry events for the same `worker_id` into one latest net baton row.
    tot_in = 0
    tot_cache_read = 0
    tot_cache_create = 0
    tot_out = 0
    tot_cost = 0.0
    runners_seen: set[str] = set()
    attempts_by_wid: dict[str, int] = {}
    latest_done_by_wid: dict[str, dict[str, Any]] = {}
    wid_order: list[str] = []
    for ev in raw_done_evs:
        wid = str(ev.get("worker_id", ""))
        if wid not in latest_done_by_wid:
            wid_order.append(wid)
        attempts_by_wid[wid] = attempts_by_wid.get(wid, 0) + 1
        latest_done_by_wid[wid] = ev
        w_tel = _extract_worker_telemetry(ev)
        if w_tel:
            r_name = str(w_tel.get("runner") or ("codex" if ev.get("codex_telemetry") else "claude"))
            runners_seen.add(r_name)
        tot_in += int(w_tel.get("input_tokens", 0) or 0)
        tot_cache_read += int(w_tel.get("cache_read_tokens", 0) or 0)
        tot_cache_create += int(w_tel.get("cache_creation_tokens", 0) or 0)
        tot_out += int(w_tel.get("output_tokens", 0) or 0)
        tot_cost += float(w_tel.get("total_cost_usd", 0.0) or 0.0)

    # OpenMC slot-addressed merge: order by (stage, worker_id), NEVER board arrival order,
    # so reruns emit a byte-identical `baton.md` (keeps the downstream KV prefix cache warm).
    def _slot(wid: str) -> tuple[int, str]:
        try:
            return (int(latest_done_by_wid[wid].get("stage", 0) or 0), wid)
        except (TypeError, ValueError):
            return (0, wid)

    done_evs = [latest_done_by_wid[w] for w in sorted(wid_order, key=_slot)]
    consolidated_retries = sum(max(0, c - 1) for c in attempts_by_wid.values())

    file_writers: dict[str, list[str]] = {}
    out_of_scope: dict[str, list[str]] = {}
    unverified_writable: list[str] = []
    worker_rows: list[dict[str, Any]] = []
    plan_writable = plan_ev.get("readonly") is False

    for ev in done_evs:
        wid = str(ev.get("worker_id", ""))
        wt = ev.get("worktree")
        base_sha = str(ev.get("base_sha", ""))
        owned = {_norm_rel_path(p) for p in (ev.get("owned_paths") or ())}
        if "changed_files" in ev and isinstance(ev["changed_files"], list):
            dirty = [_norm_rel_path(p) for p in ev["changed_files"]]
        elif wt and os.path.isdir(wt):
            dirty = _git_worktree_changed_files(wt, base_ref=base_sha)
        else:
            dirty = []
            if plan_writable and ev.get("ok"):
                unverified_writable.append(wid)
        for f in dirty:
            file_writers.setdefault(f, []).append(wid)
            if owned and f not in owned:
                out_of_scope.setdefault(wid, []).append(f)
        w_tel = _extract_worker_telemetry(ev)
        worker_rows.append(
            {
                "worker_id": wid,
                "stage": _slot(wid)[0],
                "attempts": attempts_by_wid.get(wid, 1),
                "ok": bool(ev.get("ok", False)),
                "exit_code": int(ev.get("exit_code", -1)),
                "duration_s": float(ev.get("duration_s", 0.0)),
                "session_id": str(w_tel.get("session_id") or w_tel.get("thread_id") or ""),
                "cache_hit_pct": float(w_tel.get("cache_hit_pct", 0.0)),
                "cost_usd": float(w_tel.get("total_cost_usd", 0.0)),
                "worktree": wt,
                "dirty_files": dirty,
                "summary": str(ev.get("summary_excerpt", ""))[:260],
            }
        )

    overlaps = {f: ws for f, ws in sorted(file_writers.items()) if len(ws) >= 2}
    out_of_scope = dict(sorted(out_of_scope.items()))
    try:
        expected_workers = int(plan_ev.get("workers", 0) or 0)
    except (TypeError, ValueError):
        expected_workers = 0
    missing_worker_count = max(0, expected_workers - len(worker_rows))
    denom = tot_in + tot_cache_read + tot_cache_create
    agg_cache_pct = round(100.0 * tot_cache_read / denom, 1) if denom > 0 else 0.0

    plan_runner = str(plan_ev.get("runner") or "")
    if runners_seen == {"codex"} or (not runners_seen and plan_runner == "codex"):
        tel_label = "CODEX TELEMETRY"
    elif plan_runner == "triad" and runners_seen == {"claude", "codex"}:
        tel_label = "TRIAD TELEMETRY (claude+codex)"
    elif not runners_seen or runners_seen == {"claude"}:
        tel_label = "CLAUDE TELEMETRY"
    else:
        tel_label = "RUNNER TELEMETRY"

    if overlaps:
        disjoint_status = f"COLLISION on {sorted(overlaps)}"
    elif unverified_writable:
        disjoint_status = f"UNVERIFIED (writable without isolated worktree: {unverified_writable})"
    else:
        disjoint_status = "CLEAN (0 overlaps)"

    lines = [
        f"# PRISM TAG-TEAM RELAY BATON | run={plan_ev.get('run_id', sdir.name)} | workers={len(worker_rows)}",
        f"# BRIEF COMPRESSION: {plan_ev.get('raw_tokens', 0):,} raw -> {plan_ev.get('brief_tokens', 0):,} brief",
        f"# {tel_label}: in={tot_in:,} cache_create={tot_cache_create:,} cache_read={tot_cache_read:,} ({agg_cache_pct:.1f}% hit) out={tot_out:,} cost=${tot_cost:.4f}",
        f"# CH.10 DISJOINT CHECK: {disjoint_status}",
    ]
    if out_of_scope:
        lines.append(f"# OWNERSHIP SCOPE VIOLATION: {out_of_scope}")
    if missing_worker_count:
        lines.append(
            f"# LOST WORKERS: {missing_worker_count} of {expected_workers} planned workers never reported worker_done"
        )
    for r in worker_rows:
        sid_s = f" resume={r['session_id'][:12]}" if r["session_id"] else ""
        dirty_s = f" dirty={len(r['dirty_files'])}" if r["dirty_files"] else ""
        lines.append(
            f"- [{'OK' if r['ok'] else 'FAIL'}] {r['worker_id']} ({r['duration_s']}s{sid_s}{dirty_s}): {r['summary']}"
        )
    baton_md = "\n".join(lines) + "\n"
    baton_obj: dict[str, Any] = {
        "ok": (
            all(r["ok"] for r in worker_rows)
            and not overlaps
            and not out_of_scope
            and not missing_worker_count
            and not unverified_writable
        ),
        "run_id": plan_ev.get("run_id", sdir.name),
        "workers": worker_rows,
        "expected_workers": expected_workers,
        "missing_worker_count": missing_worker_count,
        "consolidated_retries": consolidated_retries,
        "overlapping_writes": overlaps,
        "out_of_scope_writes": out_of_scope,
        "unverified_writable_workers": unverified_writable,
        "telemetry": {
            "input_tokens": tot_in,
            "cache_creation_tokens": tot_cache_create,
            "cache_read_tokens": tot_cache_read,
            "output_tokens": tot_out,
            "cache_hit_pct": agg_cache_pct,
            "total_cost_usd": round(tot_cost, 6),
        },
        "baton_tokens": estimate_tokens(baton_md),
        "baton_md": baton_md,
    }
    (sdir / "baton.md").write_text(baton_md, encoding="utf-8")
    (sdir / "baton.json").write_text(json.dumps(baton_obj, indent=2) + "\n", encoding="utf-8")
    return baton_obj


def inspect_tag_team_status(state_dir: str | Path) -> dict[str, Any]:
    """Read-only live status inspector for a Tag-Team run's `board.jsonl`."""
    sdir = Path(state_dir)
    board_path = sdir / "board.jsonl"
    if not board_path.is_file():
        raise FileNotFoundError(f"Tag-Team board not found: {board_path}")
    all_events = [json.loads(ln) for ln in board_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    events = _slice_latest_run_events(all_events)
    plan_ev = next((e for e in events if e.get("event") == "plan"), {})
    started = {e["worker_id"]: e for e in events if e.get("event") == "worker_start"}
    done = {e["worker_id"]: e for e in events if e.get("event") == "worker_done"}
    summary = next((e for e in reversed(events) if e.get("event") == "summary"), None)
    workers = []
    for wid in sorted(set(started) | set(done)):
        st_ev = started.get(wid, {})
        dn_ev = done.get(wid)
        w_tel = _extract_worker_telemetry(dn_ev) if dn_ev else None
        workers.append(
            {
                "worker_id": wid,
                "state": ("done" if dn_ev["ok"] else "failed") if dn_ev else "running",
                "cwd": st_ev.get("cwd"),
                "duration_s": dn_ev.get("duration_s") if dn_ev else None,
                "runner_telemetry": w_tel or None,
                "claude_telemetry": dn_ev.get("claude_telemetry") if dn_ev else None,
                "codex_telemetry": dn_ev.get("codex_telemetry") if dn_ev else None,
            }
        )
    return {
        "ok": True,
        "run_id": plan_ev.get("run_id", sdir.name),
        "finished": summary is not None,
        "all_ok": bool(summary.get("ok")) if summary else None,
        "workers": workers,
    }


def _resolve_triad_models(
    model: str | None,
    claude_model: str | None,
    codex_model: str | None,
) -> tuple[str | None, str]:
    """Resolve `(claude_model, codex_model)` for `runner='triad'` (defaulting Codex to GPT-6.3 Astra)."""
    cm = claude_model
    xm = codex_model
    if model:
        if "," in model:
            left, right = [p.strip() or None for p in model.split(",", 1)]
            cm = cm or left
            xm = xm or right
        elif model.strip().lower() in ("astra", "gpt-6.3-astra", "sol", "gpt-6.3-sol"):
            xm = xm or model.strip()
        else:
            cm = cm or model.strip()
    return cm, resolve_codex_model(xm)


def run_tag_team(
    plan: TagTeamPlan,
    *,
    runner: str = "triad",
    cmd_template: str | None = None,
    execute: bool = False,
    concurrency: int = 3,
    timeout_seconds: int = 300,
    worktree_base: str | Path | None = None,
    state_dir: str | Path | None = None,
    model: str | None = None,
    claude_model: str | None = None,
    codex_model: str | None = None,
    effort: str | None = None,
    permission_mode: str | None = None,
    readonly: bool | None = None,
    max_budget_usd: float | None = None,
    strict_mcp: bool = True,
    ephemeral: bool = False,
    output_schema_path: str | Path | None = None,
    skip_git_repo_check: bool = False,
    rollback_on_fail: bool = False,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Execute (or dry-run) a `TagTeamPlan` with auto-wired `prism-mcp` + live telemetry.

    Defaults to **dry-run** (`execute=False`): zero subprocesses spawned, zero worktrees created.
    - When `runner="triad"` (default): coordinates BOTH `claude` AND `codex` (GPT-6.3 Astra)
      in parallel alongside the orchestrating agent — alternating across multi-worker shards
      or fanning out a single read-only audit shard to BOTH Claude and Astra so Astra is never dropped.
    - When `runner="claude"`, wires `--mcp-config <worker.mcp.json> --strict-mcp-config`
      so Claude only loads the lean `3,860 B` `prism-mcp` schema confined to that worker's root.
    - When `runner="codex"`, wires inline `-c mcp_servers.prism.*` TOML overrides confined
      to that worker's root (defaulting to `gpt-6.3-astra`), disables unrelated `~/.codex/config.toml`
      MCP servers under `strict_mcp=True`, writes `<worker>.codex.mcp.toml`, and parses
      `codex exec --json` JSONL telemetry into `board.jsonl`.
    """
    wt_root: Path | None = validate_worktree_base(worktree_base, repo_root=plan.root) if worktree_base is not None else None
    eff_readonly = bool(readonly) if readonly is not None else (wt_root is None and permission_mode in (None, "plan", "dontAsk"))
    eff_perm = permission_mode or ("acceptEdits" if wt_root is not None else "dontAsk")
    # Under strict_mcp=True, Codex uses --ignore-user-config directly (no redundant user-config disables needed).
    codex_disable_mcps: tuple[str, ...] = ()
    if runner == "triad":
        eff_claude_model, eff_codex_model = _resolve_triad_models(model, claude_model, codex_model)
    elif runner == "codex":
        eff_claude_model = None
        eff_codex_model = resolve_codex_model(codex_model or model)
    else:
        eff_claude_model = claude_model or model
        eff_codex_model = resolve_codex_model(codex_model)

    exec_workers: list[tuple[TagTeamWorkerPlan, str]]
    if runner == "triad":
        if len(plan.workers) == 1 and eff_readonly:
            w0 = plan.workers[0]
            exec_workers = [
                (replace(w0, worker_id=f"{w0.worker_id}-claude"), "claude"),
                (replace(w0, worker_id=f"{w0.worker_id}-codex"), "codex"),
            ]
        else:
            exec_workers = [
                (w, "claude" if (idx % 2 == 0) else "codex")
                for idx, w in enumerate(plan.workers)
            ]
    else:
        exec_workers = [(w, runner) for w in plan.workers]

    def _preview_for(w_runner: str) -> list[str]:
        eff_skip_git = bool(skip_git_repo_check) or (
            w_runner == "codex" and eff_readonly and not _is_inside_git_repo(plan.root)
        )
        return _resolve_runner_argv(
            w_runner,
            cmd_template=cmd_template,
            mcp_config_path="<state_dir>/<worker_id>.mcp.json" if w_runner == "claude" else None,
            allowed_roots=[plan.root] if w_runner == "codex" else None,
            strict_mcp=strict_mcp,
            disable_mcp_servers=codex_disable_mcps,
            session_name=f"{plan.run_id}:<worker_id>",
            model=eff_codex_model if w_runner == "codex" else eff_claude_model,
            effort=effort,
            permission_mode=eff_perm,
            readonly=eff_readonly,
            max_budget_usd=max_budget_usd,
            ephemeral=ephemeral,
            output_schema_path=output_schema_path,
            skip_git_repo_check=eff_skip_git,
        )

    sample_mcp_cfg = build_prism_mcp_config([plan.root])
    sample_codex_toml = build_prism_codex_mcp_toml([plan.root]) if runner in ("codex", "triad") else None
    if runner == "triad":
        preview_by_runner = {"claude": _preview_for("claude"), "codex": _preview_for("codex")}
        preview_argv: Any = preview_by_runner
    else:
        preview_by_runner = {runner: _preview_for(runner)}
        preview_argv = preview_by_runner[runner]

    if not execute:
        dry_res: dict[str, Any] = {
            "ok": True,
            "mode": "dry_run",
            "run_id": plan.run_id,
            "runner": runner,
            "model": (
                {"claude": eff_claude_model, "codex": eff_codex_model}
                if runner == "triad"
                else (eff_codex_model if runner == "codex" else eff_claude_model)
            ),
            "runner_argv_preview": preview_argv,
            "prism_mcp_config_preview": sample_mcp_cfg,
            "worktree_base": str(wt_root) if wt_root else None,
            "permission_mode": eff_perm,
            "delay_lines_required": plan.delay_lines_required,
            "raw_tokens_total": plan.raw_tokens_total,
            "brief_tokens_total": plan.brief_tokens_total,
            "compression_ratio": plan.compression_ratio,
            "savings_pct": plan.savings_pct,
            "workers": [
                {
                    "worker_id": w.worker_id,
                    "runner": w_runner,
                    "model": eff_codex_model if w_runner == "codex" else eff_claude_model,
                    "stage": w.stage,
                    "role": w.role,
                    "owned_paths": w.owned_paths,
                    "brief_tokens": w.brief_tokens,
                    "cmd": preview_by_runner[w_runner],
                }
                for w, w_runner in exec_workers
            ],
        }
        if runner == "triad":
            dry_res["triad_runners"] = sorted({w_runner for _, w_runner in exec_workers})
        if sample_codex_toml is not None:
            dry_res["codex_mcp_toml_preview"] = sample_codex_toml
        return dry_res

    base_state = Path(state_dir) if state_dir is not None else (Path(plan.root) / ".prism_tag_team" / plan.run_id)
    base_state.mkdir(parents=True, exist_ok=True)
    board_path = base_state / "board.jsonl"
    _append_board(
        board_path,
        {
            "ts": time.time(),
            "event": "plan",
            "run_id": plan.run_id,
            "runner": runner,
            "readonly": eff_readonly,
            "workers": len(exec_workers),
            "delay_lines": plan.delay_lines_required,
            "raw_tokens": plan.raw_tokens_total,
            "brief_tokens": plan.brief_tokens_total,
        },
    )

    def _run_one(w: TagTeamWorkerPlan, w_runner: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        cwd = plan.root
        wt_path: Path | None = None
        wt_created = False
        base_sha = ""
        worker_tel: dict[str, Any] | None = None
        summary_excerpt = ""
        audit_log_path = base_state / f"{w.worker_id}.prism_audit.jsonl"
        w_model = eff_codex_model if w_runner == "codex" else eff_claude_model

        def _finish(res_dict: dict[str, Any]) -> dict[str, Any]:
            res_dict.setdefault("runner", w_runner)
            res_dict.setdefault("model", w_model)
            if rollback_on_fail and not res_dict.get("ok") and wt_created and wt_path is not None and wt_path.is_dir():
                tx = WorktreeTransactionScope(wt_path, base_sha=base_sha, enabled=True)
                res_dict["rolled_back"] = tx.rollback()
            prism_audit_summary: dict[str, Any] | None = None
            if audit_log_path.is_file():
                try:
                    prism_audit_summary = summarize_audit_log(audit_log_path)
                    res_dict["prism_audit"] = prism_audit_summary
                except Exception:
                    prism_audit_summary = None
            board_rec: dict[str, Any] = {
                "ts": time.time(),
                "event": "worker_done",
                "run_id": plan.run_id,
                "worker_id": w.worker_id,
                "runner": w_runner,
                "model": w_model,
                "stage": w.stage,
                "owned_paths": w.owned_paths,
                "base_sha": base_sha,
                "ok": res_dict["ok"],
                "exit_code": res_dict["exit_code"],
                "duration_s": res_dict["duration_s"],
                "worktree": res_dict.get("worktree"),
                "rolled_back": bool(res_dict.get("rolled_back", False)),
                "summary_excerpt": summary_excerpt,
            }
            if prism_audit_summary is not None:
                board_rec["prism_audit"] = prism_audit_summary
            if worker_tel is not None:
                tel_clean = {k: v for k, v in worker_tel.items() if k != "result_text"}
                if prism_audit_summary is not None:
                    tel_clean["prism_mcp_calls"] = max(
                        int(tel_clean.get("prism_mcp_calls") or 0),
                        int(prism_audit_summary.get("prism_mcp_calls") or 0),
                    )
                    tel_clean["prism_pdn_trip"] = prism_audit_summary.get("pdn_trip", "")
                    tel_clean["prism_audit_head_sha256"] = prism_audit_summary.get("head_sha256", "")
                board_rec["runner_telemetry"] = tel_clean
                if w_runner == "claude":
                    board_rec["claude_telemetry"] = tel_clean
                elif w_runner == "codex":
                    board_rec["codex_telemetry"] = tel_clean
            _append_board(board_path, board_rec)
            return res_dict

        if wt_root is not None:
            try:
                with _GIT_WORKTREE_LOCK:
                    wt_root.mkdir(parents=True, exist_ok=True)
                    cand_wt = wt_root / f"{plan.run_id}-{w.worker_id}"
                    branch = f"tag-team/{plan.run_id}/{w.worker_id}"
                    sha_p = subprocess.run(["git", "-C", plan.root, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
                    if sha_p.returncode == 0:
                        base_sha = sha_p.stdout.strip()
                    wt_proc = subprocess.run(
                        ["git", "-C", plan.root, "worktree", "add", "-b", branch, str(cand_wt), "HEAD"],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
            except Exception as exc:
                summary_excerpt = f"worktree add error: {type(exc).__name__}: {exc}"[:240]
                return _finish({
                    "worker_id": w.worker_id,
                    "stage": w.stage,
                    "role": w.role,
                    "owned_paths": w.owned_paths,
                    "worktree": None,
                    "ok": False,
                    "exit_code": 1,
                    "error": summary_excerpt,
                    "duration_s": round(time.perf_counter() - t0, 2),
                })
            if wt_proc.returncode != 0:
                summary_excerpt = f"worktree add failed: {(wt_proc.stderr or wt_proc.stdout).strip()[:240]}"
                return _finish({
                    "worker_id": w.worker_id,
                    "stage": w.stage,
                    "role": w.role,
                    "owned_paths": w.owned_paths,
                    "worktree": None,
                    "ok": False,
                    "exit_code": wt_proc.returncode,
                    "error": summary_excerpt,
                    "duration_s": round(time.perf_counter() - t0, 2),
                })
            wt_path = cand_wt
            wt_created = True
            cwd = str(wt_path)

        mcp_cfg_path: Path | None = None
        worker_session_label = f"{plan.run_id}:{w.worker_id}"
        if w_runner == "claude":
            mcp_cfg = build_prism_mcp_config(
                [cwd],
                audit_log=audit_log_path,
                audit_model=w_model or "",
                audit_agent="claude",
                audit_session=worker_session_label,
            )
            mcp_cfg_path = base_state / f"{w.worker_id}.mcp.json"
            mcp_cfg_path.write_text(json.dumps(mcp_cfg, indent=2) + "\n", encoding="utf-8")
        elif w_runner == "codex":
            mcp_cfg_path = base_state / f"{w.worker_id}.codex.mcp.toml"
            mcp_cfg_path.write_text(
                build_prism_codex_mcp_toml(
                    [cwd],
                    audit_log=audit_log_path,
                    audit_model=eff_codex_model,
                    audit_agent="codex",
                    audit_session=worker_session_label,
                ),
                encoding="utf-8",
            )

        eff_skip_git = bool(skip_git_repo_check) or (
            w_runner == "codex" and eff_readonly and not _is_inside_git_repo(cwd)
        )
        worker_argv = _resolve_runner_argv(
            w_runner,
            cmd_template=cmd_template,
            mcp_config_path=mcp_cfg_path if w_runner == "claude" else None,
            allowed_roots=[cwd] if w_runner == "codex" else None,
            strict_mcp=strict_mcp,
            disable_mcp_servers=codex_disable_mcps,
            session_name=worker_session_label,
            model=w_model,
            effort=effort,
            permission_mode=eff_perm,
            readonly=eff_readonly,
            max_budget_usd=max_budget_usd,
            ephemeral=ephemeral,
            output_schema_path=output_schema_path,
            skip_git_repo_check=eff_skip_git,
            audit_log=audit_log_path if w_runner == "codex" else None,
        )

        (base_state / f"{w.worker_id}.brief.md").write_text(w.brief_text, encoding="utf-8")
        _append_board(board_path, {"ts": time.time(), "event": "worker_start", "worker_id": w.worker_id, "runner": w_runner, "cwd": cwd})

        try:
            proc = subprocess.Popen(
                worker_argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                text=True,
                start_new_session=True,
            )
            try:
                stdout_txt, stderr_txt = proc.communicate(input=w.brief_text, timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                # Kill entire process group so prism-mcp grandchild never holds pipes open
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    proc.kill()
                try:
                    part_out, part_err = proc.communicate(timeout=5)
                except Exception:
                    part_out, part_err = "", ""
                (base_state / f"{w.worker_id}.raw.log").write_text(
                    (part_out or "") + ("\n--- STDERR ---\n" + part_err if part_err else ""),
                    encoding="utf-8",
                )
                # Preserve completed-turn telemetry from partial stdout on timeout so spend is never undercounted
                if w_runner == "claude" and part_out:
                    worker_tel = parse_claude_json_output(part_out)
                elif w_runner == "codex" and part_out:
                    worker_tel = parse_codex_jsonl_output(part_out, model=eff_codex_model)
                summary_excerpt = f"Timed out after {timeout_seconds}s"
                timeout_res: dict[str, Any] = {
                    "worker_id": w.worker_id,
                    "runner": w_runner,
                    "model": w_model,
                    "stage": w.stage,
                    "role": w.role,
                    "owned_paths": w.owned_paths,
                    "worktree": str(wt_path) if wt_path else None,
                    "ok": False,
                    "exit_code": 124,
                    "error": summary_excerpt,
                    "duration_s": round(time.perf_counter() - t0, 2),
                }
                if worker_tel is not None:
                    tel_clean = {k: v for k, v in worker_tel.items() if k != "result_text"}
                    timeout_res["runner_telemetry"] = tel_clean
                    if w_runner == "claude":
                        timeout_res["claude_telemetry"] = tel_clean
                    elif w_runner == "codex":
                        timeout_res["codex_telemetry"] = tel_clean
                return _finish(timeout_res)

            if w_runner == "claude":
                worker_tel = parse_claude_json_output(stdout_txt or "")
            elif w_runner == "codex":
                worker_tel = parse_codex_jsonl_output(stdout_txt or "", model=eff_codex_model)
            raw_out = (
                worker_tel["result_text"]
                if (worker_tel and worker_tel.get("result_text"))
                else ((stdout_txt or "") + ("\n--- STDERR ---\n" + stderr_txt if stderr_txt else ""))
            )
            (base_state / f"{w.worker_id}.raw.log").write_text(
                (stdout_txt or "") + ("\n--- STDERR ---\n" + stderr_txt if stderr_txt else ""),
                encoding="utf-8",
            )
            comp_log = compress_log(raw_out, kind="auto", max_tokens=600)
            summary_excerpt = " ".join(comp_log["output"].splitlines()[:3])[:260]
            missing_structured = w_runner in ("claude", "codex") and worker_tel is None
            declared_fault = bool(_WORKER_FAULT_RE.search(raw_out or ""))
            worker_ok = (
                proc.returncode == 0
                and not missing_structured
                and not (worker_tel and worker_tel.get("is_error"))
                and not declared_fault
            )
            res: dict[str, Any] = {
                "worker_id": w.worker_id,
                "runner": w_runner,
                "model": w_model,
                "stage": w.stage,
                "role": w.role,
                "owned_paths": w.owned_paths,
                "worktree": str(wt_path) if wt_path else None,
                "mcp_config": str(mcp_cfg_path) if mcp_cfg_path else None,
                "ok": worker_ok,
                "verdict": "FAULT" if declared_fault else None,
                "exit_code": proc.returncode,
                "duration_s": round(time.perf_counter() - t0, 2),
                "raw_log_tokens": comp_log["raw_tokens"],
                "compressed_log_tokens": comp_log["compressed_tokens"],
                "log_ratio": comp_log["compression_ratio"],
                "compressed_log": comp_log["output"],
            }
            if worker_tel is not None:
                tel_clean = {k: v for k, v in worker_tel.items() if k != "result_text"}
                res["runner_telemetry"] = tel_clean
                if w_runner == "claude":
                    res["claude_telemetry"] = tel_clean
                elif w_runner == "codex":
                    res["codex_telemetry"] = tel_clean
            return _finish(res)
        except FileNotFoundError:
            summary_excerpt = f"Runner executable not found: {worker_argv[0]!r}"
            return _finish({
                "worker_id": w.worker_id,
                "stage": w.stage,
                "role": w.role,
                "owned_paths": w.owned_paths,
                "worktree": str(wt_path) if wt_path else None,
                "ok": False,
                "exit_code": 127,
                "error": summary_excerpt,
                "duration_s": round(time.perf_counter() - t0, 2),
            })
        except Exception as exc:
            summary_excerpt = f"Worker exception: {type(exc).__name__}: {exc}"[:240]
            return _finish({
                "worker_id": w.worker_id,
                "stage": w.stage,
                "role": w.role,
                "owned_paths": w.owned_paths,
                "worktree": str(wt_path) if wt_path else None,
                "ok": False,
                "exit_code": 1,
                "error": summary_excerpt,
                "duration_s": round(time.perf_counter() - t0, 2),
            })

    results: list[dict[str, Any]] = []
    stages = sorted({w.stage for w, _ in exec_workers})
    max_par = max(1, min(8, concurrency))
    halted_stage: int | None = None

    def _is_cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    def _run_unless_cancelled(item: tuple[TagTeamWorkerPlan, str]) -> dict[str, Any] | None:
        # QGIS-style partial cancel: a queued worker that has not started is skipped outright.
        return None if _is_cancelled() else _run_one(item[0], item[1])

    cancelled = False
    for st in stages:
        if _is_cancelled():
            cancelled = True
            break
        stage_workers = [item for item in exec_workers if item[0].stage == st]
        stage_res: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=min(max_par, len(stage_workers))) as pool:
            futs = [pool.submit(_run_unless_cancelled, item) for item in stage_workers]
            for fut in as_completed(futs):
                res = fut.result()
                if res is not None:
                    stage_res.append(res)
        results.extend(stage_res)
        # Only a cancel that actually skipped work counts (a late set after the last stage is a no-op).
        if _is_cancelled() and len(results) < len(exec_workers):
            cancelled = True
            break
        # Gate Stage N+1 on Stage N succeeding (enforces depends_on!)
        if not all(r["ok"] for r in stage_res):
            halted_stage = st
            break

    results.sort(key=lambda r: (r["stage"], r["worker_id"]))
    baton = build_relay_baton(base_state)
    all_ok = (len(results) == len(exec_workers)) and all(r["ok"] for r in results) and baton["ok"]
    _append_board(
        board_path,
        {
            "ts": time.time(),
            "event": "summary",
            "run_id": plan.run_id,
            "ok": all_ok,
            "completed": len(results),
            "halted_stage": halted_stage,
            "cancelled": cancelled,
        },
    )
    return {
        "ok": all_ok,
        "mode": "exec",
        "run_id": plan.run_id,
        "board_path": str(board_path),
        "baton_path": str(base_state / "baton.md"),
        "halted_stage": halted_stage,
        "cancelled": cancelled,
        "completed_workers": [r["worker_id"] for r in results],
        "delay_lines_required": plan.delay_lines_required,
        "raw_tokens_total": plan.raw_tokens_total,
        "brief_tokens_total": plan.brief_tokens_total,
        "compression_ratio": plan.compression_ratio,
        "savings_pct": plan.savings_pct,
        "telemetry": baton["telemetry"],
        "overlapping_writes": baton["overlapping_writes"],
        "out_of_scope_writes": baton["out_of_scope_writes"],
        "results": results,
    }


run_swarm = run_tag_team


def _format_plan_table(plan: TagTeamPlan) -> str:
    bf = plan.bformat_summary
    vbap = ", ".join(f"{Path(r['file']).name}:{r['power_pct']:.0f}%" for r in bf.get("vbap_triplet", ()))
    lines = [
        f"PRISM TAG-TEAM PLAN | {plan.run_id} | files={plan.total_files} | workers={len(plan.workers)} | delay_lines=min(M,N)={plan.delay_lines_required}",
        f"  Task:    {plan.task}",
        f"  Tokens:  {plan.raw_tokens_total:,} raw -> {plan.brief_tokens_total:,} brief ({plan.compression_ratio:.2f}x, {plan.savings_pct:.1f}% saved)",
        f"  B-Field: W={bf['W']} X={bf['X']:+} Y={bf['Y']:+} Z={bf['Z']:+} diff={bf['diffuseness']} | VBAP=[{vbap}]",
        f"  IMD:     splits_applied={plan.imd_splits_applied}",
    ]
    if plan.lambdaphone_focus:
        lf = plan.lambdaphone_focus
        ch_s = "+".join(lf.get("channels") or ()) or "fallback"
        lines.append(
            f"  Focus:   N-Lambdaphone {lf.get('selected_files', plan.total_files)}/{lf.get('scanned_files', plan.total_files)} "
            f"files ({ch_s}, cochange_commits={lf.get('cochange_commits', 0)})"
        )
    lines.append("  Shards (disjoint write ownership + auto prism-mcp confinement):")
    for w in plan.workers:
        dep = f" after={','.join(w.depends_on)}" if w.depends_on else ""
        lines.append(
            f"    [S{w.stage}{dep}] {w.worker_id:<28} | {w.raw_tokens:>6,} -> {w.brief_tokens:>5,} tok ({w.compression_ratio:>5.2f}x) "
            f"| imd={w.imd_severity}({w.imd_risk:.2f}) | files={', '.join(w.owned_paths)}"
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tag-team",
        description="Zero-dependency Prism Tag-Team CLI: coordinate Claude + Gemini + Codex (GPT-6.3 Astra) over prism-mcp with Ambisonics/VBAP + IMD isolation.",
    )
    sub = parser.add_subparsers(dest="subcmd", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", default=".", help="Allowed repository root directory.")
        p.add_argument("--paths", nargs="+", required=True, help="Target files or directories inside --root.")
        p.add_argument("--task", required=True, help="High-level Tag-Team objective.")
        p.add_argument("--workers", type=int, default=3, help="Target worker count (1-8, default 3).")
        p.add_argument("--budget", type=int, default=1600, help="Per-worker brief token budget (default 1600).")
        p.add_argument("--max-rounds", type=int, default=2, help="Per-worker circuit-breaker round cap (default 2).")
        p.add_argument("--max-files", type=int, default=20, help="Max target files discovered inside --paths (default 20).")
        p.add_argument("--focus", dest="focus", action="store_true", default=None, help="Force N-Lambdaphone task focusing over target files.")
        p.add_argument("--no-focus", dest="focus", action="store_false", help="Disable automatic N-Lambdaphone focusing on large directories.")
        p.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_plan = sub.add_parser("plan", help="Dry-run Ambisonics/VBAP spatial sharding + IMD isolation DAG.")
    _add_common(p_plan)
    p_plan.add_argument("--out", default=None, help="Optional path to write Tag-Team plan JSON manifest.")

    p_brief = sub.add_parser("brief", help="Render compressed per-worker Prism briefs (read-only).")
    _add_common(p_brief)
    p_brief.add_argument("--worker", default=None, help="Optional single worker_id to print.")
    p_brief.add_argument("--out-dir", default=None, help="Optional directory to write <worker_id>.brief.md files.")

    p_run = sub.add_parser("run", help="Dispatch Triad (Claude + Codex/GPT-6.3 Astra) or single-runner Tag-Team via prism-mcp (dry-run unless --exec).")
    _add_common(p_run)
    p_run.add_argument("--runner", choices=("triad", "claude", "gemini", "codex", "cmd"), default="triad")
    p_run.add_argument("--cmd-template", default=None, help="Custom runner argv (required when --runner=cmd).")
    p_run.add_argument("--model", default=None, help="Model alias/name (Claude: sonnet/opus; Codex: astra/gpt-6.3-astra; Triad: 'opus,astra').")
    p_run.add_argument("--claude-model", default=None, help="Triad/Claude model override (e.g. opus, sonnet).")
    p_run.add_argument("--codex-model", default=None, help="Triad/Codex model override (default: astra -> gpt-6.3-astra).")
    p_run.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"), default=None)
    p_run.add_argument("--permission-mode", choices=("plan", "acceptEdits", "auto", "dontAsk"), default=None)
    p_run.add_argument("--readonly", action="store_true", help="Force read-only tool allowlist / Codex read-only sandbox.")
    p_run.add_argument("--max-budget-usd", type=float, default=None, help="Optional per-worker Claude USD cap.")
    p_run.add_argument("--no-strict-mcp", action="store_true", help="Allow other MCP servers alongside prism-mcp.")
    p_run.add_argument("--ephemeral", action="store_true", help="Codex: pass --ephemeral (do not persist session rollout files).")
    p_run.add_argument("--output-schema", default=None, help="Codex: optional JSON schema file path passed to --output-schema.")
    p_run.add_argument("--skip-git-repo-check", action="store_true", help="Codex: pass --skip-git-repo-check for non-git directories.")
    p_run.add_argument("--exec", dest="execute", action="store_true", help="Actually invoke runner subprocesses.")
    p_run.add_argument("--concurrency", type=int, default=3, help="Max parallel workers per stage (default 3).")
    p_run.add_argument("--timeout", type=int, default=300, help="Per-worker timeout in seconds (default 300).")
    p_run.add_argument("--worktree-base", default=None, help="Persistent non-/tmp base dir for isolated zero-.env git worktrees.")
    p_run.add_argument("--state-dir", default=None, help="Directory for board.jsonl, prism-mcp config, logs, and baton.md.")

    p_relay = sub.add_parser("relay", help="Build compact <600-tok Tag-Team handoff baton from a completed run dir.")
    p_relay.add_argument("--state-dir", required=True, help="Path to .prism_tag_team/<run_id> containing board.jsonl.")
    p_relay.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_status = sub.add_parser("status", help="Inspect live/completed Tag-Team status & runner telemetry from board.jsonl.")
    p_status.add_argument("--state-dir", required=True, help="Path to .prism_tag_team/<run_id> containing board.jsonl.")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_mcp = sub.add_parser("mcp-config", help="Print or write a hardened prism-mcp config (JSON for Claude, TOML for Codex).")
    p_mcp.add_argument("--root", action="append", required=True, help="Allowed repo root (repeatable).")
    p_mcp.add_argument("--format", choices=("json", "toml"), default="json", help="Output format: json (Claude) or toml (Codex).")
    p_mcp.add_argument("--out", default=None, help="Optional output file path.")

    args = parser.parse_args(argv)
    try:
        if args.subcmd == "mcp-config":
            if args.format == "toml":
                rendered = build_prism_codex_mcp_toml(args.root)
            else:
                cfg = build_prism_mcp_config(args.root)
                rendered = json.dumps(cfg, indent=2) + "\n"
            if args.out:
                Path(args.out).write_text(rendered, encoding="utf-8")
            else:
                sys.stdout.write(rendered)
            return 0

        if args.subcmd == "relay":
            baton = build_relay_baton(args.state_dir)
            if args.json:
                print(json.dumps(baton, indent=2))
            else:
                sys.stdout.write(baton["baton_md"])
            return 0 if baton["ok"] else 1

        if args.subcmd == "status":
            st = inspect_tag_team_status(args.state_dir)
            print(json.dumps(st, indent=2))
            return 0

        plan = plan_tag_team(
            root=args.root,
            targets=args.paths,
            task=args.task,
            workers=args.workers,
            budget_per_worker=args.budget,
            max_rounds=args.max_rounds,
            max_files=args.max_files,
            focus=args.focus,
        )
        if args.subcmd == "plan":
            payload = plan.to_dict(include_briefs=False)
            if args.out:
                Path(args.out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            if args.json:
                print(json.dumps(payload, indent=2))
            else:
                print(_format_plan_table(plan))
            return 0

        if args.subcmd == "brief":
            selected = [w for w in plan.workers if not args.worker or w.worker_id == args.worker]
            if not selected:
                sys.stderr.write(f"Unknown worker_id: {args.worker!r}\n")
                return 2
            if args.out_dir:
                out_d = Path(args.out_dir)
                out_d.mkdir(parents=True, exist_ok=True)
                for w in selected:
                    (out_d / f"{w.worker_id}.brief.md").write_text(w.brief_text, encoding="utf-8")
            if args.json:
                print(json.dumps(plan.to_dict(include_briefs=True), indent=2))
            else:
                for w in selected:
                    print(w.brief_text)
                    print("=" * 72)
            return 0

        res = run_tag_team(
            plan,
            runner=args.runner,
            cmd_template=args.cmd_template,
            execute=bool(args.execute),
            concurrency=args.concurrency,
            timeout_seconds=args.timeout,
            worktree_base=args.worktree_base,
            state_dir=args.state_dir,
            model=args.model,
            claude_model=args.claude_model,
            codex_model=args.codex_model,
            effort=args.effort,
            permission_mode=args.permission_mode,
            readonly=True if args.readonly else None,
            max_budget_usd=args.max_budget_usd,
            strict_mcp=not bool(args.no_strict_mcp),
            ephemeral=bool(args.ephemeral),
            output_schema_path=args.output_schema,
            skip_git_repo_check=bool(args.skip_git_repo_check),
        )
        if args.json or not args.execute:
            print(json.dumps(res, indent=2))
        else:
            tel = res.get("telemetry", {})
            print(
                f"PRISM TAG-TEAM EXEC | {res['run_id']} | runner={args.runner} | ok={res['ok']} | baton={res['baton_path']} "
                f"| cache_hit={tel.get('cache_hit_pct', 0.0)}% cost=${tel.get('total_cost_usd', 0.0):.4f}"
            )
            for r in res["results"]:
                w_tel = r.get("runner_telemetry") or r.get("claude_telemetry") or r.get("codex_telemetry") or {}
                c_s = f" cache={w_tel.get('cache_hit_pct', 0.0)}% ${w_tel.get('total_cost_usd', 0.0):.4f}" if w_tel else ""
                r_tag = f"[{r.get('runner', args.runner)}]"
                print(
                    f"  [S{r['stage']}]{r_tag:<8} {r['worker_id']:<28} | ok={r['ok']} exit={r['exit_code']} "
                    f"| {r['duration_s']}s{c_s} | log={r.get('raw_log_tokens', 0)}->{r.get('compressed_log_tokens', 0)}t"
                )
        return 0 if res["ok"] else 1
    except (SecurityError, ValueError, FileNotFoundError) as exc:
        sys.stderr.write(f"tag-team error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
