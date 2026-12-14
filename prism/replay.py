"""Zero-dependency Counterfactual Prompt-Token Replay & Live Debugger (`prism.replay`).

Replays any historical git commit inside isolated, detached, zero-.env worktrees across
multiple controlled Prompt Arms (e.g., Raw Historical Prompt vs. 4-Part Signal-Dense Prompt
vs. 4-Part + Prism Skeleton + Live Watchdog), streaming live turn telemetry through
`prism.watchdog.TrajectoryWatchdog` and grading each arm mechanically with `--verify-cmd`
plus `prism.prompt_lint` and prose-carrier `vocoder_cross_synth`.

Safety / Blue-Team boundaries:
  - Detached temporary git worktrees only; parent repo and branches are never mutated.
  - Zero `.env` copied into replay worktrees; external API/DB/prod env vars stripped from
    child processes (fail-closed sandbox).
  - Supports Claude Code CLI (`claude -p --output-format stream-json --verbose`), custom
    agent commands, and deterministic `--dry-run` mode.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from prism.dsp_fx import vocoder_cross_synth
from prism.prompt_lint import lint_prompt
from prism.skeleton import (
    compress_skeleton,
    estimate_tokens,
    extract_file_skeleton,
    render_skeleton,
)
from prism.watchdog import TrajectoryWatchdog, WatchdogConfig

__all__ = [
    "OutputSetSpec",
    "ReplayArm",
    "ReplayResult",
    "build_prism_context_block",
    "compute_patch_delta",
    "sanitized_replay_env",
    "run_replay_arm",
    "run_replay_suite",
    "format_comparison_table",
]

# Strip external/prod/paid-key environment variables from child replay runs (fail-closed)
_STRIP_ENV_PREFIXES: tuple[str, ...] = (
    "SAMSARA_",
    "FLY_",
    "NEON_",
    "DATABASE_URL",
    "POSTGRES_",
    "PG",
    "DROPBOX_",
    "LOADTRAXX_",
    "BUSYBUSY_",
    "BB_",
    "FOUNDATION_",
    "B2_",
    "AWS_",
    "GEX_TIMECLOCK_",
    "AUTH_SECRET",
    "GOOGLE_CLIENT_",
    "HCONNECT_",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)


@dataclass(frozen=True)
class OutputSetSpec:
    """One held-out truth horizon / output set (e.g., O0 base, O1 first-pass, O2 skeptic, O3 HEAD)."""

    name: str
    verify_cmd: str
    commit: str = ""
    inject_files: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReplayArm:
    """One counterfactual treatment arm in a prompt-token ablation."""

    name: str
    prompt: str
    use_prism: bool = False
    prism_paths: tuple[str, ...] = ()
    prism_budget_tokens: int = 1800
    max_turns: int = 20
    watchdog_abort: bool = False
    watchdog_config: WatchdogConfig | None = None
    model: str = ""


@dataclass
class ReplayResult:
    arm_name: str
    prompt_tokens: int
    effective_prompt_tokens: int
    lint_grade: str
    lint_score: int
    verify_passed: bool
    verify_exit_code: int
    verify_tail: str
    elapsed_seconds: float
    assistant_turns: int
    tool_turns: int
    rolling_novelty_pct: float
    stuck_tool_loops: int
    watchdog_status: str
    watchdog_reasons: tuple[str, ...]
    watchdog_aborted: bool
    diff_files: tuple[str, ...]
    diff_lines_added: int
    diff_lines_removed: int
    gold_file_jaccard: float | None
    vocoder_excitation_pct: float | None
    vocoder_blind_spots: int | None
    agent_usage: dict[str, Any]
    state_packet_reset: str
    output_horizons: dict[str, dict[str, Any]] | None = None
    patch_delta: dict[str, Any] | None = None
    worktree_kept: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "arm_name": self.arm_name,
            "prompt_tokens": self.prompt_tokens,
            "effective_prompt_tokens": self.effective_prompt_tokens,
            "lint_grade": self.lint_grade,
            "lint_score": self.lint_score,
            "verify_passed": self.verify_passed,
            "verify_exit_code": self.verify_exit_code,
            "verify_tail": self.verify_tail,
            "elapsed_seconds": self.elapsed_seconds,
            "assistant_turns": self.assistant_turns,
            "tool_turns": self.tool_turns,
            "rolling_novelty_pct": self.rolling_novelty_pct,
            "stuck_tool_loops": self.stuck_tool_loops,
            "watchdog_status": self.watchdog_status,
            "watchdog_reasons": list(self.watchdog_reasons),
            "watchdog_aborted": self.watchdog_aborted,
            "diff_files": list(self.diff_files),
            "diff_lines_added": self.diff_lines_added,
            "diff_lines_removed": self.diff_lines_removed,
            "gold_file_jaccard": self.gold_file_jaccard,
            "vocoder_excitation_pct": self.vocoder_excitation_pct,
            "vocoder_blind_spots": self.vocoder_blind_spots,
            "agent_usage": self.agent_usage,
            "state_packet_reset": self.state_packet_reset,
            "output_horizons": self.output_horizons or {},
            "patch_delta": self.patch_delta or {},
            "worktree_kept": self.worktree_kept,
        }


def sanitized_replay_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a fail-closed environment dict with prod/external credentials removed."""
    src = dict(os.environ if base_env is None else base_env)
    out = {}
    for k, v in src.items():
        ku = k.upper()
        if any(ku.startswith(pfx) for pfx in _STRIP_ENV_PREFIXES):
            continue
        out[k] = v
    out["PRISM_REPLAY_SANDBOX"] = "1"
    return out


