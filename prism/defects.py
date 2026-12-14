"""Stage-1 Python AST Defect Scanner, Security Spectrum Posture, and Defensive Recipes.

Pure Python standard library (zero external dependencies).
Distilled from empirical Prism dual-spectrum analysis across 155 open-source repositories
(105,952 production Python files) and 12 flagship open-source security packages.
"""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
import re
from typing import Any, Mapping

from prism.bands import SE_BIN_KEYS
from prism.skeleton import infer_se_band

__all__ = [
    "DEFENSIVE_RECIPES",
    "scan_python_defects",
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

_RE_FUNCS = frozenset({"compile", "search", "match", "fullmatch", "sub", "subn", "split", "findall", "finditer"})
_RE_FLAG_NAMES = frozenset({
    "IGNORECASE", "I", "MULTILINE", "M", "DOTALL", "S",
    "VERBOSE", "X", "ASCII", "A", "LOCALE", "L", "UNICODE", "U",
})
_PATH_PREFIX_HINTS = ("/", "\\", ".", "models", "http", "https", "file:", "v1", "api", "data", "src", "tmp")


def _is_re_flag_expr(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute) and node.attr in _RE_FLAG_NAMES:
        if isinstance(node.value, ast.Name) and node.value.id in ("re", "regex"):
            return True
    if isinstance(node, ast.Name) and node.id in _RE_FLAG_NAMES:
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _is_re_flag_expr(node.left) or _is_re_flag_expr(node.right)
    return False


def _is_test_band(path: str) -> bool:
    return infer_se_band(path) in ("UNIT", "INTEGRATION", "TEST")


def _has_exiting_tail(stmts: list[ast.stmt]) -> bool:
    return bool(stmts) and isinstance(stmts[-1], (ast.Break, ast.Return, ast.Raise))


def _block_mutates_iter_without_exit(stmts: list[ast.stmt], iter_name: str) -> int | None:
    if _has_exiting_tail(stmts):
        # e.g. `if match: del d[k]; ...; break` — exits loop immediately after mutation
        return None
    for idx, st in enumerate(stmts):
        if isinstance(st, (ast.Break, ast.Return, ast.Raise)):
            return None
        next_exits = idx + 1 < len(stmts) and isinstance(stmts[idx + 1], (ast.Break, ast.Return, ast.Raise))
        if isinstance(st, ast.Delete):
            for tgt in st.targets:
                if (
                    isinstance(tgt, ast.Subscript)
                    and isinstance(tgt.value, ast.Name)
                    and tgt.value.id == iter_name
                    and not next_exits
                ):
                    return st.lineno
        if (
            isinstance(st, ast.Expr)
            and isinstance(st.value, ast.Call)
            and isinstance(st.value.func, ast.Attribute)
            and st.value.func.attr == "pop"
            and isinstance(st.value.func.value, ast.Name)
            and st.value.func.value.id == iter_name
            and not next_exits
        ):
            return st.lineno
        if isinstance(st, ast.If):
            hit = _block_mutates_iter_without_exit(st.body, iter_name)
            if hit is not None:
                return hit
            hit = _block_mutates_iter_without_exit(st.orelse, iter_name)
            if hit is not None:
                return hit
    return None


def _file_has_safe_ruamel_yaml(src: str) -> bool:
    return bool(re.search(r"YAML\s*\([^)]*typ\s*=\s*['\"]safe['\"]", src))


def _scan_one_python_file(path: str, src: str) -> list[dict[str, Any]]:
    try:
        tree = ast.parse(src, filename=path)
    except SyntaxError:
        return []

    lines = src.splitlines()
    findings: list[dict[str, Any]] = []
    has_data_filter_guard = "data_filter" in src
    has_safe_ruamel = _file_has_safe_ruamel_yaml(src)

    def line_text(lineno: int) -> str:
        return lines[lineno - 1].strip() if 1 <= lineno <= len(lines) else ""

    def add(scar_type: str, severity: str, lineno: int, detail: str, recipe_id: str) -> None:
        findings.append(
            {
                "scar_type": scar_type,
                "severity": severity,
                "file": path,
                "line": lineno,
                "detail": detail,
                "recipe_id": recipe_id,
                "snippet": line_text(lineno)[:140],
            }
        )

    # Track except handler spans so we can flag bare `raise` outside `except`
    except_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            for sub in ast.walk(node):
                ln = getattr(sub, "lineno", None)
                if ln is not None:
                    except_lines.add(ln)

    for node in ast.walk(tree):
        # 1. `if x == "a" or "b":` — always-truthy non-empty string literal in boolean condition
        if isinstance(node, ast.If):
            if isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.Or):
                for val in node.test.values[1:]:
                    if isinstance(val, ast.Constant) and isinstance(val.value, str) and len(val.value) > 0:
                        add(
                            "if_or_nonempty_str_always_true",
                            "high",
                            node.lineno,
                            f"Always-truthy string literal {val.value!r} in `or` condition makes subsequent branches unreachable",
                            "isolated_hook_and_boundary_tests",
                        )
                        break

        # 2. `assert (cond, "msg")` — always-truthy 2-tuple assertion
        if isinstance(node, ast.Assert):
            if isinstance(node.test, ast.Tuple) and len(node.test.elts) >= 2 and node.msg is None:
                add(
                    "assert_nonempty_tuple_always_true",
                    "high",
                    node.lineno,
                    "Non-empty tuple assertion `assert (cond, msg)` is always truthy and never fails",
                    "isolated_hook_and_boundary_tests",
                )

        # 3. `x in ("foo")` / `x not in ("a, b")` — missing comma turns 1-tuple into substring match
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.In, ast.NotIn)):
            comp = node.comparators[0]
            if isinstance(comp, ast.Constant) and isinstance(comp.value, str) and len(comp.value) >= 2:
                lt = line_text(node.lineno)
                if re.search(r"\b(?:not\s+)?in\s*\(\s*['\"][^'\"]+['\"]\s*\)", lt):
                    add(
                        "in_parenthesized_str_not_tuple",
                        "high",
                        node.lineno,
                        f"Membership check against parenthesized string ({comp.value!r}) performs substring match; add trailing comma for a tuple or use `==`",
                        "allowlist_and_constant_time",
                    )

        # 4. Duplicate `if`/`elif` condition with DIFFERENT branch bodies (copy-paste dead branch)
        if isinstance(node, ast.If):
            seen_conds: dict[str, tuple[int, str]] = {}
            cur: ast.If | None = node
            while isinstance(cur, ast.If):
                cond_dump = ast.dump(cur.test)
                body_dump = ast.dump(ast.Module(body=cur.body, type_ignores=[]))
                if cond_dump in seen_conds:
                    first_ln, first_body = seen_conds[cond_dump]
                    if body_dump != first_body:
                        add(
                            "duplicate_if_elif_condition",
                            "high",
                            cur.lineno,
                            f"Duplicate `elif` condition matching L{first_ln} with distinct branch body (unreachable code)",
                            "isolated_hook_and_boundary_tests",
                        )
                else:
                    seen_conds[cond_dump] = (cur.lineno, body_dump)
                if len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
                    cur = cur.orelse[0]
                else:
                    break

        # 5. Double `os.close(fd)` in try/except (masks real exception with EBADF + FD-reuse race CWE-675)
        if isinstance(node, ast.Try):
            inner_closed: set[str] = set()
            for idx, st in enumerate(node.body):
                # Skip `os.close(fd)` immediately followed by `return`/`break` (cannot reach subsequent statements)
                next_exits = idx + 1 < len(node.body) and isinstance(node.body[idx + 1], (ast.Return, ast.Break))
                if next_exits:
                    continue
                if (
                    isinstance(st, ast.Expr)
                    and isinstance(st.value, ast.Call)
                    and isinstance(st.value.func, ast.Attribute)
                    and isinstance(st.value.func.value, ast.Name)
                    and st.value.func.value.id == "os"
                    and st.value.func.attr == "close"
                    and len(st.value.args) == 1
                    and isinstance(st.value.args[0], ast.Name)
                ):
                    # Only flag if there is another statement after os.close(fd) in the try body that can fail
                    if idx + 1 < len(node.body):
                        inner_closed.add(st.value.args[0].id)
            if inner_closed:
                for h in node.handlers:
                    for sub in ast.walk(h):
                        if (
                            isinstance(sub, ast.Call)
                            and isinstance(sub.func, ast.Attribute)
                            and isinstance(sub.func.value, ast.Name)
                            and sub.func.value.id == "os"
                            and sub.func.attr == "close"
                            and len(sub.args) == 1
                            and isinstance(sub.args[0], ast.Name)
                            and sub.args[0].id in inner_closed
                        ):
                            add(
                                "double_os_close_in_except",
                                "high",
                                sub.lineno,
                                f"`os.close({sub.args[0].id})` called both mid-try and in `except` handler (EBADF / CWE-675 FD-reuse risk)",
                                "atomic_persistence_and_fds",
                            )

        # 6. Mutating dict via `del d[k]` or `d.pop(k)` while iterating directly over `d`
        if isinstance(node, ast.For):
            iter_name: str | None = None
            if isinstance(node.iter, ast.Name):
                iter_name = node.iter.id
            elif (
                isinstance(node.iter, ast.Call)
                and isinstance(node.iter.func, ast.Attribute)
                and node.iter.func.attr in ("keys", "items", "values")
                and isinstance(node.iter.func.value, ast.Name)
            ):
                iter_name = node.iter.func.value.id
            if iter_name is not None:
                mut_ln = _block_mutates_iter_without_exit(node.body, iter_name)
                if mut_ln is not None:
                    add(
                        "mutate_dict_during_iteration",
                        "critical",
                        mut_ln,
                        f"Mutates `{iter_name}` while iterating directly over it (L{node.lineno}); raises RuntimeError on dict/OrderedDict",
                        "isolated_hook_and_boundary_tests",
                    )

        # 7. Bare `raise` outside an `except` handler (unconditional RuntimeError)
        if isinstance(node, ast.Raise) and node.exc is None and node.lineno not in except_lines:
            add(
                "bare_raise_outside_except",
                "high",
                node.lineno,
                "Bare `raise` outside an `except` block raises RuntimeError: No active exception to reraise",
                "isolated_hook_and_boundary_tests",
            )

        # 8. Call-based checks
        if isinstance(node, ast.Call):
            fn = node.func
            # 8a. `re.sub(pat, repl, s, re.IGNORECASE)` -> flags passed as `count=`
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("re", "regex")
                and fn.attr in ("sub", "subn")
                and len(node.args) == 4
                and _is_re_flag_expr(node.args[3])
            ):
                add(
                    "re_sub_flags_as_count_bug",
                    "high",
                    node.lineno,
                    f"`{fn.value.id}.{fn.attr}` passes regex flag as positional 4th arg (`count`), not `flags=`",
                    "isolated_hook_and_boundary_tests",
                )

            # 8b. `re.split(pat, s, re.IGNORECASE)` -> flags passed as `maxsplit=`
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("re", "regex")
                and fn.attr == "split"
                and len(node.args) == 3
                and _is_re_flag_expr(node.args[2])
            ):
                add(
                    "re_split_flags_as_maxsplit_bug",
                    "high",
                    node.lineno,
                    f"`{fn.value.id}.split` passes regex flag as positional 3rd arg (`maxsplit`), not `flags=`",
                    "isolated_hook_and_boundary_tests",
                )

            # 8c. Non-raw regex `\b` -> ASCII backspace `\x08`
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id in ("re", "regex")
                and fn.attr in _RE_FUNCS
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and "\x08" in node.args[0].value
            ):
                lt = line_text(node.lineno)
                if "\\u0008" not in lt and "\\x08" not in lt:
                    add(
                        "nonraw_regex_backspace_escape",
                        "high",
                        node.lineno,
                        "Non-raw string literal in regex contains `\\b` parsed as ASCII backspace `\\x08` instead of word boundary `r'\\b'`",
                        "isolated_hook_and_boundary_tests",
                    )

            # 8d. `.lstrip("models/")` / `.rstrip(".json")` character-set misuse for prefix/suffix
            if (
                isinstance(fn, ast.Attribute)
                and fn.attr in ("lstrip", "rstrip")
                and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                arg_s = node.args[0].value
                if (
                    len(arg_s) >= 4
                    and sum(c.isalpha() for c in arg_s) >= 3
                    and any(h in arg_s.lower() for h in _PATH_PREFIX_HINTS)
                    and len(set(arg_s)) >= 4
                ):
                    repl = "removeprefix" if fn.attr == "lstrip" else "removesuffix"
                    add(
                        f"str_{fn.attr}_charset_bug",
                        "high",
                        node.lineno,
                        f"`.{fn.attr}({arg_s!r})` strips any character in the set rather than the literal prefix/suffix; use `.{repl}({arg_s!r})`",
                        "safe_archive_and_paths",
                    )

            # 8e. `tar.extractall(dest)` without `filter=` or `data_filter` guard
            if (
                isinstance(fn, ast.Attribute)
                and fn.attr == "extractall"
                and isinstance(fn.value, ast.Name)
                and any(k in fn.value.id.lower() for k in ("tar", "tf", "archive"))
                and not any(kw.arg == "filter" for kw in node.keywords)
                and not has_data_filter_guard
            ):
                if "zip" not in src[max(0, src.find(line_text(node.lineno)) - 200) : src.find(line_text(node.lineno)) + 50].lower():
                    add(
                        "tarfile_extractall_no_filter",
                        "high",
                        node.lineno,
                        "Unfiltered `tarfile.extractall()` without `filter='data'` or explicit member/symlink validation (CWE-22 TarSlip)",
                        "safe_archive_and_paths",
                    )

            # 8f. `yaml.load(text)` without SafeLoader (ignoring `ruamel.yaml.YAML(typ='safe')`)
            if (
                isinstance(fn, ast.Attribute)
                and isinstance(fn.value, ast.Name)
                and fn.value.id == "yaml"
                and fn.attr == "load"
                and not has_safe_ruamel
            ):
                has_safe_loader = False
                for kw in node.keywords:
                    if kw.arg == "Loader" and ("Safe" in ast.dump(kw.value) or "Base" in ast.dump(kw.value)):
                        has_safe_loader = True
                if len(node.args) >= 2 and ("Safe" in ast.dump(node.args[1]) or "Base" in ast.dump(node.args[1])):
                    has_safe_loader = True
                if not has_safe_loader:
                    add(
                        "unsafe_yaml_load",
                        "critical",
                        node.lineno,
                        "`yaml.load()` called without SafeLoader/BaseLoader (arbitrary object deserialization CWE-502)",
                        "safe_eval_and_parsers",
                    )

    # Deduplicate by (scar_type, file, line)
    seen: set[tuple[str, str, int]] = set()
    uniq: list[dict[str, Any]] = []
    for item in findings:
        key = (item["scar_type"], item["file"], item["line"])
        if key not in seen:
            seen.add(key)
            uniq.append(item)
    return uniq


def scan_python_defects(
    sources_by_path: Mapping[str, str],
    *,
    max_findings: int = 40,
) -> list[dict[str, Any]]:
    """Stage-1 deterministic Python AST defect & security-boundary scar scanner."""
    out: list[dict[str, Any]] = []
    for path, src in sorted(sources_by_path.items()):
        if not path.endswith(".py") or _is_test_band(path):
            continue
        out.extend(_scan_one_python_file(path, src))
        if len(out) >= max_findings:
            break
    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    out.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
    return out[:max_findings]


# ------------------------------------------------------------------ Security Spectrum Posture

def assess_security_posture(
    sources_by_path: Mapping[str, str],
    *,
    top_hotspots: int = 5,
) -> dict[str, Any]:
    """Compute Prism's zero-LLM Security Spectrum Posture (12-Pole + 12-Band SE EQ + hotspots).

    Calibrated empirically against 12 flagship OSS security packages (mean R=0.43, BND=14.2%,
    high-risk files=3.0%, UNIT=41.1%) vs general OSS controls (mean R=0.76, BND=11.8%,
    high-risk files=19.7%, UNIT=14.2%).
    """
    from prism.mcp_server import _POLES_12, _compute_text_spectrum

    per_band_toks: dict[str, int] = {k: 0 for k in SE_BIN_KEYS}
    pole_totals: Counter[str] = Counter()
    total_sem_toks = 0
    weighted_h = 0.0
    weighted_risk = 0.0
    high_risk_files = 0
    elevated_risk_files = 0
    prod_files = 0
    hotspots: list[dict[str, Any]] = []

    for path, src in sorted(sources_by_path.items()):
        if not src:
            continue
        band = infer_se_band(path)
        per_band_toks[band] = per_band_toks.get(band, 0) + max(1, len(src) // 4)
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
        if sp["risk_tier"] == "high":
            high_risk_files += 1
        elif sp["risk_tier"] == "elevated":
            elevated_risk_files += 1
        if st >= 40:
            hotspots.append(
                {
                    "file": path,
                    "band": band,
                    "risk_score": sp["risk_score"],
                    "pressure_to_bnd_r": sp["rework_risk_r"],
                    "bnd_pct": sp["bnd_pct"],
                    "pressure_pct": sp["pressure_pct"],
                    "semantic_tokens": st,
                }
            )

    total_band_toks = max(1, sum(per_band_toks.values()))
    se_band_pcts = {k: round(100.0 * per_band_toks.get(k, 0) / total_band_toks, 1) for k in SE_BIN_KEYS}
    unit_band_pct = round(se_band_pcts.get("UNIT", 0.0) + se_band_pcts.get("INTEGRATION", 0.0), 1)

    denom = max(1, total_sem_toks)
    poles_pct = {p: round(100.0 * pole_totals.get(p, 0.0) / denom, 2) for p in _POLES_12}
    bnd_pct = poles_pct.get("BND", 0.0)
    pressure_pct = round(poles_pct.get("SEP", 0.0) + poles_pct.get("ORD", 0.0) + poles_pct.get("END", 0.0), 2)
    tru_pct = poles_pct.get("TRU", 0.0)
    err_pct = poles_pct.get("ERR", 0.0)
    ord_pct = poles_pct.get("ORD", 0.0)
    r_ratio = round(pressure_pct / (bnd_pct + 1.0), 3) if total_sem_toks else 0.0
    high_risk_pct = round(100.0 * high_risk_files / max(1, prod_files), 1)

    # Empirical 0-100 posture score calibrated to the 12 security packages vs general OSS
    score = 100.0
    if r_ratio > 0.50:
        score -= min(35.0, (r_ratio - 0.50) * 50.0)
    if bnd_pct < 13.0 and total_sem_toks > 0:
        score -= min(20.0, (13.0 - bnd_pct) * 3.0)
    if high_risk_pct > 5.0:
        score -= min(25.0, (high_risk_pct - 5.0) * 0.9)
    if unit_band_pct < 30.0 and len(sources_by_path) >= 2:
        score -= min(20.0, (30.0 - unit_band_pct) * 0.65)
    score_int = max(0, min(100, round(score)))
    if score_int >= 85:
        grade = "A"
    elif score_int >= 72:
        grade = "B"
    elif score_int >= 58:
        grade = "C"
    elif score_int >= 42:
        grade = "D"
    else:
        grade = "F"

    hotspots.sort(key=lambda h: (-h["risk_score"], -h["pressure_to_bnd_r"], h["file"]))
    return {
        "posture_score": score_int,
        "posture_grade": grade,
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
        "se_band_pcts": se_band_pcts,
        "poles_12_pct": poles_pct,
        "hotspots": hotspots[:top_hotspots],
    }
