"""Zero-dependency Function-Level Causal Security Bug Lifetime Timelapse.

Traces real security fixes backwards through git history to show the *entire
lifetime* of a vulnerability rather than only the single patch commit:
  1. Follows file renames (`git log --follow -m --name-status`).
  2. Runs `git blame -l -w -M` on `<fix_sha>^1` over the exact diff hunks
     modified by each security patch to identify the concrete subset of causal
     ancestor commits that authored or eroded the vulnerable lines.
  3. Extracts and AST-normalizes the target function/method (stripping
     docstrings and pure type annotations) across chronological commits to
     separate concrete behavioral changes from invisible file chore churn.
  4. Scores every concrete frame with Prism's 12-Pole Spectrum (`BND%`, `R`,
     `TRU+ERR%`, `H`), AST branch complexity, AST/ReDoS defects, and defensive
     primitive markers.
  5. Evaluates each patch with the **Patch Quality Meter** (`STRUCTURAL_HARDENING`
     vs. `DENYLIST_ACCRETION_WARNING`) so maintainers can see whether a fix
     strengthened the boundary or started a multi-patch bypass chain.
"""
from __future__ import annotations

import ast
import copy
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from prism._safe_io import GIT_PLAIN_DIFF, GIT_PLAIN_NAMES, text_of
from prism.defects import scan_python_defects
from prism.bands import _compute_text_spectrum
from prism.skeleton import infer_se_band, split_source_lines

__all__ = [
    "assess_patch_quality",
    "format_timelapse_report",
    "trace_commit_timelapses",
    "trace_security_timelapse",
]

_DEFENSIVE_RX: dict[str, re.Pattern[str]] = {
    "constant_time": re.compile(r"\b(?:compare_digest|constant_time_compare|safe_str_cmp)\b"),
    "allowlist": re.compile(r"\b(?:ALLOWED|VALID|SAFE|STANDARD|DISALLOWED|FORBIDDEN)_[A-Z0-9_]+\b|\bfrozenset\s*\("),
    "size_or_count_cap": re.compile(r"\b(?:max_|MAX_|limit|LIMIT|_MAX_)\w*"),
    "path_guard": re.compile(
        r"\b(?:commonpath|is_relative_to|posixpath\.normpath|os\.path\.isabs|_os_alt_seps|device_names|data_filter)\b"
    ),
    "secure_temp": re.compile(r"\b(?:mkstemp|mkdtemp|NamedTemporaryFile|TemporaryDirectory)\b"),
    "explicit_raise": re.compile(r"\braise\s+[A-Z]\w*(?:Error|Exception)\b"),
}

_HUNK_RX = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_FULL_SHA_RX = re.compile(r"^[0-9a-f]{40}$")


def _git_run(repo_dir: Path, args: Sequence[str], *, timeout: int = 60) -> str:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    proc = subprocess.run(
        [*GIT_PLAIN_NAMES, "-C", str(repo_dir), *args],
        capture_output=True,
        encoding="utf-8",
        env=env,
        timeout=timeout,
        errors="replace",
    )
    return proc.stdout if proc.returncode == 0 else ""


def _parse_file_history_with_paths(repo_dir: Path, rel_path: str, max_commits: int = 600) -> list[tuple[str, str, str, str]]:
    """Return chronological ``(full_sha, date, subject, path_at_commit)`` tuples."""
    out = _git_run(
        repo_dir,
        [
            "log",
            "--root",
            "--no-relative",
            "--follow",
            "-m",
            "--name-status",
            "--format=COMMIT|%H|%ad|%s",
            "--date=short",
            f"-n{max(1, max_commits)}",
            "--",
            rel_path,
        ],
    )
    entries: list[list[str]] = []
    seen: set[str] = set()
    cur: list[str] | None = None
    cur_path = rel_path
    for line in out.splitlines():
        if line.startswith("COMMIT|"):
            if cur is not None and cur[0] not in seen:
                seen.add(cur[0])
                entries.append(cur)
            parts = line.split("|", 3)
            if len(parts) == 4:
                _, sha, dt, subj = parts
                cur = [sha, dt, subj, cur_path]
        elif line.strip() and cur is not None:
            parts = line.split("\t")
            status = parts[0]
            if status.startswith("R") and len(parts) >= 3:
                cur[3] = parts[2]
                cur_path = parts[1]
            elif len(parts) >= 2 and Path(parts[1]).name == Path(cur_path).name:
                cur[3] = parts[1]
                cur_path = parts[1]
    if cur is not None and cur[0] not in seen:
        seen.add(cur[0])
        entries.append(cur)
    entries.reverse()
    return [(e[0], e[1], e[2], e[3]) for e in entries]


