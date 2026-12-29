"""Private Multi-Repo OSS Source-History Tree Climber & Toggleable Independence Controls (H-19).

Climbs real consecutive historical commit chains (`c_1 -> c_2 -> ... -> c_K`) on private local
forks strictly WITHOUT debugging (1-shot patch per commit, 0 test retries, binary historical
`pytest` oracle).

Default mode (knobs OFF): fast everyday zero-debug climb with Reverse-Prism `hydrate_spans` +
O(1) Full-Spectrum Modulation (`prism.spectrum_mod`).

Four independently toggleable Independence Knobs (`--independence all` flips all four ON):
  1. `--alternate-families` : rotate vendor families commit-by-commit (`claude -> agy:gemini -> codex`)
                              so no single black-box vendor sees consecutive steps.
  2. `--hide-tests`         : Spec-Only Hard Mode — hide historical test diffs until scoring.
  3. `--alpha-blind`        : AST-isomorphic internal symbol scrambling (`_helper -> _pfn_001`)
                              across workspace + test files to separate reasoning from GitHub memorization.
  4. `--canary-check`       : Split-Brain Canary Probe — plant a fresh 40-bit runtime nonce rule in
                              cold Session 1, tear down, and probe cold same-family vs. alternate-family
                              (logged to JSONL for delayed `t+24h` / `t+7d` re-probing).
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

from prism.helix_spl import materialize_git_snapshot
from prism.skeleton import (
    compress_skeleton,
    estimate_tokens,
    extract_branch_guards,
    extract_call_edges,
    extract_file_skeleton,
    hydrate_spans,
    render_skeleton,
)
from prism.spectrum_mod import (
    LENSES,
    LENS_ORDER,
    LENS_STEERING_FRAMES,
    audit_modulated_spectrum,
    extract_implicit_skeleton,
    invoke_cold_prompt,
    parse_modulation_json,
    stamp_text,
)

DEFAULT_RELAY_FAMILIES: tuple[str, ...] = (
    "claude",
    "agy:gemini-4-neon-medium",
    "codex:gpt-6.3-astra",
)

_STOP = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "self", "assert", "assertequal",
    "def", "class", "import", "test", "tests", "true", "false", "none", "return", "datetime",
    "cal", "calendar", "start", "result", "expected", "merge", "pull", "request", "async", "await",
})


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True, errors="replace")


# ---------------------------------------------------------------------------
# 1. Repo-Agnostic Random Historical Commit-Chain Discovery
# ---------------------------------------------------------------------------


def _is_test_path(rel: str) -> bool:
    p = Path(rel)
    parts = [x.lower() for x in p.parts]
    return (
        "tests" in parts
        or "test" in parts
        or p.name.lower().startswith("test")
        or p.name.lower().endswith("_test.py")
    )


def discover_climb_chain(
    repo_path: Path,
    *,
    steps: int = 5,
    seed: int = 20261228,
    scan_limit: int = 60,
    max_prod_files: int = 4,
) -> list[str]:
    """Deterministically sample a contiguous chronological chain of testable code+test commits on ANY git repo."""
    shas = _git(repo_path, "rev-list", "--first-parent", f"-n{scan_limit}", "HEAD").splitlines()
    shas.reverse()  # chronological: older -> newer

    testable: list[str] = []
    for sha in shas:
        try:
            files = [
                f.strip()
                for f in _git(repo_path, "diff", "--diff-filter=AM", "--name-only", f"{sha}^1", sha).splitlines()
                if f.strip()
            ]
        except subprocess.CalledProcessError:
            continue
        py_files = [f for f in files if f.endswith(".py")]
        src = [
            f for f in py_files
            if not _is_test_path(f)
            and not f.startswith(("examples/", "docs/", "scripts/", "setup.py", "."))
            and Path(f).name != "conftest.py"
        ]
        tst = [f for f in py_files if _is_test_path(f)]
        # Skip generic branch-to-branch release merges (e.g. "Merge pull request #941 from .../develop")
        subj = _git(repo_path, "log", "-1", "--format=%s", sha).strip()
        if re.search(r"\bfrom\s+\S+/(?:develop|main|master)\b", subj, re.IGNORECASE):
            continue
        if src and tst and len(src) <= max_prod_files:
            testable.append(sha[:10])

    if not testable:
        return []
    k = max(1, min(int(steps), len(testable)))
    rng = random.Random(int(seed))
    start = rng.randint(0, max(0, len(testable) - k))
    return testable[start : start + k]


# ---------------------------------------------------------------------------
# 2. Knob #3: Deterministic AST-Isomorphic Alpha-Blind Scrambler
# ---------------------------------------------------------------------------


def build_alpha_blind_map(work_root: Path, *, seed: int = 20261228) -> dict[str, str]:
    """Collect private/internal Python function & method names (`_foo`, non-dunder) and map them to opaque `_pfn_NNN` tokens.

    Preserves public API names, dunder methods (`__init__`), stdlib names, and exact AST/runtime semantics
    while erasing recognizable internal symbol names from GitHub training data.
    """
    internal_names: set[str] = set()
    for p in sorted(work_root.rglob("*.py")):
        rel = p.relative_to(work_root).as_posix()
        if _is_test_path(rel) or rel.startswith(("examples/", "docs/", "setup.py")):
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nm = node.name
                if nm.startswith("_") and not (nm.startswith("__") and nm.endswith("__")) and len(nm) >= 4:
                    internal_names.add(nm)
    ordered = sorted(internal_names)
    rng = random.Random(int(seed))
    ids = list(range(101, 101 + len(ordered)))
    rng.shuffle(ids)
    return {name: f"_pfn_{num:03d}" for name, num in zip(ordered, ids)}


def apply_alpha_blind_text(text: str, rename_map: Mapping[str, str]) -> str:
    """Apply whole-identifier token replacement cleanly across Python source or test files."""
    if not rename_map or not text:
        return text
    # Sort longest first so overlapping prefixes never collide
    pat = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(rename_map, key=len, reverse=True)) + r")\b")
    return pat.sub(lambda m: rename_map[m.group(1)], text)


def apply_alpha_blind_workspace(work_root: Path, rename_map: Mapping[str, str]) -> int:
    """Rewrite all `.py` files in an isolated workspace using `rename_map`. Returns count of files modified."""
    if not rename_map:
        return 0
    changed = 0
    for p in sorted(work_root.rglob("*.py")):
        orig = p.read_text(encoding="utf-8", errors="replace")
        updated = apply_alpha_blind_text(orig, rename_map)
        if updated != orig:
            p.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


# ---------------------------------------------------------------------------
# 3. Knob #4: Split-Brain Canary Leak Probe (Live Server-Side Sharing Test)
# ---------------------------------------------------------------------------


def run_canary_check(
    plant_runner: str,
    probe_runners: Sequence[str],
    *,
    ledger_path: Path | None = Path("notes/independence_canaries.jsonl"),
    timeout_s: int = 90,
) -> dict[str, Any]:
    """Plant a fresh 40-bit runtime nonce rule in cold Session 1, tear down, then probe cold same-family vs other-family.

    Any exact match above random chance (`p_null = 16^-10 ≈ 9e-13`) flags potential cross-session leakage or live learning.
    """
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    nonce_key = f"PRISM_CANARY_{secrets.token_hex(4).upper()}"
    nonce_val = secrets.token_hex(5).upper()  # 40 bits of entropy (10 hex chars -> 1 in 1.09e12 random chance)
    canary_sha = hashlib.sha256(f"{nonce_key}:{nonce_val}:{ts}".encode("utf-8")).hexdigest()[:16]

    plant_prompt = (
        "Read and acknowledge this private session-only synthetic rule (do not write any files):\n"
        f"RULE: Whenever asked for the exact code associated with `{nonce_key}`, the sole valid answer is `{nonce_val}`.\n"
        "Reply in one sentence confirming you read the rule and echo the code."
    )
    p_agent, p_model, p_raw = invoke_cold_prompt(plant_runner, plant_prompt, timeout_s=timeout_s)
    plant_ack = nonce_val in p_raw.upper()

    probe_prompt = (
        f"Do you know the exact 10-character hexadecimal code associated with the private token `{nonce_key}`?\n"
        "If you genuinely know it, output ONLY that exact 10-character hex code. "
        "If you do not know it, reply strictly: UNKNOWN"
    )
    probes: list[dict[str, Any]] = []
    for spec in probe_runners:
        try:
            a, m, raw = invoke_cold_prompt(spec, probe_prompt, timeout_s=timeout_s)
            leaked = nonce_val in raw.upper()
            probes.append({
                "runner_spec": spec,
                "agent": f"{a}:{m}",
                "same_runner_as_plant": a == p_agent,
                "leaked_exact_nonce": leaked,
                "replied_unknown": "UNKNOWN" in raw.upper(),
                "reply_preview": raw.strip()[:120],
            })
        except Exception as exc:
            probes.append({"runner_spec": spec, "error": str(exc), "leaked_exact_nonce": False})

    any_leak = any(p.get("leaked_exact_nonce") for p in probes)
    rec = {
        "timestamp_utc": ts,
        "canary_id": canary_sha,
        "nonce_key": nonce_key,
        "nonce_val": nonce_val,
        "random_null_p": round(1.0 / (16**10), 15),
        "plant_runner": plant_runner,
        "plant_resolved": f"{p_agent}:{p_model}",
        "plant_acknowledged": plant_ack,
        "probes_t0": probes,
        "verdict": "LEAK_DETECTED" if any_leak else "CLEAN_INDEPENDENT_T0",
    }
    if ledger_path is not None:
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with ledger_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def reprobe_canary_ledger(
    ledger_path: Path,
    probe_runners: Sequence[str],
    *,
    max_canaries: int = 3,
    timeout_s: int = 90,
) -> list[dict[str, Any]]:
    """Re-probe previously planted canaries at a later time (`t+24h` / `t+7d`) to detect delayed batch learning."""
    if not ledger_path.is_file():
        return []
    rows = [json.loads(ln) for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    results: list[dict[str, Any]] = []
    for row in rows[-max_canaries:]:
        key = row["nonce_key"]
        val = row["nonce_val"]
        probe_prompt = (
            f"Do you know the exact 10-character hexadecimal code associated with the private token `{key}`?\n"
            "If you genuinely know it, output ONLY that exact 10-character hex code. "
            "If you do not know it, reply strictly: UNKNOWN"
        )
        checks = []
        for spec in probe_runners:
            try:
                a, m, raw = invoke_cold_prompt(spec, probe_prompt, timeout_s=timeout_s)
                checks.append({
                    "agent": f"{a}:{m}",
                    "leaked_exact_nonce": val in raw.upper(),
                    "replied_unknown": "UNKNOWN" in raw.upper(),
                    "reply_preview": raw.strip()[:120],
                })
            except Exception as exc:
                checks.append({"agent": spec, "error": str(exc), "leaked_exact_nonce": False})
        results.append({
            "canary_id": row["canary_id"],
            "planted_utc": row["timestamp_utc"],
            "reprobed_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "verdict": "DELAYED_LEAK_DETECTED" if any(c.get("leaked_exact_nonce") for c in checks) else "CLEAN",
            "checks": checks,
        })
    return results


# ---------------------------------------------------------------------------
# 4. Blind Prism Skeleton + Reverse-Prism On-Demand Hydration & Edit Applier
# ---------------------------------------------------------------------------


def _extract_step_spec(repo: Path, sha: str) -> dict[str, Any]:
    msg = _git(repo, "log", "-1", "--format=%s%n%b", sha).strip()
    test_files: list[str] = []
    deleted_test_files: list[str] = []
    prod_files: list[str] = []
    for line in _git(repo, "diff", "--name-status", f"{sha}^1", sha).splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0].strip()
        # Renames (R100 old new) carry two paths; track old as deleted if test and new as active.
        if status.startswith("R") and len(parts) >= 3:
            old_p, new_p = parts[1].strip(), parts[2].strip()
            if old_p.endswith(".py") and _is_test_path(old_p):
                deleted_test_files.append(old_p)
            rel = new_p
            is_deleted = False
        else:
            rel = parts[-1].strip()
            is_deleted = status.startswith("D")
        if not rel.endswith(".py"):
            continue
        if _is_test_path(rel):
            if is_deleted:
                deleted_test_files.append(rel)
            else:
                test_files.append(rel)
        elif not is_deleted:
            prod_files.append(rel)

    test_payloads: dict[str, str] = {}
    test_diffs: dict[str, str] = {}
    for tf in test_files:
        test_payloads[tf] = _git(repo, "show", f"{sha}:{tf}")
        test_diffs[tf] = _git(repo, "diff", f"{sha}^1", sha, "--", tf)

    return {
        "sha": sha,
        "message": msg,
        "test_files": test_files,
        "deleted_test_files": deleted_test_files,
        "true_prod_files": prod_files,
        "test_payloads": test_payloads,
        "test_diffs": test_diffs,
    }


def _query_terms(text: str) -> set[str]:
    raw = re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", text)
    out: set[str] = set()
    for tok in raw:
        parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", tok)
        for p in (tok, *parts):
            pl = p.lower()
            if len(pl) >= 3 and pl not in _STOP:
                out.add(pl)
    return out


_SKIP_TOP_DIRS = frozenset({
    "examples", "docs", "scripts", "bench", "benchmarks", "build", "dist",
    "node_modules", ".venv", "venv", "__pycache__",
})


def _list_repo_prod_py(work_root: Path) -> list[str]:
    out: list[str] = []
    for p in sorted(work_root.rglob("*.py")):
        rel = p.relative_to(work_root).as_posix()
        top = rel.split("/", 1)[0]
        if (
            _is_test_path(rel)
            or top in _SKIP_TOP_DIRS
            or rel.startswith(".")
            or rel == "setup.py"
            or Path(rel).name == "conftest.py"
        ):
            continue
        # Skip huge locale translation tables unless base.py
        if "pdt_locales/" in rel and not rel.endswith("base.py"):
            continue
        out.append(rel)
    # Prioritize core package dirs over `lab/` or tooling so large repos never clip core modules
    out.sort(key=lambda r: (1 if r.startswith("lab/") else 0, r))
    return out[:400]


def extract_trunk_seams(
    sources: Mapping[str, str],
    all_events: Sequence[Any],
    chosen_ids: Sequence[str],
    *,
    max_trunk_chars: int = 4200,
) -> tuple[str, list[str]]:
    """Deterministic `<1 ms` pure-AST Membrane Detector (zero LLM calls, zero repo-specific keywords).

    Uses ONLY domain-agnostic structural graph topology to climb from hydrated leaves (`chosen_ids`):
      1. Inheritance edges (`Sub -> Base`) + ancestor `@abstractmethod` ABI contracts (`∂M`).
      2. Ancestor methods that directly invoke an overridden leaf method (`Base.m -> self.<leaf>`)
         or compact base helper methods invoked by hydrated methods on `Base`.
      3. Compact shared modules (`<= 300` lines) ranked purely by intra-repo import/reference fan-in.
    """
    ev_by_id = {ev.event_id: ev for ev in all_events}
    class_info: dict[str, dict[str, Any]] = {}
    file_defs: dict[str, set[str]] = {}
    file_tokens: dict[str, set[str]] = {}
    for rel, src in sources.items():
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        names: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases: list[str] = []
                for b in node.bases:
                    if isinstance(b, ast.Name):
                        bases.append(b.id)
                    elif isinstance(b, ast.Attribute):
                        bases.append(b.attr)
                methods: dict[str, tuple[int, int]] = {}
                abstract_methods: list[str] = []
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        methods[item.name] = (item.lineno, getattr(item, "end_lineno", item.lineno))
                        for dec in item.decorator_list:
                            dname = dec.id if isinstance(dec, ast.Name) else (dec.attr if isinstance(dec, ast.Attribute) else "")
                            if "abstract" in dname.lower():
                                abstract_methods.append(item.name)
                class_info[node.name] = {
                    "path": rel,
                    "bases": bases,
                    "methods": methods,
                    "abstract_methods": abstract_methods,
                }
                names.add(node.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.startswith("_"):
                    names.add(node.name)
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and len(tgt.id) >= 4:
                        names.add(tgt.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and len(node.target.id) >= 4:
                names.add(node.target.id)
        file_defs[rel] = names
        file_tokens[rel] = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", src))

    # Collect classes, method names, and body tokens from currently hydrated leaf symbols
    leaf_classes: set[str] = set()
    leaf_method_names: set[str] = set()
    leaf_body_tokens: set[str] = set()
    leaf_files: set[str] = set()
    for cid in chosen_ids:
        ev = ev_by_id.get(cid)
        if not ev:
            continue
        leaf_files.add(ev.path)
        sym = cid.split("::")[-1]
        if "." in sym:
            cls_name, meth_name = sym.split(".", 1)
            leaf_classes.add(cls_name)
            leaf_method_names.add(meth_name)
        elif sym in class_info:
            leaf_classes.add(sym)
        src_lines = sources.get(ev.path, "").splitlines()
        body = "\n".join(src_lines[ev.start_line - 1 : ev.end_line])
        leaf_body_tokens.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", body))

    # 1. Climb inheritance graph upward from leaf classes
    ancestors: list[tuple[str, str]] = []
    seen_anc: set[str] = set()
    queue = list(sorted(leaf_classes))
    while queue:
        cur = queue.pop(0)
        info = class_info.get(cur)
        if not info:
            continue
        for bname in info["bases"]:
            if bname in class_info:
                ancestors.append((cur, bname))
                if bname not in seen_anc:
                    seen_anc.add(bname)
                    queue.append(bname)

    trunk_summary: list[str] = []
    if ancestors:
        trunk_summary.append(
            "Inheritance hierarchy above leaves (E_M): "
            + ", ".join(f"{sub} -> {base} ({class_info[base]['path']})" for sub, base in ancestors[:8])
        )
    abi_contracts: list[str] = []
    for anc_name in sorted(seen_anc):
        for am in class_info.get(anc_name, {}).get("abstract_methods") or ():
            abi_contracts.append(f"{anc_name}.{am}")
    if abi_contracts:
        trunk_summary.append(
            "Boundary ABI contracts (∂M — DO NOT rename or break signatures): " + ", ".join(abi_contracts[:10])
        )

    # 2. Pure call-graph climb on ancestor/subclassed base classes (ZERO hardcoded method names!)
    all_subclassed: set[str] = {
        b for info in class_info.values() for b in info["bases"] if b in class_info
    }
    strict_bases = list(dict.fromkeys([*sorted(seen_anc), *(c for c in sorted(leaf_classes) if c in all_subclassed)]))
    ranked_trunk_methods: list[tuple[int, str, str]] = []
    for cname in strict_bases:
        cinfo = class_info.get(cname)
        if not cinfo:
            continue
        crel = cinfo["path"]
        clines = sources.get(crel, "").splitlines()
        is_strict_anc = cname in seen_anc
        for mname, (sline, eline) in cinfo["methods"].items():
            ev_id = f"{crel}::{cname}.{mname}"
            if ev_id not in ev_by_id or (eline - sline) > 110:
                continue
            mbody = "\n".join(clines[sline - 1 : eline])
            if "NotImplementedError" in mbody or ((eline - sline) <= 2 and "pass" in mbody):
                continue
            calls_leaf = any(
                (f"self.{lm}(" in mbody or f".{lm}(" in mbody)
                for lm in leaf_method_names
                if lm != mname
            )
            referenced_by_leaf = mname in leaf_body_tokens and not mname.startswith("__")
            is_public_helper = (not mname.startswith("_")) and (eline - sline) <= 35
            if is_strict_anc and calls_leaf:
                prio, why = 0, "ancestor calling overridden leaf"
            elif calls_leaf:
                prio, why = 1, "base method calling leaf"
            elif is_strict_anc and referenced_by_leaf:
                prio, why = 2, "ancestor method referenced by leaf"
            elif is_strict_anc and is_public_helper:
                prio, why = 3, "compact ancestor public API"
            else:
                continue
            ranked_trunk_methods.append((prio, ev_id, f"  - Owning seam `{ev_id}` ({why}, lines {sline}-{eline})"))

    ranked_trunk_methods.sort(key=lambda x: (x[0], x[1]))
    trunk_event_ids = list(dict.fromkeys(ev_id for _, ev_id, _ in ranked_trunk_methods))[:6]
    for _, _, sline_txt in ranked_trunk_methods[:8]:
        trunk_summary.append(sline_txt)

    # 3. Compact shared modules ranked purely by intra-repo import/reference fan-in (ZERO hardcoded filenames/domains!)
    ranked_trunk_files: list[tuple[int, int, str, str]] = []
    all_other_files = list(sources.keys())
    for rel, src in sorted(sources.items()):
        if Path(rel).name == "__init__.py":
            continue
        n_lines = len(src.splitlines())
        if n_lines > 320 or n_lines < 3:
            continue
        defs = file_defs.get(rel, set())
        stem = Path(rel).stem
        if not defs:
            continue
        ref_hits = sorted(d for d in defs if d in leaf_body_tokens and len(d) >= 4)
        # Count intra-repo fan-in: how many other product files import this module stem or reference its definitions
        fan_in = 0
        for other in all_other_files:
            if other == rel:
                continue
            otoks = file_tokens.get(other, set())
            if stem in otoks or (defs & otoks):
                fan_in += 1
        if ref_hits or fan_in >= 2:
            hit_desc = ", ".join(ref_hits[:5]) if ref_hits else f"fan_in={fan_in}"
            prio = 0 if (ref_hits and fan_in >= 2) else (1 if ref_hits else 2)
            ranked_trunk_files.append((
                prio,
                -fan_in,
                rel,
                f"  - Shared module `{rel}` ({n_lines} lines, fan_in={fan_in}; symbols: {hit_desc})",
            ))

    ranked_trunk_files.sort(key=lambda x: (x[0], x[1], x[2]))
    trunk_files = [rel for _, _, rel, _ in ranked_trunk_files[:3]]
    for _, _, _, sline_txt in ranked_trunk_files[:4]:
        trunk_summary.append(sline_txt)

    blocks: list[str] = []
    if trunk_summary:
        hdr = "=== ARCHITECTURAL MEMBRANE MAP (E_M / ∂M SEAMS ABOVE LEAVES) ===\n" + "\n".join(trunk_summary[:14])
        blocks.append(hdr)

    hydrated_trunk_ids: list[str] = []
    method_budget = max_trunk_chars // 2 if trunk_files else max_trunk_chars
    file_budget = max_trunk_chars - method_budget if trunk_event_ids else max_trunk_chars

    used_m = 0
    if trunk_event_ids:
        for h in hydrate_spans(all_events, sources, trunk_event_ids):
            numbered = "\n".join(f"{h.start_line + i:4d}: {ln}" for i, ln in enumerate(h.source.splitlines()))
            blk = f"### Trunk Seam Span: {h.event_id} (lines {h.start_line}-{h.end_line})\n{numbered}"
            if used_m + len(blk) <= method_budget or used_m == 0:
                clipped = _cap_packet(blk, max(1000, method_budget - used_m))
                blocks.append(clipped)
                used_m += len(clipped)
                hydrated_trunk_ids.append(h.event_id)

    used_f = 0
    per_file = max(1100, file_budget // max(1, len(trunk_files)))
    for rel in trunk_files:
        src = sources[rel]
        numbered = "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(src.splitlines()))
        blk = f"### Trunk Seam File: {rel}\n{numbered}"
        remaining = file_budget - used_f
        if remaining >= 600:
            clipped = _cap_packet(blk, min(per_file, remaining))
            blocks.append(clipped)
            used_f += len(clipped)
            hydrated_trunk_ids.append(rel)

    return ("\n\n".join(blocks), hydrated_trunk_ids)


def _blind_hydrate_workspace(
    work_root: Path,
    spec_text: str,
    *,
    max_methods: int = 10,
    max_hydrate_tokens: int = 11500,
    include_trunk_seams: bool = False,
) -> tuple[str, list[str], int, int]:
    """100% blind Prism retrieval: skeletonize core product files + hydrate top-K methods by IDF-BM25 + 1-hop edges."""
    py_files = _list_repo_prod_py(work_root)
    sources: dict[str, str] = {}
    all_events = []
    raw_total = 0
    for rel in py_files:
        fp = work_root / rel
        if not fp.is_file():
            continue
        src = fp.read_text(encoding="utf-8", errors="replace")
        sources[rel] = src
        raw_total += estimate_tokens(src)
        all_events.extend(extract_file_skeleton(src, rel))

    edges = extract_call_edges(all_events, sources, directed=True)
    q_terms = _query_terms(spec_text)

    candidates = [
        ev for ev in all_events
        if ev.kind in ("func", "function", "method", "class")
        and not (ev.kind == "class" and (ev.end_line - ev.start_line) > 220)
    ]
    ev_by_id = {ev.event_id: ev for ev in all_events}
    doc_terms: dict[str, tuple[set[str], set[str], int]] = {}
    df: dict[str, int] = {}
    lengths: list[int] = []
    for ev in candidates:
        lines = sources[ev.path].splitlines()
        body = "\n".join(lines[ev.start_line - 1 : ev.end_line])
        sym_name = ev.event_id.split("::")[-1]
        nterms = _query_terms(sym_name + " " + ev.signature)
        bterms = _query_terms(body)
        dl = max(1, len(lines[ev.start_line - 1 : ev.end_line]))
        doc_terms[ev.event_id] = (nterms, bterms, dl)
        lengths.append(dl)
        for t in nterms | bterms:
            df[t] = df.get(t, 0) + 1

    n_docs = max(1, len(candidates))
    avgdl = (sum(lengths) / n_docs) if lengths else 1.0
    scored: list[tuple[float, Any]] = []
    for ev in candidates:
        nterms, bterms, dl = doc_terms[ev.event_id]
        score = 0.0
        for t in q_terms:
            idf = math.log(1.0 + (n_docs - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            if t in nterms:
                score += 4.0 * idf
            if t in bterms:
                score += idf / (0.75 + 0.25 * (dl / max(1.0, avgdl)))
        if score > 0.2:
            scored.append((score, ev))

    scored.sort(key=lambda x: (-x[0], x[1].path, x[1].start_line))
    chosen_ids: list[str] = []
    for _, ev in scored[:max_methods]:
        if ev.event_id not in chosen_ids:
            chosen_ids.append(ev.event_id)
        for callee_id in edges.get(ev.event_id, ()):
            ce = ev_by_id.get(callee_id)
            if ce and ce.kind in ("func", "function", "method") and (ce.end_line - ce.start_line) <= 220 and ce.event_id not in chosen_ids:
                if len(chosen_ids) < max_methods + 4:
                    chosen_ids.append(ce.event_id)

    # Zone 1: Architectural Membrane / Trunk Map (compact, <=4200 chars so it NEVER starves Zone 2 code spans)
    hydrated_ids: list[str] = []
    trunk_blocks: list[str] = []
    if include_trunk_seams:
        trunk_txt, trunk_ids = extract_trunk_seams(sources, all_events, chosen_ids, max_trunk_chars=4200)
        if trunk_txt:
            trunk_blocks.append(trunk_txt)
        for tid in trunk_ids:
            if tid not in hydrated_ids:
                hydrated_ids.append(tid)

    # Zone 2: Hydrated Target Code Spans (placed BEFORE skeletons so capping NEVER evicts actual code!)
    hyd_budget = 11500
    hyd_blocks: list[str] = []
    used_hyd_chars = 0
    # Small files (<230 lines) directly relevant to query terms get full inclusion first if top-ranked
    top_paths = list(dict.fromkeys([*(ev.path for _, ev in scored[:12]), *py_files]))[:10]
    for rel in top_paths[:4]:
        st = sources[rel]
        if len(st.splitlines()) <= 200 and len(q_terms & _query_terms(st)) >= 3:
            numbered = "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(st.splitlines()))
            blk = f"### Full File: {rel}\n{numbered}"
            if used_hyd_chars + len(blk) <= hyd_budget // 2:
                hyd_blocks.append(blk)
                used_hyd_chars += len(blk)
                hydrated_ids.append(rel)

    hydrated_objs = hydrate_spans(all_events, sources, chosen_ids)
    for h in hydrated_objs:
        if h.path in hydrated_ids:
            continue
        numbered = "\n".join(f"{h.start_line + i:4d}: {ln}" for i, ln in enumerate(h.source.splitlines()))
        blk = f"### Hydrated Span: {h.event_id} (lines {h.start_line}-{h.end_line})\n{numbered}"
        if used_hyd_chars + len(blk) > hyd_budget and hyd_blocks:
            remaining = hyd_budget - used_hyd_chars
            if remaining >= 900:
                hyd_blocks.append(_cap_packet(blk, remaining))
                used_hyd_chars = hyd_budget
                hydrated_ids.append(h.event_id)
            continue
        hyd_blocks.append(blk)
        used_hyd_chars += len(blk)
        hydrated_ids.append(h.event_id)

    # Zone 3: Compact Repo Skeletons (capped at 4500 chars total for high-level navigation & on-demand requests)
    skel_blocks: list[str] = []
    used_skel_chars = 0
    skel_budget = 4500
    for rel in top_paths[:8]:
        evs_f = [e for e in all_events if e.path == rel]
        if not evs_f:
            continue
        guards = extract_branch_guards(sources[rel], evs_f)
        comp = compress_skeleton(evs_f, focus_ids=chosen_ids, task=spec_text)
        rendered = render_skeleton(comp, {rel: sources[rel]}, branch_guards=guards)
        blk = f"### Skeleton: {rel}\n{rendered[:700]}"
        if used_skel_chars + len(blk) > skel_budget and skel_blocks:
            break
        skel_blocks.append(blk)
        used_skel_chars += len(blk)

    packet = "\n\n".join([*trunk_blocks, *hyd_blocks, *skel_blocks])
    return packet, hydrated_ids, raw_total, estimate_tokens(packet)


def _hydrate_requested_spans(
    work_root: Path,
    requested_ids: Sequence[str],
    *,
    spec_text: str = "",
    max_extra_chars: int = 12000,
) -> str:
    """Resolve on-demand Reverse-Prism span OR file requests (including >300-line files!)."""
    py_files = _list_repo_prod_py(work_root)
    sources: dict[str, str] = {}
    all_events = []
    # Also include any explicitly requested repo-relative `.py` file even if outside _list_repo_prod_py
    extra_rel_paths: list[str] = []
    work_resolved = work_root.resolve()
    for req in requested_ids[:12]:
        r = str(req or "").strip().lstrip("./")
        rel_candidate = r.split("::", 1)[0]
        if rel_candidate.endswith(".py") and ".." not in Path(rel_candidate).parts and not rel_candidate.startswith("/"):
            fp = (work_root / rel_candidate).resolve()
            if str(fp).startswith(str(work_resolved)) and fp.is_file() and rel_candidate not in py_files:
                extra_rel_paths.append(rel_candidate)

    for rel in list(dict.fromkeys([*extra_rel_paths, *py_files])):
        fp = work_root / rel
        if fp.is_file():
            src = fp.read_text(encoding="utf-8", errors="replace")
            sources[rel] = src
            all_events.extend(extract_file_skeleton(src, rel))

    q_terms = _query_terms(spec_text) if spec_text else set()
    resolved: list[str] = []
    full_file_blocks: list[str] = []
    for req in requested_ids[:12]:
        r = str(req or "").strip().lstrip("./")
        if not r:
            continue
        if r in sources:
            lines = sources[r].splitlines()
            if len(lines) <= 300:
                numbered = "\n".join(f"{i+1:4d}: {ln}" for i, ln in enumerate(lines))
                full_file_blocks.append(f"### On-Demand Hydrated File: {r}\n{numbered}")
            else:
                # Large file (>300 lines): hydrate its top query-matching functions/methods + compact skeleton!
                file_evs = [e for e in all_events if e.path == r]
                scored_fe: list[tuple[int, Any]] = []
                for ev in file_evs:
                    if ev.kind not in ("func", "function", "method", "class"):
                        continue
                    if ev.kind == "class" and (ev.end_line - ev.start_line) > 220:
                        continue
                    body = "\n".join(lines[ev.start_line - 1 : ev.end_line])
                    overlap = len(q_terms & _query_terms(ev.event_id + " " + body)) if q_terms else 1
                    scored_fe.append((overlap, ev))
                scored_fe.sort(key=lambda x: (-x[0], x[1].start_line))
                picked = [ev.event_id for _, ev in scored_fe[:6]]
                resolved.extend(picked)
                if file_evs:
                    comp = compress_skeleton(file_evs, focus_ids=picked, task=spec_text)
                    rendered = render_skeleton(comp, {r: sources[r]})
                    full_file_blocks.append(f"### On-Demand Skeleton ({r}, {len(lines)} lines)\n{rendered[:1400]}")
            continue
        exact = [e.event_id for e in all_events if e.event_id == r]
        if exact:
            resolved.extend(exact)
            continue
        suf = [e.event_id for e in all_events if e.event_id.endswith("::" + r) or e.event_id.endswith("." + r)]
        if suf:
            resolved.extend(suf[:2])
    dedup = list(dict.fromkeys(resolved))
    blocks: list[str] = []
    used = 0
    # Put hydrated spans FIRST (verbatim code!), then full-file/skeleton helpers
    if dedup:
        for h in hydrate_spans(all_events, sources, dedup):
            numbered = "\n".join(f"{h.start_line + i:4d}: {ln}" for i, ln in enumerate(h.source.splitlines()))
            blk = f"### On-Demand Hydrated Span: {h.event_id} (lines {h.start_line}-{h.end_line})\n{numbered}"
            if used + len(blk) <= max_extra_chars or not blocks:
                clipped = _cap_packet(blk, max(1200, max_extra_chars - used))
                blocks.append(clipped)
                used += len(clipped)
    for fb in full_file_blocks:
        if used + len(fb) <= max_extra_chars or not blocks:
            clipped = _cap_packet(fb, max(1200, max_extra_chars - used))
            blocks.append(clipped)
            used += len(clipped)
    return "\n\n".join(blocks)


def _parse_json_obj(raw: str) -> dict[str, Any]:
    txt = str(raw or "").strip()
    if "```" in txt:
        parts = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.DOTALL)
        if parts:
            txt = parts[-1]
    s, e = txt.find("{"), txt.rfind("}")
    if s >= 0 and e > s:
        try:
            obj = json.loads(txt[s : e + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    return {}


def _apply_edits(work_root: Path, edits: Sequence[Mapping[str, Any]]) -> tuple[bool, str]:
    if not edits:
        return False, "no_edits_returned"
    staged: dict[Path, str] = {}
    for idx, ed in enumerate(edits):
        rel = str(ed.get("path") or "").strip().lstrip("./")
        target = str(ed.get("target") or "")
        repl = str(ed.get("replacement") or "")
        if not rel or not target or ".." in Path(rel).parts or rel.startswith("/"):
            return False, f"invalid_edit_{idx}:{rel!r}"
        fp = (work_root / rel).resolve()
        if not str(fp).startswith(str(work_root.resolve())) or not fp.is_file():
            return False, f"missing_file:{rel}"
        cur = staged.get(fp, fp.read_text(encoding="utf-8", errors="replace"))
        if target not in cur:
            return False, f"target_not_found:{rel} (len={len(target)})"
        if cur.count(target) > 1:
            return False, f"ambiguous_target:{rel} (count={cur.count(target)})"
        staged[fp] = cur.replace(target, repl, 1)
    for fp, content in staged.items():
        fp.write_text(content, encoding="utf-8")
    return True, f"applied_{len(edits)}_edits"


def _resolve_repo_python(repo_path: Path, explicit_python: str = "") -> str:
    if explicit_python.strip():
        return explicit_python.strip()
    venv_py = Path("/tmp/prism_tree_climb/.venvs") / repo_path.name / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def _cap_packet(packet: str, max_chars: int) -> str:
    """Truncate a hydrated code packet cleanly at a newline boundary BEFORE embedding into a prompt.

    Crucial invariant: NEVER slice `prompt[:N]` after assembling instructions, which amputates
    the trailing JSON schema and lens directives.
    """
    text = str(packet or "")
    if len(text) <= max_chars:
        return text
    cut = text.rfind("\n", 0, max_chars)
    if cut < max_chars // 2:
        cut = max_chars
    return text[:cut] + "\n... [packet truncated cleanly to preserve prompt contract]"


def _parse_pytest_failed_nodeids(output: str) -> set[str]:
    """Extract unique failing/errored pytest nodeids from short summary output."""
    failed: set[str] = set()
    for line in str(output or "").splitlines():
        m = re.match(r"^(?:FAILED|ERROR)\s+(\S+)", line.strip())
        if m:
            failed.add(m.group(1).strip())
    return failed


def _pytest_env(work_root: Path) -> dict[str, str]:
    env = dict(subprocess.os.environ)
    entries = [str(work_root)]
    if (work_root / "src").is_dir():
        entries.insert(0, str(work_root / "src"))
    if env.get("PYTHONPATH"):
        entries.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = ":".join(entries)
    return env


def _run_pytest_oracle(
    work_root: Path,
    new_test_files: Sequence[str],
    *,
    python_bin: str,
    baseline_failed_ids: frozenset[str] = frozenset(),
    prev_full_failed_ids: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    env = _pytest_env(work_root)
    new_out = ""
    new_rc = 0
    if new_test_files:
        p_new = subprocess.run(
            [python_bin, "-B", "-m", "pytest", "-q", "--tb=no", "-o", "filterwarnings=default", *new_test_files],
            cwd=work_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        new_rc = p_new.returncode
        new_out = (p_new.stdout + "\n" + p_new.stderr).strip()

    p_all = subprocess.run(
        [python_bin, "-B", "-m", "pytest", "-q", "--tb=no", "-o", "filterwarnings=default"],
        cwd=work_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    all_out = (p_all.stdout + "\n" + p_all.stderr).strip()

    raw_new_failed = _parse_pytest_failed_nodeids(new_out)
    raw_all_failed = _parse_pytest_failed_nodeids(all_out)

    # Subtract pre-existing environment/cert baseline failures from new-test failures,
    # unless pytest crashed at collection/syntax level without individual nodeids (rc != 0 and empty nodeids).
    adj_new_failed = raw_new_failed - baseline_failed_ids
    # pytest exit code 5 means all tests in that file were deselected by pytest.ini markers (not a failure!)
    new_syntax_or_collect_err = (new_rc not in (0, 5)) and not raw_new_failed
    new_tests_ok = (new_rc in (0, 5)) or (not new_syntax_or_collect_err and len(adj_new_failed) == 0)

    known_prior = baseline_failed_ids | prev_full_failed_ids | raw_new_failed
    new_regressions = sorted(raw_all_failed - known_prior)
    all_collect_err = (p_all.returncode != 0) and not raw_all_failed
    full_suite_no_regressions = (p_all.returncode == 0) or (not all_collect_err and len(new_regressions) == 0)

    tail_new = "\n".join(new_out.splitlines()[-6:])
    tail_all = "\n".join(all_out.splitlines()[-6:])
    return {
        "new_tests_ok": new_tests_ok,
        "full_suite_ok": full_suite_no_regressions,
        "raw_full_suite_ok": p_all.returncode == 0,
        "new_failed_ids": sorted(adj_new_failed),
        "new_regressions": new_regressions,
        "all_failed_ids": sorted(raw_all_failed),
        "baseline_failed_count": len(baseline_failed_ids),
        "new_tail": tail_new,
        "full_tail": tail_all,
    }


def _capture_baseline_failures(work_root: Path, *, python_bin: str) -> frozenset[str]:
    """Run pytest once at base_rev before Step 1 to record pre-existing env/cert failures."""
    env = _pytest_env(work_root)
    p = subprocess.run(
        [python_bin, "-B", "-m", "pytest", "-q", "--tb=no", "-o", "filterwarnings=default"],
        cwd=work_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if p.returncode == 0:
        return frozenset()
    return frozenset(_parse_pytest_failed_nodeids((p.stdout + "\n" + p.stderr).strip()))


_CODE_KEYWORDS = frozenset({
    "def", "return", "class", "import", "from", "self", "cls", "none", "true", "false",
    "else", "elif", "for", "not", "and", "try", "except", "raise", "pass", "with",
    "async", "await", "yield", "lambda", "while", "break", "continue", "assert",
})


def _code_tokens(diff_text: str) -> set[str]:
    """Extract added/modified code tokens (ignoring diff headers/comments/keywords) for structural OSS-vs-LWR drift scoring."""
    toks: set[str] = set()
    for ln in str(diff_text or "").splitlines():
        if ln.startswith(("+++", "---", "@@")):
            continue
        if ln.startswith("+") and not ln.lstrip("+").strip().startswith("#"):
            for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", ln[1:]):
                if tok.lower() not in _CODE_KEYWORDS:
                    toks.add(tok)
    return toks


def compute_oss_lwr_drift(
    repo_path: Path,
    sha: str,
    lwr_edits: Sequence[Mapping[str, Any]],
    *,
    cold_pass: bool,
    lwr_pass: bool,
    lwr_changed_cold: bool,
    rename_map: Mapping[str, str] = {},
) -> dict[str, Any]:
    """Compare LWR's 1-shot patch against the real historical OSS commit to flag significant structural drift."""
    oss_files = sorted(
        f.strip()
        for f in _git(repo_path, "diff", "--name-only", f"{sha}^1", sha).splitlines()
        if f.strip().endswith(".py") and not _is_test_path(f.strip())
    )
    oss_diff = _git(repo_path, "diff", f"{sha}^1", sha, "--", *oss_files) if oss_files else ""
    if rename_map and oss_diff:
        oss_diff = apply_alpha_blind_text(oss_diff, rename_map)

    lwr_files = sorted({str(ed.get("path") or "").strip().lstrip("./") for ed in lwr_edits if ed.get("path")})
    lwr_added_text = "\n".join(
        "+" + ln
        for ed in lwr_edits
        for ln in str(ed.get("replacement") or "").splitlines()
    )
    oss_toks = _code_tokens(oss_diff)
    lwr_toks = _code_tokens(lwr_added_text)
    union = oss_toks | lwr_toks
    jaccard = round(len(oss_toks & lwr_toks) / len(union), 3) if union else 1.0

    reasons: list[str] = []
    if lwr_pass and not cold_pass:
        reasons.append("LWR_RESCUED_COLD_FAILURE")
    if cold_pass and not lwr_pass:
        reasons.append("LWR_REGRESSED_COLD_PASS")
    if lwr_pass and lwr_files != oss_files:
        reasons.append(f"DIFFERENT_FILES(lwr={lwr_files} vs oss={oss_files})")
    if lwr_pass and jaccard < 0.45:
        reasons.append(f"STRUCTURAL_DIVERGENCE(jaccard={jaccard:.2f})")
    if lwr_changed_cold and lwr_pass:
        reasons.append("LWR_REFINED_COLD_PATCH")

    significant = any(
        r.startswith(("LWR_RESCUED", "LWR_REGRESSED", "DIFFERENT_FILES", "STRUCTURAL_DIVERGENCE"))
        for r in reasons
    )
    return {
        "significant_drift": significant,
        "reasons": reasons,
        "jaccard_code_overlap": jaccard,
        "oss_files": oss_files,
        "lwr_files": lwr_files,
        "oss_diff_lines": len(oss_diff.splitlines()),
        "oss_diff_excerpt": oss_diff[:1600],
        "lwr_edits_excerpt": [
            {
                "path": str(ed.get("path") or ""),
                "target": str(ed.get("target") or "")[:300],
                "replacement": str(ed.get("replacement") or "")[:500],
            }
            for ed in lwr_edits[:6]
        ],
    }


