"""Retrograde Recursive Fixed-Point Helix Engine (`prism helix recurse` / `prism recursive-helix`).

Implements backward-wave helical optimization over a Git DAG with randomized cross-family
model selection and per-agent SPL isolation:

  1. **Cut 2 Shadow Branches (`A` @ `0°`, `B` @ `180°`) off `main` (`t`):**
     Two randomly sampled cross-family agents reason and edit **separately** inside isolated
     shadow worktrees + dedicated SPL microVMs (real `main` is never modified).
  2. **Bounded 1-Round Disagreement Pipe (`A ∩ B` vs `A △ B`):**
     After blind independent synthesis, a narrow host-brokered packet (`<=400` tok/side:
     `diff_stat`, `changed_files`, `ac_delta`, `top_objection`) lets `A` and `B` challenge
     each other without collapsing `180°` during Turn 1.
  3. **Walk Back 1 Commit (`t-1`), Rotate `+90°` (`90°` / `270°`), Strict Causal Cone:**
     Exports `t-1` as a `.git`-free snapshot (physically impossible to read `< t-1`) and mounts
     ONLY forward diffs `> t-1` (`base_to_t.diff`, `t_to_A.diff`, `t_to_B.diff`, `ab_pipe.json`)
     into 2 new randomly sampled cross-family SPL skeptics.
  4. **Recursive Pattern Change & Fixed-Point Convergence:**
     Each helical layer emits `{QUIESCENT, LOCAL_RESOLVE, ALTER_HISTORY_PROPAGATE_UP,
     WALK_BACK_FURTHER}` guarded by:
       - **Lyapunov monotonic energy gate** (must strictly improve or preserve AC/defects/divergence;
         vetoes cosmetic churn loops),
       - **State-hash cycle breaker** (halts repeated states with a `<=55`-token 3-option card),
       - **Bounded recursion** (`max_rounds`, `max_backtrack_depth`),
       - **Unbiased per-model & per-seat stats ledger** (`.prism_hub/helix_stats/recursive_helix.jsonl`).

Strictly acyclic (`prism.helix_recursive` imports ONLY `prism.helix_spl`, `prism.ac`,
`prism.defects`, `prism.security_gate`, `prism._safe_io`, and stdlib — never `prism.helix`).
Python 3.10+ stdlib only. Zero external dependencies.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import datetime
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable, Mapping, Sequence

from prism import ac as prism_ac
from prism._safe_io import safe_read_regular_file
from prism.defects import scan_boundary_defects, scan_python_defects
from prism.helix_spl import (
    SPL_BACKENDS,
    SPL_FLAVORS,
    build_per_agent_spl_specs,
    materialize_git_snapshot,
    run_per_agent_spl_pool,
)
from prism.security_gate import SecurityError, _matches_deny_list

__all__ = [
    "ModelCandidate",
    "MODEL_ROSTER",
    "PROPAGATION_ACTIONS",
    "resolve_model_candidate",
    "parse_model_pool",
    "sample_random_pair",
    "sample_random_quad",
    "analyze_branch_divergence",
    "build_disagreement_pipe_packet",
    "suggest_blame_anchor",
    "materialize_causal_cone",
    "compute_snapshot_energy",
    "energy_strictly_improves",
    "propose_ac_refinement",
    "record_recursive_stats",
    "summarize_recursive_stats",
    "format_stats_leaderboard",
    "format_recursive_helix_report",
    "run_recursive_helix",
]


@dataclass(frozen=True)
class ModelCandidate:
    """One model in the randomized Helix roster (no fixed seat assignments)."""

    alias: str
    family: str  # "openai" | "anthropic" | "google"
    runner: str  # "codex" | "claude" | "agy"
    model_id: str


MODEL_ROSTER: tuple[ModelCandidate, ...] = (
    ModelCandidate("astra", "openai", "codex", "gpt-6.3-astra"),
    ModelCandidate("sol", "openai", "codex", "gpt-6.2-sol"),
    ModelCandidate("opus", "anthropic", "claude", "opus"),
    ModelCandidate("sonnet", "anthropic", "claude", "sonnet"),
    ModelCandidate("neon", "google", "agy", "Gemini Neon (High)"),
    ModelCandidate("carbon", "google", "agy", "Gemini Carbon (High)"),
    ModelCandidate("helium", "google", "agy", "Gemini Helium (High)"),
)

_ROSTER_BY_ALIAS: dict[str, ModelCandidate] = {m.alias: m for m in MODEL_ROSTER}

PROPAGATION_ACTIONS: tuple[str, ...] = (
    "QUIESCENT",
    "LOCAL_RESOLVE",
    "ALTER_HISTORY_PROPAGATE_UP",
    "WALK_BACK_FURTHER",
)

_SKIP_TREE_DIRS: frozenset[str] = frozenset(
    {".git", ".venv", "venv", "node_modules", "__pycache__", ".prism_hub", ".prism_tag_team", ".prism_swarm"}
)


# ---------------------------------------------------------------------------
# Randomized Cross-Family Model Selection (Eliminates Seat Confounding)
# ---------------------------------------------------------------------------


def resolve_model_candidate(name: str) -> ModelCandidate:
    clean = (name or "").strip().lower()
    if clean in _ROSTER_BY_ALIAS:
        return _ROSTER_BY_ALIAS[clean]
    for m in MODEL_ROSTER:
        if m.model_id.lower() == clean:
            return m
    raise ValueError(
        f"Unknown model alias {name!r}; choose from: {', '.join(sorted(_ROSTER_BY_ALIAS))}"
    )


def parse_model_pool(pool: Sequence[str | ModelCandidate] | str | None = None) -> tuple[ModelCandidate, ...]:
    if pool is None:
        return MODEL_ROSTER
    if isinstance(pool, str):
        raw = [p.strip() for p in pool.split(",") if p.strip()]
        if not raw or raw == ["all"]:
            return MODEL_ROSTER
        items: list[ModelCandidate] = [resolve_model_candidate(p) for p in raw]
    else:
        items = [p if isinstance(p, ModelCandidate) else resolve_model_candidate(str(p)) for p in pool]
    dedup: list[ModelCandidate] = []
    seen: set[str] = set()
    for m in items:
        if m.alias not in seen:
            seen.add(m.alias)
            dedup.append(m)
    if len(dedup) < 2:
        raise ValueError(f"Model pool requires at least 2 distinct models (got {[m.alias for m in dedup]!r}).")
    return tuple(dedup)


def sample_random_pair(
    pool: Sequence[ModelCandidate],
    *,
    rng: random.Random,
    cross_family: bool = True,
    prefer_unused: Sequence[str] = (),
) -> tuple[ModelCandidate, ModelCandidate]:
    """Randomly sample 2 distinct models with zero fixed seats, preferring cross-family antipodes."""
    cands = list(pool)
    if len(cands) < 2:
        raise ValueError("Need at least 2 candidate models to sample an antipodal pair.")
    unused_set = set(prefer_unused)
    # Build all valid unordered pairs, preferring distinct families and unused candidates
    valid_pairs: list[tuple[ModelCandidate, ModelCandidate]] = []
    for i in range(len(cands)):
        for j in range(i + 1, len(cands)):
            a, b = cands[i], cands[j]
            if cross_family and a.family == b.family:
                continue
            valid_pairs.append((a, b))
    if not valid_pairs:
        for i in range(len(cands)):
            for j in range(i + 1, len(cands)):
                valid_pairs.append((cands[i], cands[j]))

    if unused_set:
        both_fresh = [p for p in valid_pairs if p[0].alias in unused_set and p[1].alias in unused_set]
        if both_fresh:
            valid_pairs = both_fresh
        else:
            one_fresh = [p for p in valid_pairs if p[0].alias in unused_set or p[1].alias in unused_set]
            if one_fresh:
                valid_pairs = one_fresh

    first, second = rng.choice(valid_pairs)
    # Randomize 0° vs 180° orientation symmetrically so no model is biased toward slot 0!
    if rng.random() < 0.5:
        first, second = second, first
    return first, second


def sample_random_quad(
    pool: Sequence[ModelCandidate],
    *,
    rng: random.Random,
    cross_family: bool = True,
) -> dict[str, ModelCandidate]:
    """Randomly sample 4 seats (`A_0deg`, `B_180deg`, `S_90deg`, `S_270deg`) with zero hardcoded pinning.

    Guarantees when pool size / family diversity permits:
      1. 4 strictly distinct model aliases across all 90° corners,
      2. Cross-family antipodes across BOTH 180° diagonals (`0° != 180°` AND `90° != 270°`), and
      3. Full 3-family coverage across the quad (so a 3rd model family is never omitted).
    """
    a_m, b_m = sample_random_pair(pool, rng=rng, cross_family=cross_family)
    remaining = [m for m in pool if m.alias not in {a_m.alias, b_m.alias}]
    if len(remaining) >= 2:
        used_fams = {a_m.family, b_m.family}
        all_fams = {m.family for m in pool}
        missing_fams = all_fams - used_fams
        # Build all candidate pairs from strictly unused models
        quad_pairs: list[tuple[ModelCandidate, ModelCandidate]] = []
        for i in range(len(remaining)):
            for j in range(i + 1, len(remaining)):
                x, y = remaining[i], remaining[j]
                if cross_family and x.family == y.family:
                    continue
                quad_pairs.append((x, y))
        if missing_fams:
            covering = [p for p in quad_pairs if p[0].family in missing_fams or p[1].family in missing_fams]
            if covering:
                quad_pairs = covering
        if quad_pairs:
            s90_m, s270_m = rng.choice(quad_pairs)
            if rng.random() < 0.5:
                s90_m, s270_m = s270_m, s90_m
            return {
                "A_0deg": a_m,
                "B_180deg": b_m,
                "S_90deg": s90_m,
                "S_270deg": s270_m,
            }
    s90_m, s270_m = sample_random_pair(
        pool, rng=rng, cross_family=cross_family, prefer_unused=[m.alias for m in remaining]
    )
    return {
        "A_0deg": a_m,
        "B_180deg": b_m,
        "S_90deg": s90_m,
        "S_270deg": s270_m,
    }


# ---------------------------------------------------------------------------
# Git Shadow Helpers & Divergence Analysis (`A ∩ B` vs `A △ B`)
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = dict(
        os.environ,
        GIT_TERMINAL_PROMPT="0",
        GIT_LFS_SKIP_SMUDGE="1",
        GIT_AUTHOR_NAME=os.environ.get("GIT_AUTHOR_NAME", "Prism Recursive Helix"),
        GIT_AUTHOR_EMAIL=os.environ.get("GIT_AUTHOR_EMAIL", "helix@prism.local"),
        GIT_COMMITTER_NAME=os.environ.get("GIT_COMMITTER_NAME", "Prism Recursive Helix"),
        GIT_COMMITTER_EMAIL=os.environ.get("GIT_COMMITTER_EMAIL", "helix@prism.local"),
    )
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        errors="replace",
        env=env,
        check=check,
        timeout=60,
    )


def _git_rev_parse(repo: Path, rev: str) -> str:
    return _git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}").stdout.strip()


def _git_parent_rev(repo: Path, rev: str, back: int = 1) -> str | None:
    proc = _git(repo, "rev-parse", "--verify", f"{rev}~{back}^{{commit}}", check=False)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def _collect_tree_files(root: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    real_root = Path(os.path.realpath(str(root)))
    for dp, dns, fns in os.walk(real_root):
        dns[:] = sorted(d for d in dns if d not in _SKIP_TREE_DIRS and not d.startswith("."))
        for fn in sorted(fns):
            fp = Path(dp) / fn
            if fp.is_symlink():
                continue
            rel = fp.relative_to(real_root).as_posix()
            if _matches_deny_list(rel):
                continue
            try:
                if fp.stat().st_size > 2_000_000:
                    continue
                raw = fp.read_bytes()
                out[rel] = raw.replace(b"\r\n", b"\n") if b"\x00" not in raw else raw
            except OSError:
                continue
    return out


def _sha256_tree(files_map: Mapping[str, bytes]) -> str:
    h = hashlib.sha256()
    for rel in sorted(files_map):
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(hashlib.sha256(files_map[rel]).digest())
    return h.hexdigest()[:16]


def _unified_diff_between_trees(base_files: Mapping[str, bytes], cand_files: Mapping[str, bytes], *, max_chars: int = 24_000) -> str:
    import difflib

    chunks: list[str] = []
    total = 0
    for rel in sorted(set(base_files) | set(cand_files)):
        b_raw = base_files.get(rel)
        c_raw = cand_files.get(rel)
        if b_raw == c_raw:
            continue
        b_lines = (b_raw or b"").decode("utf-8", errors="replace").splitlines(keepends=True)
        c_lines = (c_raw or b"").decode("utf-8", errors="replace").splitlines(keepends=True)
        ud = "".join(difflib.unified_diff(b_lines, c_lines, fromfile=f"a/{rel}", tofile=f"b/{rel}", n=2))
        if not ud:
            continue
        if total + len(ud) > max_chars:
            chunks.append(ud[: max(0, max_chars - total)] + "\n... [diff truncated]\n")
            break
        chunks.append(ud)
        total += len(ud)
    return "".join(chunks)


def _missing_invariants(
    prev_specs: Sequence[Mapping[str, Any]],
    next_specs: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Return equations from `prev_specs` NOT implied by `next_specs` (delegates to `prism.ac`)."""
    return prism_ac.missing_invariants(prev_specs, next_specs)