def _extract_symbol_node(src: str, symbol: str) -> tuple[str | None, str | None, int]:
    """Return ``(source_slice, normalized_ast_dump, branch_count)`` for ``symbol``."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None, None, 0

    lines = split_source_lines(src)
    target_node: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    if "." in symbol:
        cls_name, fn_name = symbol.split(".", 1)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == cls_name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == fn_name:
                        target_node = item
                        break
            if target_node is not None:
                break
    else:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol:
                target_node = node
                break

    if target_node is None:
        return None, None, 0

    start = target_node.lineno
    end = getattr(target_node, "end_lineno", start)
    slice_src = "\n".join(lines[start - 1 : end])

    # Normalize AST by stripping docstrings and pure type annotations so chore-only edits
    # stay classified as invisible churn rather than behavioral mutations.
    try:
        node_copy = copy.deepcopy(target_node)
        if (
            node_copy.body
            and isinstance(node_copy.body[0], ast.Expr)
            and isinstance(node_copy.body[0].value, ast.Constant)
            and isinstance(node_copy.body[0].value.value, str)
        ):
            node_copy.body = node_copy.body[1:]
        node_copy.returns = None
        for arg in (
            list(node_copy.args.posonlyargs)
            + list(node_copy.args.args)
            + list(node_copy.args.kwonlyargs)
            + ([node_copy.args.vararg] if node_copy.args.vararg else [])
            + ([node_copy.args.kwarg] if node_copy.args.kwarg else [])
        ):
            arg.annotation = None
        for sub in ast.walk(node_copy):
            if isinstance(sub, ast.AnnAssign):
                sub.annotation = ast.Constant(value=None)

        norm = ast.dump(node_copy, include_attributes=False)
    except (RecursionError, MemoryError):
        norm = slice_src
    branches = sum(
        1
        for n in ast.walk(target_node)
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.BoolOp))
    )
    return slice_src, norm, branches


def _extract_blame_ancestors(repo_dir: Path, fix_sha: str, file_path: str) -> dict[str, int]:
    """Run ``git blame`` on ``<fix_sha>^1`` for the exact hunk lines modified by ``fix_sha``."""
    diff_out = _git_run(repo_dir, [*GIT_PLAIN_DIFF, "-U0", f"{fix_sha}^1", fix_sha, "--", file_path])
    actual_path = file_path
    if not diff_out:
        names = _git_run(repo_dir, ["diff-tree", "--relative", "--no-commit-id", "--name-only", "-r", fix_sha]).splitlines()
        cand = [n for n in names if Path(n).name == Path(file_path).name]
        if cand:
            actual_path = cand[0]
            diff_out = _git_run(repo_dir, [*GIT_PLAIN_DIFF, "-U0", f"{fix_sha}^1", fix_sha, "--", actual_path])
    if not diff_out:
        return {}

    ranges: list[tuple[int, int]] = []
    for line in diff_out.splitlines():
        m = _HUNK_RX.match(line)
        if not m:
            continue
        old_start = int(m.group(1))
        old_count = int(m.group(2)) if m.group(2) is not None else 1
        if old_count == 0:
            s = max(1, old_start - 2)
            e = max(s, old_start + 2)
        else:
            s = max(1, old_start)
            e = old_start + old_count - 1
        ranges.append((s, e))

    blamed: dict[str, int] = {}
    for s, e in ranges[:12]:
        bout = _git_run(
            repo_dir,
            ["blame", "--line-porcelain", "-w", "-M", "-L", f"{s},{e}", f"{fix_sha}^1", "--", actual_path],
        )
        for bl in bout.splitlines():
            if bl.startswith("\t"):
                continue
            tok = bl.split(" ", 1)[0]
            if _FULL_SHA_RX.match(tok) and tok != "0" * 40:
                blamed[tok] = blamed.get(tok, 0) + 1
    return blamed


def _score_source(path: str, src: str, branches: int | None = None) -> dict[str, Any]:
    sp = _compute_text_spectrum(src, path)
    p = sp["pole_shares"]
    ast_hits = scan_python_defects({path: src}, max_findings=20)
    def_hits = [name for name, rx in _DEFENSIVE_RX.items() if rx.search(src)]
    return {
        "loc": len(src.splitlines()),
        "sem_tokens": sp["semantic_tokens"],
        "H": sp["shannon_entropy_h"],
        "bnd_pct": sp["bnd_pct"],
        "press_pct": sp["pressure_pct"],
        "R": sp["rework_risk_r"],
        "tru_pct": round(p.get("TRU", 0.0) * 100.0, 2),
        "err_pct": round(p.get("ERR", 0.0) * 100.0, 2),
        "ord_pct": round(p.get("ORD", 0.0) * 100.0, 2),
        "tru_err_pct": round((p.get("TRU", 0.0) + p.get("ERR", 0.0)) * 100.0, 2),
        "risk_score": sp["risk_score"],
        "risk_tier": sp["risk_tier"],
        "branches": branches,
        "ast_defects": [d["scar_type"] for d in ast_hits],
        "defensive_markers": def_hits,
    }


def _batch_read_blobs(repo_dir: Path, specs: Sequence[str], chunk_size: int = 100) -> list[str | None]:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_LFS_SKIP_SMUDGE="1")
    blobs: list[str | None] = []
    for start_i in range(0, len(specs), chunk_size):
        chunk = specs[start_i : start_i + chunk_size]
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "cat-file", "--batch"],
            input=("\n".join(chunk) + "\n").encode("utf-8"),
            capture_output=True,
            env=env,
            timeout=120,
        )
        raw = proc.stdout
        pos = 0
        for _ in chunk:
            nl = raw.find(b"\n", pos)
            if nl == -1:
                blobs.append(None)
                continue
            header = raw[pos:nl].decode("utf-8", errors="replace")
            pos = nl + 1
            if header.endswith(" missing") or " blob " not in header:
                blobs.append(None)
                continue
            size = int(header.split(" ")[2])
            blobs.append(text_of(raw[pos : pos + size]))
            pos += size + 1
    return blobs


def assess_patch_quality(pre_metrics: Mapping[str, Any], post_metrics: Mapping[str, Any]) -> dict[str, Any]:
    """Evaluate a security patch's Prism spectral move (Patch Quality Meter).

    Distinguishes **STRUCTURAL_HARDENING** (reduces `R`, raises `BND%`, or
    adopts canonical defensive primitives with bounded branching) from
    **DENYLIST_ACCRETION_WARNING** (inflates `R` and branches while eroding
    `BND%` — the empirical signature of multi-patch bypass chains).
    """
    delta_r = round(float(post_metrics.get("R", 0.0)) - float(pre_metrics.get("R", 0.0)), 3)
    delta_bnd = round(float(post_metrics.get("bnd_pct", 0.0)) - float(pre_metrics.get("bnd_pct", 0.0)), 2)
    pre_br = int(pre_metrics.get("branches") or 0)
    post_br = int(post_metrics.get("branches") or 0)
    delta_br = post_br - pre_br
    delta_loc = int(post_metrics.get("loc", 0)) - int(pre_metrics.get("loc", 0))

    pre_defs = set(pre_metrics.get("defensive_markers") or ())
    post_defs = set(post_metrics.get("defensive_markers") or ())
    added_defs = sorted(post_defs - pre_defs)

    pre_ast = len(pre_metrics.get("ast_defects") or ())
    post_ast = len(post_metrics.get("ast_defects") or ())
    defects_closed = max(0, pre_ast - post_ast)

    if (delta_r >= 0.25 and delta_br >= 3) or (delta_br >= 5 and delta_bnd <= -0.5):
        verdict = "DENYLIST_ACCRETION_WARNING"
        reason = (
            f"Patch inflated complexity (dR={delta_r:+.2f}, dBranches={delta_br:+d}, dBND={delta_bnd:+.1f}%) — "
            "high risk of follow-on bypass chain; prefer canonical parser or allow-list primitive."
        )
    elif (
        delta_r <= -0.10
        or defects_closed > 0
        or (added_defs and delta_r <= 0.15)
        or (delta_bnd >= 0.5 and delta_br <= 2)
    ):
        verdict = "STRUCTURAL_HARDENING"
        reason = (
            f"Patch strengthened boundary structure (dR={delta_r:+.2f}, dBND={delta_bnd:+.1f}%, "
            f"dBranches={delta_br:+d}, +primitives={added_defs or 'none'})."
        )
    else:
        verdict = "NEUTRAL_PATCH"
        reason = (
            f"Localized patch with modest spectral shift (dR={delta_r:+.2f}, dBND={delta_bnd:+.1f}%, "
            f"dBranches={delta_br:+d})."
        )

    return {
        "verdict": verdict,
        "reason": reason,
        "delta_r": delta_r,
        "delta_bnd_pct": delta_bnd,
        "delta_branches": delta_br,
        "delta_loc": delta_loc,
        "added_defensive_markers": added_defs,
        "defects_closed": defects_closed,
    }


def _days_between(d1: str, d2: str) -> int:
    try:
        return (datetime.strptime(d2, "%Y-%m-%d") - datetime.strptime(d1, "%Y-%m-%d")).days
    except ValueError:
        return -1


def trace_security_timelapse(
    repo_path: str | Path,
    file_path: str,
    symbol: str,
    fix_shas: Sequence[str] = (),
    *,
    max_commits: int = 600,
) -> dict[str, Any]:
    """Trace a function's complete causal security lifetime and Prism spectrum trajectory."""
    repo_dir = Path(repo_path).resolve()
    if not _git_run(repo_dir, ["rev-parse", "--git-dir"]):
        raise FileNotFoundError(f"Not a git repository: {repo_dir}")

    history = _parse_file_history_with_paths(repo_dir, file_path, max_commits=max_commits)
    if not history:
        raise ValueError(f"No git history found for {file_path} in {repo_dir}")

    fix_full_set: set[str] = set()
    unresolved_shas: list[str] = []
    for short in fix_shas:
        full = _git_run(repo_dir, ["rev-parse", short]).strip()
        if full:
            fix_full_set.add(full)
        else:
            unresolved_shas.append(short)
    if fix_shas and not fix_full_set:
        raise ValueError(f"None of the provided fix SHA(s) resolved in git: {unresolved_shas!r}")

    blame_counts: dict[str, int] = {}
    blame_by_fix: dict[str, list[str]] = {}
    for full_fix in sorted(fix_full_set):
        b = _extract_blame_ancestors(repo_dir, full_fix, file_path)
        blame_by_fix[full_fix[:8]] = [k[:8] for k in b]
        for k, cnt in b.items():
            blame_counts[k] = blame_counts.get(k, 0) + cnt

    first_fix_idx: int | None = None
    for idx, (sha, _, _, _) in enumerate(history):
        if sha in fix_full_set:
            first_fix_idx = idx
            break

    blobs = _batch_read_blobs(repo_dir, [f"{sha}:{fpath}" for sha, _, _, fpath in history])

    concrete_frames: list[dict[str, Any]] = []
    prev_norm: str | None = None
    prev_loc = 0
    seen_birth = False
    birth_idx: int | None = None
    invisible_pre_fix = 0

    for idx, ((sha, dt, subj, fpath), blob) in enumerate(zip(history, blobs)):
        if not blob:
            continue
        fn_src, norm, branches = _extract_symbol_node(blob, symbol)
        if fn_src is None:
            continue

        is_fix = sha in fix_full_set
        is_blame = sha in blame_counts
        ast_changed = norm != prev_norm

        if not seen_birth:
            seen_birth = True
            birth_idx = idx

        if not ast_changed and not is_fix and not is_blame:
            if first_fix_idx is not None and idx < first_fix_idx:
                invisible_pre_fix += 1
            continue

        if len(concrete_frames) == 0:
            role = "BIRTH_GENESIS + CAUSAL_BLAME" if is_blame else "BIRTH_GENESIS"
        elif is_fix:
            role = "SECURITY_FIX" if not any(f["is_fix"] for f in concrete_frames) else "BYPASS_OR_FOLLOWUP_FIX"
        elif is_blame:
            role = "CAUSAL_BLAME_MUTATION" if ast_changed else "CAUSAL_BLAME_CONTEXT"
        else:
            low = subj.lower()
            if first_fix_idx is not None and idx > first_fix_idx:
                role = "POST_FIX_HARDENING" if any(k in low for k in ("fix", "guard", "limit", "reject", "prevent")) else "POST_FIX_EVOLUTION"
            else:
                role = "PRE_FIX_PARTIAL_FIX" if any(k in low for k in ("fix", "bug", "guard", "edge", "handle")) else "PRE_FIX_ACCRETION"

        fn_metrics = _score_source(fpath, fn_src, branches=branches)
        file_metrics = _score_source(fpath, blob)
        delta_fn_loc = fn_metrics["loc"] - prev_loc if concrete_frames else fn_metrics["loc"]

        frame: dict[str, Any] = {
            "file_commit_idx": idx,
            "sha": sha[:8],
            "date": dt,
            "role": role,
            "is_fix": is_fix,
            "is_causal_blame": is_blame,
            "blamed_lines": blame_counts.get(sha, 0),
            "ast_changed": ast_changed,
            "delta_fn_loc": delta_fn_loc,
            "subject": subj[:110],
            "fn_metrics": fn_metrics,
            "file_metrics": {
                "loc": file_metrics["loc"],
                "bnd_pct": file_metrics["bnd_pct"],
                "R": file_metrics["R"],
                "tru_err_pct": file_metrics["tru_err_pct"],
                "risk_tier": file_metrics["risk_tier"],
            },
        }
        if is_fix and concrete_frames:
            frame["patch_quality"] = assess_patch_quality(concrete_frames[-1]["fn_metrics"], fn_metrics)
        concrete_frames.append(frame)
        prev_norm = norm
        prev_loc = fn_metrics["loc"]

    if not concrete_frames:
        raise ValueError(f"Symbol {symbol!r} not found in history of {file_path}")

    t_birth = concrete_frames[0]
    fix_frames = [f for f in concrete_frames if f["is_fix"]]
    total_file_since_birth = len(history) - (birth_idx or 0)

    if fix_frames:
        t_first_fix = fix_frames[0]
        t_last_fix = fix_frames[-1]
        first_fix_fidx = concrete_frames.index(t_first_fix)
        t_pre_fix = concrete_frames[first_fix_fidx - 1] if first_fix_fidx > 0 else t_birth
        dwell_days = _days_between(t_birth["date"], t_first_fix["date"])
        tail_days = _days_between(t_first_fix["date"], t_last_fix["date"])
        pre_fix_concrete = [f for f in concrete_frames if f["file_commit_idx"] < t_first_fix["file_commit_idx"]]
        if len(fix_frames) >= 3:
            archetype = "MULTI_PATCH_BYPASS_CHAIN"
        elif len(pre_fix_concrete) <= 2 and dwell_days >= 365:
            archetype = "BORN_VULNERABLE_DORMANT"
        elif len(pre_fix_concrete) >= 3:
            archetype = "ACCRETION_EROSION_DRIFT"
        else:
            archetype = "BORN_VULNERABLE_ACUTE"
        overall_patch_quality = assess_patch_quality(t_pre_fix["fn_metrics"], t_last_fix["fn_metrics"])
        first_fix_date: str | None = t_first_fix["date"]
        first_fix_sha: str | None = t_first_fix["sha"]
        last_fix_date: str | None = t_last_fix["date"]
        last_fix_sha: str | None = t_last_fix["sha"]
    else:
        t_pre_fix = t_birth
        dwell_days = 0
        tail_days = 0
        pre_fix_concrete = []
        archetype = "NO_FIX_SPECIFIED"
        overall_patch_quality = assess_patch_quality(t_birth["fn_metrics"], concrete_frames[-1]["fn_metrics"])
        first_fix_date = None
        first_fix_sha = None
        last_fix_date = None
        last_fix_sha = None

    return {
        "repo": repo_dir.name,
        "file": file_path,
        "symbol": symbol,
        "archetype": archetype,
        "birth_date": t_birth["date"],
        "birth_sha": t_birth["sha"],
        "first_fix_date": first_fix_date,
        "first_fix_sha": first_fix_sha,
        "last_fix_date": last_fix_date,
        "last_fix_sha": last_fix_sha,
        "dwell_days": dwell_days,
        "patch_tail_days": tail_days,
        "total_file_commits_since_birth": total_file_since_birth,
        "invisible_file_churn_before_fix": invisible_pre_fix,
        "concrete_func_commits_total": len(concrete_frames),
        "concrete_func_commits_before_fix": len(pre_fix_concrete),
        "causal_blame_commits_count": sum(1 for f in concrete_frames if f["is_causal_blame"]),
        "security_fix_commits_count": len(fix_frames),
        "pre_fix_elevated_warning": bool(t_pre_fix["fn_metrics"]["R"] >= 1.15 or t_birth["fn_metrics"]["R"] >= 1.15),
        "overall_patch_quality": overall_patch_quality,
        "blame_by_fix": blame_by_fix,
        "frames": concrete_frames,
    }


