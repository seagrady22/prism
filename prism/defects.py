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

from prism.bands import SE_BIN_KEYS, SE_MAJOR_MINOR_PAIRS, SE_TWELVE_BINS
from prism.skeleton import infer_se_band
from prism.skeleton_types import split_source_lines, strip_py_comments as _strip_py_comments

__all__ = [
    "DEFENSIVE_RECIPES",
    "SCANNED_SUFFIXES",
    "scan_python_defects",
    "scan_boundary_defects",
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
    "finite_numeric_and_sentinel_boundaries": {
        "title": "Out-of-Band Unknowns, Explicit Finiteness & Exact Bounds",
        "reference_repos": "Prism .ac 0.20 boundary synthesis",
        "rule": "Never encode absent/exhausted states with in-band sentinels (NaN, UINT_MAX, or missing-key False fallthroughs); validate math.isfinite() before float expiry/rate-limit comparisons, reject ordered comparisons on booleans, and prove numeric clamp/range bounds satisfiable.",
    },
    "atomic_state_and_guard_ordering": {
        "title": "Guard-Before-Transform & Synchronized Companion Indexes",
        "reference_repos": "Prism chiral commutator & state-invariant audits",
        "rule": "Enforce authorization/sandbox attribute checks before wrapper or dispatch short-circuits, wrap parsers/hashers inside the same exception boundary as callers, and keep companion dict/order structures updated atomically.",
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


_ORIG_AST_PARSE = ast.parse
_ORIG_AST_ITER_CHILD_NODES = ast.iter_child_nodes
_ORIG_FLOW_RUN_PRESCAN = _PythonFlowState.run_prescan


def _native_defects_bypassed() -> bool:
    return (
        ast.parse is not _ORIG_AST_PARSE
        or ast.iter_child_nodes is not _ORIG_AST_ITER_CHILD_NODES
        or _PythonFlowState.run_prescan is not _ORIG_FLOW_RUN_PRESCAN
    )


def _scan_one_python_file(
    path: str,
    src: str,
    *,
    guard_ledger: Any = None,
    _ast_cache: dict[str, ast.Module | None] | None = None,
) -> list[dict[str, Any]] | None:
    """The findings, or None for a file that this Python cannot read: new syntax, a mistake, or nested too deeply."""
    if _ast_cache is not None and path in _ast_cache:
        tree = _ast_cache[path]
        if tree is None:
            return None
    else:
        try:
            tree = ast.parse(src, filename=path)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            if _ast_cache is not None:
                _ast_cache[path] = None
            return None
        if _ast_cache is not None:
            _ast_cache[path] = tree
    try:
        flow = _PythonFlowState(path, src, tree, guard_ledger=guard_ledger)
        flow.run_prescan()
        return emit_ast_defects(flow)
    except (RecursionError, MemoryError):  # these checks call themselves for each level, and `"a" + "b" + ...` has a level per part
        return None


#: The files `scan_python_defects` reads. `prism xray` names the others it was given.
SCANNED_SUFFIXES: tuple[str, ...] = (".py", ".pyw")


def _decode_cstr_slice(buf_ptr: Any, off: int, length: int) -> str:
    if not buf_ptr or length <= 0:
        return ""
    import ctypes
    return ctypes.string_at(buf_ptr + off, length).decode("utf-8")


def _guard_disq_parse_flags(guard_ledger: Any) -> int:
    if guard_ledger is None:
        return 0
    from prism._native_loader import (
        PARSE_FLAG_DISQ_DATA_FILTER,
        PARSE_FLAG_DISQ_HAND_TAR,
        PARSE_FLAG_DISQ_NOQA_S506,
        PARSE_FLAG_DISQ_RUAMEL_SAFE,
    )
    flags = 0
    if not guard_ledger.is_trusted("data_filter_guard"):
        flags |= PARSE_FLAG_DISQ_DATA_FILTER
    if not guard_ledger.is_trusted("hand_tar_guard"):
        flags |= PARSE_FLAG_DISQ_HAND_TAR
    if not guard_ledger.is_trusted("ruamel_safe_yaml_guard"):
        flags |= PARSE_FLAG_DISQ_RUAMEL_SAFE
    if not guard_ledger.is_trusted("noqa_s506_guard"):
        flags |= PARSE_FLAG_DISQ_NOQA_S506
    return flags


def _scan_defects_stage4_native(
    eligible: list[tuple[str, str]],
    *,
    max_findings: int,
    guard_ledger: Any,
    _fused_ctx: tuple[Any, list[str], dict[str, int]] | None = None,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]] | None:
    import ctypes
    from prism._native_loader import (
        PARSE_FLAG_DEFECTS,
        PRISM_OK,
        PrismDefectBatchOut,
        get_stage4_lib,
        host_py_parse_flags,
        pack_raw_py_files,
    )

    lib = get_stage4_lib()
    if lib is None or not eligible:
        return None
    disq_flags = _guard_disq_parse_flags(guard_ledger)
    # Fast fused path: reuse already-parsed PyAstArena batch when ALL eligible files are present.
    if _fused_ctx is not None and hasattr(lib, "prism_batch_scan_defects"):
        py_batch, py_paths, py_idx_map = _fused_ctx
        if all(p in py_idx_map for p, _ in eligible):
            m = len(py_paths)
            status_arr = (ctypes.c_uint8 * m)()
            out = PrismDefectBatchOut(struct_size=ctypes.sizeof(PrismDefectBatchOut))
            elig_set = {p for p, _ in eligible}
            st = lib.prism_batch_scan_defects(py_batch, disq_flags, 0, ctypes.byref(out), status_arr)
            if st == PRISM_OK:
                findings: list[dict[str, Any]] = []
                untaped: list[tuple[str, str]] = []
                try:
                    sbuf = out.str_buf
                    slen = int(out.str_len)
                    raw = ctypes.string_at(sbuf, slen) if (sbuf and slen > 0) else b""
                    for i in range(out.count):
                        it = out.items[i]
                        if status_arr[it.file_index] != 0:
                            continue
                        orig_path = py_paths[it.file_index]
                        if orig_path not in elig_set:
                            continue
                        findings.append({
                            "scar_type": raw[it.scar_type_off : it.scar_type_off + it.scar_type_len].decode("utf-8"),
                            "severity": raw[it.severity_off : it.severity_off + it.severity_len].decode("utf-8"),
                            "file": orig_path,
                            "line": int(it.line),
                            "detail": raw[it.detail_off : it.detail_off + it.detail_len].decode("utf-8"),
                            "recipe_id": raw[it.recipe_off : it.recipe_off + it.recipe_len].decode("utf-8"),
                            "snippet": raw[it.snippet_off : it.snippet_off + it.snippet_len].decode("utf-8"),
                        })
                finally:
                    lib.prism_free_defect_batch(ctypes.byref(out))
                for orig_path, orig_src in eligible:
                    if status_arr[py_idx_map[orig_path]] != 0:
                        untaped.append((orig_path, orig_src))
                if not untaped:
                    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
                    findings.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
                    return findings[:max_findings], []
                return findings, untaped
            lib.prism_free_defect_batch(ctypes.byref(out))

    base_flags = PARSE_FLAG_DEFECTS | host_py_parse_flags() | disq_flags
    files_arr, keep, enc_ok_idx, enc_fail_idx = pack_raw_py_files(eligible, base_flags)
    untaped = [eligible[i] for i in enc_fail_idx]
    m = len(enc_ok_idx)
    if m == 0:
        return [], untaped
    status_arr = (ctypes.c_uint8 * m)()
    out = PrismDefectBatchOut(struct_size=ctypes.sizeof(PrismDefectBatchOut))
    c_cap = 0 if untaped else max(0, max_findings)
    st = lib.prism_scan_python_defects_raw_batch(files_arr, m, c_cap, ctypes.byref(out), status_arr)
    if st != PRISM_OK:
        lib.prism_free_defect_batch(ctypes.byref(out))
        return None
    findings = []
    try:
        sbuf = out.str_buf
        slen = int(out.str_len)
        raw = ctypes.string_at(sbuf, slen) if (sbuf and slen > 0) else b""
        for i in range(out.count):
            it = out.items[i]
            orig_path = eligible[enc_ok_idx[it.file_index]][0]
            findings.append({
                "scar_type": raw[it.scar_type_off : it.scar_type_off + it.scar_type_len].decode("utf-8"),
                "severity": raw[it.severity_off : it.severity_off + it.severity_len].decode("utf-8"),
                "file": orig_path,
                "line": int(it.line),
                "detail": raw[it.detail_off : it.detail_off + it.detail_len].decode("utf-8"),
                "recipe_id": raw[it.recipe_off : it.recipe_off + it.recipe_len].decode("utf-8"),
                "snippet": raw[it.snippet_off : it.snippet_off + it.snippet_len].decode("utf-8"),
            })
    finally:
        lib.prism_free_defect_batch(ctypes.byref(out))
    _ = keep
    untaped_idx = set(enc_fail_idx)
    for k in range(m):
        if status_arr[k] != 0:
            untaped_idx.add(enc_ok_idx[k])
    untaped = [eligible[i] for i in sorted(untaped_idx)]
    return findings, untaped


def _scan_defects_native(
    eligible: list[tuple[str, str]],
    *,
    max_findings: int,
    guard_ledger: Any,
    _ast_cache: dict[str, ast.Module | None] | None,
) -> tuple[list[dict[str, Any]], list[tuple[str, str]]] | None:
    import ctypes
    from prism._ast_tape import build_ast_tape
    from prism._native_loader import (
        PRISM_OK,
        PrismAstTape,
        PrismDefectBatchOut,
        get_stage3_lib,
        stage3_tape_enabled,
    )

    if not stage3_tape_enabled():
        return None
    lib = get_stage3_lib()
    if lib is None or not eligible:
        return None
    bundles = []
    taped_paths: list[str] = []
    untaped: list[tuple[str, str]] = []
    for path, src in eligible:
        if _ast_cache is not None and path in _ast_cache:
            tree = _ast_cache[path]
            if tree is None:
                untaped.append((path, src))
                continue
        else:
            try:
                tree = ast.parse(src, filename=path)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                if _ast_cache is not None:
                    _ast_cache[path] = None
                untaped.append((path, src))
                continue
            if _ast_cache is not None:
                _ast_cache[path] = tree
        try:
            b = build_ast_tape(path, src, tree, include_defects=True, guard_ledger=guard_ledger)
        except (RecursionError, MemoryError):
            b = None
        if b is None:
            untaped.append((path, src))
        else:
            bundles.append(b)
            taped_paths.append(path)
    if not bundles:
        return [], untaped
    tape_arr = (PrismAstTape * len(bundles))()
    for i, b in enumerate(bundles):
        tape_arr[i] = b.tape
    out = PrismDefectBatchOut(struct_size=ctypes.sizeof(PrismDefectBatchOut))
    # If untaped fallback files exist, defer max_findings cap until after merge.
    c_cap = 0 if untaped else max(0, max_findings)
    st = lib.prism_scan_python_defects_tape_batch(tape_arr, len(bundles), c_cap, ctypes.byref(out))
    if st != PRISM_OK:
        lib.prism_free_defect_batch(ctypes.byref(out))
        return None
    findings: list[dict[str, Any]] = []
    try:
        sb = out.str_buf
        for i in range(out.count):
            it = out.items[i]
            findings.append({
                "scar_type": _decode_cstr_slice(sb, it.scar_type_off, it.scar_type_len),
                "severity": _decode_cstr_slice(sb, it.severity_off, it.severity_len),
                "file": taped_paths[it.file_index],
                "line": int(it.line),
                "detail": _decode_cstr_slice(sb, it.detail_off, it.detail_len),
                "recipe_id": _decode_cstr_slice(sb, it.recipe_off, it.recipe_len),
                "snippet": _decode_cstr_slice(sb, it.snippet_off, it.snippet_len),
            })
    finally:
        lib.prism_free_defect_batch(ctypes.byref(out))
    return findings, untaped


def scan_python_defects(
    sources_by_path: Mapping[str, str],
    *,
    max_findings: int = 40,
    guard_ledger: Any = None,
    not_read: list[str] | None = None,
    _ast_cache: dict[str, ast.Module | None] | None = None,
    _fused_ctx: tuple[Any, list[str], dict[str, int]] | None = None,
) -> list[dict[str, Any]]:
    """Stage-1 deterministic Python AST defect & security-boundary scar scanner.

    The paths of files that this Python cannot read are added to `not_read`.

    When `guard_ledger` (`prism.guard_tallies.GuardLedger`) is provided, any suppression
    rule marked disqualified (`contradicted > confirmed`) is refused so it cannot silence
    findings (ADR-0017 fail-toward-visible-error invariant).
    """
    eligible = [
        (path, src)
        for path, src in sorted(sources_by_path.items())
        if path.lower().endswith(SCANNED_SUFFIXES) and not _is_test_band(path)
    ]
    if not eligible:
        return []
    if max_findings <= 0 and not_read is None:
        return []
    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    native_res = None
    if not _native_defects_bypassed():
        native_res = _scan_defects_stage4_native(
            eligible,
            max_findings=max_findings,
            guard_ledger=guard_ledger,
            _fused_ctx=_fused_ctx,
        )
        if native_res is None:
            native_res = _scan_defects_native(
                eligible,
                max_findings=max_findings,
                guard_ledger=guard_ledger,
                _ast_cache=_ast_cache,
            )
    if native_res is not None:
        out, untaped = native_res
        if not untaped:
            return out[:max_findings]
        for path, src in untaped:
            found = _scan_one_python_file(path, src, guard_ledger=guard_ledger, _ast_cache=_ast_cache)
            if found is None:
                if not_read is not None:
                    not_read.append(path)
            else:
                out.extend(found)
        out.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
        return out[:max_findings]
    out = []
    for path, src in eligible:
        found = _scan_one_python_file(path, src, guard_ledger=guard_ledger, _ast_cache=_ast_cache)
        if found is None:
            if not_read is not None:
                not_read.append(path)
        else:
            out.extend(found)
    out.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
    return out[:max_findings]


def _extract_numeric_lit(expr: ast.expr) -> float | None:
    """Return an exact finite numeric literal value (excluding bool!) or None."""
    if isinstance(expr, ast.Constant) and type(expr.value) in (int, float):
        v = float(expr.value)
        return v if v == v and abs(v) != float("inf") else None
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, (ast.USub, ast.UAdd)):
        inner = _extract_numeric_lit(expr.operand)
        if inner is not None:
            return -inner if isinstance(expr.op, ast.USub) else inner
    return None


