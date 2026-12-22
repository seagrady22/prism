"""Stage-1 Python AST Defect Scanner, Security Spectrum Posture, and Defensive Recipes.

Pure Python standard library (zero external dependencies).
Distilled from empirical Prism dual-spectrum analysis across 155 open-source repositories
(105,952 production Python files) and 12 flagship open-source security packages.
"""
from __future__ import annotations

import ast
from collections import Counter
import io
from pathlib import Path
import re
import tokenize
from typing import Any, Mapping, Sequence

from prism._comments import without_comments_and_strings
from prism.bands import SE_BIN_KEYS, SE_MAJOR_MINOR_PAIRS, SE_TWELVE_BINS
from prism.skeleton import infer_se_band
from prism.skeleton_types import split_source_lines, strip_py_comments as _strip_py_comments

__all__ = [
    "DEFENSIVE_RECIPES",
    "SCANNED_SUFFIXES",
    "scan_python_defects",
    "summarize_python_surface",
    "assess_security_posture",
]

# ------------------------------------------------------------------ 7 Shareable Defensive Primitives

DEFENSIVE_RECIPES: dict[str, dict[str, str]] = {
    "safe_eval_and_parsers": {
        "title": "Forbid-by-Default Safe Parsing (No Raw eval/exec/yaml.load)",
        "reference_repos": "tiran/defusedxml, mitmproxy/mitmproxy, PyCQA/bandit",
        "rule": "Use ast.literal_eval (with input length cap), yaml.safe_load / ruamel.yaml.YAML(typ='safe', pure=True), or defusedxml instead of raw eval/exec/yaml.load.",
    },
    "safe_archive_and_paths": {
        "title": "Two-Tier Safe Archive Extraction & Path Confinement",
        "reference_repos": "PyCQA/bandit (B202), davidjurgens/potato",
        "rule": "Use tar.extractall(dest, filter='data') on Python >=3.10.12 with an explicit member/symlink/hardlink/device fallback on older Pythons; verify containment with target.resolve().is_relative_to(dest.resolve()) rather than str.startswith().",
    },
    "safe_subprocess_and_isolation": {
        "title": "Argv-Only Subprocess Execution & OS-Level Isolation",
        "reference_repos": "freedomofpress/dangerzone, GitGuardian/ggshield",
        "rule": "Pass list[str] with shell=False and bind untrusted values behind flags or '--'; isolate untrusted code/documents with OS/container boundaries (--cap-drop=ALL, no-new-privileges, --network=none, seccomp), never Python exec() deny-lists.",
    },
    "allowlist_and_constant_time": {
        "title": "Allow-List-First Policy & Constant-Time Crypto Primitives",
        "reference_repos": "jpadilla/pyjwt, pyca/cryptography, authlib/authlib",
        "rule": "Require explicit allow-lists (algorithms=[...], ALLOWED_MODES) rather than deny-lists; compare secrets/MACs with hmac.compare_digest and generate tokens with secrets.",
    },
    "composable_secret_pii_pipeline": {
        "title": "Composable Secret & PII Scanning Protocol",
        "reference_repos": "Yelp/detect-secrets, protectai/llm-guard",
        "rule": "Adopt a uniform scan(text) -> (sanitized, is_valid, risk_score) interface backed by high-recall detectors, low-FP heuristic filters, and hash-committed baselines.",
    },
    "atomic_persistence_and_fds": {
        "title": "Single-Owner FD & Atomic Persistence Boundary",
        "reference_repos": "pyca/cryptography, GitGuardian/ggshield",
        "rule": "Write via tempfile.mkstemp(dir=dst.parent) -> with os.fdopen(fd, 'wb'): flush + os.fsync -> os.replace(tmp, dst) with cleanup on failure; never double-close raw file descriptors.",
    },
    "isolated_hook_and_boundary_tests": {
        "title": "Self-Verifying Isolated Probes & >=30% Unit Boundary Shell",
        "reference_repos": "GitGuardian/ggshield (probe.py), NVIDIA/garak",
        "rule": "Verify hooks/CLI contracts in an ephemeral TemporaryDirectory with process-group timeout kills and maintain >=30% unit test mass asserting fail-closed behavior on adversarial inputs.",
    },
}