def build_prism_context_block(
    worktree: Path,
    rel_paths: Sequence[str],
    *,
    task: str,
    budget_tokens: int = 1800,
) -> tuple[str, int, int]:
    """Pre-compress target files inside `worktree` via Prism Skeleton for Turn-1 injection."""
    sources: dict[str, str] = {}
    events = []
    for rp in rel_paths:
        fp = (worktree / rp).resolve()
        try:
            fp.relative_to(worktree.resolve())
        except ValueError:
            continue
        if not fp.is_file():
            continue
        txt = fp.read_text(encoding="utf-8", errors="replace")
        sources[rp] = txt
        events.extend(extract_file_skeleton(txt, rp))
    if not events:
        return "", 0, 0
    raw_tok = sum(estimate_tokens(t) for t in sources.values())
    comp = compress_skeleton(events, task=task)
    rendered = render_skeleton(comp, sources)
    # Trim cleanly to budget if needed
    max_chars = max(512, budget_tokens * 4)
    if len(rendered) > max_chars:
        rendered = rendered[:max_chars] + "\n# ... (trimmed to prism_budget_tokens; read exact lines on demand)\n"
    comp_tok = estimate_tokens(rendered)
    block = (
        "\n\n--- PRISM PRE-COMPRESSED CODE MAP "
        f"({raw_tok:,} raw tok -> {comp_tok:,} tok, {raw_tok / max(1, comp_tok):.2f}x) ---\n"
        + rendered
    )
    return block, raw_tok, comp_tok


def _git_diff_stats(worktree: Path) -> tuple[str, tuple[str, ...], int, int]:
    diff_txt = subprocess.check_output(
        ["git", "-C", str(worktree), "diff", "--no-color"],
        text=True,
        errors="replace",
    )
    # Include untracked files list for awareness
    untracked = subprocess.check_output(
        ["git", "-C", str(worktree), "ls-files", "--others", "--exclude-standard"],
        text=True,
        errors="replace",
    ).splitlines()
    files: list[str] = []
    ins = dels = 0
    for ln in diff_txt.splitlines():
        if ln.startswith("+++ b/"):
            fp = ln[6:].strip()
            if fp not in files:
                files.append(fp)
        elif ln.startswith("+") and not ln.startswith("+++"):
            ins += 1
        elif ln.startswith("-") and not ln.startswith("---"):
            dels += 1
    for u in untracked:
        if u and u not in files:
            files.append(u)
    return diff_txt, tuple(files), ins, dels