def _discover_symbols_in_commit(repo_dir: Path, sha: str) -> list[tuple[str, str]]:
    """Auto-discover ``(file_path, symbol_name)`` pairs modified by a Python fix commit."""
    changed = _git_run(repo_dir, ["diff-tree", "--relative", "--no-commit-id", "--name-only", "-r", sha]).splitlines()
    prod_py = [
        f
        for f in changed
        if f.lower().endswith((".py", ".pyw")) and infer_se_band(f) not in ("UNIT", "INTEGRATION", "TEST")
    ]
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for path in prod_py:
        diff = _git_run(repo_dir, [*GIT_PLAIN_DIFF, "-U0", f"{sha}^1", sha, "--", path])
        [src] = _batch_read_blobs(repo_dir, [f"{sha}:./{path}"])
        if not diff or not src:
            continue
        new_lines: list[int] = []
        for ln in diff.splitlines():
            m = _HUNK_RX.match(ln)
            if m:
                s = int(m.group(3))
                c = int(m.group(4)) if m.group(4) is not None else 1
                new_lines.extend(range(s, s + max(c, 1)))
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", node.lineno)
                if any(node.lineno <= line_no <= end for line_no in new_lines):
                    pair = (path, node.name)
                    if pair not in seen:
                        seen.add(pair)
                        found.append(pair)
            elif isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        end = getattr(item, "end_lineno", item.lineno)
                        if any(item.lineno <= line_no <= end for line_no in new_lines):
                            pair = (path, f"{node.name}.{item.name}")
                            if pair not in seen:
                                seen.add(pair)
                                found.append(pair)
    return found