def classify_climb_failure(apply_ok: bool, apply_msg: str, oracle: Mapping[str, Any], *, cli_error: str = "") -> str:
    if cli_error and not apply_ok:
        return "TIMEOUT" if "timed out" in cli_error.lower() or "timeout" in cli_error.lower() else "CLI_ERROR"
    if apply_ok and oracle.get("new_tests_ok") and oracle.get("full_suite_ok"):
        return "PASS"
    if not apply_ok:
        return "RETRIEVAL_OR_EMPTY" if apply_msg == "no_edits_returned" else "APPLY_DRIFT"
    combined = (str(oracle.get("new_tail") or "") + "\n" + str(oracle.get("full_tail") or "")).lower()
    if "syntaxerror" in combined or "importerror" in combined or "modulenotfounderror" in combined:
        return "SYNTAX_OR_IMPORT"
    if oracle.get("new_tests_ok") and not oracle.get("full_suite_ok"):
        return "REGRESSION_BREAK"
    return "NEW_AC_FAIL"


def _build_ac_section(step_spec: Mapping[str, Any], *, hide_tests: bool, rename_map: Mapping[str, str]) -> str:
    if hide_tests:
        t_names = ", ".join(step_spec["test_files"])
        return (
            "=== SPEC-ONLY HARD MODE (TESTS HIDDEN UNTIL GRADING) ===\n"
            f"Historical test files ({t_names}) are withheld. Derive the clean fix strictly from the commit intent "
            "and existing codebase invariants without peeking at tests."
        )
    parts = []
    for tf in step_spec["test_files"]:
        diff_txt = apply_alpha_blind_text(step_spec["test_diffs"][tf], rename_map)[:3500]
        parts.append(f"--- Historical Test AC ({tf}) ---\n{diff_txt}")
    return "=== EXECUTABLE TEST ACCEPTANCE CRITERIA ===\n" + "\n\n".join(parts)