_DIFF_SYM_RX = re.compile(
    r"^[+-]\s*(?:def|async\s+def|class)\s+([A-Za-z_][A-Za-z0-9_]{1,48})\b",
    re.MULTILINE,
)
_PYTEST_FAIL_NODE_RX = re.compile(r"^FAILED\s+([^\s]+)(?:\s+-\s+(.*))?$", re.MULTILINE)
_PYTEST_SUMMARY_RX = re.compile(r"(\d+)\s+(passed|failed|error|errors)\b")
_API_COUPLING_ERR_RX = re.compile(
    r"\b(?:ImportError|ModuleNotFoundError|AttributeError|NameError|"
    r"TypeError:.*(?:unexpected keyword|missing \d+ required|takes \d+ positional))\b"
)


def _is_code_path(fp: str) -> bool:
    return (
        not fp.startswith(("docs/", "tests/", "test_"))
        and not fp.endswith((".md", ".txt", ".rst"))
        and "/tests/" not in fp
    )


def compute_patch_delta(
    repo: Path,
    base_commit: str,
    gold_commit: str,
    arm_diff_txt: str,
    arm_diff_files: Sequence[str],
) -> dict[str, Any]:
    """Compute the 4-quadrant delta between what an arm produced vs. the landed gold commit."""
    if not gold_commit:
        return {}
    try:
        gold_diff = subprocess.check_output(
            ["git", "-C", str(repo), "diff", "--no-color", base_commit, gold_commit],
            text=True,
            errors="replace",
        )
    except subprocess.CalledProcessError:
        return {}

    gold_files = {
        ln[6:].strip()
        for ln in gold_diff.splitlines()
        if ln.startswith("+++ b/") and _is_code_path(ln[6:].strip())
    }
    arm_files = {fp for fp in arm_diff_files if _is_code_path(fp)}

    gold_syms = set(_DIFF_SYM_RX.findall(gold_diff))
    arm_syms = set(_DIFF_SYM_RX.findall(arm_diff_txt))

    gold_churn = sum(
        1 for ln in gold_diff.splitlines()
        if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))
    )
    arm_churn = sum(
        1 for ln in arm_diff_txt.splitlines()
        if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))
    )

    return {
        "got_and_needed_files": sorted(gold_files & arm_files),
        "did_not_get_files": sorted(gold_files - arm_files),
        "got_and_not_needed_files": sorted(arm_files - gold_files),
        "got_and_needed_symbols": sorted(gold_syms & arm_syms),
        "did_not_get_symbols": sorted(gold_syms - arm_syms),
        "got_and_not_needed_symbols": sorted(arm_syms - gold_syms),
        "gold_churn_lines": gold_churn,
        "arm_churn_lines": arm_churn,
        "churn_ratio_vs_gold": round(arm_churn / max(1, gold_churn), 2),
    }


def _evaluate_output_set(
    repo: Path,
    wt_dir: Path,
    spec: OutputSetSpec,
    env: Mapping[str, str],
) -> dict[str, Any]:
    """Evaluate one held-out output horizon (`O0`, `O1`, `O2`, ...) cleanly without mutating arm edits."""
    backups: dict[Path, bytes | None] = {}
    try:
        if spec.commit and spec.inject_files:
            for tfp in spec.inject_files:
                out_p = wt_dir / tfp
                backups[out_p] = out_p.read_bytes() if out_p.exists() else None
                content = subprocess.check_output(
                    ["git", "-C", str(repo), "show", f"{spec.commit}:{tfp}"],
                    text=True,
                    errors="replace",
                )
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(content, encoding="utf-8")

        vr = subprocess.run(
            spec.verify_cmd,
            shell=True,
            cwd=str(wt_dir),
            env=dict(env),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=180,
        )
        out = vr.stdout
        counts: dict[str, int] = {"passed": 0, "failed": 0, "errors": 0}
        for num_s, kind in _PYTEST_SUMMARY_RX.findall(out):
            k = "errors" if kind.startswith("error") else kind
            counts[k] = int(num_s)

        failed_nodes: list[str] = []
        coupling_fails: list[str] = []
        behavioral_fails: list[str] = []
        for node, reason in _PYTEST_FAIL_NODE_RX.findall(out):
            failed_nodes.append(node)
            if _API_COUPLING_ERR_RX.search(reason or ""):
                coupling_fails.append(node)
            else:
                behavioral_fails.append(node)

        tail_lines = [ln for ln in out.splitlines() if ln.strip()][-4:]
        return {
            "passed": vr.returncode == 0,
            "exit_code": vr.returncode,
            "tests_passed": counts["passed"],
            "tests_failed": counts["failed"] + counts["errors"],
            "failed_tests": failed_nodes[:12],
            "behavioral_fails": behavioral_fails[:12],
            "api_coupling_fails": coupling_fails[:12],
            "tail": " | ".join(tail_lines)[:240],
        }
    finally:
        for out_p, orig in backups.items():
            if orig is None:
                out_p.unlink(missing_ok=True)
            else:
                out_p.write_bytes(orig)