def _is_nan_expr(expr: ast.expr) -> bool:
    """Detect explicit NaN literal constructors (`float('nan')`, `math.nan`, `np.nan`)."""
    if isinstance(expr, ast.Attribute) and expr.attr == "nan" and isinstance(expr.value, ast.Name):
        return expr.value.id in ("math", "cmath", "np", "numpy")
    if (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Name)
        and expr.func.id == "float"
        and len(expr.args) == 1
        and not expr.keywords
        and isinstance(expr.args[0], ast.Constant)
        and isinstance(expr.args[0].value, str)
    ):
        return expr.args[0].value.strip().lower() in ("nan", "+nan", "-nan")
    return False


def _is_bool_lit(expr: ast.expr) -> bool:
    return isinstance(expr, ast.Constant) and type(expr.value) is bool


def _single_var_bound(node: ast.Compare) -> tuple[str, str, float] | None:
    """Extract `(var_dump, op_dir, bound)` for a simple 2-operand numeric comparison on one variable."""
    if len(node.ops) != 1 or len(node.comparators) != 1:
        return None
    lhs, op, rhs = node.left, node.ops[0], node.comparators[0]
    if not isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
        return None
    r_num = _extract_numeric_lit(rhs)
    if r_num is not None and isinstance(lhs, (ast.Name, ast.Attribute)):
        tag = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}[type(op)]
        return ast.dump(lhs), tag, r_num
    l_num = _extract_numeric_lit(lhs)
    if l_num is not None and isinstance(rhs, (ast.Name, ast.Attribute)):
        tag = {ast.Lt: ">", ast.LtE: ">=", ast.Gt: "<", ast.GtE: "<="}[type(op)]
        return ast.dump(rhs), tag, l_num
    return None