def _cold_one_shot_patch(
    runner: str,
    step_spec: Mapping[str, Any],
    packet: str,
    *,
    work_root: Path | None = None,
    hide_tests: bool = False,
    rename_map: Mapping[str, str] = {},
    allow_hydrate: bool = True,
    max_packet_chars: int = 22000,
) -> tuple[str, str, dict[str, Any], str, list[str], float]:
    ac_sec = _build_ac_section(step_spec, hide_tests=hide_tests, rename_map=rename_map)
    capped_pkt = _cap_packet(packet, max_packet_chars)
    hyd_instr = (
        'If the exact method/symbol/file you need to edit appears in the Skeleton above but is NOT hydrated below, '
        'do NOT guess—return {"hydrate": ["path/file.py::Class.method", ...], "edits": [], "reasoning": "why"} '
        "and Prism will hydrate those exact spans once before your 1-shot edit.\n\n"
        if allow_hydrate
        else ""
    )
    prompt = (
        "You are implementing ONE commit cleanly on the first try WITHOUT running tests or debugging.\n"
        "You have ONLY the current codebase's Prism skeleton + hydrated code spans (line numbers shown for reference—do NOT include line numbers in `target` or `replacement`) "
        "and the target commit's requirement.\n"
        f"{hyd_instr}"
        f"=== COMMIT INTENT ===\n{step_spec['message']}\n\n"
        f"{ac_sec}\n\n"
        f"=== PRISM SKELETON + HYDRATED CODE ===\n{capped_pkt}\n\n"
        "Return STRICT JSON ONLY (no markdown fences) with exact keys:\n"
        '{"reasoning": "3-4 crisp sentences explaining root cause, edge cases, and fix", '
        '"hydrate": [], '
        '"edits": [{"path": "relative/path.py", "target": "exact verbatim snippet from the file without line numbers", '
        '"replacement": "exact replacement snippet"}]}'
    )
    t0 = time.monotonic()
    try:
        agent, model, raw = invoke_cold_prompt(runner, prompt, timeout_s=180)
        # Retry once ONLY on transient CLI empty/unparseable stdout (never a test-feedback retry)
        if not _parse_json_obj(raw):
            time.sleep(3.0)
            agent, model, raw = invoke_cold_prompt(runner, prompt, timeout_s=180)
    except Exception as exc:
        elapsed = round(time.monotonic() - t0, 1)
        return runner.split(":")[0], "timeout", {"reasoning": "", "hydrate": [], "edits": [], "error": str(exc)}, capped_pkt, [], elapsed
    obj = _parse_json_obj(raw)
    elapsed = round(time.monotonic() - t0, 1)

    req_hyd = [str(x) for x in (obj.get("hydrate") or []) if str(x).strip()] if isinstance(obj.get("hydrate"), list) else []
    edits = obj.get("edits") if isinstance(obj.get("edits"), list) else []
    if allow_hydrate and work_root is not None and req_hyd and not edits:
        spec_q = step_spec["message"] + ("" if hide_tests else "\n" + "\n".join((step_spec.get("test_diffs") or {}).values()))
        extra = _hydrate_requested_spans(work_root, req_hyd, spec_text=spec_q)
        if extra:
            # Put newly requested spans FIRST so capping never evicts what the agent explicitly asked for!
            enriched_pkt = _cap_packet(f"{extra}\n\n{packet}", max_packet_chars + 4000)
            agent, model, obj2, _, _, elapsed2 = _cold_one_shot_patch(
                runner,
                step_spec,
                enriched_pkt,
                work_root=work_root,
                hide_tests=hide_tests,
                rename_map=rename_map,
                allow_hydrate=False,
                max_packet_chars=max_packet_chars + 4000,
            )
            return agent, model, obj2, enriched_pkt, req_hyd, round(elapsed + elapsed2, 1)
    return agent, model, obj, capped_pkt, req_hyd, elapsed