def _gold_files(repo: Path, gold_commit: str) -> set[str]:
    if not gold_commit:
        return set()
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), "show", "--name-only", "--format=", gold_commit],
            text=True,
            errors="replace",
        )
        return {ln.strip() for ln in out.splitlines() if ln.strip()}
    except subprocess.CalledProcessError:
        return set()


def _materialize_hermetic_snapshot(
    repo: Path,
    base_commit: str,
    dest: Path,
    *,
    strip_paths: Sequence[str] = (".claude/settings.json", ".claude/settings.local.json"),
) -> None:
    """Create a hermetic 1-commit git snapshot at `base_commit` with ZERO future git history.

    Using `git archive` + fresh `git init` physically eliminates git-history leakage
    (agents cannot run `git log`/`git show`/`git restore` against future branches or
    gold commits in the parent repo's object store).
    """
    dest.mkdir(parents=True, exist_ok=True)
    tar_path = dest.parent / "snapshot.tar"
    subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", "-o", str(tar_path), base_commit],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    with tarfile.open(tar_path, "r") as tf:
        tf.extractall(dest)
    tar_path.unlink(missing_ok=True)

    for sp in strip_paths:
        target = (dest / sp).resolve()
        try:
            target.relative_to(dest.resolve())
        except ValueError:
            continue
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists():
            target.unlink(missing_ok=True)

    subprocess.run(["git", "-C", str(dest), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(dest), "config", "user.email", "replay@prism.local"], check=True)
    subprocess.run(["git", "-C", str(dest), "config", "user.name", "Prism Replay"], check=True)
    subprocess.run(["git", "-C", str(dest), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(dest), "commit", "-q", "--no-verify", "-m", "prism replay base"], check=True)


def _parse_claude_stream_line(
    line: str,
    wd: TrajectoryWatchdog,
    arm_name: str,
    usage_out: dict[str, Any],
    seen_msg_ids: set[str],
    *,
    verbose: bool,
) -> tuple[bool, str]:
    """Feed one `claude -p --output-format stream-json --verbose` event into Watchdog."""
    line = line.strip()
    if not line or not line.startswith("{"):
        return False, ""
    try:
        ev = json.loads(line)
    except json.JSONDecodeError:
        return False, ""

    etype = ev.get("type")
    if etype == "assistant":
        msg = ev.get("message") or {}
        mid = str(msg.get("id") or "")
        content = msg.get("content") or []
        texts = []
        tools = []
        for blk in content:
            if not isinstance(blk, dict):
                continue
            bt = blk.get("type")
            if bt == "text" and blk.get("text"):
                texts.append(str(blk["text"]))
            elif bt == "tool_use":
                tname = str(blk.get("name") or "tool")
                inp = blk.get("input") or {}
                hint = str(inp.get("file_path") or inp.get("path") or inp.get("command") or "")[:48]
                tools.append(f"{tname}({hint})" if hint else tname)
        body = "\n".join(texts) + (("\n[tools: " + ", ".join(tools) + "]") if tools else "")
        # Deduplicate repeated stream-json chunks sharing the same Anthropic message.id
        if mid and mid in seen_msg_ids:
            if verbose and tools:
                print(f"    [{arm_name} | cont] {', '.join(tools[:2])}", flush=True)
            return False, ""
        if mid:
            seen_msg_ids.add(mid)
        v = wd.observe("assistant", body)
        if verbose:
            tag = ", ".join(tools[:2]) if tools else (texts[0].replace("\n", " ")[:48] if texts else "...")
            print(
                f"  [{arm_name} | T{v.assistant_turns:02d}] ctx={v.context_tokens:>6,}t | "
                f"cum={v.cumulative_input_tokens:>8,}t | nov={v.rolling_novelty_pct:>5.1f}% | "
                f"stuck={v.stuck_tool_loops} | {v.status.upper():<4} | {tag}",
                flush=True,
            )
        return (v.status == "trip"), ", ".join(v.reasons)

    if etype == "user":
        msg = ev.get("message") or {}
        content = msg.get("content") or []
        tool_chunks = []
        for blk in content:
            if isinstance(blk, dict) and blk.get("type") == "tool_result":
                raw_c = blk.get("content")
                if isinstance(raw_c, str):
                    tool_chunks.append(raw_c)
                elif isinstance(raw_c, list):
                    tool_chunks.append(
                        "\n".join(str(x.get("text") or "") for x in raw_c if isinstance(x, dict))
                    )
        if tool_chunks:
            v = wd.observe("tool", "\n".join(tool_chunks))
            return (v.status == "trip"), ", ".join(v.reasons)

    if etype == "result":
        u = ev.get("usage") or {}
        usage_out.update(
            {
                "input_tokens": u.get("input_tokens", 0),
                "cache_creation_input_tokens": u.get("cache_creation_input_tokens", 0),
                "cache_read_input_tokens": u.get("cache_read_input_tokens", 0),
                "output_tokens": u.get("output_tokens", 0),
                "total_cost_usd": ev.get("total_cost_usd"),
                "num_turns": ev.get("num_turns"),
                "subtype": ev.get("subtype"),
                "is_error": ev.get("is_error", False),
            }
        )
    return False, ""