def scan_boundary_defects(
    sources_by_path: Mapping[str, str],
    *,
    max_findings: int = 40,
    _ast_cache: dict[str, ast.Module | None] | None = None,
) -> list[dict[str, Any]]:
    """Deterministic zero-false-positive AST scanner for numeric & sentinel boundary bugs."""
    eligible = [
        (path, src)
        for path, src in sorted(sources_by_path.items())
        if path.lower().endswith(SCANNED_SUFFIXES) and not _is_test_band(path)
    ]
    if not eligible or max_findings <= 0:
        return []
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int]] = set()

    def _emit(scar_type: str, severity: str, path: str, lines: list[str], lineno: int, detail: str) -> None:
        key = (scar_type, path, lineno)
        if key in seen:
            return
        seen.add(key)
        snippet = lines[lineno - 1].strip()[:140] if 1 <= lineno <= len(lines) else ""
        findings.append({
            "scar_type": scar_type,
            "severity": severity,
            "file": path,
            "line": lineno,
            "detail": detail,
            "recipe_id": "finite_numeric_and_sentinel_boundaries",
            "snippet": snippet,
        })

    for path, src in eligible:
        if _ast_cache is not None and path in _ast_cache:
            tree = _ast_cache[path]
            if tree is None:
                continue
        else:
            try:
                tree = ast.parse(src, filename=path)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                if _ast_cache is not None:
                    _ast_cache[path] = None
                continue
            if _ast_cache is not None:
                _ast_cache[path] = tree
        lines = split_source_lines(src)

        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                operands = [node.left, *node.comparators]
                if any(isinstance(op, (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for op in node.ops):
                    if any(_is_nan_expr(e) for e in operands):
                        _emit(
                            "nan_equality_or_order_comparison",
                            "high",
                            path,
                            lines,
                            node.lineno,
                            "Comparison against NaN literal (`float('nan')` / `math.nan`) never matches; use `math.isnan()`",
                        )
                for a, op, b in zip(operands, node.ops, operands[1:]):
                    if isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) and (_is_bool_lit(a) or _is_bool_lit(b)):
                        _emit(
                            "bool_ordered_comparison",
                            "high",
                            path,
                            lines,
                            node.lineno,
                            "Ordered comparison (`<, <=, >, >=`) against boolean literal relies on `bool` inheriting `int`",
                        )
                        break
                if len(node.ops) == 2:
                    op1, op2 = node.ops
                    v_left = _extract_numeric_lit(operands[0])
                    v_right = _extract_numeric_lit(operands[2])
                    if v_left is not None and v_right is not None:
                        if isinstance(op1, (ast.Lt, ast.LtE)) and isinstance(op2, (ast.Lt, ast.LtE)):
                            strict = isinstance(op1, ast.Lt) or isinstance(op2, ast.Lt)
                            if (v_left >= v_right) if strict else (v_left > v_right):
                                _emit(
                                    "inverted_numeric_clamp_or_range",
                                    "high",
                                    path,
                                    lines,
                                    node.lineno,
                                    f"Chained range comparison has contradictory literal bounds ({v_left:g} vs {v_right:g}) and is always False",
                                )
                        elif isinstance(op1, (ast.Gt, ast.GtE)) and isinstance(op2, (ast.Gt, ast.GtE)):
                            strict = isinstance(op1, ast.Gt) or isinstance(op2, ast.Gt)
                            if (v_left <= v_right) if strict else (v_left < v_right):
                                _emit(
                                    "inverted_numeric_clamp_or_range",
                                    "high",
                                    path,
                                    lines,
                                    node.lineno,
                                    f"Chained range comparison has contradictory literal bounds ({v_left:g} vs {v_right:g}) and is always False",
                                )

            elif isinstance(node, ast.BoolOp) and len(node.values) >= 2:
                bounds_by_var: dict[str, list[tuple[str, float]]] = {}
                for part in node.values:
                    if isinstance(part, ast.Compare):
                        b = _single_var_bound(part)
                        if b is not None:
                            bounds_by_var.setdefault(b[0], []).append((b[1], b[2]))
                for var_bounds in bounds_by_var.values():
                    if len(var_bounds) < 2:
                        continue
                    lows = [(op, v) for op, v in var_bounds if op in (">", ">=")]
                    highs = [(op, v) for op, v in var_bounds if op in ("<", "<=")]
                    if not lows or not highs:
                        continue
                    if isinstance(node.op, ast.And):
                        for lop, lv in lows:
                            for hop, hv in highs:
                                strict = lop == ">" or hop == "<"
                                if (lv >= hv) if strict else (lv > hv):
                                    _emit(
                                        "inverted_numeric_clamp_or_range",
                                        "high",
                                        path,
                                        lines,
                                        node.lineno,
                                        f"Conjunctive bounds (`{lop} {lv:g}` and `{hop} {hv:g}`) are unsatisfiable (always False)",
                                    )
                                    break
                            else:
                                continue
                            break
                    elif isinstance(node.op, ast.Or):
                        for lop, lv in lows:
                            for hop, hv in highs:
                                strict_both = lop == ">" and hop == "<"
                                if (lv < hv) if strict_both else (lv <= hv):
                                    _emit(
                                        "inverted_numeric_clamp_or_range",
                                        "high",
                                        path,
                                        lines,
                                        node.lineno,
                                        f"Disjunctive bounds (`{hop} {hv:g}` or `{lop} {lv:g}`) cover all real numbers (always True)",
                                    )
                                    break
                            else:
                                continue
                            break

            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("min", "max")
                and len(node.args) == 2
                and not node.keywords
            ):
                outer_op = node.func.id
                inner_want = "max" if outer_op == "min" else "min"
                outer_lit = None
                inner_call = None
                for idx_a, arg in enumerate(node.args):
                    other = node.args[1 - idx_a]
                    lit = _extract_numeric_lit(arg)
                    if (
                        lit is not None
                        and isinstance(other, ast.Call)
                        and isinstance(other.func, ast.Name)
                        and other.func.id == inner_want
                        and len(other.args) == 2
                        and not other.keywords
                    ):
                        outer_lit = lit
                        inner_call = other
                        break
                if outer_lit is not None and inner_call is not None:
                    inner_lits = [v for v in (_extract_numeric_lit(a) for a in inner_call.args) if v is not None]
                    if len(inner_lits) == 1:
                        inner_lit = inner_lits[0]
                        lo, hi = (inner_lit, outer_lit) if outer_op == "min" else (outer_lit, inner_lit)
                        if lo > hi:
                            _emit(
                                "inverted_numeric_clamp_or_range",
                                "high",
                                path,
                                lines,
                                node.lineno,
                                f"Inverted numeric clamp `{outer_op}(..., {inner_want}(...))` has lower bound {lo:g} > upper bound {hi:g} and collapses to constant {outer_lit:g}",
                            )

    sev_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda r: (sev_order.get(r["severity"], 9), r["file"], r["line"]))
    return findings[:max_findings]