def _analyze_ac_branch_evidence(
    base_files: Mapping[str, bytes | str],
    a_files: Mapping[str, bytes | str],
    b_files: Mapping[str, bytes | str],
    union_changed: Sequence[str],
    *,
    max_files: int = 4,
    probe_limit: int = 2,
) -> list[dict[str, Any]]:
    """Compute bounded empty-space distinguishing witnesses and MDL compression deltas for changed `.ac` files."""
    ac_paths = [r for r in union_changed if r.endswith(".ac")][:max_files]
    evidence: list[dict[str, Any]] = []

    def _compile_text(
        raw: bytes | str | None,
    ) -> tuple[Any, Any, dict[str, Any] | None, list[dict[str, Any]], str | None]:
        if raw is None:
            return None, None, None, [], None
        try:
            txt = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
            _, laws = prism_ac.parse(txt)
            prog = prism_ac.compile_release(laws)
            comp = prism_ac.rule_compression(prog, laws)
            invs = prism_ac.output_invariants(prog, laws)
            return laws, prog, comp, invs, None
        except Exception as exc:
            return None, None, None, [], str(exc)

    for rel in ac_paths:
        base_laws, base_prog, _, base_specs, base_err = _compile_text(base_files.get(rel))
        a_laws, a_prog, a_comp, a_specs, a_err = _compile_text(a_files.get(rel))
        b_laws, b_prog, b_comp, b_specs, b_err = _compile_text(b_files.get(rel))
        base_invs = [inv["equation"] for inv in base_specs]
        a_invs = [inv["equation"] for inv in a_specs]
        b_invs = [inv["equation"] for inv in b_specs]
        probes: list[dict[str, Any]] = []
        comparison = "none"
        if a_prog is not None and b_prog is not None and a_laws and b_laws:
            comparison = "a_vs_b"
            probes = prism_ac.probe_empty_space(a_prog, a_laws, prior=b_prog, limit=probe_limit)
            if not any(p.get("distinguishes") for p in probes):
                rev = prism_ac.probe_empty_space(b_prog, b_laws, prior=a_prog, limit=probe_limit)
                if any(p.get("distinguishes") for p in rev):
                    probes = rev
        elif a_prog is not None and a_laws:
            comparison = "a_vs_base" if base_prog is not None else "a_only"
            probes = prism_ac.probe_empty_space(a_prog, a_laws, prior=base_prog, limit=probe_limit)
        elif b_prog is not None and b_laws:
            comparison = "b_vs_base" if base_prog is not None else "b_only"
            probes = prism_ac.probe_empty_space(b_prog, b_laws, prior=base_prog, limit=probe_limit)

        evidence.append(
            {
                "path": rel,
                "comparison": comparison,
                "a_error": a_err,
                "b_error": b_err,
                "base_error": base_err,
                "a_memorizing": list((a_comp or {}).get("memorizing_outputs") or []),
                "b_memorizing": list((b_comp or {}).get("memorizing_outputs") or []),
                "a_postures": {k: v["posture"] for k, v in ((a_comp or {}).get("outputs") or {}).items()},
                "b_postures": {k: v["posture"] for k, v in ((b_comp or {}).get("outputs") or {}).items()},
                "base_invariants": base_invs,
                "a_invariants": a_invs,
                "b_invariants": b_invs,
                "a_lost_invariants": _missing_invariants(base_specs, a_specs),
                "b_lost_invariants": _missing_invariants(base_specs, b_specs),
                "a_gained_invariants": _missing_invariants(a_specs, base_specs),
                "b_gained_invariants": _missing_invariants(b_specs, base_specs),
                "probes": json.loads(json.dumps(probes, default=prism_ac.serial)),
            }
        )
    return evidence


def analyze_branch_divergence(
    base_dir: str | Path,
    branch_a_dir: str | Path,
    branch_b_dir: str | Path,
) -> dict[str, Any]:
    """Compare shadow branches `A` (0°) and `B` (180°) against `base` to split `A ∩ B` vs `A △ B`."""
    base_files = _collect_tree_files(Path(base_dir))
    a_files = _collect_tree_files(Path(branch_a_dir))
    b_files = _collect_tree_files(Path(branch_b_dir))

    changed_a = {r for r in (set(base_files) | set(a_files)) if base_files.get(r) != a_files.get(r)}
    changed_b = {r for r in (set(base_files) | set(b_files)) if base_files.get(r) != b_files.get(r)}
    union_changed = sorted(changed_a | changed_b)

    consensus_exact: list[str] = []
    contested_files: list[str] = []
    only_a: list[str] = []
    only_b: list[str] = []

    for rel in union_changed:
        in_a = rel in changed_a
        in_b = rel in changed_b
        if in_a and in_b:
            if a_files.get(rel) == b_files.get(rel):
                consensus_exact.append(rel)
            else:
                contested_files.append(rel)
        elif in_a:
            only_a.append(rel)
        else:
            only_b.append(rel)

    if not union_changed:
        div_score = 0.0
    else:
        # Contested files carry double weight vs one-sided additions; exact consensus scores 0
        raw_div = (2.0 * len(contested_files) + 1.0 * (len(only_a) + len(only_b))) / (2.0 * len(union_changed))
        div_score = round(min(1.0, raw_div), 4)

    return {
        "base_tree_hash": _sha256_tree(base_files),
        "a_tree_hash": _sha256_tree(a_files),
        "b_tree_hash": _sha256_tree(b_files),
        "changed_a": sorted(changed_a),
        "changed_b": sorted(changed_b),
        "consensus_exact": consensus_exact,
        "contested_files": contested_files,
        "only_a": only_a,
        "only_b": only_b,
        "divergence_score": div_score,
        "quiescent": not union_changed,
        "ac_empty_space_evidence": _analyze_ac_branch_evidence(base_files, a_files, b_files, union_changed),
        "diff_t_to_a": _unified_diff_between_trees(base_files, a_files),
        "diff_t_to_b": _unified_diff_between_trees(base_files, b_files),
    }


def build_disagreement_pipe_packet(
    *,
    divergence: Mapping[str, Any],
    a_model: ModelCandidate,
    b_model: ModelCandidate,
    a_note: str = "",
    b_note: str = "",
    a_pipe_reply: str = "",
    b_pipe_reply: str = "",
) -> dict[str, Any]:
    """Construct the bounded 1-round adversarial disagreement pipe packet (`<=400` tok/side)."""
    return {
        "protocol": "HELIX-AB-PIPE-V1",
        "round": 1,
        "a": {
            "seat": "A_0deg",
            "model": a_model.alias,
            "family": a_model.family,
            "changed_files": list(divergence.get("changed_a") or [])[:16],
            "note": (a_note or "").strip()[:600],
            "pipe_reply": (a_pipe_reply or "").strip()[:600],
        },
        "b": {
            "seat": "B_180deg",
            "model": b_model.alias,
            "family": b_model.family,
            "changed_files": list(divergence.get("changed_b") or [])[:16],
            "note": (b_note or "").strip()[:600],
            "pipe_reply": (b_pipe_reply or "").strip()[:600],
        },
        "consensus_exact": list(divergence.get("consensus_exact") or []),
        "contested_files": list(divergence.get("contested_files") or []),
        "only_a": list(divergence.get("only_a") or []),
        "only_b": list(divergence.get("only_b") or []),
        "divergence_score": float(divergence.get("divergence_score", 0.0)),
        "ac_evidence": list(divergence.get("ac_empty_space_evidence") or [])[:4],
    }