def run_replay_arm(
    repo: Path,
    base_commit: str,
    arm: ReplayArm,
    *,
    verify_cmd: str = "",
    gold_commit: str = "",
    gold_test_files: Sequence[str] = (),
    output_sets: Sequence[OutputSetSpec] = (),
    strip_paths: Sequence[str] = (".claude/settings.json", ".claude/settings.local.json"),
    agent_backend: str = "claude",
    custom_agent_cmd: Sequence[str] | None = None,
    dry_run: bool = False,
    keep_worktree: bool = False,
    timeout_seconds: int = 300,
    verbose: bool = True,
) -> ReplayResult:
    """Execute one isolated counterfactual prompt arm in a hermetic 1-commit git snapshot."""
    repo = repo.resolve()
    lint_res = lint_prompt(arm.prompt)
    prompt_tok = lint_res["tokens"]

    tmp_root = Path(tempfile.mkdtemp(prefix=f"prism_replay_{re.sub(r'[^a-zA-Z0-9_-]', '_', arm.name)}_"))
    wt_dir = tmp_root / "wt"
    env = sanitized_replay_env()
    t0 = time.monotonic()

    try:
        _materialize_hermetic_snapshot(repo, base_commit, wt_dir, strip_paths=strip_paths)

        # Optionally inject Prism pre-compressed skeleton block on Turn 1
        effective_prompt = arm.prompt
        prism_meta: dict[str, Any] = {}
        if arm.use_prism and arm.prism_paths:
            pblock, raw_t, comp_t = build_prism_context_block(
                wt_dir, arm.prism_paths, task=arm.prompt, budget_tokens=arm.prism_budget_tokens
            )
            if pblock:
                effective_prompt = arm.prompt + pblock
                prism_meta = {"prism_raw_tokens": raw_t, "prism_skeleton_tokens": comp_t}
        eff_tok = estimate_tokens(effective_prompt)

        wd = TrajectoryWatchdog(
            config=arm.watchdog_config or WatchdogConfig(max_assistant_turns=arm.max_turns),
            goal=arm.prompt[:180],
        )
        wd.observe("user", effective_prompt)
        usage_out: dict[str, Any] = dict(prism_meta)
        seen_msg_ids: set[str] = set()
        aborted = False

        if verbose:
            print(
                f"\n=== REPLAY ARM `{arm.name}` | base={base_commit[:10]} (hermetic) | "
                f"prompt={prompt_tok}t (eff={eff_tok}t) | lint={lint_res['grade']}({lint_res['score']}) "
                f"| prism={arm.use_prism} | dry_run={dry_run} ===",
                flush=True,
            )

        if not dry_run:
            if custom_agent_cmd:
                cmd = list(custom_agent_cmd)
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(wt_dir),
                    env={**env, "PRISM_REPLAY_PROMPT": effective_prompt},
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                assert proc.stdout is not None
                for ln in proc.stdout:
                    tripped, _ = _parse_claude_stream_line(ln, wd, arm.name, usage_out, seen_msg_ids, verbose=verbose)
                    if not ln.strip().startswith("{") and ln.strip():
                        wd.observe("assistant", ln.strip())
                    if tripped and arm.watchdog_abort:
                        aborted = True
                        proc.terminate()
                        break
                proc.wait(timeout=timeout_seconds)
            elif agent_backend == "claude":
                claude_bin = shutil.which("claude")
                if not claude_bin:
                    raise FileNotFoundError("`claude` CLI not found on PATH.")
                cmd = [
                    claude_bin,
                    "-p",
                    effective_prompt,
                    "--output-format",
                    "stream-json",
                    "--verbose",
                    "--permission-mode",
                    "acceptEdits",
                    "--allowedTools",
                    "Read,Edit,Write,Glob,Grep,Bash(pytest:*),Bash(python3 -m pytest:*),Bash(git diff:*),Bash(git status:*)",
                    "--max-turns",
                    str(arm.max_turns),
                ]
                if arm.model:
                    cmd.extend(["--model", arm.model])
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(wt_dir),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                assert proc.stdout is not None
                deadline = time.monotonic() + timeout_seconds
                for ln in proc.stdout:
                    tripped, _ = _parse_claude_stream_line(ln, wd, arm.name, usage_out, seen_msg_ids, verbose=verbose)
                    if tripped and arm.watchdog_abort:
                        aborted = True
                        proc.terminate()
                        break
                    if time.monotonic() > deadline:
                        aborted = True
                        proc.terminate()
                        break
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            else:
                raise ValueError(f"Unsupported agent_backend: {agent_backend!r}")

        # Inspect diff produced by the arm (before injecting held-out gold test files!)
        diff_txt, diff_files, ins, dels = _git_diff_stats(wt_dir)

        # 4-Quadrant Patch Delta against gold_commit (before injecting test files)
        patch_delta = compute_patch_delta(repo, base_commit, gold_commit, diff_txt, diff_files)

        # Evaluate multi-horizon output sets (O0, O1, O2, O3...) if specified
        horizon_results: dict[str, dict[str, Any]] = {}
        if output_sets:
            for ospec in output_sets:
                horizon_results[ospec.name] = _evaluate_output_set(repo, wt_dir, ospec, env)

        # Inject held-out gold test files from parent repo ONLY AFTER the agent finishes
        if gold_commit and gold_test_files:
            for tfp in gold_test_files:
                content = subprocess.check_output(
                    ["git", "-C", str(repo), "show", f"{gold_commit}:{tfp}"],
                    text=True,
                    errors="replace",
                )
                out_p = wt_dir / tfp
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_text(content, encoding="utf-8")

        # Gold commit file overlap
        gold_j: float | None = None
        if gold_commit:
            gf = _gold_files(repo, gold_commit)
            df = set(diff_files)
            if gf or df:
                gold_j = round(len(gf & df) / max(1, len(gf | df)), 3)

        # Prose-carrier vocoder truth audit of prompt against produced diff
        voc_exc: float | None = None
        voc_bs: int | None = None
        if diff_txt.strip():
            d_evs = extract_file_skeleton(diff_txt, f"{arm.name}.diff")
            p_evs = extract_file_skeleton(arm.prompt, f"{arm.name}.md")
            voc = vocoder_cross_synth(
                f"{arm.name}.diff",
                diff_txt,
                d_evs,
                {f"{arm.name}.md": arm.prompt},
                p_evs,
                task=arm.name,
                budget_tokens=1200,
                carrier_mode="prose",
            )
            pa = voc.get("prose_audit") or {}
            voc_exc = pa.get("prompt_excitation_pct")
            voc_bs = pa.get("prompt_blind_spot_count")

        # Run mechanical verification command in isolated worktree (or derive from final output_set)
        verify_passed = False
        verify_rc = -1
        verify_tail = "(skipped)"
        if verify_cmd.strip():
            vr = subprocess.run(
                verify_cmd,
                shell=True,
                cwd=str(wt_dir),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=180,
            )
            verify_rc = vr.returncode
            verify_passed = vr.returncode == 0
            tail_lines = [ln for ln in vr.stdout.splitlines() if ln.strip()][-4:]
            verify_tail = " | ".join(tail_lines)[:240]
        elif horizon_results:
            last_h = list(horizon_results.values())[-1]
            verify_passed = bool(last_h["passed"])
            verify_rc = int(last_h["exit_code"])
            verify_tail = str(last_h["tail"])

        v = wd.verdict()
        elapsed = round(time.monotonic() - t0, 2)
        return ReplayResult(
            arm_name=arm.name,
            prompt_tokens=prompt_tok,
            effective_prompt_tokens=eff_tok,
            lint_grade=lint_res["grade"],
            lint_score=lint_res["score"],
            verify_passed=verify_passed,
            verify_exit_code=verify_rc,
            verify_tail=verify_tail,
            elapsed_seconds=elapsed,
            assistant_turns=v.assistant_turns,
            tool_turns=v.tool_turns,
            rolling_novelty_pct=v.rolling_novelty_pct,
            stuck_tool_loops=v.stuck_tool_loops,
            watchdog_status=v.status,
            watchdog_reasons=v.reasons,
            watchdog_aborted=aborted,
            diff_files=diff_files,
            diff_lines_added=ins,
            diff_lines_removed=dels,
            gold_file_jaccard=gold_j,
            vocoder_excitation_pct=voc_exc,
            vocoder_blind_spots=voc_bs,
            agent_usage=usage_out,
            state_packet_reset=wd.state_packet_reset(),
            output_horizons=horizon_results,
            patch_delta=patch_delta,
            worktree_kept=str(wt_dir) if keep_worktree else "",
        )
    finally:
        if not keep_worktree:
            shutil.rmtree(tmp_root, ignore_errors=True)