from prism._defects_calls import emit_ast_defects
from prism._defects_flow import _PythonFlowState
from prism._defects_regex import (
    _NOQA_S506_RE,
    _PATH_PREFIX_HINTS,
    _RE_FLAG_NAMES,
    _RE_FUNCS,
    _UNANCHORED_RE_FUNCS,
    _atom_contains_unbounded_quant,
    _atom_is_optional,
    _block_mutates_iter_without_exit,
    _branch_has_redos_inside_quantified_group,
    _char_class_contains_literal,
    _comment_noqa_s506_lines,
    _file_has_safe_ruamel_yaml,
    _has_exiting_tail,
    _has_nested_quantifier_redos,
    _is_re_flag_expr,
    _is_tailfree_single_atomic_group,
    _is_test_band,
    _is_unbounded_backtracking_quant,
    _ruamel_yaml_ctor_safety,
    _split_top_level_branches,
    _tokenize_regex_branch,
)


def _scan_one_python_file(
    path: str,
    src: str,
    *,
    guard_ledger: Any = None,
) -> list[dict[str, Any]] | None:
    """The findings, or None for a file that this Python cannot read: new syntax, a mistake, or nested too deeply."""
    try:
        tree = ast.parse(src, filename=path)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    try:
        flow = _PythonFlowState(path, src, tree, guard_ledger=guard_ledger)
        flow.run_prescan()
        return emit_ast_defects(flow)
    except (RecursionError, MemoryError):  # these checks call themselves for each level, and `"a" + "b" + ...` has a level per part
        return None


#: The files `scan_python_defects` reads. `prism xray` names the others it was given.
SCANNED_SUFFIXES: tuple[str, ...] = (".py", ".pyw")