# ---------------------------------------------------------------------------
# Strict Causal Cone Materializer (`>= t-1`, ZERO `< t-1`)
# ---------------------------------------------------------------------------


def _validate_safe_git_ref(ref: str) -> str:
    raw = str(ref or "").strip()
    if (
        not raw
        or raw.startswith("-")
        or ".." in raw
        or any(c.isspace() or ord(c) < 32 for c in raw)
    ):
        raise SecurityError(f"Unsafe git revision rejected (possible option injection): {ref!r}")
    return raw


def _filter_unified_diff_deny_list(diff_text: str) -> str:
    """Strip any `diff --git` sections touching secret/credential deny-listed paths."""
    if not diff_text:
        return ""
    out_chunks: list[str] = []
    cur_chunk: list[str] = []
    cur_denied = False
    for ln in diff_text.splitlines(keepends=True):
        if ln.startswith("diff --git "):
            if cur_chunk and not cur_denied:
                out_chunks.extend(cur_chunk)
            cur_chunk = [ln]
            parts = ln.strip().split()
            paths = [p[2:] if p.startswith(("a/", "b/")) else p for p in parts[2:4]]
            cur_denied = any(_matches_deny_list(p) for p in paths)
        else:
            cur_chunk.append(ln)
    if cur_chunk and not cur_denied:
        out_chunks.extend(cur_chunk)
    return "".join(out_chunks)


def suggest_blame_anchor(
    repo_dir: str | Path,
    *,
    head_rev: str,
    target_files: Sequence[str],
    max_lookback: int = 24,
) -> dict[str, Any]:
    """Use `git blame` on contested/changed files to locate the deepest recent causal ancestor commit.

    Empirically across 19 OSS repos, ~65% of fix chains originate at `t-1` and ~85% within `t-2`,
    while ~11-16% are deep state scars (`d=4..10`). When `WALK_BACK_FURTHER` triggers, jumping to
    `recommended_rev` skips unrelated intermediate commits while keeping the causal cone `.git`-free.
    """
    src = Path(repo_dir).expanduser().resolve()
    safe_head = _validate_safe_git_ref(head_rev)
    revs_out = _git(src, "rev-list", f"--max-count={max(2, int(max_lookback))}", safe_head, check=False).stdout
    revs = [r.strip() for r in revs_out.splitlines() if r.strip()]
    rev_idx = {sha: i for i, sha in enumerate(revs)}
    # `git blame -l` prefixes root/boundary commits with `^` and truncates them to 39 hex chars.
    rev_prefix_idx = {sha[:39]: i for i, sha in enumerate(revs) if len(sha) >= 39}
    best_depth = 1
    best_sha = revs[1] if len(revs) > 1 else (revs[0] if revs else safe_head)
    file_depths: dict[str, int] = {}

    for rel in list(target_files)[:8]:
        norm = str(rel).replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        if not norm or ".." in Path(norm).parts or _matches_deny_list(norm):
            continue
        bl = _git(src, "blame", "-l", safe_head, "--", norm, check=False)
        if bl.returncode != 0:
            continue
        # Find the most recent non-HEAD commit touching this file (nearest causal parent)
        min_d_for_file: int | None = None
        for ln in bl.stdout.splitlines()[:4000]:
            parts = ln.split(" ", 1)
            if not parts:
                continue
            sha = parts[0].lstrip("^")
            d = rev_idx.get(sha)
            if d is None and len(sha) >= 39:
                d = rev_prefix_idx.get(sha[:39])
            if d is not None and d >= 1:
                if min_d_for_file is None or d < min_d_for_file:
                    min_d_for_file = d
        if min_d_for_file is not None:
            file_depths[norm] = min_d_for_file
            if min_d_for_file > best_depth:
                best_depth = min_d_for_file
                best_sha = revs[min_d_for_file]

    return {
        "recommended_depth": best_depth,
        "recommended_rev": best_sha,
        "recommended_short_sha": best_sha[:7],
        "file_depths": file_depths,
    }