def run_replay_suite(
    repo: Path,
    base_commit: str,
    arms: Sequence[ReplayArm],
    *,
    verify_cmd: str = "",
    gold_commit: str = "",
    gold_test_files: Sequence[str] = (),
    output_sets: Sequence[OutputSetSpec] = (),
    strip_paths: Sequence[str] = (".claude/settings.json", ".claude/settings.local.json"),
    agent_backend: str = "claude",
    custom_agent_cmd: Sequence[str] | None = None,
    dry_run: bool = False,
    keep_worktrees: bool = False,
    timeout_seconds: int = 300,
    verbose: bool = True,
) -> list[ReplayResult]:
    return [
        run_replay_arm(
            repo,
            base_commit,
            arm,
            verify_cmd=verify_cmd,
            gold_commit=gold_commit,
            gold_test_files=gold_test_files,
            output_sets=output_sets,
            strip_paths=strip_paths,
            agent_backend=agent_backend,
            custom_agent_cmd=custom_agent_cmd,
            dry_run=dry_run,
            keep_worktree=keep_worktrees,
            timeout_seconds=timeout_seconds,
            verbose=verbose,
        )
        for arm in arms
    ]


def format_comparison_table(results: Sequence[ReplayResult]) -> str:
    hdr = (
        f"{'Arm':<18} {'Lint':<8} {'PrmTok':>6} {'Pass':<5} {'Turns':>5} {'Sec':>6} "
        f"{'Nov%':>5} {'Stuck':>5} {'WD':<4} {'Diff+-':>9} {'GoldJ':>6} {'OutTok':>7} {'CacheR':>8}"
    )
    lines = [hdr, "-" * len(hdr)]
    for r in results:
        u = r.agent_usage or {}
        out_t = u.get("output_tokens", 0)
        cache_r = u.get("cache_read_input_tokens", 0)
        gj = f"{r.gold_file_jaccard:.2f}" if r.gold_file_jaccard is not None else "n/a"
        lines.append(
            f"{r.arm_name:<18} {r.lint_grade}({r.lint_score:>3})  {r.prompt_tokens:>6} "
            f"{'PASS' if r.verify_passed else 'FAIL':<5} {r.assistant_turns:>5} {r.elapsed_seconds:>6.1f} "
            f"{r.rolling_novelty_pct:>5.1f} {r.stuck_tool_loops:>5} {r.watchdog_status.upper():<4} "
            f"+{r.diff_lines_added}/-{r.diff_lines_removed:<4} {gj:>6} {out_t:>7} {cache_r:>8}"
        )
    if any(r.output_horizons for r in results):
        h_names = list(dict.fromkeys(hn for r in results for hn in (r.output_horizons or {})))
        lines.append("")
        lines.append("=== OUTPUT HORIZON MATRIX (O0 -> O1 -> O2...) ===")
        hhdr = f"{'Arm':<18} " + " ".join(f"{hn:<18}" for hn in h_names)
        lines.append(hhdr)
        lines.append("-" * len(hhdr))
        for r in results:
            cells = []
            for hn in h_names:
                h = (r.output_horizons or {}).get(hn)
                if not h:
                    cells.append(f"{'n/a':<18}")
                else:
                    tag = "PASS" if h["passed"] else f"FAIL({h['tests_failed']})"
                    detail = f"{h['tests_passed']}p/{h['tests_failed']}f"
                    cells.append(f"{tag + ' ' + detail:<18}")
            lines.append(f"{r.arm_name:<18} " + " ".join(cells))
    if any(r.patch_delta for r in results):
        lines.append("")
        lines.append("=== 4-QUADRANT PATCH DELTA VS GOLD ===")
        for r in results:
            pd = r.patch_delta or {}
            if not pd:
                continue
            lines.append(
                f"  {r.arm_name:<18} | churn={pd['arm_churn_lines']}/{pd['gold_churn_lines']} ({pd['churn_ratio_vs_gold']}x) "
                f"| missed_files={pd['did_not_get_files'] or ['none']} "
                f"| extra_files={pd['got_and_not_needed_files'] or ['none']} "
                f"| missed_syms={pd['did_not_get_symbols'][:5] or ['none']}"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prism Counterfactual Prompt-Token Replay & Live Debugger.")
    parser.add_argument("--spec", type=Path, required=True, help="JSON replay spec file (repo, base_commit, verify_cmd, arms).")
    parser.add_argument("--dry-run", action="store_true", help="Create worktrees, lint prompts, run verify_cmd without calling an LLM.")
    parser.add_argument("--keep-worktrees", action="store_true")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--out-json", type=Path, help="Optional path to save full JSON comparison report.")
    args = parser.parse_args(argv)

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    repo = Path(spec["repo"])
    arms = [
        ReplayArm(
            name=a["name"],
            prompt=a["prompt"],
            use_prism=bool(a.get("use_prism", False)),
            prism_paths=tuple(a.get("prism_paths", ())),
            prism_budget_tokens=int(a.get("prism_budget_tokens", 1800)),
            max_turns=int(a.get("max_turns", 20)),
            watchdog_abort=bool(a.get("watchdog_abort", False)),
            model=str(a.get("model", "")),
        )
        for a in spec["arms"]
    ]
    out_sets = [
        OutputSetSpec(
            name=o["name"],
            verify_cmd=o["verify_cmd"],
            commit=str(o.get("commit", "")),
            inject_files=tuple(o.get("inject_files", ())),
        )
        for o in spec.get("output_sets", ())
    ]
    results = run_replay_suite(
        repo,
        spec["base_commit"],
        arms,
        verify_cmd=spec.get("verify_cmd", ""),
        gold_commit=spec.get("gold_commit", ""),
        gold_test_files=tuple(spec.get("gold_test_files", ())),
        output_sets=out_sets,
        strip_paths=tuple(spec.get("strip_paths", (".claude/settings.json", ".claude/settings.local.json"))),
        agent_backend=spec.get("agent_backend", "claude"),
        dry_run=args.dry_run,
        keep_worktrees=args.keep_worktrees,
        timeout_seconds=args.timeout,
    )
    print("\n=== COUNTERFACTUAL PROMPT-TOKEN COMPARISON ===")
    print(format_comparison_table(results))
    if args.out_json:
        args.out_json.write_text(json.dumps([r.to_dict() for r in results], indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