# ------------------------------------------------------------------ White-Light Security Refraction

_TRUST_BOUNDARY_CODE_RX = re.compile(
    r"\b(?:"
    r"tarfile|zipfile|extractall|subprocess|os\.system|os\.popen|shutil\.unpack_archive"
    r"|yaml\.load|yaml\.safe_load|pickle\.loads?|marshal\.loads|shelve|eval\(|exec\("
    r"|requests\.|urllib\.|httpx|aiohttp|socket\.|ssl\.|tls|sqlite3|psycopg|sqlalchemy|cursor\.execute"
    r"|jwt|hmac\.|hashlib|secrets\.|cryptography|fernet|oauth|csrf|cors|seccomp|sandbox"
    r"|os\.open|tempfile\.mkstemp|os\.replace|os\.rename|chmod"
    r")\b",
)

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


def _assess_posture_native(
    sources_by_path: Mapping[str, str],
    defects: Sequence[Mapping[str, Any]],
    dependency_cycles: int,
    top_hotspots: int,
) -> dict[str, Any] | None:
    import ctypes
    from prism._native_loader import (
        PAIR_STATUS_NAMES,
        POLE_NAMES,
        PRISM_OK,
        SE_BAND_NAMES,
        PackedBytesArena,
        PrismBytes,
        PrismPostureHotspot,
        PrismPostureResult,
        get_native_lib,
    )

    lib = get_native_lib()
    if lib is None or not sources_by_path or dependency_cycles < 0:
        return None
    items = sorted(sources_by_path.items())
    n = len(items)
    defects_by_file: Counter[str] = Counter()
    for d in defects:
        f = str(d.get("file", ""))
        if f:
            defects_by_file[f] += 1
    arena = PackedBytesArena()
    pairs: list[tuple[int, int]] = []
    dcounts_arr = (ctypes.c_uint32 * n)()
    sorted_paths: list[str] = []
    try:
        for i, (path, src) in enumerate(items):
            pairs.append((arena.add(path.encode("utf-8")), arena.add(src.encode("utf-8"))))
            dcounts_arr[i] = defects_by_file.get(path, 0)
            sorted_paths.append(path)
    except UnicodeEncodeError:
        return None
    spans, keep = arena.finalize()
    paths_arr = (PrismBytes * n)()
    srcs_arr = (PrismBytes * n)()
    for i, (pi, si) in enumerate(pairs):
        paths_arr[i] = spans[pi]
        srcs_arr[i] = spans[si]
    h_cap = max(0, int(top_hotspots))
    hs_arr = (PrismPostureHotspot * h_cap)() if h_cap > 0 else None
    tb_arr = (PrismPostureHotspot * h_cap)() if h_cap > 0 else None
    res = PrismPostureResult(struct_size=ctypes.sizeof(PrismPostureResult))
    st = lib.prism_assess_security_posture(
        paths_arr,
        srcs_arr,
        dcounts_arr,
        n,
        len(defects),
        dependency_cycles,
        h_cap,
        ctypes.byref(res),
        hs_arr,
        h_cap,
        tb_arr,
        h_cap,
    )
    if st != PRISM_OK:
        return None

    def _hs_row(h: Any) -> dict[str, Any]:
        return {
            "file": sorted_paths[h.file_index],
            "band": SE_BAND_NAMES[h.band],
            "is_trust_boundary": bool(h.is_trust_boundary),
            "risk_score": float(h.risk_score),
            "pressure_to_bnd_r": float(h.pressure_to_bnd_r),
            "bnd_pct": float(h.bnd_pct),
            "pressure_pct": float(h.pressure_pct),
            "semantic_tokens": int(h.semantic_tokens),
        }

    chromatic_pairs: dict[str, dict[str, Any]] = {}
    for cp in res.chromatic_pairs:
        maj = SE_BAND_NAMES[cp.major_band]
        mn = SE_BAND_NAMES[cp.minor_band]
        chromatic_pairs[f"{maj}/{mn}"] = {
            "major_band": maj,
            "minor_band": mn,
            "major_files": int(cp.major_files),
            "minor_files": int(cp.minor_files),
            "major_token_pct": float(cp.major_token_pct),
            "minor_token_pct": float(cp.minor_token_pct),
            "minor_share_of_pair_pct": float(cp.minor_share_of_pair_pct),
            "bnd_pct": float(cp.bnd_pct),
            "pressure_to_bnd_r": float(cp.pressure_to_bnd_r),
            "defects": int(cp.defects),
            "status": PAIR_STATUS_NAMES[cp.status],
        }
    wl_score_int = int(res.white_light_score)
    wl_grade = chr(res.white_light_grade)
    return {
        "white_light_score": wl_score_int,
        "white_light_grade": wl_grade,
        "trust_boundary_score": int(res.trust_boundary_score),
        "trust_boundary_grade": chr(res.trust_boundary_grade),
        "trust_boundary_files": int(res.trust_boundary_files),
        "trust_boundary_bnd_pct": float(res.trust_boundary_bnd_pct),
        "trust_boundary_r": float(res.trust_boundary_r),
        "trust_boundary_tru_err_pct": float(res.trust_boundary_tru_err_pct),
        "structural_integrity_score": int(res.structural_integrity_score),
        "structural_integrity_grade": chr(res.structural_integrity_grade),
        "major_band_pct": float(res.major_band_pct),
        "minor_band_pct": float(res.minor_band_pct),
        "dependency_cycles": int(res.dependency_cycles),
        "posture_score": wl_score_int,
        "posture_grade": wl_grade,
        "prod_files": int(res.prod_files),
        "shannon_entropy_h": float(res.shannon_entropy_h),
        "bnd_pct": float(res.bnd_pct),
        "pressure_pct": float(res.pressure_pct),
        "pressure_to_bnd_r": float(res.pressure_to_bnd_r),
        "tru_pct": float(res.tru_pct),
        "err_pct": float(res.err_pct),
        "ord_pct": float(res.ord_pct),
        "mean_risk_score": float(res.mean_risk_score),
        "high_risk_file_pct": float(res.high_risk_file_pct),
        "elevated_risk_file_pct": float(res.elevated_risk_file_pct),
        "unit_band_pct": float(res.unit_band_pct),
        "chromatic_pairs": chromatic_pairs,
        "se_band_pcts": {name: float(res.se_band_pcts[i]) for i, name in enumerate(SE_BAND_NAMES)},
        "poles_12_pct": {name: float(res.poles_12_pct[i]) for i, name in enumerate(POLE_NAMES)},
        "trust_boundary_hotspots": [_hs_row(tb_arr[i]) for i in range(res.tb_hotspot_count)] if tb_arr is not None else [],
        "hotspots": [_hs_row(hs_arr[i]) for i in range(res.hotspot_count)] if hs_arr is not None else [],
    }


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
    native_out = _assess_posture_native(sources_by_path, defects, dependency_cycles, top_hotspots)
    if native_out is not None:
        return native_out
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

        is_tb = band in ("ARCH", "CONTRACT", "CONTROLLER") or bool(_TRUST_BOUNDARY_CODE_RX.search(src))
        if is_tb:
            tb_files += 1
            tb_sem_toks += st
            tb_bnd_toks += file_bnd_toks
            tb_press_toks += file_press_toks
            tb_tru_err_toks += file_tru_err_toks
            tb_defects += defects_by_file.get(path, 0)
            if sp["risk_tier"] == "high":
                tb_high_risk += 1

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
    return {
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
        "hotspots": hotspots[:top_hotspots],
    }