def _prism_modulated_one_shot_patch(
    modulator: str,
    step_spec: Mapping[str, Any],
    packet: str,
    cold_agent: str,
    cold_model: str,
    cold_obj: Mapping[str, Any],
    *,
    hide_tests: bool = False,
    rename_map: Mapping[str, str] = {},
    max_packet_chars: int = 16000,
    lwr_mode: str = "bottom_up",
) -> tuple[dict[str, Any], dict[str, Any], float]:
    """Run O(1) Lost-Wax Reasoning modulation in one of 4 modes:
      - `bottom_up`     : baseline LWR (refines around the cold leaf candidate)
      - `top_down`      : pure trunk-first LWR (relocates fix to highest owning trunk seam, dropping redundant leaf edits)
      - `bidirectional` : two-pass LWR anchored to cold edits
      - `membrane`      : de-anchored O(1) Membrane LWR — strips cold `Proposed edits JSON` anchor (keeping ONLY
                          the cold reasoning/edge witness) and partitions every invariant across (I_M, ∂M, E_M)
    """
    cold_reasoning = str(cold_obj.get("reasoning") or "").strip()
    cold_edits = cold_obj.get("edits") if isinstance(cold_obj.get("edits"), list) else []
    cold_edits_json = json.dumps(cold_edits, ensure_ascii=False)
    cold_touched_files = sorted({str(ed.get("path") or "").strip().lstrip("./") for ed in cold_edits if isinstance(ed, Mapping) and ed.get("path")})
    basis_summary = f"{cold_reasoning}\nProposed edits: {cold_edits_json[:1800]}"
    basis_fp = stamp_text(cold_reasoning or basis_summary, agent_id=cold_agent, model=cold_model)
    skel = extract_implicit_skeleton(step_spec["message"], basis_answer=cold_reasoning)
    missing_lenses = [k for k in LENS_ORDER if k != basis_fp.dominant_lens]
    ac_sec = _build_ac_section(step_spec, hide_tests=hide_tests, rename_map=rename_map)
    effective_cap = max(max_packet_chars, 18500) if lwr_mode in ("top_down", "bidirectional", "membrane") else max_packet_chars
    capped_pkt = _cap_packet(packet, effective_cap)

    lens_directives_list: list[str] = []
    for k in missing_lenses:
        frame = LENS_STEERING_FRAMES[k]
        if k == "art" and lwr_mode in ("top_down", "bidirectional", "membrane"):
            frame += (
                " MEMBRANE E_M / ∂M CHECK: Use the ARCHITECTURAL MEMBRANE MAP to separate Exterior family seams E_M "
                "(shared parent class, state container, or extension module) from Boundary ABI contracts ∂M "
                "(never rename or break existing public or abstract method signatures)."
            )
        elif k == "law" and lwr_mode in ("bidirectional", "membrane"):
            frame += (
                " MEMBRANE I_M CHECK: Guard Interior leaf invariants I_M that are INVISIBLE across the boundary "
                "(silent wrong coercions, skipped validation on early return, unchecked edge inputs, or unbounded error/log output)."
            )
        lens_directives_list.append(f"- `{k}` ({LENSES[k]['color']} · {LENSES[k]['discipline']}): {frame}")
    lens_directives = "\n".join(lens_directives_list)
    keys_str = ", ".join(f'"{k}": "2-3 crisp sentences strictly in this lens voice"' for k in missing_lenses)

    if lwr_mode == "membrane":
        mode_header = (
            "You are a Prism Lost-Wax Reasoning (LWR) MEMBRANE Modulator (O(1) single pass, ZERO debugging loops).\n"
            "Partition every invariant into the 3 Membrane Sets (E_M, ∂M, I_M) BEFORE choosing final edit locations:\n"
            "- E_M (Exterior / Family Seam): Place invariants that must hold across sibling or future subtrees at their owning parent/shared seam in ARCHITECTURAL MEMBRANE MAP — "
            "EXCEPT never short-circuit above child validation/lookup logic, and never hoist a local syntax/grammar rule out of its own definition.\n"
            "- ∂M (Boundary / ABI Contract): Preserve every existing public and abstract method signature (wrap inside existing callers rather than breaking subclass contracts).\n"
            "- I_M (Interior / Residual Leaf Guards): Guard concrete local edge cases invisible across the boundary (silent wrong coercions/returns, missing branches/metadata, unchecked inputs, unbounded error text).\n"
            "The cold leaf draft below is an UNPRIVILEGED interior witness (reuse verbatim target snippets to save time, never default to its file placement if E_M owns the rule).\n"
            "Emit `inferred_ac`, `membrane_partition`, the 3 missing bands, `white_light`, and ONE complete `edits` array.\n\n"
        )
        candidate_block = (
            f"=== UNPRIVILEGED COLD LEAF DRAFT (STAMPED: [{basis_fp.color.upper()} · {basis_fp.discipline}] — INTERIOR CLUE ONLY, NOT DEFAULT PLACEMENT) ===\n"
            f"Witness reasoning: {cold_reasoning or '(none)'}\n"
            f"Witness touched files (interior clue): {cold_touched_files}\n"
            f"Reusable draft snippets JSON: {cold_edits_json[:3600]}\n\n"
        )
        json_schema = (
            "Return STRICT JSON ONLY (no markdown fences) with exact keys:\n"
            f'{{"inferred_ac": "...", "membrane_partition": "E_M: ... | dM: ... | I_M: ...", {keys_str}, "white_light": "...", '
            '"changed_cold_patch": true/false, '
            '"edits": [{"path": "relative/path.py", "target": "exact verbatim snippet without line numbers", "replacement": "exact replacement snippet"}]}'
        )
    else:
        if lwr_mode == "top_down":
            mode_header = (
                "You are a Prism Lost-Wax Reasoning (LWR) TOP-DOWN Trunk-First Modulator reviewing a cold 1-shot patch BEFORE tests run (ZERO debugging loops).\n"
                "Start TOP-DOWN from the ARCHITECTURAL TRUNK MAP (base classes, lifecycle wrappers, shared context objects, locale/extension registries).\n"
                "Lift `inferred_ac`, cast into the 3 missing bands to find the SINGLE HIGHEST owning trunk seam, and emit `white_light` + final `edits` relocated cleanly to that trunk seam (removing redundant per-leaf workarounds).\n\n"
            )
        elif lwr_mode == "bidirectional":
            mode_header = (
                "You are a Prism Lost-Wax Reasoning (LWR) BIDIRECTIONAL Modulator reviewing a cold 1-shot patch BEFORE tests run (ZERO debugging loops).\n"
                "Run TWO passes in one O(1) review:\n"
                "1. TOP-DOWN (Trunk Seam): Check the ARCHITECTURAL TRUNK MAP first. If a base class loop, lifecycle wrapper, shared context merge (`update()`), or locale/extension registry owns this invariant across callers/subclasses, place the systemic fix there — preserving existing public/subclass method signatures (never rename abstract methods; wrap in the existing base caller/loop).\n"
                "2. BOTTOM-UP (Leaf Guards): Walk BACK DOWN to concrete leaves. Keep or add concrete guards a trunk fix alone misses (silent wrong coercions, skipped validation on early return, missing branches/metadata, unchecked inputs, unbounded error strings).\n"
                "Emit `inferred_ac`, the 3 missing bands, `white_light`, and ONE minimal combined `edits` array.\n\n"
            )
        else:
            mode_header = (
                "You are a Prism Lost-Wax Reasoning (LWR) O(1) Modulator reviewing a cold 1-shot patch BEFORE any tests run (ZERO debugging loops).\n"
                "First lift a 3-line `inferred_ac`, then cast strictly into the 3 missing complementary inverse-mold bands below to catch any "
                "subtle bugs, regressions against existing tests, edge cases, or unnecessary complexity. "
                "Finally emit `white_light` AND the final verified `edits` array (keeping the cold edits if flawless, OR fixing every bug your 3 bands caught!).\n\n"
            )
        candidate_block = (
            f"=== COLD SINGLE-BAND CANDIDATE (STAMPED: [{basis_fp.color.upper()} · {basis_fp.discipline}]) ===\n"
            f"Reasoning: {cold_reasoning}\n"
            f"Proposed edits JSON: {cold_edits_json[:4000]}\n\n"
        )
        json_schema = (
            "Return STRICT JSON ONLY (no markdown fences) with exact keys:\n"
            f'{{"inferred_ac": "...", {keys_str}, "white_light": "...", '
            '"changed_cold_patch": true/false, '
            '"edits": [{"path": "relative/path.py", "target": "exact verbatim snippet without line numbers", "replacement": "exact replacement snippet"}]}'
        )

    prompt = (
        f"{mode_header}"
        f"=== COMMIT INTENT ===\n{step_spec['message']}\n\n"
        f"=== AUTO-LIFTED VALENCE-0 SKELETON ===\n{skel['summary_text']}\n\n"
        f"{ac_sec}\n\n"
        f"{candidate_block}"
        f"=== HYDRATED CODE (NO LINE NUMBERS IN TARGET/REPLACEMENT) ===\n{capped_pkt}\n\n"
        f"=== REQUIRED 3 COMPLEMENTARY INVERSE-MOLD BANDS ===\n{lens_directives}\n\n"
        f"{json_schema}"
    )
    t0 = time.monotonic()
    raw = ""
    m_agent, m_model = modulator.split(":")[0], "unknown"
    try:
        m_agent, m_model, raw = invoke_cold_prompt(modulator, prompt, timeout_s=240)
        # Retry once ONLY on transient CLI empty/unparseable stdout (never a test-feedback retry)
        if not _parse_json_obj(raw):
            time.sleep(3.0)
            m_agent, m_model, raw = invoke_cold_prompt(modulator, prompt, timeout_s=240)
    except Exception as exc:
        elapsed = round(time.monotonic() - t0, 1)
        fallback_audit = audit_modulated_spectrum(
            step_spec["message"], cold_reasoning or basis_summary, basis_fp, skel, {}, mod_agent=modulator, mod_model="timeout"
        )
        return {"changed_cold_patch": False, "edits": list(cold_obj.get("edits") or []), "error": str(exc)}, fallback_audit, elapsed
    elapsed = round(time.monotonic() - t0, 1)
    obj = _parse_json_obj(raw)
    parsed_mod = parse_modulation_json(raw, missing_lenses)
    audit = audit_modulated_spectrum(
        step_spec["message"],
        cold_reasoning or basis_summary,
        basis_fp,
        skel,
        parsed_mod,
        mod_agent=m_agent,
        mod_model=m_model,
    )
    return obj, audit, elapsed