def trace_commit_timelapses(
    repo_path: str | Path,
    fix_shas: Sequence[str],
    *,
    max_symbols: int = 5,
    max_commits: int = 600,
) -> list[dict[str, Any]]:
    """Auto-discover modified Python symbols from ``fix_shas`` and build a timelapse for each."""
    repo_dir = Path(repo_path).resolve()
    targets: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for sha in fix_shas:
        for pair in _discover_symbols_in_commit(repo_dir, sha):
            if pair not in seen:
                seen.add(pair)
                targets.append(pair)
                if len(targets) >= max_symbols:
                    break
        if len(targets) >= max_symbols:
            break

    reports: list[dict[str, Any]] = []
    for fpath, sym in targets:
        try:
            reports.append(
                trace_security_timelapse(repo_dir, fpath, sym, fix_shas=fix_shas, max_commits=max_commits)
            )
        except ValueError:
            continue
    return reports


def format_timelapse_report(report: Mapping[str, Any]) -> str:
    """Format a causal security timelapse report into a compact human-readable table."""
    pq = report["overall_patch_quality"]
    frames = report["frames"]
    tot = max(1, int(report["total_file_commits_since_birth"]))
    conc_pct = 100.0 * int(report["concrete_func_commits_total"]) / tot
    lines = [
        f"PRISM SECURITY TIMELAPSE — {report['repo']} :: {report['file']} :: {report['symbol']}()",
        f"  Archetype   : {report['archetype']}",
        (
            f"  Lifetime    : birth={report['birth_date']} ({report['birth_sha']}) -> "
            f"1st_fix={report['first_fix_date']} (dwell={report['dwell_days']}d) -> "
            f"last_fix={report['last_fix_date']} (tail={report['patch_tail_days']}d)"
        ),
        (
            f"  Commit Funnel: {tot} file commits -> {report['concrete_func_commits_total']} concrete AST "
            f"({conc_pct:.1f}%) · {report['causal_blame_commits_count']} git-blame · "
            f"{report['security_fix_commits_count']} fixes · {report['invisible_file_churn_before_fix']} invisible pre-fix"
        ),
        f"  Patch Meter : {pq['verdict']} — {pq['reason']}",
        "",
        "  DATE        SHA       LOC(d)   BR   BND%     R     ROLE                            SUBJECT",
    ]
    for f in frames:
        m = f["fn_metrics"]
        bl = f" [BLAME:{f['blamed_lines']}L]" if f["is_causal_blame"] else ""
        role_s = (f["role"] + bl)[:30]
        lines.append(
            f"  {f['date']}  {f['sha']}  {m['loc']:3d}({f['delta_fn_loc']:+3d})  {int(m['branches'] or 0):2d}  "
            f"{m['bnd_pct']:5.1f}%  {m['R']:5.2f}  {role_s:30s}  {f['subject'][:48]}"
        )
    return "\n".join(lines)