def scan_python_defects(
    sources_by_path: Mapping[str, str],
    *,
    max_findings: int = 40,
    guard_ledger: Any = None,
    not_read: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Stage-1 deterministic Python AST defect & security-boundary scar scanner.

    The paths of files that this Python cannot read are added to `not_read`.

    When `guard_ledger` (`prism.guard_tallies.GuardLedger`) is provided, any suppression
    rule marked disqualified (`contradicted > confirmed`) is refused so it cannot silence
    findings (ADR-0017 fail-toward-visible-error invariant).
    """
    out: list[dict[str, Any]] = []
    for path, src in sorted(sources_by_path.items()):
        if not path.lower().endswith(SCANNED_SUFFIXES) or _is_test_band(path):
            continue
        found = _scan_one_python_file(path, src, guard_ledger=guard_ledger)
        if found is None and not_read is not None:
            not_read.append(path)
        out.extend(found or ())
    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    out.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
    return out[:max_findings]


# ------------------------------------------------------------------ White-Light Security Refraction

_TRUST_BOUNDARY_CODE_RX = re.compile(
    r"\b(?:"
    r"tarfile|zipfile|extractall|subprocess|os\.system|os\.popen|shutil\.unpack_archive"
    r"|yaml\.load|yaml\.safe_load|pickle\.loads?|marshal\.loads|shelve|eval\(|exec\("
    r"|requests\.|urllib\.|httpx|aiohttp|socket\.|ssl\.|tls\.|sqlite3|psycopg|sqlalchemy|cursor\.execute"
    r"|jwt|hmac\.|hashlib|secrets\.|cryptography|fernet|oauth|csrf|cors|seccomp|sandbox"
    r"|os\.open|tempfile\.mkstemp|os\.replace|os\.rename|chmod"
    r")\b",
)

_NON_CODE_POSTURE_SUFFIXES: frozenset[str] = frozenset({".md", ".markdown", ".rst", ".txt", ".adoc"})
_TB_PY_SUFFIXES: frozenset[str] = frozenset({".py", ".pyw", ".pyi"})
_TB_PY_STRIP_RX = re.compile(
    r'"""(?:\\.|[^\\])*?"""|\'\'\'(?:\\.|[^\\])*?\'\'\'|"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'|#[^\r\n]*',
    re.DOTALL,
)
_TB_CLIKE_STRIP_RX = re.compile(
    r'"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'|`(?:\\.|[^`\\])*`|/\*[\s\S]*?\*/|//[^\r\n]*',
    re.DOTALL,
)


def _strip_comments_and_strings_for_tb(src: str, path: str) -> str:
    """Remove comments and string literals before trust-boundary matching so docs/suffix tables never false-positive."""
    cleaned = without_comments_and_strings(src, path, string='""')
    if cleaned is not None:
        return cleaned
    suf = Path(path).suffix.lower()
    rx = _TB_PY_STRIP_RX if suf in _TB_PY_SUFFIXES else _TB_CLIKE_STRIP_RX
    return rx.sub(" ", src)

def _is_broad_except_type(exc_type: ast.expr | None) -> bool:
    if exc_type is None:
        return True
    if isinstance(exc_type, ast.Name):
        return exc_type.id in ("Exception", "BaseException")
    if isinstance(exc_type, ast.Attribute):
        return exc_type.attr in ("Exception", "BaseException")
    if isinstance(exc_type, ast.Tuple):
        return any(_is_broad_except_type(elt) for elt in exc_type.elts)
    return False


def _is_simple_literal(expr: ast.expr | None) -> bool:
    if expr is None or isinstance(expr, ast.Constant):
        return True
    if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
        return len(expr.elts) == 0
    if isinstance(expr, ast.Dict):
        return len(expr.keys) == 0
    return False


def _is_silent_fallback_handler(handler: ast.ExceptHandler) -> bool:
    if len(handler.body) != 1:
        return False
    stmt = handler.body[0]
    if isinstance(stmt, (ast.Pass, ast.Continue)):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
        return True
    if isinstance(stmt, ast.Return):
        return _is_simple_literal(stmt.value)
    if isinstance(stmt, ast.Assign):
        return _is_simple_literal(stmt.value)
    return False


def _count_function_decisions(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Count branch decisions strictly inside `fn` (excluding nested def/class bodies, iterative/recursion-safe)."""
    match_case_type = getattr(ast, "match_case", None)
    decisions = 0
    stack: list[ast.AST] = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            decisions += 1
        elif match_case_type is not None and isinstance(node, match_case_type):
            decisions += 1
        elif isinstance(node, ast.BoolOp):
            decisions += max(0, len(node.values) - 1)
        elif isinstance(node, ast.comprehension):
            decisions += 1 + len(node.ifs)
        stack.extend(ast.iter_child_nodes(node))
    return decisions


def summarize_python_surface(
    sources_by_path: Mapping[str, str],
    *,
    top_n: int = 5,
) -> dict[str, Any]:
    """Compute rename-invariant AST surface counters across non-test Python files (broad excepts & largest functions)."""
    py_parsed = 0
    broad_handlers = 0
    broad_files: set[str] = set()
    silent_broad = 0
    largest_funcs: list[dict[str, Any]] = []

    for path, src in sorted(sources_by_path.items()):
        if not src or Path(path).suffix.lower() not in (".py", ".pyw"):
            continue
        if infer_se_band(path) in ("UNIT", "INTEGRATION", "TEST"):
            continue
        try:
            tree = ast.parse(src, filename=path)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        py_parsed += 1
        # Iterative AST walk so deep expressions never hit RecursionError
        stack: list[ast.AST] = [tree]
        while stack:
            node = stack.pop()
            if isinstance(node, ast.ExceptHandler) and _is_broad_except_type(node.type):
                broad_handlers += 1
                broad_files.add(path)
                if _is_silent_fallback_handler(node):
                    silent_broad += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end_ln = getattr(node, "end_lineno", None) or node.lineno
                span = max(1, int(end_ln) - int(node.lineno) + 1)
                largest_funcs.append(
                    {
                        "file": path,
                        "symbol": node.name,
                        "line": int(node.lineno),
                        "lines": span,
                        "decisions": _count_function_decisions(node),
                    }
                )
            stack.extend(ast.iter_child_nodes(node))

    largest_funcs.sort(key=lambda r: (-r["lines"], -r["decisions"], r["file"], r["line"]))
    return {
        "python_files_parsed": py_parsed,
        "broad_except_handlers": broad_handlers,
        "broad_except_files": len(broad_files),
        "silent_broad_except_handlers": silent_broad,
        "largest_functions": largest_funcs[: max(0, int(top_n))],
    }


def _score_to_grade(score: int) -> str:
    if score >= 85:
        return "A"
    if score >= 72:
        return "B"
    if score >= 58:
        return "C"
    if score >= 42:
        return "D"
    return "F"


def assess_security_posture(
    sources_by_path: Mapping[str, str],
    *,
    defects: Sequence[Mapping[str, Any]] = (),
    dependency_cycles: int = 0,
    top_hotspots: int = 5,
) -> dict[str, Any]:
    """Compute Prism's White-Light Security Refraction directly on the 6 Major <-> Minor Chromatic Pairs.

    Security is the white-light problem: it spans every domain, with no untouched wavelengths.
    Prism refracts security across three nested levels of its native chromatic geometry:
      - Level 0 (White Light): weakest-link composite (`0.55 * min + 0.45 * mean`) across both axes.
      - Level 1 (2 Polarities / Axes): `trust_boundary_score` (files crossing untrusted I/O) vs.
        `structural_integrity_score` (whole-repo Major/Minor balance, UNIT/INT shell, cycles, AST/ReDoS).
      - Level 2 (6 Chromatic Pairs from `SE_MAJOR_MINOR_PAIRS`): MODEL<->TYPES, CONTROLLER<->CONTRACT,
        VIEW<->INTERACTION, INTEGRATION<->UNIT, DOMAIN<->ARCH, PROCESS<->DEVOPS — each scored for
        Major/Minor closure (`closed`, `open_major_only`, `minor_only`, `dark`), BND%, R, and defects.
      - Level 3 (12 SE Bands x 12 Semantic Poles): exact band shares and pole spectrum.
    """
    from prism.bands import _POLES_12, _compute_text_spectrum

    defects_by_file: Counter[str] = Counter()
    for d in defects:
        f = str(d.get("file", ""))
        if f:
            defects_by_file[f] += 1

    per_band_toks: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    per_band_files: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    per_band_sem: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    per_band_bnd: dict[str, float] = {k: 0.0 for k in SE_BIN_KEYS}
    per_band_press: dict[str, float] = {k: 0.0 for k in SE_BIN_KEYS}
    per_band_defects: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}

    pole_totals: Counter[str] = Counter()
    total_sem_toks = 0
    weighted_h = 0.0
    weighted_risk = 0.0
    high_risk_files = 0
    elevated_risk_files = 0
    prod_files = 0

    # Trust-boundary cross-cutting overlay accumulators
    tb_files = 0
    tb_sem_toks = 0
    tb_bnd_toks = 0.0
    tb_press_toks = 0.0
    tb_tru_err_toks = 0.0
    tb_high_risk = 0
    tb_defects = 0

    hotspots: list[dict[str, Any]] = []
    tb_hotspots: list[dict[str, Any]] = []
    tb_surface_files: list[dict[str, Any]] = []

    for path, src in sorted(sources_by_path.items()):
        if not src:
            continue
        band = infer_se_band(path)
        raw_toks = max(1, len(src) // 4)
        per_band_toks[band] = per_band_toks.get(band, 0) + raw_toks
        per_band_files[band] = per_band_files.get(band, 0) + 1
        per_band_defects[band] = per_band_defects.get(band, 0) + defects_by_file.get(path, 0)

        if band in ("UNIT", "INTEGRATION", "TEST"):
            continue
        sp = _compute_text_spectrum(src, path)
        st = int(sp["semantic_tokens"])
        if st <= 0:
            continue
        prod_files += 1
        total_sem_toks += st
        weighted_h += float(sp["shannon_entropy_h"]) * st
        weighted_risk += float(sp["risk_score"]) * st
        for pole, share in sp["pole_shares"].items():
            pole_totals[pole] += float(share) * st

        file_bnd_toks = float(sp["pole_shares"].get("BND", 0.0)) * st
        file_press_toks = (
            float(sp["pole_shares"].get("SEP", 0.0))
            + float(sp["pole_shares"].get("ORD", 0.0))
            + float(sp["pole_shares"].get("END", 0.0))
        ) * st
        file_tru_err_toks = (
            float(sp["pole_shares"].get("TRU", 0.0))
            + float(sp["pole_shares"].get("ERR", 0.0))
        ) * st

        per_band_sem[band] = per_band_sem.get(band, 0) + st
        per_band_bnd[band] = per_band_bnd.get(band, 0.0) + file_bnd_toks
        per_band_press[band] = per_band_press.get(band, 0.0) + file_press_toks

        if sp["risk_tier"] == "high":
            high_risk_files += 1
        elif sp["risk_tier"] == "elevated":
            elevated_risk_files += 1

        suf = Path(path).suffix.lower()
        if suf in _NON_CODE_POSTURE_SUFFIXES:
            is_tb = False
        elif band in ("ARCH", "CONTRACT", "CONTROLLER"):
            is_tb = True
        else:
            is_tb = bool(_TRUST_BOUNDARY_CODE_RX.search(_strip_comments_and_strings_for_tb(src, path)))
        if is_tb:
            tb_files += 1
            tb_sem_toks += st
            tb_bnd_toks += file_bnd_toks
            tb_press_toks += file_press_toks
            tb_tru_err_toks += file_tru_err_toks
            file_defects = defects_by_file.get(path, 0)
            tb_defects += file_defects
            if sp["risk_tier"] == "high":
                tb_high_risk += 1
            tb_surface_files.append(
                {
                    "file": path,
                    "band": band,
                    "lines": len(split_source_lines(src)),
                    "defects": file_defects,
                }
            )

        if st >= 40:
            row = {
                "file": path,
                "band": band,
                "is_trust_boundary": is_tb,
                "risk_score": sp["risk_score"],
                "pressure_to_bnd_r": sp["rework_risk_r"],
                "bnd_pct": sp["bnd_pct"],
                "pressure_pct": sp["pressure_pct"],
                "semantic_tokens": st,
            }
            hotspots.append(row)
            if is_tb:
                tb_hotspots.append(row)

    total_band_toks = max(1, sum(per_band_toks.values()))
    se_band_pcts = {k: round(100.0 * per_band_toks.get(k, 0) / total_band_toks, 1) for k in SE_BIN_KEYS}
    unit_band_pct = round(se_band_pcts.get("UNIT", 0.0) + se_band_pcts.get("INTEGRATION", 0.0), 1)
    major_toks = sum(per_band_toks.get(k, 0) for k, (pol, _) in SE_TWELVE_BINS.items() if pol == "major")
    minor_toks = sum(per_band_toks.get(k, 0) for k, (pol, _) in SE_TWELVE_BINS.items() if pol == "minor")
    major_pct = round(100.0 * major_toks / total_band_toks, 1)
    minor_pct = round(100.0 * minor_toks / total_band_toks, 1)

    denom = max(1, total_sem_toks)
    poles_pct = {p: round(100.0 * pole_totals.get(p, 0.0) / denom, 2) for p in _POLES_12}
    bnd_pct = poles_pct.get("BND", 0.0)
    pressure_pct = round(poles_pct.get("SEP", 0.0) + poles_pct.get("ORD", 0.0) + poles_pct.get("END", 0.0), 2)
    tru_pct = poles_pct.get("TRU", 0.0)
    err_pct = poles_pct.get("ERR", 0.0)
    ord_pct = poles_pct.get("ORD", 0.0)
    r_ratio = round(pressure_pct / (bnd_pct + 1.0), 3) if total_sem_toks else 0.0
    high_risk_pct = round(100.0 * high_risk_files / max(1, prod_files), 1)

    # --- Axis 1: Trust-Boundary Posture Score (0-100) ---
    if tb_sem_toks > 0:
        tb_bnd_pct = round(100.0 * tb_bnd_toks / tb_sem_toks, 2)
        tb_press_pct = round(100.0 * tb_press_toks / tb_sem_toks, 2)
        tb_tru_err_pct = round(100.0 * tb_tru_err_toks / tb_sem_toks, 2)
        tb_r = round(tb_press_pct / (tb_bnd_pct + 1.0), 3)
        tb_hi_pct = round(100.0 * tb_high_risk / max(1, tb_files), 1)
    else:
        tb_bnd_pct, tb_press_pct, tb_tru_err_pct, tb_r, tb_hi_pct = bnd_pct, pressure_pct, round(tru_pct + err_pct, 2), r_ratio, high_risk_pct

    tb_score = 100.0
    if tb_r > 0.50:
        tb_score -= min(35.0, (tb_r - 0.50) * 45.0)
    if tb_bnd_pct < 13.0 and (tb_sem_toks or total_sem_toks):
        tb_score -= min(20.0, (13.0 - tb_bnd_pct) * 3.0)
    if tb_hi_pct > 5.0:
        tb_score -= min(20.0, (tb_hi_pct - 5.0) * 0.8)
    if tb_tru_err_pct < 2.0 and (tb_sem_toks or total_sem_toks):
        tb_score -= min(10.0, (2.0 - tb_tru_err_pct) * 5.0)
    if tb_defects > 0:
        tb_score -= min(25.0, tb_defects * 8.0)
    tb_score_int = max(0, min(100, round(tb_score)))
    tb_grade = _score_to_grade(tb_score_int)

    # --- Axis 2: Structural & Parser Integrity Score (0-100 across ALL 6 pairs) ---
    total_defects = len(defects)
    struct_score = 100.0
    if unit_band_pct < 30.0 and len(sources_by_path) >= 2:
        struct_score -= min(28.0, (30.0 - unit_band_pct) * 0.95)
    if minor_pct < 35.0 and len(sources_by_path) >= 2:
        struct_score -= min(15.0, (35.0 - minor_pct) * 0.5)
    if r_ratio > 0.65:
        struct_score -= min(22.0, (r_ratio - 0.65) * 30.0)
    if high_risk_pct > 10.0:
        struct_score -= min(15.0, (high_risk_pct - 10.0) * 0.6)
    if dependency_cycles > 0:
        struct_score -= min(15.0, dependency_cycles * 6.0)
    if total_defects > 0:
        struct_score -= min(20.0, total_defects * 5.0)
    struct_score_int = max(0, min(100, round(struct_score)))
    struct_grade = _score_to_grade(struct_score_int)

    # --- Level 0: White-Light Composite (weakest-link aware: no untouched wavelengths) ---
    wl_score_int = max(
        0,
        min(
            100,
            round(0.55 * min(tb_score_int, struct_score_int) + 0.45 * ((tb_score_int + struct_score_int) / 2.0)),
        ),
    )
    wl_grade = _score_to_grade(wl_score_int)

    # --- Level 2: Native 6 Major <-> Minor Chromatic Pairs (`SE_MAJOR_MINOR_PAIRS`) ---
    chromatic_pairs: dict[str, dict[str, Any]] = {}
    for maj, _maj_desc, min_, _min_desc in SE_MAJOR_MINOR_PAIRS:
        pair_key = f"{maj}/{min_}"
        m_files = per_band_files.get(maj, 0)
        n_files = per_band_files.get(min_, 0)
        m_toks = per_band_toks.get(maj, 0)
        n_toks = per_band_toks.get(min_, 0)
        p_toks = m_toks + n_toks
        p_sem = per_band_sem.get(maj, 0) + per_band_sem.get(min_, 0)
        p_bnd = round(100.0 * (per_band_bnd.get(maj, 0.0) + per_band_bnd.get(min_, 0.0)) / p_sem, 1) if p_sem else 0.0
        p_press = round(100.0 * (per_band_press.get(maj, 0.0) + per_band_press.get(min_, 0.0)) / p_sem, 1) if p_sem else 0.0
        p_r = round(p_press / (p_bnd + 1.0), 2) if p_sem else 0.0
        p_defects = per_band_defects.get(maj, 0) + per_band_defects.get(min_, 0)
        if m_files == 0 and n_files == 0:
            status = "dark"
        elif m_files > 0 and n_files == 0:
            status = "open_major_only"
        elif m_files == 0 and n_files > 0:
            status = "minor_only"
        else:
            status = "closed"
        chromatic_pairs[pair_key] = {
            "major_band": maj,
            "minor_band": min_,
            "major_files": m_files,
            "minor_files": n_files,
            "major_token_pct": round(100.0 * m_toks / total_band_toks, 1),
            "minor_token_pct": round(100.0 * n_toks / total_band_toks, 1),
            "minor_share_of_pair_pct": round(100.0 * n_toks / p_toks, 1) if p_toks else 0.0,
            "bnd_pct": p_bnd,
            "pressure_to_bnd_r": p_r,
            "defects": p_defects,
            "status": status,
        }

    hotspots.sort(key=lambda h: (-h["risk_score"], -h["pressure_to_bnd_r"], h["file"]))
    tb_hotspots.sort(key=lambda h: (-h["risk_score"], -h["pressure_to_bnd_r"], h["file"]))
    tb_surface_files.sort(key=lambda h: (-h["defects"], -h["lines"], h["file"]))
    surface_audit = summarize_python_surface(sources_by_path, top_n=max(3, top_hotspots))
    return {
        "calibration": "retired_uncalibrated_lexical_heuristic",
        "grade_retired": True,
        "white_light_score": wl_score_int,
        "white_light_grade": wl_grade,
        "trust_boundary_score": tb_score_int,
        "trust_boundary_grade": tb_grade,
        "trust_boundary_files": tb_files,
        "trust_boundary_bnd_pct": tb_bnd_pct,
        "trust_boundary_r": tb_r,
        "trust_boundary_tru_err_pct": tb_tru_err_pct,
        "structural_integrity_score": struct_score_int,
        "structural_integrity_grade": struct_grade,
        "major_band_pct": major_pct,
        "minor_band_pct": minor_pct,
        "dependency_cycles": dependency_cycles,
        # Backwards-compatible aliases
        "posture_score": wl_score_int,
        "posture_grade": wl_grade,
        "prod_files": prod_files,
        "shannon_entropy_h": round(weighted_h / denom, 3) if total_sem_toks else 0.0,
        "bnd_pct": bnd_pct,
        "pressure_pct": pressure_pct,
        "pressure_to_bnd_r": r_ratio,
        "tru_pct": tru_pct,
        "err_pct": err_pct,
        "ord_pct": ord_pct,
        "mean_risk_score": round(weighted_risk / denom, 3) if total_sem_toks else 0.0,
        "high_risk_file_pct": high_risk_pct,
        "elevated_risk_file_pct": round(100.0 * elevated_risk_files / max(1, prod_files), 1),
        "unit_band_pct": unit_band_pct,
        "chromatic_pairs": chromatic_pairs,
        "se_band_pcts": se_band_pcts,
        "poles_12_pct": poles_pct,
        "trust_boundary_hotspots": tb_hotspots[:top_hotspots],
        "largest_trust_boundary_files": tb_surface_files[:top_hotspots],
        "surface_audit": surface_audit,
        "hotspots": hotspots[:top_hotspots],
    }