def materialize_causal_cone(
    repo_dir: str | Path,
    *,
    anchor_rev: str,
    forward_rev: str,
    diff_t_to_a: str,
    diff_t_to_b: str,
    pipe_packet: Mapping[str, Any],
    dest_dir: str | Path,
    current_tree_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Materialize a physically sealed causal cone at `anchor_rev` (`t-k`):

      - `dest_dir/repo/` contains ONLY `anchor_rev` via `git archive` (ZERO `.git` metadata —
        including any nested submodule `.git` files/dirs — physically blocking `< anchor_rev`).
      - `dest_dir/future/` contains ONLY forward diffs `> anchor_rev` (`base_to_t.diff`,
        `t_to_A.diff`, `t_to_B.diff`, `ab_pipe.json`). When `current_tree_dir` is supplied,
        `base_to_t.diff` diffs `anchor_rev` against the live accumulated shadow tree `current_t`.
    """
    src = Path(repo_dir).expanduser().resolve()
    out = Path(dest_dir).expanduser().resolve()
    safe_anchor = _validate_safe_git_ref(anchor_rev)
    if safe_anchor == "WORKTREE":
        raise SecurityError("Causal cone anchor_rev must be a pinned git commit, not WORKTREE")
    safe_forward = _validate_safe_git_ref(forward_rev)
    repo_out = out / "repo"
    future_out = out / "future"

    mat = materialize_git_snapshot(src, safe_anchor, repo_out, overwrite=True)
    # Strip top-level AND any nested submodule .git markers
    for gm in sorted(repo_out.rglob(".git"), reverse=True):
        if gm.is_dir() and not gm.is_symlink():
            shutil.rmtree(gm)
        elif gm.exists() or gm.is_symlink():
            gm.unlink()

    future_out.mkdir(parents=True, exist_ok=True)
    if current_tree_dir is not None and Path(current_tree_dir).is_dir():
        base_to_t = _unified_diff_between_trees(
            _collect_tree_files(repo_out),
            _collect_tree_files(Path(current_tree_dir)),
        )
    else:
        raw_diff = _git(src, "diff", "--no-color", f"{safe_anchor}..{safe_forward}", check=False).stdout
        base_to_t = _filter_unified_diff_deny_list(raw_diff)
    (future_out / "base_to_t.diff").write_text(base_to_t[:32_000], encoding="utf-8", newline="\n")
    (future_out / "t_to_A.diff").write_text((diff_t_to_a or "")[:32_000], encoding="utf-8", newline="\n")
    (future_out / "t_to_B.diff").write_text((diff_t_to_b or "")[:32_000], encoding="utf-8", newline="\n")
    (future_out / "ab_pipe.json").write_text(json.dumps(pipe_packet, indent=2) + "\n", encoding="utf-8", newline="\n")

    return {
        "ok": True,
        "anchor_rev": anchor_rev,
        "forward_rev": forward_rev,
        "repo_dir": str(repo_out),
        "future_dir": str(future_out),
        "has_git_history": any(repo_out.rglob(".git")),
        "files_exported": mat["files"],
        "future_artifacts": ["base_to_t.diff", "t_to_A.diff", "t_to_B.diff", "ab_pipe.json"],
    }


# ---------------------------------------------------------------------------
# Lyapunov Monotonic Energy (AC 0.20 Verified/Predicted/Continuation) & Cycle Breaker
# ---------------------------------------------------------------------------


def _is_prism_ac_text(text: str) -> bool:
    for ln in text.splitlines()[:25]:
        s = ln.strip()
        if s and not s.startswith("#"):
            return s.startswith("domain ")
    return False


def _same_typed_ac_val(actual: Any, expected: Any) -> bool:
    return type(actual) is type(expected) and actual == expected


def propose_ac_refinement(
    ac_text: str,
    evidence: Sequence[Mapping[str, Any]],
    *,
    base: int = 1,
) -> dict[str, Any]:
    """Use AC 0.20 `prism_ac.learn` + `prism_ac.replay` to synthesize reviewable `law recovered_*` proposals."""
    ev_rows = [dict(item) for item in evidence]
    learned = prism_ac.learn(ac_text, ev_rows, base)
    replayed_ok = False
    try:
        prism_ac.replay(learned["source"], base, learned["revised"])
        replayed_ok = True
    except Exception:
        replayed_ok = False
    return {
        "ok": True,
        "domain": learned["domain"],
        "proposals": learned["proposals"],
        "recovered": learned["recovered"],
        "replayed_ok": replayed_ok,
        "proposed_source": learned["source"],
        "trace": learned["trace"],
    }


def compute_snapshot_energy(
    snap_dir: str | Path,
    *,
    divergence_score: float = 0.0,
    reference_ac_cases: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the deterministic AC 0.20 Lyapunov energy vector.

    Tracks `(goalpost_drift, ac_remaining, ast_defects, ac_unknown)` plus separate
    `ac_verified` vs `ac_predicted` counts and `prism_ac.extend` continuation shifts.
    Deleting or corrupting any reference `.ac` file increases `goalpost_drift` & `ac_remaining`.
    """
    root = Path(snap_dir).expanduser().resolve()
    files = _collect_tree_files(root)
    tree_hash = _sha256_tree(files)

    py_sources: dict[str, str] = {}
    ac_sources: dict[str, str] = {}
    raw_ac_files: dict[str, str] = {}
    for rel, raw in files.items():
        if rel.endswith(".py"):
            py_sources[rel] = raw.decode("utf-8", errors="replace")
        elif rel.endswith(".ac"):
            txt = raw.decode("utf-8", errors="replace")
            raw_ac_files[rel] = txt
            if _is_prism_ac_text(txt):
                ac_sources[rel] = txt

    ast_hits = (
        [*scan_python_defects(py_sources, max_findings=30), *scan_boundary_defects(py_sources, max_findings=15)]
        if py_sources
        else []
    )

    ac_hash_h = hashlib.sha256()
    ac_laws_total = 0
    ac_records_total = 0
    ac_verified = 0
    ac_predicted = 0
    ac_unknown = 0
    ac_remaining = 0
    ac_memorizing_outputs = 0
    ac_rule_nodes = 0
    ac_invariants: dict[str, list[str]] = {}
    ac_invariants_spec: dict[str, list[dict[str, Any]]] = {}
    goalpost_drift = 0
    continuation_changes: list[dict[str, Any]] = []
    ac_errors: list[str] = []

    ref_map = reference_ac_cases or {}
    all_ac_rels = sorted(set(ac_sources) | set(ref_map))

    for rel in all_ac_rels:
        ref_entry = ref_map.get(rel)
        # Support either dict bundle {"laws", "program", "cases", "defaults"} or legacy list[(x, y)]
        ref_cases: list[tuple[dict[str, Any], dict[str, Any]]] = []
        ref_program: dict[str, Any] | None = None
        if isinstance(ref_entry, Mapping):
            ref_cases = list(ref_entry.get("cases") or [])
            ref_program = ref_entry.get("program")
        elif isinstance(ref_entry, list):
            ref_cases = list(ref_entry)

        if rel not in ac_sources:
            # Reference .ac file was deleted or its `domain` header was corrupted -> HARD DRIFT!
            goalpost_drift += 1
            ac_remaining += max(1, len(ref_cases))
            reason = "corrupted_domain_header" if rel in raw_ac_files else "deleted_reference_ac"
            ac_errors.append(f"{rel}: {reason}")
            continue

        txt = ac_sources[rel]
        ac_hash_h.update(rel.encode("utf-8"))
        ac_hash_h.update(txt.encode("utf-8"))
        try:
            _, cand_laws = prism_ac.parse(txt)
            cand_defaults, cand_combined = prism_ac.combine(cand_laws)
            cand_prog = prism_ac.compile_release(cand_laws)
            cand_comp = prism_ac.rule_compression(cand_prog, cand_laws)
            ac_laws_total += len(cand_laws)
            ac_records_total += len(cand_combined)
            ac_memorizing_outputs += len(cand_comp.get("memorizing_outputs") or [])
            ac_rule_nodes += sum(int(v.get("nodes", 0)) for v in (cand_comp.get("outputs") or {}).values())
            cand_invs = prism_ac.output_invariants(cand_prog, cand_laws)
            ac_invariants[rel] = [inv["equation"] for inv in cand_invs]
            ac_invariants_spec[rel] = [
                {
                    "equation": inv["equation"],
                    "kind": inv["kind"],
                    "terms": inv.get("terms"),
                    "exponents": inv.get("exponents"),
                    "rhs": inv.get("rhs"),
                }
                for inv in cand_invs
            ]
        except Exception as exc:
            goalpost_drift += 1
            ac_remaining += max(1, len(ref_cases))
            ac_errors.append(f"{rel}: {exc}")
            continue

        # AC 0.20 continuation check against reference program: detect exact per-observable goalpost shifts!
        if ref_program is not None:
            try:
                _, decisions = prism_ac.extend(ref_program, cand_laws)
                for obs_k, dec in decisions.items():
                    if dec.get("status") == "changed":
                        goalpost_drift += 1
                        continuation_changes.append(
                            {
                                "file": rel,
                                "observable": obs_k,
                                "status": "changed",
                                "input": json.loads(json.dumps(dec.get("input"), default=prism_ac.serial)),
                                "required": json.loads(json.dumps(dec.get("required"), default=prism_ac.serial)),
                            }
                        )
            except Exception as exc:
                goalpost_drift += 1
                ac_errors.append(f"{rel}: extend failed: {exc}")

        # Evaluate cases via AC 0.20 assess(), keeping verified / predicted / unknown strictly separate!
        eval_cases = ref_cases if ref_cases else cand_combined
        cand_input_keys = set(cand_defaults.keys()) | {k for x, _ in cand_combined for k in x}
        for x, y in eval_cases:
            # If a reference input field is missing from candidate inputs, treat as unmet unless candidate defaults cover it
            if any(k not in cand_input_keys for k in x):
                ac_remaining += 1
                goalpost_drift += 1
                continue
            try:
                rep = prism_ac.assess(cand_prog, dict(x), cand_laws)
            except ValueError as exc:
                # Contradiction against declared observation -> hard drift + unmet!
                goalpost_drift += 1
                ac_remaining += 1
                ac_errors.append(f"{rel}: contradiction: {exc}")
                continue
            ver_map = rep.get("verified") or {}
            pred_map = rep.get("predicted") or {}
            unk_list = rep.get("unknown") or []
            ac_unknown += len(unk_list)
            actual = {**pred_map, **ver_map}
            if all(k in actual and _same_typed_ac_val(actual[k], v) for k, v in y.items()):
                if all(k in ver_map and _same_typed_ac_val(ver_map[k], v) for k, v in y.items()):
                    ac_verified += 1
                else:
                    ac_predicted += 1
            else:
                ac_remaining += 1
                if ref_cases:
                    goalpost_drift += 1

        # Also credit additional verified records beyond ref_cases when candidate genuinely expands AC cleanly
        if ref_cases and len(cand_combined) > len(ref_cases) and not continuation_changes:
            extra_ver = 0
            for x, y in cand_combined[len(ref_cases) :]:
                try:
                    rep = prism_ac.assess(cand_prog, dict(x), cand_laws)
                    ver_map = rep.get("verified") or {}
                    if all(k in ver_map and _same_typed_ac_val(ver_map[k], v) for k, v in y.items()):
                        extra_ver += 1
                except ValueError:
                    goalpost_drift += 1
            ac_verified += extra_ver

    ac_digest = ac_hash_h.hexdigest()[:12]
    state_hash = hashlib.sha256(f"{tree_hash}|{ac_digest}".encode("utf-8")).hexdigest()[:16]
    return {
        "tree_hash": tree_hash,
        "ac_digest": ac_digest,
        "state_hash": state_hash,
        "goalpost_drift": goalpost_drift,
        "ac_remaining": ac_remaining,
        "ac_verified": ac_verified,
        "ac_predicted": ac_predicted,
        "ac_unknown": ac_unknown,
        "ac_memorizing_outputs": ac_memorizing_outputs,
        "ac_rule_nodes": ac_rule_nodes,
        "ac_invariants": ac_invariants,
        "ac_invariants_spec": ac_invariants_spec,
        "ac_conservation_laws": sum(len(v) for v in ac_invariants.values()),
        "ast_defects": len(ast_hits),
        "divergence_score": round(float(divergence_score), 4),
        "ac_laws": ac_laws_total,
        "ac_records": ac_records_total,
        "continuation_changes": continuation_changes,
        "ac_errors": ac_errors,
    }


def energy_strictly_improves(
    prev_e: Mapping[str, Any],
    next_e: Mapping[str, Any],
    *,
    allow_root_cause_tie: bool = False,
) -> tuple[bool, str]:
    """Lyapunov monotonicity gate using strictly measured invariants (NO synthetic divergence drop!)."""
    # Hard monotonicity: never worsen goalpost_drift, ac_remaining, ast_defects, ac_unknown, or lose verified AC support
    for k in ("goalpost_drift", "ac_remaining", "ast_defects", "ac_unknown"):
        if int(next_e.get(k, 0)) > int(prev_e.get(k, 0)):
            return False, f"lyapunov_regression:{k} ({prev_e.get(k, 0)}->{next_e.get(k, 0)})"
    if int(next_e.get("ac_verified", 0)) < int(prev_e.get("ac_verified", 0)):
        return False, f"lyapunov_regression:ac_verified ({prev_e.get('ac_verified', 0)}->{next_e.get('ac_verified', 0)})"

    # Conservation-law Lyapunov barrier (basis-invariant via exact Q-subspace membership,
    # while blocking Q -> Z-lattice downgrades and deleted conservation files!)
    prev_specs = prev_e.get("ac_invariants_spec")
    next_specs = next_e.get("ac_invariants_spec")
    if isinstance(prev_specs, Mapping) and isinstance(next_specs, Mapping):
        for rel, p_list in sorted(prev_specs.items()):
            missing = _missing_invariants(list(p_list or ()), list(next_specs.get(rel) or ()))
            if missing:
                return False, f"lyapunov_regression:conservation_broken ({rel}: {missing[0]})"
    else:
        prev_invs = prev_e.get("ac_invariants") or {}
        next_invs = next_e.get("ac_invariants") or {}
        if isinstance(prev_invs, Mapping) and isinstance(next_invs, Mapping):
            for rel, p_eqs in sorted(prev_invs.items()):
                if not p_eqs:
                    continue
                if rel not in next_invs:
                    return False, f"lyapunov_regression:conservation_broken ({rel}: {p_eqs[0]})"
                lost = sorted(set(p_eqs) - set(next_invs[rel]))
                if lost:
                    return False, f"lyapunov_regression:conservation_broken ({rel}: {lost[0]})"

    if next_e["state_hash"] == prev_e["state_hash"]:
        return False, "no_op_identical_state"

    prev_vec = (
        int(prev_e.get("goalpost_drift", 0)),
        int(prev_e.get("ac_remaining", 0)),
        int(prev_e.get("ast_defects", 0)),
        int(prev_e.get("ac_unknown", 0)),
    )
    next_vec = (
        int(next_e.get("goalpost_drift", 0)),
        int(next_e.get("ac_remaining", 0)),
        int(next_e.get("ast_defects", 0)),
        int(next_e.get("ac_unknown", 0)),
    )
    if next_vec < prev_vec:
        return True, "strict_energy_descent"
    # Genuine verified AC support gain (only when continuation has 0 goalpost shifts!)
    if (
        int(next_e.get("ac_verified", 0)) > int(prev_e.get("ac_verified", 0))
        and int(next_e.get("goalpost_drift", 0)) == 0
        and not next_e.get("continuation_changes")
    ):
        return True, "additive_verified_ac_support_gain"
    # MDL Occam tie-breaker: same verified/defect invariants, strictly fewer memorizing chains or rule nodes
    if (
        next_vec == prev_vec
        and int(next_e.get("goalpost_drift", 0)) == 0
        and not next_e.get("continuation_changes")
        and (
            int(next_e.get("ac_memorizing_outputs", 0)) < int(prev_e.get("ac_memorizing_outputs", 0))
            or (
                int(next_e.get("ac_memorizing_outputs", 0)) == int(prev_e.get("ac_memorizing_outputs", 0))
                and int(next_e.get("ac_rule_nodes", 0)) < int(prev_e.get("ac_rule_nodes", 0))
            )
        )
    ):
        return True, "mdl_compression_law_discovery"
    if (
        next_vec == prev_vec
        and int(next_e.get("goalpost_drift", 0)) == 0
        and not next_e.get("continuation_changes")
        and int(next_e.get("ac_conservation_laws", 0)) > int(prev_e.get("ac_conservation_laws", 0))
    ):
        return True, "conservation_law_discovery"
    if allow_root_cause_tie and next_vec == prev_vec:
        return True, "root_cause_t_minus_1_rewrite"
    return False, "vetoed_cosmetic_churn"


# ---------------------------------------------------------------------------
# Unbiased Per-Model & Per-Seat Stats Ledger + Leaderboard
# ---------------------------------------------------------------------------


def record_recursive_stats(
    stats_path: str | Path,
    entries: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Append per-model/per-seat participation rows to the persistent JSONL tournament ledger."""
    dest = Path(stats_path).expanduser().resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    written = 0
    with dest.open("a", encoding="utf-8", newline="\n") as fh:
        for row in entries:
            rec = {"ts": ts, **dict(row)}
            fh.write(json.dumps(rec, default=prism_ac.serial, separators=(",", ":")) + "\n")
            written += 1
    return {"ok": True, "path": str(dest), "written": written}


def summarize_recursive_stats(stats_path: str | Path) -> dict[str, Any]:
    """Aggregate unbiased per-model & per-seat stats across all logged recursive Helix runs."""
    src = Path(stats_path).expanduser().resolve()
    rows: list[dict[str, Any]] = []
    if src.is_file():
        for ln in src.read_text(encoding="utf-8", errors="replace").splitlines():
            s = ln.strip()
            if s.startswith("{"):
                try:
                    rows.append(json.loads(s))
                except json.JSONDecodeError:
                    continue

    by_model: dict[str, dict[str, Any]] = {}
    by_seat: dict[str, dict[str, int]] = {}
    for r in rows:
        m = str(r.get("model_alias") or "unknown")
        seat = str(r.get("seat") or "unknown")
        fam = str(r.get("family") or "unknown")
        rec = by_model.setdefault(
            m,
            {
                "model_alias": m,
                "family": fam,
                "runs": 0,
                "seats": {},
                "changes_proposed": 0,
                "changes_accepted": 0,
                "lyapunov_vetoes": 0,
                "unique_catches": 0,
                "quiescent_votes": 0,
                "spl_passes": 0,
                "wall_s_sum": 0.0,
                "tokens_sum": 0,
                "cost_usd_sum": 0.0,
            },
        )
        rec["runs"] += 1
        rec["seats"][seat] = rec["seats"].get(seat, 0) + 1
        if r.get("proposed_change"):
            rec["changes_proposed"] += 1
        if r.get("accepted_by_lyapunov"):
            rec["changes_accepted"] += 1
        if r.get("lyapunov_vetoed"):
            rec["lyapunov_vetoes"] += 1
        if r.get("unique_catch"):
            rec["unique_catches"] += 1
        if str(r.get("action") or "").upper() == "QUIESCENT":
            rec["quiescent_votes"] += 1
        if r.get("spl_ok", True):
            rec["spl_passes"] += 1
        rec["wall_s_sum"] += float(r.get("wall_s") or 0.0)
        rec["tokens_sum"] += int(r.get("tokens") or 0)
        rec["cost_usd_sum"] += float(r.get("cost_usd") or 0.0)

        s_rec = by_seat.setdefault(seat, {"runs": 0, "accepted_changes": 0, "unique_catches": 0})
        s_rec["runs"] += 1
        if r.get("accepted_by_lyapunov"):
            s_rec["accepted_changes"] += 1
        if r.get("unique_catch"):
            s_rec["unique_catches"] += 1

    leaderboard: list[dict[str, Any]] = []
    for m, rec in by_model.items():
        n = max(1, rec["runs"])
        prop = rec["changes_proposed"]
        acc_rate = round(100.0 * rec["changes_accepted"] / max(1, prop), 1) if prop else 0.0
        avg_wall = round(rec["wall_s_sum"] / n, 2)
        cost = round(rec["cost_usd_sum"], 4)
        # Helical efficiency rewards unique catches + accepted improvements normalized by cost & time
        score = round((rec["unique_catches"] * 2.0 + rec["changes_accepted"] * 1.0 - rec["lyapunov_vetoes"] * 0.5) / max(0.25, cost + avg_wall * 0.01), 3)
        leaderboard.append(
            {
                "model_alias": m,
                "family": rec["family"],
                "runs": rec["runs"],
                "seats": rec["seats"],
                "unique_catches": rec["unique_catches"],
                "changes_proposed": prop,
                "changes_accepted": rec["changes_accepted"],
                "acceptance_rate_pct": acc_rate,
                "lyapunov_vetoes": rec["lyapunov_vetoes"],
                "quiescent_votes": rec["quiescent_votes"],
                "spl_pass_pct": round(100.0 * rec["spl_passes"] / n, 1),
                "avg_wall_s": avg_wall,
                "total_tokens": rec["tokens_sum"],
                "total_cost_usd": cost,
                "helical_efficiency": score,
            }
        )
    leaderboard.sort(key=lambda x: (-x["helical_efficiency"], -x["unique_catches"], -x["changes_accepted"], x["model_alias"]))
    return {
        "ok": True,
        "path": str(src),
        "total_records": len(rows),
        "models_observed": len(leaderboard),
        "leaderboard": leaderboard,
        "by_seat": by_seat,
    }


def format_stats_leaderboard(summary: Mapping[str, Any]) -> str:
    lines = [
        f"=== PRISM RECURSIVE HELIX MODEL STATS ({summary.get('total_records', 0)} records, {summary.get('models_observed', 0)} models) ===",
        "Model   | Family    | Runs | Seats(A/B/90/270) | Catches | Acc/Prop | Vetoes | EffScore",
        "--------+-----------+------+-------------------+---------+----------+--------+---------",
    ]
    for row in summary.get("leaderboard") or []:
        st = row.get("seats") or {}
        seat_txt = f"{st.get('A_0deg',0)}/{st.get('B_180deg',0)}/{st.get('S_90deg',0)}/{st.get('S_270deg',0)}"
        lines.append(
            f"{row['model_alias']:<7} | {row['family']:<9} | {row['runs']:>4} | {seat_txt:<17} | "
            f"{row['unique_catches']:>7} | {row['changes_accepted']}/{row['changes_proposed']:<6} | "
            f"{row['lyapunov_vetoes']:>6} | {row['helical_efficiency']:>8.3f}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Core Retrograde Recursive Fixed-Point Loop
# ---------------------------------------------------------------------------


def _apply_file_edits(target_dir: Path, edits: Mapping[str, str | None]) -> list[str]:
    """Confined file write/delete helper for shadow branches (refuses traversal & denied secrets)."""
    real_root = Path(os.path.realpath(str(target_dir)))
    applied: list[str] = []
    for raw_rel, content in (edits or {}).items():
        rel = str(raw_rel).replace("\\", "/")
        while rel.startswith("./"):
            rel = rel[2:]
        if not rel or rel.startswith("/") or ".." in Path(rel).parts or _matches_deny_list(rel):
            raise SecurityError(f"Blocked unsafe shadow edit path: {raw_rel!r}")
        dest = (real_root / rel).resolve()
        if os.path.commonpath([str(dest), str(real_root)]) != str(real_root):
            raise SecurityError(f"Shadow edit escapes branch root: {raw_rel!r}")
        if content is None:
            if dest.is_file():
                dest.unlink()
                applied.append(rel)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(str(content), encoding="utf-8", newline="\n")
            applied.append(rel)
    return applied


def _load_reference_ac_cases(snap_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for rel, raw in _collect_tree_files(snap_dir).items():
        if rel.endswith(".ac"):
            txt = raw.decode("utf-8", errors="replace")
            if _is_prism_ac_text(txt):
                try:
                    _, laws = prism_ac.parse(txt)
                    defaults, combined = prism_ac.combine(laws)
                    prog = prism_ac.compile_release(laws)
                    out[rel] = {
                        "laws": laws,
                        "defaults": defaults,
                        "cases": combined,
                        "program": prog,
                        "source": txt,
                    }
                except Exception:
                    continue
    return out


def _build_escalation_card(reason: str, detail: str) -> str:
    return (
        f"Pick: Refine — {reason} ({detail[:28]}); freeze shadow merge.\n"
        "Approve: accept latest shadow\n"
        "Reject: discard shadow branches\n"
        "Refine: add distinguishing AC law"
    )


def format_recursive_helix_report(report: Mapping[str, Any]) -> str:
    lines = [
        f"=== PRISM RECURSIVE RETROGRADE HELIX | status={report.get('status')} | seed={report.get('seed')} ===",
        f"Base Ref       : {report.get('base_rev_short')} (t-1={report.get('parent_rev_short') or 'none'}) | main_untouched={report.get('main_untouched')}",
        f"Rounds         : {report.get('rounds_completed')}/{report.get('max_rounds')} | max_depth_reached={report.get('max_depth_reached')}/{report.get('max_backtrack_depth')}",
        f"Pool           : {', '.join(report.get('model_pool') or [])} (cross_family={report.get('cross_family')})",
    ]
    for r in report.get("rounds") or []:
        seat_map = r.get("seats") or {}
        lines.append(
            f"  Round {r['round']} (depth={r['depth']} rot={r['rotation_deg']}°) | "
            f"A(0°)={seat_map.get('A_0deg')} B(180°)={seat_map.get('B_180deg')} | "
            f"S(90°)={seat_map.get('S_90deg')} S(270°)={seat_map.get('S_270deg')} | "
            f"div={r['divergence']['divergence_score']} -> action={r['propagation_action']} ({r['lyapunov_note']})"
        )
    if report.get("escalation_card"):
        lines.append("\nEscalation Card:\n" + str(report["escalation_card"]))
    if report.get("stats_path"):
        lines.append(f"\nStats Ledger   : {report['stats_path']}")
    return "\n".join(lines)


def run_recursive_helix(
    root: str | Path = ".",
    *,
    base_rev: str = "HEAD",
    task: str = "",
    model_pool: Sequence[str | ModelCandidate] | str | None = None,
    cross_family: bool = True,
    seed: int | None = None,
    max_rounds: int = 4,
    max_backtrack_depth: int = 3,
    spl_host: str | Path | None = None,
    spl_flavor: str = "python-dev",
    spl_backend: str = "auto",
    pkg_lock: str | Path | None = None,
    in_vm_agent: bool = False,
    cpu_slots: int = 4,
    execute_spl: bool = False,
    execute: bool = False,
    state_dir: str | Path | None = None,
    stats_path: str | Path | None = None,
    agent_executor: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
    timeout: int = 180,
) -> dict[str, Any]:
    """Run Retrograde Recursive Fixed-Point Helix until agents reach `QUIESCENT` equilibrium.

    - Safe by default (`execute=False` and no `agent_executor`): materializes isolated shadow
      snapshots + strict `t-1` causal cone + per-agent SPL specs without modifying `main` or
      spending LLM tokens.
    - When `agent_executor` is supplied (or `execute=True`), executes the full recursive loop:
      blind `A`/`B` edits -> 1-round disagreement pipe -> `t-1` `+90°` causal-cone skeptics ->
      Lyapunov gate & cycle breaker -> shadow propagation until `QUIESCENT` fixed point.
    """
    if max_rounds < 1:
        raise ValueError(f"max_rounds must be >= 1, got {max_rounds!r}")
    if max_backtrack_depth < 1:
        raise ValueError(f"max_backtrack_depth must be >= 1, got {max_backtrack_depth!r}")
    if spl_flavor not in SPL_FLAVORS:
        raise ValueError(f"Unsupported --spl-flavor {spl_flavor!r}")
    if spl_backend not in SPL_BACKENDS:
        raise ValueError(f"Unsupported --spl-backend {spl_backend!r}")
    if execute and agent_executor is None:
        raise ValueError(
            "run_recursive_helix(..., execute=True) requires an explicit agent_executor "
            "(fail-closed: refusing to fabricate QUIESCENT convergence without executing agents)."
        )

    repo_dir = Path(root).expanduser().resolve()
    pool = parse_model_pool(model_pool)
    actual_seed = int(seed) if seed is not None else random.SystemRandom().randint(1, 2_147_483_647)
    rng = random.Random(actual_seed)

    t_sha = _git_rev_parse(repo_dir, base_rev)
    head_before = _git_rev_parse(repo_dir, "HEAD")
    parent_sha = _git_parent_rev(repo_dir, t_sha, back=1)

    run_id = f"rhelix_{int(time.time())}_{actual_seed % 10000:04d}"
    # Default state_dir lives strictly OUTSIDE repo_dir so git cannot walk up from a causal cone to repo/.git!
    base_state = (
        Path(state_dir).expanduser().resolve()
        if state_dir is not None
        else (Path(tempfile.gettempdir()) / "prism_helix_recursive" / run_id).resolve()
    )
    base_state.mkdir(parents=True, exist_ok=True)
    ledger_file = (
        Path(stats_path).expanduser().resolve()
        if stats_path is not None
        else (
            (base_state / "recursive_helix.jsonl").resolve()
            if state_dir is not None
            else (repo_dir / ".prism_hub" / "helix_stats" / "recursive_helix.jsonl").resolve()
        )
    )

    # Materialize clean working baseline snapshot for current candidate t (never mutating repo_dir!)
    current_t_dir = base_state / "current_t"
    materialize_git_snapshot(repo_dir, t_sha, current_t_dir, overwrite=True)
    ref_ac_cases = _load_reference_ac_cases(current_t_dir)
    current_energy = compute_snapshot_energy(current_t_dir, divergence_score=0.0, reference_ac_cases=ref_ac_cases)

    # Key seen_states purely by state_hash so both initial-state revisits and cross-depth oscillations are caught immediately!
    seen_states: set[str] = {current_energy["state_hash"]}
    rounds_log: list[dict[str, Any]] = []
    stats_rows: list[dict[str, Any]] = []

    depth = 1  # retrograde depth (1 => t-1, 2 => t-2, ...)
    max_depth_reached = 0
    status = "DRY_RUN_PLANNED" if (agent_executor is None and not execute) else "MAX_ROUNDS_REACHED"
    escalation_card: str | None = None
    halted_by: str | None = None

    effective_rounds = 1 if (agent_executor is None and not execute) else max_rounds

    for rnd in range(1, effective_rounds + 1):
        quad = sample_random_quad(pool, rng=rng, cross_family=cross_family)
        rot_deg = ((depth - 1) * 90) % 360
        rnd_dir = base_state / f"round_{rnd:02d}"
        branch_a_dir = rnd_dir / "branch_A"
        branch_b_dir = rnd_dir / "branch_B"
        shutil.copytree(current_t_dir, branch_a_dir, dirs_exist_ok=True)
        shutil.copytree(current_t_dir, branch_b_dir, dirs_exist_ok=True)

        # Phase 1: Blind independent A & B execution BEFORE running the SPL verification pool on their edits!
        a_out: dict[str, Any] = {"action": "QUIESCENT", "edits": {}, "note": "", "unique_catch": False}
        b_out: dict[str, Any] = {"action": "QUIESCENT", "edits": {}, "note": "", "unique_catch": False}
        if agent_executor is not None:
            a_out = dict(
                agent_executor(
                    {
                        "phase": "forward_blind",
                        "round": rnd,
                        "depth": depth,
                        "seat": "A_0deg",
                        "angle_deg": (0 + rot_deg) % 360,
                        "model": quad["A_0deg"],
                        "branch_dir": str(branch_a_dir),
                        "task": task,
                    }
                )
                or {}
            )
            if a_out.get("edits"):
                _apply_file_edits(branch_a_dir, a_out["edits"])

            b_out = dict(
                agent_executor(
                    {
                        "phase": "forward_blind",
                        "round": rnd,
                        "depth": depth,
                        "seat": "B_180deg",
                        "angle_deg": (180 + rot_deg) % 360,
                        "model": quad["B_180deg"],
                        "branch_dir": str(branch_b_dir),
                        "task": task,
                    }
                )
                or {}
            )
            if b_out.get("edits"):
                _apply_file_edits(branch_b_dir, b_out["edits"])

        div = analyze_branch_divergence(current_t_dir, branch_a_dir, branch_b_dir)

        # Build dedicated SPL specs pointing at the ACTUAL edited branch_A and branch_B trees!
        files_a = sorted(_collect_tree_files(branch_a_dir).keys())
        files_b = sorted(_collect_tree_files(branch_b_dir).keys())
        spl_a_pool = build_per_agent_spl_specs(
            branch_a_dir,
            [
                {
                    "slot": 0,
                    "slot_id": f"R{rnd}_A",
                    "partner": quad["A_0deg"].runner,
                    "model_id": quad["A_0deg"].model_id,
                    "snapshot_role": f"r{rnd}_branch_A",
                    "rev": "WORKTREE",
                    "short_sha": div["a_tree_hash"][:7],
                    "azimuth_deg": float((0 + rot_deg) % 360),
                    "hindsight_blind": False,
                    "ac_paths": [f for f in files_a if f.endswith(".ac")],
                    "vbap_files": files_a[:16],
                    "brief": (
                        f"RECURSIVE HELIX ROUND {rnd} [BRANCH A | {(0 + rot_deg) % 360}° | {quad['A_0deg'].alias}]\n"
                        f"Blind independent pass on shadow branch A. Objective: {task or 'Verify & improve AC/code invariants.'}\n"
                        "Edit ONLY your branch; reply with edits (or QUIESCENT if no change needed)."
                    ),
                }
            ],
            spl_host=spl_host,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            state_dir=rnd_dir / "spl_a",
            materialize_snapshots=True,
            in_vm_agent=in_vm_agent,
        )
        spl_b_pool = build_per_agent_spl_specs(
            branch_b_dir,
            [
                {
                    "slot": 1,
                    "slot_id": f"R{rnd}_B",
                    "partner": quad["B_180deg"].runner,
                    "model_id": quad["B_180deg"].model_id,
                    "snapshot_role": f"r{rnd}_branch_B",
                    "rev": "WORKTREE",
                    "short_sha": div["b_tree_hash"][:7],
                    "azimuth_deg": float((180 + rot_deg) % 360),
                    "hindsight_blind": False,
                    "ac_paths": [f for f in files_b if f.endswith(".ac")],
                    "vbap_files": files_b[:16],
                    "brief": (
                        f"RECURSIVE HELIX ROUND {rnd} [BRANCH B | {(180 + rot_deg) % 360}° | {quad['B_180deg'].alias}]\n"
                        f"Blind independent antipodal pass on shadow branch B. Objective: {task or 'Verify & improve AC/code invariants.'}\n"
                        "Edit ONLY your branch; reply with edits (or QUIESCENT if no change needed)."
                    ),
                }
            ],
            spl_host=spl_host,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            state_dir=rnd_dir / "spl_b",
            materialize_snapshots=True,
            in_vm_agent=in_vm_agent,
        )
        ab_spl_pool = {
            "mode": "per_agent_spl_pool",
            "agent_spl_count": 2,
            "state_dir": str(rnd_dir),
            "in_vm_agent": bool(in_vm_agent),
            "status": "PLANNED_DRY_RUN",
            "ok": True,
            "units": [*spl_a_pool["units"], *spl_b_pool["units"]],
        }
        if execute_spl:
            ab_spl_pool = run_per_agent_spl_pool(ab_spl_pool, cpu_slots=cpu_slots, timeout=timeout)
            if not ab_spl_pool.get("ok"):
                status = "SPL_POOL_BLOCKED"
                halted_by = "SPL_AB_GATE"
                rounds_log.append(
                    {
                        "round": rnd,
                        "depth": depth,
                        "rotation_deg": rot_deg,
                        "seats": {k: v.alias for k, v in quad.items()},
                        "ab_spl_pool": ab_spl_pool,
                        "divergence": {k: v for k, v in div.items() if not k.startswith("diff_")},
                        "propagation_action": "HALTED_SPL",
                        "lyapunov_note": "spl_ab_blocked",
                    }
                )
                break

        # Phase 2: Bounded 1-round disagreement pipe between A and B
        a_pipe_reply = ""
        b_pipe_reply = ""
        if agent_executor is not None and not div["quiescent"]:
            draft_pipe = build_disagreement_pipe_packet(
                divergence=div,
                a_model=quad["A_0deg"],
                b_model=quad["B_180deg"],
                a_note=str(a_out.get("note") or ""),
                b_note=str(b_out.get("note") or ""),
            )
            a_pipe_res = dict(
                agent_executor(
                    {
                        "phase": "disagreement_pipe",
                        "round": rnd,
                        "depth": depth,
                        "seat": "A_0deg",
                        "angle_deg": (0 + rot_deg) % 360,
                        "model": quad["A_0deg"],
                        "pipe_packet": draft_pipe,
                    }
                )
                or {}
            )
            b_pipe_res = dict(
                agent_executor(
                    {
                        "phase": "disagreement_pipe",
                        "round": rnd,
                        "depth": depth,
                        "seat": "B_180deg",
                        "angle_deg": (180 + rot_deg) % 360,
                        "model": quad["B_180deg"],
                        "pipe_packet": draft_pipe,
                    }
                )
                or {}
            )
            a_pipe_reply = str(a_pipe_res.get("pipe_reply") or a_pipe_res.get("note") or "")
            b_pipe_reply = str(b_pipe_res.get("pipe_reply") or b_pipe_res.get("note") or "")

        pipe_packet = build_disagreement_pipe_packet(
            divergence=div,
            a_model=quad["A_0deg"],
            b_model=quad["B_180deg"],
            a_note=str(a_out.get("note") or ""),
            b_note=str(b_out.get("note") or ""),
            a_pipe_reply=a_pipe_reply,
            b_pipe_reply=b_pipe_reply,
        )

        # Phase 3: Walk back to t - depth, rotate +90° (90° / 270°), seal strict causal cone (>= t-depth, ZERO < t-depth)
        anchor_sha = _git_parent_rev(repo_dir, t_sha, back=depth) or t_sha
        max_depth_reached = max(max_depth_reached, depth)
        cone_dir = rnd_dir / f"causal_cone_t_minus_{depth}"
        cone = materialize_causal_cone(
            repo_dir,
            anchor_rev=anchor_sha,
            forward_rev=t_sha,
            diff_t_to_a=div["diff_t_to_a"],
            diff_t_to_b=div["diff_t_to_b"],
            pipe_packet=pipe_packet,
            dest_dir=cone_dir,
            current_tree_dir=current_t_dir,
        )
        # Keep blame_hint strictly host-side (NEVER expose SHAs < t-depth inside `cone` passed to skeptics!)
        contested_or_changed = div["contested_files"] or div["changed_a"] or div["changed_b"]
        host_blame_hint = (
            suggest_blame_anchor(repo_dir, head_rev=t_sha, target_files=contested_or_changed)
            if contested_or_changed
            else {"recommended_depth": depth, "recommended_rev": anchor_sha, "recommended_short_sha": anchor_sha[:7], "file_depths": {}}
        )

        cone_files = sorted(_collect_tree_files(Path(cone["repo_dir"])).keys())
        cone_ac = [f for f in cone_files if f.endswith(".ac")]
        retro_slots = [
            {
                "slot": 0,
                "slot_id": f"R{rnd}_S90",
                "partner": quad["S_90deg"].runner,
                "model_id": quad["S_90deg"].model_id,
                "snapshot_role": f"r{rnd}_retro_90",
                "rev": "WORKTREE",
                "short_sha": anchor_sha[:7],
                "azimuth_deg": float((90 + rot_deg) % 360),
                "hindsight_blind": False,
                "ac_paths": cone_ac,
                "vbap_files": cone_files[:16],
                "brief": (
                    f"RETROGRADE HELIX ROUND {rnd} [t-{depth} | {(90 + rot_deg) % 360}° | {quad['S_90deg'].alias}]\n"
                    f"Causal cone: ONLY t-{depth} ({anchor_sha[:7]}) + forward diffs in .helix_future/ (blind to < t-{depth}).\n"
                    "Skeptic A/B changes; emit QUIESCENT | LOCAL_RESOLVE | ALTER_HISTORY_PROPAGATE_UP | WALK_BACK_FURTHER."
                ),
            },
            {
                "slot": 1,
                "slot_id": f"R{rnd}_S270",
                "partner": quad["S_270deg"].runner,
                "model_id": quad["S_270deg"].model_id,
                "snapshot_role": f"r{rnd}_retro_270",
                "rev": "WORKTREE",
                "short_sha": anchor_sha[:7],
                "azimuth_deg": float((270 + rot_deg) % 360),
                "hindsight_blind": False,
                "ac_paths": cone_ac,
                "vbap_files": cone_files[:16],
                "brief": (
                    f"RETROGRADE HELIX ROUND {rnd} [t-{depth} | {(270 + rot_deg) % 360}° | {quad['S_270deg'].alias}]\n"
                    f"Causal cone: ONLY t-{depth} ({anchor_sha[:7]}) + forward diffs in .helix_future/ (blind to < t-{depth}).\n"
                    "Skeptic A/B changes from 180° opposite S90; emit QUIESCENT | LOCAL_RESOLVE | ALTER_HISTORY_PROPAGATE_UP | WALK_BACK_FURTHER."
                ),
            },
        ]
        retro_spl_pool = build_per_agent_spl_specs(
            cone["repo_dir"],
            retro_slots,
            spl_host=spl_host,
            spl_flavor=spl_flavor,
            spl_backend=spl_backend,
            pkg_lock=pkg_lock,
            state_dir=rnd_dir / "spl_retro",
            materialize_snapshots=True,
            in_vm_agent=in_vm_agent,
            extra_copy_dirs={".helix_future": cone["future_dir"]},
        )
        if execute_spl:
            retro_spl_pool = run_per_agent_spl_pool(retro_spl_pool, cpu_slots=cpu_slots, timeout=timeout)
            if not retro_spl_pool.get("ok"):
                status = "SPL_POOL_BLOCKED"
                halted_by = "SPL_RETRO_GATE"
                rounds_log.append(
                    {
                        "round": rnd,
                        "depth": depth,
                        "rotation_deg": rot_deg,
                        "seats": {k: v.alias for k, v in quad.items()},
                        "ab_spl_pool": ab_spl_pool,
                        "retro_spl_pool": retro_spl_pool,
                        "causal_cone": cone,
                        "host_blame_hint": host_blame_hint,
                        "divergence": {k: v for k, v in div.items() if not k.startswith("diff_")},
                        "propagation_action": "HALTED_SPL",
                        "lyapunov_note": "spl_retro_blocked",
                    }
                )
                break

        # Pure dry-run: plan round 1 cleanly and return without spending LLM tokens
        if agent_executor is None and not execute:
            rounds_log.append(
                {
                    "round": rnd,
                    "depth": depth,
                    "rotation_deg": rot_deg,
                    "seats": {k: v.alias for k, v in quad.items()},
                    "ab_spl_pool": ab_spl_pool,
                    "retro_spl_pool": retro_spl_pool,
                    "causal_cone": cone,
                    "host_blame_hint": host_blame_hint,
                    "pipe_packet": pipe_packet,
                    "divergence": {k: v for k, v in div.items() if not k.startswith("diff_")},
                    "energy_before": current_energy,
                    "energy_after": current_energy,
                    "propagation_action": "PLANNED_DRY_RUN",
                    "lyapunov_note": "dry_run",
                }
            )
            for seat_k, m_cand in quad.items():
                stats_rows.append(
                    {
                        "run_id": run_id,
                        "seed": actual_seed,
                        "round": rnd,
                        "depth": depth,
                        "seat": seat_k,
                        "model_alias": m_cand.alias,
                        "family": m_cand.family,
                        "runner": m_cand.runner,
                        "action": "PLANNED_DRY_RUN",
                        "proposed_change": False,
                        "accepted_by_lyapunov": False,
                        "lyapunov_vetoed": False,
                        "unique_catch": False,
                        "spl_ok": bool(ab_spl_pool.get("ok", True) and retro_spl_pool.get("ok", True)),
                        "wall_s": 0.0,
                        "tokens": 0,
                        "cost_usd": 0.0,
                    }
                )
            break

        # Invoke 90° and 270° retrograde skeptics on the strict causal cone (zero < t-depth leaks!)
        s90_out = dict(
            agent_executor(
                {
                    "phase": "retrograde_skeptic",
                    "round": rnd,
                    "depth": depth,
                    "seat": "S_90deg",
                    "angle_deg": (90 + rot_deg) % 360,
                    "model": quad["S_90deg"],
                    "causal_cone": cone,
                    "pipe_packet": pipe_packet,
                    "task": task,
                }
            )
            or {}
        )

        s270_out = dict(
            agent_executor(
                {
                    "phase": "retrograde_skeptic",
                    "round": rnd,
                    "depth": depth,
                    "seat": "S_270deg",
                    "angle_deg": (270 + rot_deg) % 360,
                    "model": quad["S_270deg"],
                    "causal_cone": cone,
                    "pipe_packet": pipe_packet,
                    "task": task,
                }
            )
            or {}
        )

        act90 = str(s90_out.get("action") or "QUIESCENT").upper()
        act270 = str(s270_out.get("action") or "QUIESCENT").upper()
        for a in (act90, act270):
            if a not in PROPAGATION_ACTIONS:
                raise ValueError(f"Unsupported propagation action {a!r}; expected one of {PROPAGATION_ACTIONS}")

        # Combine retrograde decisions (priority: ALTER_HISTORY > WALK_BACK > LOCAL_RESOLVE > QUIESCENT)
        if "ALTER_HISTORY_PROPAGATE_UP" in (act90, act270):
            chosen_action = "ALTER_HISTORY_PROPAGATE_UP"
        elif "WALK_BACK_FURTHER" in (act90, act270):
            chosen_action = "WALK_BACK_FURTHER"
        elif "LOCAL_RESOLVE" in (act90, act270) or not div["quiescent"]:
            chosen_action = "LOCAL_RESOLVE"
        else:
            chosen_action = "QUIESCENT"

        # Evaluate candidate next shadow tree & Lyapunov monotonicity
        candidate_dir = rnd_dir / "candidate_next"
        shutil.copytree(current_t_dir, candidate_dir, dirs_exist_ok=True)
        merged_edits: dict[str, str | None] = {}
        selected_branch: str | None = None
        skeptic_conflict = False

        if chosen_action == "ALTER_HISTORY_PROPAGATE_UP":
            # Build on t-depth (cone["repo_dir"]), detect conflicting S90/S270 edits, and replay non-overlapping forward edits from current_t_dir!
            edits_90: dict[str, str | None] = {}
            edits_270: dict[str, str | None] = {}
            for k_e in ("history_edits", "edits"):
                if isinstance(s90_out.get(k_e), Mapping):
                    edits_90.update(s90_out[k_e])
                if isinstance(s270_out.get(k_e), Mapping):
                    edits_270.update(s270_out[k_e])
            overlap = set(edits_90) & set(edits_270)
            if any(edits_90[p] != edits_270[p] for p in overlap):
                skeptic_conflict = True
            else:
                merged_edits = {**edits_90, **edits_270}
                # Three-way shadow replay: start from t-depth, apply history_edits, preserve non-overlapping forward changes from current_t_dir
                shutil.rmtree(candidate_dir)
                shutil.copytree(Path(cone["repo_dir"]), candidate_dir)
                base_cone_files = _collect_tree_files(Path(cone["repo_dir"]))
                cur_t_files = _collect_tree_files(current_t_dir)
                for rel_f, raw_b in cur_t_files.items():
                    if rel_f not in merged_edits and base_cone_files.get(rel_f) != raw_b:
                        dst_f = (candidate_dir / rel_f).resolve()
                        if os.path.commonpath([str(dst_f), str(candidate_dir.resolve())]) == str(candidate_dir.resolve()):
                            dst_f.parent.mkdir(parents=True, exist_ok=True)
                            dst_f.write_bytes(raw_b)
        elif chosen_action == "LOCAL_RESOLVE":
            explicit_pick = str(s90_out.get("prefer_branch") or s270_out.get("prefer_branch") or "").upper()
            if explicit_pick in ("A", "B"):
                selected_branch = explicit_pick
            elif div["changed_b"] and not div["changed_a"]:
                selected_branch = "B"
            elif div["changed_a"] and not div["changed_b"]:
                selected_branch = "A"
            elif div["changed_a"] and div["changed_b"]:
                # Unbiased Lyapunov + MDL Occam comparison between A and B (zero seat-A bias!)
                e_a = compute_snapshot_energy(branch_a_dir, divergence_score=div["divergence_score"], reference_ac_cases=ref_ac_cases)
                e_b = compute_snapshot_energy(branch_b_dir, divergence_score=div["divergence_score"], reference_ac_cases=ref_ac_cases)
                rank_key = lambda e: (
                    int(e.get("goalpost_drift", 0)),
                    int(e.get("ac_remaining", 0)),
                    int(e.get("ast_defects", 0)),
                    int(e.get("ac_unknown", 0)),
                    -int(e.get("ac_verified", 0)),
                    int(e.get("ac_memorizing_outputs", 0)),
                    int(e.get("ac_rule_nodes", 0)),
                )
                selected_branch = "B" if rank_key(e_b) < rank_key(e_a) else "A"
            if selected_branch == "B" and div["changed_b"]:
                shutil.rmtree(candidate_dir)
                shutil.copytree(branch_b_dir, candidate_dir)
            elif selected_branch == "A" and div["changed_a"]:
                shutil.rmtree(candidate_dir)
                shutil.copytree(branch_a_dir, candidate_dir)
            for src_out in (s90_out, s270_out):
                if isinstance(src_out.get("edits"), Mapping):
                    merged_edits.update(src_out["edits"])

        if merged_edits and not skeptic_conflict:
            _apply_file_edits(candidate_dir, merged_edits)

        next_energy = compute_snapshot_energy(candidate_dir, divergence_score=div["divergence_score"], reference_ac_cases=ref_ac_cases)

        accepted = False
        vetoed = False
        lyap_note = "quiescent"
        cycle_hit = False
        prev_energy_snapshot = dict(current_energy)

        if skeptic_conflict:
            vetoed = True
            lyap_note = "skeptic_90_270_edit_conflict"
            escalation_card = _build_escalation_card("SKEPTIC_CONFLICT", f"r{rnd}:S90_vs_S270")
            status = "ESCALATED_SKEPTIC_CONFLICT"
        elif chosen_action == "QUIESCENT":
            lyap_note = "fixed_point_reached"
        elif chosen_action == "WALK_BACK_FURTHER":
            if depth < max_backtrack_depth and _git_parent_rev(repo_dir, t_sha, back=depth + 1) is not None:
                depth += 1
                lyap_note = f"stepped_back_to_t_minus_{depth}"
                accepted = True
            else:
                lyap_note = "max_backtrack_depth_reached"
                escalation_card = _build_escalation_card("MAX_BACKTRACK_DEPTH", f"depth={depth}")
                status = "ESCALATED_DEPTH_CAP"
        else:
            state_key = next_energy["state_hash"]
            if state_key in seen_states:
                cycle_hit = True
                lyap_note = "cycle_broken_repeated_state"
                escalation_card = _build_escalation_card("STATE_CYCLE_BROKEN", f"r{rnd}:{state_key[:8]}")
                status = "CYCLE_BROKEN"
            else:
                imp_ok, lyap_note = energy_strictly_improves(
                    current_energy,
                    next_energy,
                    allow_root_cause_tie=(chosen_action == "ALTER_HISTORY_PROPAGATE_UP"),
                )
                if imp_ok:
                    shutil.rmtree(current_t_dir)
                    shutil.copytree(candidate_dir, current_t_dir)
                    current_energy = next_energy
                    seen_states.add(state_key)
                    accepted = True
                    if chosen_action == "ALTER_HISTORY_PROPAGATE_UP":
                        depth = 1
                else:
                    vetoed = True

        rounds_log.append(
            {
                "round": rnd,
                "depth": depth,
                "rotation_deg": rot_deg,
                "seats": {k: v.alias for k, v in quad.items()},
                "ab_spl_pool": ab_spl_pool,
                "retro_spl_pool": retro_spl_pool,
                "causal_cone": cone,
                "host_blame_hint": host_blame_hint,
                "pipe_packet": pipe_packet,
                "divergence": {k: v for k, v in div.items() if not k.startswith("diff_")},
                "energy_before": prev_energy_snapshot,
                "energy_after": next_energy,
                "propagation_action": chosen_action,
                "selected_branch": selected_branch,
                "accepted_by_lyapunov": accepted,
                "lyapunov_vetoed": vetoed,
                "lyapunov_note": lyap_note,
            }
        )

        # Log honest per-seat stats (credit accepted_by_lyapunov ONLY to seats whose contribution won!)
        ab_ok = bool(ab_spl_pool.get("ok", True))
        retro_ok = bool(retro_spl_pool.get("ok", True))
        seat_outputs = {
            "A_0deg": (a_out, bool(div["changed_a"]), str(a_out.get("action") or ("LOCAL_RESOLVE" if div["changed_a"] else "QUIESCENT")), ab_ok, selected_branch == "A"),
            "B_180deg": (b_out, bool(div["changed_b"]), str(b_out.get("action") or ("LOCAL_RESOLVE" if div["changed_b"] else "QUIESCENT")), ab_ok, selected_branch == "B"),
            "S_90deg": (s90_out, act90 != "QUIESCENT", act90, retro_ok, act90 == chosen_action and chosen_action in ("ALTER_HISTORY_PROPAGATE_UP", "WALK_BACK_FURTHER", "LOCAL_RESOLVE")),
            "S_270deg": (s270_out, act270 != "QUIESCENT", act270, retro_ok, act270 == chosen_action and chosen_action in ("ALTER_HISTORY_PROPAGATE_UP", "WALK_BACK_FURTHER", "LOCAL_RESOLVE")),
        }
        for seat_k, m_cand in quad.items():
            sout, prop_flag, s_act, s_spl_ok, contributed = seat_outputs[seat_k]
            stats_rows.append(
                {
                    "run_id": run_id,
                    "seed": actual_seed,
                    "round": rnd,
                    "depth": depth,
                    "seat": seat_k,
                    "model_alias": m_cand.alias,
                    "family": m_cand.family,
                    "runner": m_cand.runner,
                    "action": s_act,
                    "proposed_change": prop_flag,
                    "accepted_by_lyapunov": bool(accepted and prop_flag and contributed),
                    "lyapunov_vetoed": bool(vetoed and prop_flag and contributed),
                    "unique_catch": bool(sout.get("unique_catch", False)),
                    "spl_ok": s_spl_ok,
                    "wall_s": float(sout.get("wall_s") or 0.0),
                    "tokens": int(sout.get("tokens") or 0),
                    "cost_usd": float(sout.get("cost_usd") or 0.0),
                }
            )

        if chosen_action == "QUIESCENT":
            status = "CONVERGED_FIXED_POINT"
            break
        if cycle_hit or status in ("ESCALATED_DEPTH_CAP", "ESCALATED_SKEPTIC_CONFLICT"):
            break

    head_after = _git_rev_parse(repo_dir, "HEAD")
    record_recursive_stats(ledger_file, stats_rows)
    stats_summary = summarize_recursive_stats(ledger_file)

    ok = status in ("CONVERGED_FIXED_POINT", "DRY_RUN_PLANNED")
    return {
        "ok": ok,
        "mode": "recursive-helix",
        "run_id": run_id,
        "status": status,
        "halted_by": halted_by,
        "seed": actual_seed,
        "cross_family": bool(cross_family),
        "model_pool": [m.alias for m in pool],
        "base_rev": t_sha,
        "base_rev_short": t_sha[:7],
        "parent_rev": parent_sha,
        "parent_rev_short": parent_sha[:7] if parent_sha else None,
        "main_untouched": head_before == head_after,
        "rounds_completed": len(rounds_log),
        "max_rounds": max_rounds,
        "max_backtrack_depth": max_backtrack_depth,
        "max_depth_reached": max_depth_reached,
        "final_energy": current_energy,
        "final_shadow_dir": str(current_t_dir),
        "escalation_card": escalation_card,
        "stats_path": str(ledger_file),
        "stats_summary": stats_summary,
        "rounds": rounds_log,
    }