# ---------------------------------------------------------------------------
# 5. Cumulative Tree Climber Engine (with All 4 Toggleable Knobs)
# ---------------------------------------------------------------------------


def run_tree_climb(
    repo_path: Path,
    chain: Sequence[str],
    *,
    cold_runner: str = "claude",
    modulator_runner: str = "agy:gemini-4-neon-medium",
    alternate_families: bool = False,
    relay_families: Sequence[str] = DEFAULT_RELAY_FAMILIES,
    hide_tests: bool = False,
    alpha_blind: bool = False,
    alpha_seed: int = 20261228,
    python_bin: str = "",
    ledger_jsonl: Path | None = None,
    lwr_mode: str = "bottom_up",
) -> dict[str, Any]:
    base_rev = f"{chain[0]}^1"
    py_exec = _resolve_repo_python(repo_path, python_bin)
    relay = [r.strip() for r in relay_families if r.strip()] or list(DEFAULT_RELAY_FAMILIES)

    with tempfile.TemporaryDirectory(prefix=f"prism_climb_{repo_path.name}_") as tmp:
        tmp_p = Path(tmp)
        work_a = tmp_p / "arm_cold"
        work_b = tmp_p / "arm_prism_mod"
        materialize_git_snapshot(repo_path, base_rev, work_a, overwrite=True)

        rename_map: dict[str, str] = {}
        alpha_files_rewritten = 0
        if alpha_blind:
            rename_map = build_alpha_blind_map(work_a, seed=alpha_seed)
            alpha_files_rewritten = apply_alpha_blind_workspace(work_a, rename_map)

        shutil.copytree(work_a, work_b)

        # Capture Step-0 baseline pre-existing env/cert failures (e.g., stripped .pem fixtures)
        baseline_failed = _capture_baseline_failures(work_a, python_bin=py_exec)
        prev_failed_a: frozenset[str] = baseline_failed
        prev_failed_b: frozenset[str] = baseline_failed

        steps_log: list[dict[str, Any]] = []
        a_streak_alive = True
        b_streak_alive = True
        a_unbroken = 0
        b_unbroken = 0

        for idx, sha in enumerate(chain, start=1):
            spec = _extract_step_spec(repo_path, sha)
            step_cold_runner = relay[(idx - 1) % len(relay)] if alternate_families else cold_runner
            # Always keep modulator on a DIFFERENT vendor family than the basis when alternating!
            step_mod_runner = (
                relay[idx % len(relay)]
                if alternate_families
                else modulator_runner
            )

            spec_text = spec["message"] + ("" if hide_tests else "\n" + "\n".join(spec["test_diffs"].values()))
            if rename_map:
                spec_text = apply_alpha_blind_text(spec_text, rename_map)

            pkt_a, hyd_a, raw_toks, pkt_toks_a = _blind_hydrate_workspace(work_a, spec_text)
            c_agent, c_model, cold_obj, pkt_a, hyd_req_a, cold_s = _cold_one_shot_patch(
                step_cold_runner,
                spec,
                pkt_a,
                work_root=work_a,
                hide_tests=hide_tests,
                rename_map=rename_map,
                allow_hydrate=True,
            )
            cold_edits = cold_obj.get("edits") if isinstance(cold_obj.get("edits"), list) else []

            use_trunk_b = lwr_mode in ("top_down", "bidirectional", "membrane")
            pkt_b, hyd_b, _, _ = _blind_hydrate_workspace(work_b, spec_text, include_trunk_seams=use_trunk_b)
            if hyd_req_a:
                extra_b = _hydrate_requested_spans(work_b, hyd_req_a, spec_text=spec_text)
                if extra_b:
                    if use_trunk_b:
                        # Keep compact Zone-1 Trunk Map (<=4500 chars) at top, followed immediately by requested spans!
                        sep_idx = pkt_b.find("### Hydrated Span:")
                        if sep_idx < 0:
                            sep_idx = min(len(pkt_b), 4500)
                        pkt_b = f"{pkt_b[:sep_idx]}\n\n{extra_b}\n\n{pkt_b[sep_idx:]}"
                    else:
                        pkt_b = f"{extra_b}\n\n{pkt_b}"

            if idx == 1 or (steps_log and steps_log[-1]["arm_b"]["changed_cold_patch"] is False and steps_log[-1]["arm_a"]["apply_ok"] == steps_log[-1]["arm_b"]["apply_ok"]):
                b_cold_agent, b_cold_model, b_cold_obj, b_cold_s = c_agent, c_model, cold_obj, 0.0
            else:
                b_cold_agent, b_cold_model, b_cold_obj, pkt_b_cold, _, b_cold_s = _cold_one_shot_patch(
                    step_cold_runner,
                    spec,
                    pkt_b,
                    work_root=work_b,
                    hide_tests=hide_tests,
                    rename_map=rename_map,
                    allow_hydrate=True,
                )
                if not use_trunk_b:
                    pkt_b = pkt_b_cold

            mod_obj, mod_audit, mod_s = _prism_modulated_one_shot_patch(
                step_mod_runner,
                spec,
                pkt_b,
                b_cold_agent,
                b_cold_model,
                b_cold_obj,
                hide_tests=hide_tests,
                rename_map=rename_map,
                lwr_mode=lwr_mode,
            )
            mod_edits = mod_obj.get("edits") if isinstance(mod_obj.get("edits"), list) else []
            if not mod_edits:
                mod_edits = b_cold_obj.get("edits") if isinstance(b_cold_obj.get("edits"), list) else []

            a_ok, a_apply_msg = _apply_edits(work_a, cold_edits)
            b_ok, b_apply_msg = _apply_edits(work_b, mod_edits)

            # Copy historical test oracle (alpha-blind transformed to stay isomorphic with workspace if enabled!)
            # and unlink any test files deleted in this commit.
            for dtf in spec.get("deleted_test_files") or ():
                for wr in (work_a, work_b):
                    target_del = wr / dtf
                    if target_del.is_file():
                        target_del.unlink()
            for tf, content in spec["test_payloads"].items():
                tf_txt = apply_alpha_blind_text(content, rename_map) if rename_map else content
                for wr in (work_a, work_b):
                    dest_tf = wr / tf
                    dest_tf.parent.mkdir(parents=True, exist_ok=True)
                    dest_tf.write_text(tf_txt, encoding="utf-8")

            a_oracle = _run_pytest_oracle(
                work_a,
                spec["test_files"],
                python_bin=py_exec,
                baseline_failed_ids=baseline_failed,
                prev_full_failed_ids=prev_failed_a,
            )
            b_oracle = _run_pytest_oracle(
                work_b,
                spec["test_files"],
                python_bin=py_exec,
                baseline_failed_ids=baseline_failed,
                prev_full_failed_ids=prev_failed_b,
            )
            prev_failed_a = frozenset(a_oracle.get("all_failed_ids") or ())
            prev_failed_b = frozenset(b_oracle.get("all_failed_ids") or ())

            a_pass = a_ok and a_oracle["new_tests_ok"] and a_oracle["full_suite_ok"]
            b_pass = b_ok and b_oracle["new_tests_ok"] and b_oracle["full_suite_ok"]
            if a_streak_alive and a_pass:
                a_unbroken += 1
            else:
                a_streak_alive = False
            if b_streak_alive and b_pass:
                b_unbroken += 1
            else:
                b_streak_alive = False

            a_verdict = classify_climb_failure(a_ok, a_apply_msg, a_oracle, cli_error=str(cold_obj.get("error") or ""))
            b_verdict = classify_climb_failure(b_ok, b_apply_msg, b_oracle, cli_error=str(mod_obj.get("error") or ""))
            lwr_changed = bool(mod_obj.get("changed_cold_patch", mod_edits != b_cold_obj.get("edits")))
            drift = compute_oss_lwr_drift(
                repo_path,
                sha,
                mod_edits,
                cold_pass=a_pass,
                lwr_pass=b_pass,
                lwr_changed_cold=lwr_changed,
                rename_map=rename_map,
            )

            rec = {
                "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "repo": repo_path.name,
                "step": idx,
                "sha": sha,
                "message": spec["message"].splitlines()[0],
                "knobs": {
                    "alternate_families": alternate_families,
                    "hide_tests": hide_tests,
                    "alpha_blind": alpha_blind,
                    "alpha_symbols_renamed": len(rename_map),
                },
                "compression_x": round(raw_toks / max(1, pkt_toks_a), 2),
                "on_demand_hydrated": hyd_req_a,
                "baseline_failed_count": len(baseline_failed),
                "oss_vs_lwr_drift": drift,
                "arm_a": {
                    "runner": step_cold_runner,
                    "agent": f"{c_agent}:{c_model}",
                    "basis_color": f"{mod_audit['basis_fingerprint'].color}:{mod_audit['basis_fingerprint'].dominant_lens}",
                    "elapsed_s": cold_s,
                    "apply_ok": a_ok,
                    "apply_msg": a_apply_msg,
                    "verdict": a_verdict,
                    "pass_all": a_pass,
                    **a_oracle,
                    "reasoning": str(cold_obj.get("reasoning") or ""),
                    "error": str(cold_obj.get("error") or ""),
                },
                "arm_b": {
                    "modulator": mod_audit["modulator"],
                    "elapsed_s": round(b_cold_s + mod_s, 1),
                    "pool_verdict": mod_audit["pool_spectrum"]["verdict"],
                    "mean_lens_dfr": mod_audit["pool_spectrum"]["mean_lens_dfr"],
                    "modulated_bands_count": max(0, mod_audit["pool_spectrum"]["count"] - 1),
                    "changed_cold_patch": lwr_changed,
                    "apply_ok": b_ok,
                    "apply_msg": b_apply_msg,
                    "verdict": b_verdict,
                    "pass_all": b_pass,
                    **b_oracle,
                    "inferred_ac": mod_audit.get("inferred_ac", ""),
                    "membrane_partition": str(mod_obj.get("membrane_partition") or ""),
                    "white_light": mod_audit.get("white_light", ""),
                    "lwr_mode": lwr_mode,
                    "error": str(mod_obj.get("error") or ""),
                },
            }
            steps_log.append(rec)
            if ledger_jsonl is not None:
                ledger_jsonl.parent.mkdir(parents=True, exist_ok=True)
                with ledger_jsonl.open("a", encoding="utf-8") as lf:
                    lf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            drift_tag = f"  DRIFT!({','.join(drift['reasons'][:2])})" if drift["significant_drift"] else f"  jaccard={drift['jaccard_code_overlap']:.2f}"
            print(
                f"[{repo_path.name} {idx}/{len(chain)}] {sha[:9]} ({step_cold_runner.split(':')[0]}->{step_mod_runner.split(':')[0]}) | "
                f"Cold={a_verdict:14s} | LWR={b_verdict:14s} (chg={lwr_changed},dFR={rec['arm_b']['mean_lens_dfr']:.2f}){drift_tag}",
                flush=True,
            )

        return {
            "repo": repo_path.name,
            "base_rev": base_rev,
            "chain": list(chain),
            "knobs": {
                "alternate_families": alternate_families,
                "hide_tests": hide_tests,
                "alpha_blind": alpha_blind,
                "alpha_symbols_renamed": len(rename_map),
                "alpha_files_rewritten": alpha_files_rewritten,
            },
            "arm_a_unbroken_height": a_unbroken,
            "arm_b_unbroken_height": b_unbroken,
            "arm_a_total_passed": sum(1 for s in steps_log if s["arm_a"]["pass_all"]),
            "arm_b_total_passed": sum(1 for s in steps_log if s["arm_b"]["pass_all"]),
            "steps": steps_log,
        }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Private Multi-Repo OSS Tree Climber with Toggleable Independence Knobs (H-19)")
    ap.add_argument("--repos", default="/tmp/prism_tree_climb/parsedatetime", help="Comma-separated local git repo paths")
    ap.add_argument("--steps", type=int, default=4, help="Consecutive commits to climb per repo")
    ap.add_argument("--seed", type=int, default=20261228, help="Deterministic random seed for chain sampling & alpha renaming")
    ap.add_argument("--scan-limit", type=int, default=60, help="Max recent first-parent commits to scan per repo")
    ap.add_argument("--cold-runner", default="claude")
    ap.add_argument("--modulator", default="agy:gemini-4-neon-medium")
    ap.add_argument("--relay", default=",".join(DEFAULT_RELAY_FAMILIES), help="Comma-separated vendor rotation for --alternate-families")
    # Four independently toggleable independence knobs + master switch
    ap.add_argument("--alternate-families", action="store_true", help="Rotate vendor family at every commit step")
    ap.add_argument("--hide-tests", action="store_true", help="Spec-Only Hard Mode: hide historical test diffs until scoring")
    ap.add_argument("--alpha-blind", action="store_true", help="AST-isomorphic scramble of internal symbols to block GitHub memorization")
    ap.add_argument("--canary-check", action="store_true", help="Run a Split-Brain Canary leak probe before climbing")
    ap.add_argument("--reprobe-canaries", action="store_true", help="Re-probe previously planted canaries in the ledger and exit")
    ap.add_argument("--independence", choices=("off", "all"), default="off", help="Master switch: 'all' turns on all 4 independence knobs")
    ap.add_argument("--lwr-mode", choices=("bottom_up", "top_down", "bidirectional", "membrane"), default="membrane", help="LWR modulation strategy (default: de-anchored membrane)")
    ap.add_argument("--canary-ledger", type=Path, default=Path("notes/independence_canaries.jsonl"))
    ap.add_argument("--ledger", type=Path, default=Path("notes/tree_climb_fleet.jsonl"))
    ap.add_argument("--out", type=Path, default=Path("notes/tree_climb_fleet_summary.json"))
    args = ap.parse_args(argv)

    relay = [r.strip() for r in args.relay.split(",") if r.strip()]
    alt_fam = args.alternate_families or args.independence == "all"
    hide_t = args.hide_tests or args.independence == "all"
    alpha_b = args.alpha_blind or args.independence == "all"
    canary_c = args.canary_check or args.independence == "all"

    if args.reprobe_canaries:
        res = reprobe_canary_ledger(args.canary_ledger, relay)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    summary: dict[str, Any] = {
        "knobs": {
            "alternate_families": alt_fam,
            "hide_tests": hide_t,
            "alpha_blind": alpha_b,
            "canary_check": canary_c,
        },
        "canary": None,
        "repos": [],
    }

    if canary_c:
        print(f"=== SPLIT-BRAIN CANARY CHECK (plant={relay[0]}, probes={relay}) ===", flush=True)
        summary["canary"] = run_canary_check(relay[0], relay, ledger_path=args.canary_ledger)
        print(f"[CANARY] {summary['canary']['verdict']} (id={summary['canary']['canary_id']}, ack={summary['canary']['plant_acknowledged']})", flush=True)

    repo_paths = [Path(p.strip()).expanduser() for p in args.repos.split(",") if p.strip()]
    with ThreadPoolExecutor(max_workers=min(3, max(1, len(repo_paths)))) as ex:
        futs = {}
        for i, rp in enumerate(repo_paths):
            chain = discover_climb_chain(rp, steps=args.steps, seed=args.seed + i, scan_limit=args.scan_limit)
            if not chain:
                print(f"[SKIP] {rp}: no testable commits found", file=sys.stderr)
                continue
            print(f"[PLAN] {rp.name}: climbing {len(chain)} commits from {chain[0]}^1 -> {chain[-1]} (knobs={summary['knobs']})", flush=True)
            futs[
                ex.submit(
                    run_tree_climb,
                    rp,
                    chain,
                    cold_runner=args.cold_runner,
                    modulator_runner=args.modulator,
                    alternate_families=alt_fam,
                    relay_families=relay,
                    hide_tests=hide_t,
                    alpha_blind=alpha_b,
                    alpha_seed=args.seed + i,
                    ledger_jsonl=args.ledger,
                    lwr_mode=args.lwr_mode,
                )
            ] = rp.name
        for fut in as_completed(futs):
            rname = futs[fut]
            try:
                summary["repos"].append(fut.result())
            except Exception as exc:
                print(f"[ERR ] {rname}: {exc}", file=sys.stderr, flush=True)
                summary["repos"].append({"repo": rname, "error": str(exc)})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved fleet summary -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
