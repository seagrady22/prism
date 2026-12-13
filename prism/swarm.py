"""Zero-dependency DSP-grounded CLI Swarm Orchestrator (`prism-swarm`).

Uses Reiss & McPherson signal-processing primitives directly from `prism.dsp_fx` and
`prism.log_filter` to plan, compress, isolate, and dispatch multi-agent CLI swarms
(`claude -p`, `gemini`, `codex`, or custom local runners) with 100% Python stdlib:

  1. **Ch. 9 Ambisonics B-Format + 3D VBAP (`solve_vbap_3d`, `ambisonic_bformat_encode`)**:
     Decomposes target files into a shared omnidirectional `W` core (`@repo_ir`) plus
     orthogonal worker shards (`+Z` Contracts/Tests, `+X` Core Domain, `-Z` FFI/Native,
     `Y` Parity/Diffs) with constant-power weights (`sum g^2 = 1.0`).
  2. **Ch. 7 IMD Cross-Talk Isolation (`measure_imd_crosstalk`, Eq. 7.12-7.15)**:
     Detects non-harmonic high-slew mutation pairs landing in the same worker shard and
     splits them across isolated shards or sequential DAG stages to prevent rule bleed.
  3. **Ch. 10 Multi-Agent Delay-Line Theorem (`p. 247`, Fig. 10.3)**:
     Enforces strictly disjoint write ownership across parallel workers (`min(M, N)`
     isolated delay lines / zero-`.env` git worktrees, hard-refusing volatile `/tmp/`).
  4. **Safe by Default**:
     `plan` and `brief` are strictly read-only. `run` defaults to dry-run and only spawns
     subprocesses when `--exec` is explicitly provided; all worker output is compressed
     10x-40x via `prism.log_filter.compress_log` into an append-only `board.jsonl` ledger.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
import datetime
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

from prism.dsp_fx import (
    ambisonic_bformat_encode,
    build_repo_ir,
    measure_imd_crosstalk,
)
from prism.log_filter import compress_log
from prism.mcp_server import PrismMCPServer, SecurityError, _matches_deny_list
from prism.skeleton import estimate_tokens

__all__ = [
    "SwarmWorkerPlan",
    "SwarmPlan",
    "validate_worktree_base",
    "discover_target_paths",
    "plan_swarm",
    "render_worker_brief",
    "run_swarm",
    "main",
]

_CODE_EXTS: frozenset[str] = frozenset(
    {
        ".py", ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx",
        ".ts", ".tsx", ".js", ".jsx", ".mjs", ".rs", ".sql", ".md", ".sh",
    }
)
_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", "__pycache__", ".pytest_cache", ".mypy_cache",
        ".ruff_cache", "node_modules", ".venv", "venv", "dist", "build",
        ".prism_swarm", ".prism_hub", ".claude",
    }
)
_RUNNER_TEMPLATES: dict[str, list[str]] = {
    "claude": ["claude", "-p", "--output-format", "text"],
    "gemini": ["gemini", "-p"],
    "codex": ["codex", "exec", "-"],
}

_ROLE_SPECS: tuple[tuple[str, str, float, float], ...] = (
    ("core-domain", "+X(front-focus)+0Z(domain)", 0.0, 0.0),
    ("contracts-tests", "+X(front-focus)++Z(contracts/tests)", 0.0, 45.0),
    ("ffi-native", "+X(front-focus)+-Z(ffi/native)", 0.0, -45.0),
    ("parity-siblings", "Y(lateral-diff)+0Z(domain)", 60.0, 0.0),
)


@dataclass
class SwarmWorkerPlan:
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
class SwarmPlan:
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
    workers: list[SwarmWorkerPlan] = field(default_factory=list)

    def to_dict(self, *, include_briefs: bool = False) -> dict[str, Any]:
        workers_out = []
        for w in self.workers:
            d = asdict(w)
            if not include_briefs:
                d.pop("brief_text", None)
            workers_out.append(d)
        return {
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
            "workers": workers_out,
        }


def validate_worktree_base(worktree_base: str | Path) -> Path:
    """Refuse volatile temporary directories (`/tmp`, `/var/tmp`, system tempdir) for persistent worktrees."""
    resolved = Path(os.path.realpath(os.path.expanduser(str(worktree_base))))
    volatile_roots = {
        Path("/tmp"),
        Path("/private/tmp"),
        Path("/var/tmp"),
        Path("/private/var/tmp"),
        Path(os.path.realpath(tempfile.gettempdir())),
    }
    for vroot in volatile_roots:
        try:
            if resolved == vroot or vroot in resolved.parents:
                raise SecurityError(
                    f"Refusing volatile worktree base {str(resolved)!r}: "
                    "use a persistent sibling directory (never /tmp or system tempdir)."
                )
        except OSError:
            continue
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
                dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIR_NAMES and not d.startswith("."))
                for fn in sorted(filenames):
                    if len(found) >= max_files:
                        break
                    if Path(fn).suffix.lower() not in _CODE_EXTS:
                        continue
                    _add_file(os.path.realpath(os.path.join(dirpath, fn)))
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
    """Build a compact, self-contained, zero-bloat worker prompt with strict write ownership."""
    dep_line = f" | depends_on={','.join(depends_on)}" if depends_on else ""
    owned_s = ", ".join(owned_paths)
    imd_line = f"\n# IMD GUARD: {imd_note}" if imd_note else ""
    return (
        f"# PRISM-SWARM WORKER BRIEF | id={worker_id} | role={role} | stage={stage}{dep_line}\n"
        f"# TASK: {task}\n"
        f"# OWNED FILES (exclusive write scope): {owned_s}\n"
        f"# CIRCUIT BREAKER: max_rounds={max_rounds} | never edit outside OWNED FILES | hydrate exact lines via prism_hydrate\n"
        f"{repo_ir_prompt}{imd_line}\n\n"
        f"{packet_text.rstrip()}\n\n"
        f"# HANDOFF CONTRACT (report ONCE when landed/held/stuck):\n"
        f"# return: branch, head_sha, diff_stat, oracle_cmd+exit, unchecked, verdict(HOLDS|FAULT)\n"
    )


def plan_swarm(
    root: str | Path,
    targets: Sequence[str],
    task: str,
    *,
    workers: int = 3,
    budget_per_worker: int = 1_600,
    max_rounds: int = 2,
    max_files: int = 20,
) -> SwarmPlan:
    """Spatially partition target files into orthogonal, IMD-isolated worker shards under strict budgets."""
    if not task or not task.strip():
        raise ValueError("'task' must be a non-empty string.")
    if workers < 1 or workers > 8:
        raise ValueError("'workers' must be between 1 and 8.")
    if budget_per_worker < 256 or budget_per_worker > 16_000:
        raise ValueError("'budget_per_worker' must be between 256 and 16,000.")

    real_root = os.path.realpath(os.path.expanduser(str(root)))
    files = discover_target_paths(real_root, targets, max_files=max_files)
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

    # Build active non-empty shards; merge/split to match `effective_n` cleanly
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

    # If more non-empty axis buckets than requested workers, merge smallest into largest
    while len(shards) > effective_n:
        shards.sort(key=lambda s: len(s["files"]))
        smallest = shards.pop(0)
        shards[0]["files"].extend(smallest["files"])

    # If fewer shards than requested workers, split largest multi-file shard along Y (lateral)
    while len(shards) < effective_n:
        splittable = [s for s in shards if len(s["files"]) >= 2]
        if not splittable:
            break
        biggest = max(splittable, key=lambda s: sum(estimate_tokens(sources_by_ev[f]) for f in s["files"]))
        # Sort by token size descending and alternate split (greedy load balance)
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
    # If any shard still holds >= 2 files with HIGH non-harmonic IMD cross-talk, isolate the
    # highest-IMD colliding file into a clean Stage-2 shard (or move to another shard if room)!
    imd_splits = 0
    final_shards: list[dict[str, Any]] = []
    for sh in shards:
        if len(sh["files"]) >= 2:
            sh_evs = [ev for f in sh["files"] for ev in ev_by_ev_lbl[f]]
            sh_srcs = {f: sources_by_ev[f] for f in sh["files"]}
            imd = measure_imd_crosstalk(sh_evs, sh_srcs)
            if imd["severity"] == "high" and imd["non_harmonic_pairs"] and (len(final_shards) + len(shards)) < 8:
                # Isolate the file contributing most IMD cross-talk into a clean sequential Stage-2 shard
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
    worker_plans: list[SwarmWorkerPlan] = []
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

        # Build steered compressed packet strictly under budget_per_worker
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
            SwarmWorkerPlan(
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

    brief_total = sum(w.brief_tokens for w in worker_plans)
    total_ratio = round(raw_total / max(1, brief_total), 2) if raw_total else 1.0
    total_saved = round(100.0 * (1.0 - brief_total / max(1, raw_total)), 1) if raw_total else 0.0

    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha256(f"{real_root}|{task}|{','.join(files)}".encode("utf-8")).hexdigest()[:6]
    run_id = f"swarm-{ts}-{digest}"

    return SwarmPlan(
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
    )


def _resolve_runner_argv(runner: str, cmd_template: str | None = None) -> list[str]:
    if runner == "cmd":
        if not cmd_template or not cmd_template.strip():
            raise ValueError("--cmd-template is required when --runner=cmd.")
        argv = shlex.split(cmd_template)
        if not argv:
            raise ValueError("--cmd-template parsed to empty command.")
        return argv
    if runner not in _RUNNER_TEMPLATES:
        raise ValueError(f"Unsupported runner {runner!r}; choose from: {', '.join(sorted(_RUNNER_TEMPLATES))}, cmd.")
    return list(_RUNNER_TEMPLATES[runner])


def _append_board(board_path: Path, event: Mapping[str, Any]) -> None:
    board_path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(dict(event), separators=(",", ":"), ensure_ascii=False) + "\n"
    with open(board_path, "a", encoding="utf-8") as fh:
        fh.write(line)


def run_swarm(
    plan: SwarmPlan,
    *,
    runner: str = "claude",
    cmd_template: str | None = None,
    execute: bool = False,
    concurrency: int = 3,
    timeout_seconds: int = 300,
    worktree_base: str | Path | None = None,
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute (or dry-run) a `SwarmPlan` in topological DAG stages with compressed log capture.

    By default (`execute=False`) this is a **strict dry-run**: zero subprocesses spawned,
    zero git worktrees created. Pass `execute=True` (`--exec`) to actually invoke the runner.
    """
    argv = _resolve_runner_argv(runner, cmd_template)
    wt_root: Path | None = validate_worktree_base(worktree_base) if worktree_base is not None else None

    if not execute:
        return {
            "ok": True,
            "mode": "dry_run",
            "run_id": plan.run_id,
            "runner_argv": argv,
            "worktree_base": str(wt_root) if wt_root else None,
            "delay_lines_required": plan.delay_lines_required,
            "raw_tokens_total": plan.raw_tokens_total,
            "brief_tokens_total": plan.brief_tokens_total,
            "compression_ratio": plan.compression_ratio,
            "savings_pct": plan.savings_pct,
            "workers": [
                {
                    "worker_id": w.worker_id,
                    "stage": w.stage,
                    "role": w.role,
                    "owned_paths": w.owned_paths,
                    "brief_tokens": w.brief_tokens,
                    "cmd": argv,
                }
                for w in plan.workers
            ],
        }

    base_state = Path(state_dir) if state_dir is not None else (Path(plan.root) / ".prism_swarm" / plan.run_id)
    base_state.mkdir(parents=True, exist_ok=True)
    board_path = base_state / "board.jsonl"
    _append_board(
        board_path,
        {
            "ts": time.time(),
            "event": "plan",
            "run_id": plan.run_id,
            "workers": len(plan.workers),
            "delay_lines": plan.delay_lines_required,
            "raw_tokens": plan.raw_tokens_total,
            "brief_tokens": plan.brief_tokens_total,
        },
    )

    def _run_one(w: SwarmWorkerPlan) -> dict[str, Any]:
        t0 = time.perf_counter()
        cwd = plan.root
        wt_path: Path | None = None
        if wt_root is not None:
            wt_root.mkdir(parents=True, exist_ok=True)
            wt_path = wt_root / f"{plan.run_id}-{w.worker_id}"
            branch = f"prism-swarm/{plan.run_id}/{w.worker_id}"
            wt_proc = subprocess.run(
                ["git", "-C", plan.root, "worktree", "add", "-b", branch, str(wt_path), "HEAD"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if wt_proc.returncode != 0:
                return {
                    "worker_id": w.worker_id,
                    "stage": w.stage,
                    "ok": False,
                    "exit_code": wt_proc.returncode,
                    "error": f"worktree add failed: {(wt_proc.stderr or wt_proc.stdout).strip()[:240]}",
                    "duration_s": round(time.perf_counter() - t0, 2),
                }
            cwd = str(wt_path)

        (base_state / f"{w.worker_id}.brief.md").write_text(w.brief_text, encoding="utf-8")
        _append_board(board_path, {"ts": time.time(), "event": "worker_start", "worker_id": w.worker_id, "cwd": cwd})

        try:
            proc = subprocess.run(
                argv,
                input=w.brief_text,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
            raw_out = (proc.stdout or "") + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else "")
            (base_state / f"{w.worker_id}.raw.log").write_text(raw_out, encoding="utf-8")
            comp_log = compress_log(raw_out, kind="auto", max_tokens=600)
            res = {
                "worker_id": w.worker_id,
                "stage": w.stage,
                "role": w.role,
                "owned_paths": w.owned_paths,
                "worktree": str(wt_path) if wt_path else None,
                "ok": proc.returncode == 0,
                "exit_code": proc.returncode,
                "duration_s": round(time.perf_counter() - t0, 2),
                "raw_log_tokens": comp_log["raw_tokens"],
                "compressed_log_tokens": comp_log["compressed_tokens"],
                "log_ratio": comp_log["compression_ratio"],
                "compressed_log": comp_log["output"],
            }
        except subprocess.TimeoutExpired:
            res = {
                "worker_id": w.worker_id,
                "stage": w.stage,
                "role": w.role,
                "owned_paths": w.owned_paths,
                "worktree": str(wt_path) if wt_path else None,
                "ok": False,
                "exit_code": 124,
                "error": f"Timed out after {timeout_seconds}s",
                "duration_s": round(time.perf_counter() - t0, 2),
            }
        except FileNotFoundError:
            res = {
                "worker_id": w.worker_id,
                "stage": w.stage,
                "role": w.role,
                "owned_paths": w.owned_paths,
                "worktree": str(wt_path) if wt_path else None,
                "ok": False,
                "exit_code": 127,
                "error": f"Runner executable not found: {argv[0]!r}",
                "duration_s": round(time.perf_counter() - t0, 2),
            }

        _append_board(
            board_path,
            {
                "ts": time.time(),
                "event": "worker_done",
                "worker_id": w.worker_id,
                "ok": res["ok"],
                "exit_code": res["exit_code"],
                "duration_s": res["duration_s"],
            },
        )
        return res

    results: list[dict[str, Any]] = []
    stages = sorted({w.stage for w in plan.workers})
    max_par = max(1, min(8, concurrency))
    for st in stages:
        stage_workers = [w for w in plan.workers if w.stage == st]
        with ThreadPoolExecutor(max_workers=min(max_par, len(stage_workers))) as pool:
            futs = [pool.submit(_run_one, w) for w in stage_workers]
            for fut in as_completed(futs):
                results.append(fut.result())

    results.sort(key=lambda r: (r["stage"], r["worker_id"]))
    all_ok = all(r["ok"] for r in results)
    _append_board(board_path, {"ts": time.time(), "event": "summary", "ok": all_ok, "completed": len(results)})
    return {
        "ok": all_ok,
        "mode": "exec",
        "run_id": plan.run_id,
        "board_path": str(board_path),
        "delay_lines_required": plan.delay_lines_required,
        "raw_tokens_total": plan.raw_tokens_total,
        "brief_tokens_total": plan.brief_tokens_total,
        "compression_ratio": plan.compression_ratio,
        "savings_pct": plan.savings_pct,
        "results": results,
    }


def _format_plan_table(plan: SwarmPlan) -> str:
    bf = plan.bformat_summary
    vbap = ", ".join(f"{Path(r['file']).name}:{r['power_pct']:.0f}%" for r in bf.get("vbap_triplet", ()))
    lines = [
        f"PRISM-SWARM PLAN | {plan.run_id} | files={plan.total_files} | workers={len(plan.workers)} | delay_lines=min(M,N)={plan.delay_lines_required}",
        f"  Task:    {plan.task}",
        f"  Tokens:  {plan.raw_tokens_total:,} raw -> {plan.brief_tokens_total:,} brief ({plan.compression_ratio:.2f}x, {plan.savings_pct:.1f}% saved)",
        f"  B-Field: W={bf['W']} X={bf['X']:+} Y={bf['Y']:+} Z={bf['Z']:+} diff={bf['diffuseness']} | VBAP=[{vbap}]",
        f"  IMD:     splits_applied={plan.imd_splits_applied}",
        "  Shards (disjoint write ownership):",
    ]
    for w in plan.workers:
        dep = f" after={','.join(w.depends_on)}" if w.depends_on else ""
        lines.append(
            f"    [S{w.stage}{dep}] {w.worker_id:<24} | {w.raw_tokens:>6,} -> {w.brief_tokens:>5,} tok ({w.compression_ratio:>5.2f}x) "
            f"| imd={w.imd_severity}({w.imd_risk:.2f}) | files={', '.join(w.owned_paths)}"
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prism-swarm",
        description="Zero-dependency DSP-grounded multi-agent CLI swarm orchestrator (Ambisonics/VBAP + IMD + Log Filter).",
    )
    sub = parser.add_subparsers(dest="subcmd", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", default=".", help="Allowed repository root directory.")
        p.add_argument("--paths", nargs="+", required=True, help="Target files or directories inside --root.")
        p.add_argument("--task", required=True, help="High-level swarm objective.")
        p.add_argument("--workers", type=int, default=3, help="Target worker count (1-8, default 3).")
        p.add_argument("--budget", type=int, default=1600, help="Per-worker brief token budget (default 1600).")
        p.add_argument("--max-rounds", type=int, default=2, help="Per-worker circuit-breaker round cap (default 2).")
        p.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_plan = sub.add_parser("plan", help="Dry-run Ambisonics/VBAP spatial sharding + IMD isolation DAG.")
    _add_common(p_plan)
    p_plan.add_argument("--out", default=None, help="Optional path to write swarm plan JSON manifest.")

    p_brief = sub.add_parser("brief", help="Render compressed per-worker Prism briefs (read-only).")
    _add_common(p_brief)
    p_brief.add_argument("--worker", default=None, help="Optional single worker_id to print.")
    p_brief.add_argument("--out-dir", default=None, help="Optional directory to write <worker_id>.brief.md files.")

    p_run = sub.add_parser("run", help="Dispatch swarm workers via CLI (dry-run unless --exec is passed).")
    _add_common(p_run)
    p_run.add_argument("--runner", choices=("claude", "gemini", "codex", "cmd"), default="claude")
    p_run.add_argument("--cmd-template", default=None, help="Custom runner argv (required when --runner=cmd).")
    p_run.add_argument("--exec", dest="execute", action="store_true", help="Actually invoke runner subprocesses.")
    p_run.add_argument("--concurrency", type=int, default=3, help="Max parallel workers per stage (default 3).")
    p_run.add_argument("--timeout", type=int, default=300, help="Per-worker timeout in seconds (default 300).")
    p_run.add_argument("--worktree-base", default=None, help="Persistent non-/tmp base dir for isolated zero-.env git worktrees.")
    p_run.add_argument("--state-dir", default=None, help="Directory for board.jsonl and compressed worker logs.")

    args = parser.parse_args(argv)
    try:
        plan = plan_swarm(
            root=args.root,
            targets=args.paths,
            task=args.task,
            workers=args.workers,
            budget_per_worker=args.budget,
            max_rounds=args.max_rounds,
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

        res = run_swarm(
            plan,
            runner=args.runner,
            cmd_template=args.cmd_template,
            execute=bool(args.execute),
            concurrency=args.concurrency,
            timeout_seconds=args.timeout,
            worktree_base=args.worktree_base,
            state_dir=args.state_dir,
        )
        if args.json or not args.execute:
            print(json.dumps(res, indent=2))
        else:
            print(f"PRISM-SWARM EXEC | {res['run_id']} | ok={res['ok']} | board={res['board_path']}")
            for r in res["results"]:
                print(
                    f"  [S{r['stage']}] {r['worker_id']:<24} | ok={r['ok']} exit={r['exit_code']} "
                    f"| {r['duration_s']}s | log={r.get('raw_log_tokens', 0)}->{r.get('compressed_log_tokens', 0)}t"
                )
        return 0 if res["ok"] else 1
    except (SecurityError, ValueError, FileNotFoundError) as exc:
        sys.stderr.write(f"prism-swarm error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
