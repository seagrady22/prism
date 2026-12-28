"""Compounding hindsight scar ledger, pre-flight advisor, and corpus pattern harvester.

Turns empirically verified DHSPL catches and Prism Library expansions into an executable,
self-verifying `prism-ac-scar-v1` scar catalog surfaced before an agent writes line 1 of
a `.ac` contract, plus an atomic one-command contribution loop (`record_scar`).

Layer L6: imports only `syntax`, `compiler`, `evidence`, `doctor`, `prism._safe_io`,
and Python 3.10+ stdlib (zero dependency on `learning.py`, zero cycles).
"""
from __future__ import annotations

import bisect
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import threading
import time
from typing import Any
import unicodedata

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - non-Windows
    msvcrt = None  # type: ignore[assignment]

from prism._safe_io import safe_read_regular_file

from .compiler import compile_release
from .doctor import diagnose_ac
from .evidence import diff_releases
from .syntax import parse, parse_domains

SCAR_SCHEMA = "prism-ac-scar-v1"
ADVICE_SCHEMA = "prism-ac-advice-v1"

MAX_LEDGER_BYTES = 1_048_576  # 1 MiB
MAX_LEDGER_SCARS = 512
MAX_RECORD_BYTES = 12_288  # 12 KiB per JSONL line
MAX_HARVEST_FILES = 256
_MAX_HARVEST_DIRS = 4096
_MAX_HARVEST_UNREADABLE = 256
MAX_AC_FILE_BYTES = 262_144  # 256 KiB per .ac file
MAX_SNIPPET_CHARS = 4_096

VALID_TOPOLOGIES: frozenset[str] = frozenset({
    "all",
    "bool_cube",
    "numeric_law",
    "categorical_dispatch",
    "multi_domain",
    "knowledge_contract",
    "state_gate",
})

_TOPOLOGY_ALIASES: dict[str, str] = {
    "all": "all",
    "bool_cube": "bool_cube",
    "bool-cube": "bool_cube",
    "numeric_law": "numeric_law",
    "numeric-law": "numeric_law",
    "categorical_dispatch": "categorical_dispatch",
    "categorical-dispatch": "categorical_dispatch",
    "dispatch": "categorical_dispatch",
    "multi_domain": "multi_domain",
    "multi-domain": "multi_domain",
    "knowledge_contract": "knowledge_contract",
    "knowledge-contract": "knowledge_contract",
    "knowledge": "knowledge_contract",
    "state_gate": "state_gate",
    "state-gate": "state_gate",
}

VALID_DOCTOR_CODES: frozenset[str] = frozenset({
    "SYNTAX_FIX",
    "LAW_CONFLICT",
    "DEFAULT_CONFLICT",
    "UNKNOWN_DOMAIN",
    "INERT_AXIS",
    "DISJOINT_GRAB_BAG_DOMAIN",
    "PER_LAW_1D_CHECKLIST",
    "CONSTANT_LAW",
    "COMPOUND_AXIS_NAME",
    "DISCRETE_INT_TRAP",
    "TRIVIAL_CONJUNCTION_THEATER",
    "EMPTY_SPACE_HOLES",
    "POSTURE_CALIBRATION",
    "HEADROOM_WARNING",
})

ALLOWED_SCAR_KEYS: frozenset[str] = frozenset({
    "schema",
    "id",
    "title",
    "topology",
    "tags",
    "doctor_code",
    "preflight_rule",
    "symptom",
    "bad_ac",
    "good_ac",
    "provenance",
    "sha256",
})

_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
_TAG_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_EPISTEMIC_PREFIX_RE = re.compile(
    r'"(?:historical|counterfactual|textual|deduced|dataset|empirical|primary|audit)_'
)
_NUMERIC_LAW_FORMS = frozenset({
    "polynomial",
    "guarded",
    "rational",
    "mod_affine",
    "div_affine",
    "piecewise",
    "minmax",
    "remainder",
    "quotient",
})
_HARVEST_SKIP_DIRS = frozenset({
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "node_modules",
    ".pytest_cache",
    "dist",
    "build",
})
_HARVEST_PACKAGE_DIRS = frozenset({
    "site-packages",
    "dist-packages",
})
_RLOCK_TYPE = type(threading.RLock())
if "_INPROC_LOCK" not in globals():
    _INPROC_LOCK = threading.Lock()
if not isinstance(globals().get("_FD_REGISTRY_LOCK"), _RLOCK_TYPE):
    _FD_REGISTRY_LOCK = threading.RLock()
if "_ACTIVE_LOCK_FDS" not in globals():
    _ACTIVE_LOCK_FDS: set[int] = set()
_SUPPORTS_DIR_FD = (
    os.open in os.supports_dir_fd
    and os.stat in os.supports_dir_fd
    and os.rename in os.supports_dir_fd
    and os.unlink in os.supports_dir_fd
)
_WIN_LOCK_FILENAME = ".prism_ac_ledger.ac_lock"
_LOCK_TIMEOUT_SEC = 10.0
_TOKEN_UNIT_RE = re.compile(r" ?[A-Za-z]+|[0-9]|[^\sA-Za-z0-9]|\s+")


def _at_fork_before() -> None:
    _FD_REGISTRY_LOCK.acquire()


def _at_fork_parent() -> None:
    _FD_REGISTRY_LOCK.release()


def _at_fork_child() -> None:
    global _INPROC_LOCK, _FD_REGISTRY_LOCK
    for fd in list(_ACTIVE_LOCK_FDS):
        try:
            os.close(fd)
        except OSError:
            pass
    _ACTIVE_LOCK_FDS.clear()
    _FD_REGISTRY_LOCK = threading.RLock()
    _INPROC_LOCK = threading.Lock()


if hasattr(os, "register_at_fork") and not globals().get("_AT_FORK_REGISTERED"):
    os.register_at_fork(
        before=_at_fork_before,
        after_in_parent=_at_fork_parent,
        after_in_child=_at_fork_child,
    )
    _AT_FORK_REGISTERED = True
_DOCTOR_CODE_PRIORITY: tuple[str, ...] = (
    "SYNTAX_FIX",
    "LAW_CONFLICT",
    "DEFAULT_CONFLICT",
    "INERT_AXIS",
    "DISJOINT_GRAB_BAG_DOMAIN",
    "PER_LAW_1D_CHECKLIST",
    "CONSTANT_LAW",
    "DISCRETE_INT_TRAP",
    "COMPOUND_AXIS_NAME",
    "EMPTY_SPACE_HOLES",
    "HEADROOM_WARNING",
    "TRIVIAL_CONJUNCTION_THEATER",
)


def _normalize_topology(topology: str) -> str:
    if type(topology) is not str:
        raise ValueError(f"invalid topology: {topology!r}")
    norm = _TOPOLOGY_ALIASES.get(topology.strip().lower())
    if norm is None:
        raise ValueError(
            f"unknown topology {topology!r} (valid: {', '.join(sorted(VALID_TOPOLOGIES))})"
        )
    return norm


def _is_single_line(value: str, min_len: int, max_len: int) -> bool:
    if type(value) is not str:
        return False
    if not (min_len <= len(value) <= max_len):
        return False
    if any(
        ord(ch) < 32
        or ord(ch) == 127
        or (0xD800 <= ord(ch) <= 0xDFFF)
        or ch in ("\x85", "\u2028", "\u2029")
        for ch in value
    ):
        return False
    return bool(value.strip())


def _is_valid_snippet(value: Any) -> bool:
    if type(value) is not str:
        return False
    if not (1 <= len(value) <= MAX_SNIPPET_CHARS):
        return False
    if value.startswith("\ufeff"):
        return False
    if any(
        (ord(ch) < 32 and ch not in ("\n", "\t"))
        or ord(ch) == 127
        or (0xD800 <= ord(ch) <= 0xDFFF)
        or ch in ("\x85", "\u2028", "\u2029")
        for ch in value
    ):
        return False
    return True


def _compute_scar_sha256(record: Mapping[str, Any]) -> str:
    canonical = {
        "id": record["id"],
        "topology": record["topology"],
        "doctor_code": record["doctor_code"],
        "preflight_rule": record["preflight_rule"],
        "bad_ac": record["bad_ac"],
        "good_ac": record["good_ac"],
    }
    raw = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _validate_scar_record(record: Any, *, context: str = "scar") -> list[str]:
    """Validate a `prism-ac-scar-v1` record fail-closed; return a list of error strings."""
    errors: list[str] = []
    if not isinstance(record, Mapping):
        return [f"{context}: expected JSON object"]
    keys = set(record.keys())
    extra = sorted(keys - ALLOWED_SCAR_KEYS)
    missing = sorted(ALLOWED_SCAR_KEYS - keys)
    if extra:
        errors.append(f"{context}: disallowed extra key(s): {', '.join(extra)}")
    if missing:
        errors.append(f"{context}: missing required key(s): {', '.join(missing)}")
    if errors:
        return errors

    if record["schema"] != SCAR_SCHEMA:
        errors.append(f"{context}: schema must be {SCAR_SCHEMA!r}")
    if type(record["id"]) is not str or not _ID_RE.fullmatch(record["id"]):
        errors.append(f"{context}: invalid id {record['id']!r}")
    if not _is_single_line(record["title"], 1, 120):
        errors.append(f"{context}: title must be a non-empty single line (<=120 chars)")
    if type(record["topology"]) is not str or record["topology"] not in VALID_TOPOLOGIES:
        errors.append(f"{context}: invalid topology {record['topology']!r}")

    tags = record["tags"]
    if type(tags) is not list or not (1 <= len(tags) <= 8):
        errors.append(f"{context}: tags must be a list of 1..8 unique sorted slugs")
    elif not all(type(t) is str and _TAG_RE.fullmatch(t) for t in tags):
        errors.append(f"{context}: invalid tag slug in {tags!r}")
    elif tags != sorted(set(tags)):
        errors.append(f"{context}: tags must be strictly sorted and unique")

    dcode = record["doctor_code"]
    if dcode is not None and (type(dcode) is not str or dcode not in VALID_DOCTOR_CODES):
        errors.append(f"{context}: invalid doctor_code {dcode!r}")

    if not _is_single_line(record["preflight_rule"], 1, 220):
        errors.append(f"{context}: preflight_rule must be a non-empty single line (<=220 chars)")
    if not _is_single_line(record["symptom"], 1, 240):
        errors.append(f"{context}: symptom must be a non-empty single line (<=240 chars)")
    if not _is_single_line(record["provenance"], 1, 160):
        errors.append(f"{context}: provenance must be a non-empty single line (<=160 chars)")

    bad_ac = record["bad_ac"]
    good_ac = record["good_ac"]
    if bad_ac is not None and not _is_valid_snippet(bad_ac):
        errors.append(
            f"{context}: bad_ac must be null or 1..{MAX_SNIPPET_CHARS} LF-only chars without BOM or control characters"
        )
    if good_ac is not None and not _is_valid_snippet(good_ac):
        errors.append(
            f"{context}: good_ac must be null or 1..{MAX_SNIPPET_CHARS} LF-only chars without BOM or control characters"
        )
    if (bad_ac is None) != (good_ac is None):
        errors.append(f"{context}: bad_ac and good_ac must both be provided or both be null")
    if dcode is not None and (bad_ac is None or good_ac is None):
        errors.append(f"{context}: doctor_code {dcode!r} requires both bad_ac and good_ac")

    sha = record["sha256"]
    if type(sha) is not str or not _SHA256_RE.fullmatch(sha):
        errors.append(f"{context}: invalid sha256 format")
    elif not errors:
        expected = _compute_scar_sha256(record)
        if sha != expected:
            errors.append(f"{context}: sha256 mismatch (expected {expected}, got {sha})")

    return errors


def _make_scar(
    *,
    id: str,
    title: str,
    topology: str,
    tags: Sequence[str],
    doctor_code: str | None,
    preflight_rule: str,
    symptom: str,
    bad_ac: str | None,
    good_ac: str | None,
    provenance: str,
) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "schema": SCAR_SCHEMA,
        "id": id,
        "title": title,
        "topology": topology,
        "tags": sorted(set(tags)),
        "doctor_code": doctor_code,
        "preflight_rule": preflight_rule,
        "symptom": symptom,
        "bad_ac": bad_ac,
        "good_ac": good_ac,
        "provenance": provenance,
        "sha256": "",
    }
    rec["sha256"] = _compute_scar_sha256(rec)
    errs = _validate_scar_record(rec, context=f"builtin:{id}")
    if errs:
        raise ValueError("; ".join(errs))
    return rec


def _clone_scar(record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema": record["schema"],
        "id": record["id"],
        "title": record["title"],
        "topology": record["topology"],
        "tags": list(record["tags"]),
        "doctor_code": record["doctor_code"],
        "preflight_rule": record["preflight_rule"],
        "symptom": record["symptom"],
        "bad_ac": record["bad_ac"],
        "good_ac": record["good_ac"],
        "provenance": record["provenance"],
        "sha256": record["sha256"],
    }


BUILTIN_SCARS: tuple[dict[str, Any], ...] = (
    # --- 13 Mechanizable Scars (verified bad_ac -> good_ac pairs) ---
    _make_scar(
        id="per_law_1d_checklist",
        title="Per-law 1D string checklist degeneracy",
        topology="categorical_dispatch",
        tags=("checklist", "degeneracy", "multi-axis"),
        doctor_code="PER_LAW_1D_CHECKLIST",
        preflight_rule="Vary >=2 orthogonal axes inside each law; never pin one axis to a singleton alongside a string enum.",
        symptom="Splitting a Boolean into singleton laws left 1 varying string axis per law and tripped degeneracy (11/50 OSS PRs; Vol. 013).",
        bad_ac=(
            "domain psf\n"
            "  law aberrated_only\n"
            "    for aberrated in [true]\n"
            '    for mode in ["bright", "spec", "faint"]\n'
            '    expect out = "core" if mode == "bright" else ("loss" if mode == "spec" else "blocked")\n'
            "  law clean_only\n"
            "    for aberrated in [false]\n"
            '    for mode in ["bright", "spec", "faint"]\n'
            '    expect out = "design_psf"\n'
        ),
        good_ac=(
            "domain psf\n"
            "  law psf_regimes\n"
            "    for aberrated in [false, true]\n"
            '    for mode in ["bright", "spec", "faint"]\n'
            '    expect out = "design_psf" if not aberrated else ("core" if mode == "bright" else ("loss" if mode == "spec" else "blocked"))\n'
        ),
        provenance="prism-library Vol.004/013; oss-prism-lab 11/50 PRs",
    ),
    _make_scar(
        id="inert_axis_tautology",
        title="Inert axis masked by tautological padding",
        topology="bool_cube",
        tags=("inert-axis", "sensitivity", "tautology"),
        doctor_code="INERT_AXIS",
        preflight_rule="Verify every `for` axis flips >=1 output across 1-hop pairs; never pad unused axes with `or true`.",
        symptom="Axes that never change any output (including `or true` padding) triggered Round-1 REVISE across both corpora.",
        bad_ac=(
            "domain gram_solve\n"
            "  law batch_parity\n"
            "    for is_spd in [false, true]\n"
            "    for is_batched in [false, true]\n"
            "    expect ok = is_spd and ((not is_batched) or true)\n"
        ),
        good_ac=(
            "domain gram_solve\n"
            "  law batch_parity\n"
            "    for is_spd in [false, true]\n"
            "    for is_batched in [false, true]\n"
            '    expect ok = "fail_not_spd" if not is_spd else ("batched_solve" if is_batched else "single_solve")\n'
        ),
        provenance="prism-library vol-004 Vol.015 L25; oss-prism-lab ezdxf_1562/py2many_843",
    ),
    _make_scar(
        id="constant_law_no_contrast",
        title="Tautological law with constant output across all cells",
        topology="categorical_dispatch",
        tags=("constant-law", "contrast", "tautology"),
        doctor_code="CONSTANT_LAW",
        preflight_rule="Include the failure/contrast toggle in the domain so a law cannot emit one constant output across all cells.",
        symptom="Laws asserting only the happy path (`expect status = \"exact\"`) test zero discriminating boundaries.",
        bad_ac=(
            "domain dtype_equiv\n"
            "  law narrow_matches_f64\n"
            '    for op in ["filter", "decimate"]\n'
            '    for dtype in ["int16", "float16"]\n'
            '    expect status = "exact"\n'
        ),
        good_ac=(
            "domain dtype_equiv\n"
            "  law narrow_promotion_gate\n"
            "    for promoted_to_f64 in [false, true]\n"
            "    for is_narrow_dtype in [false, true]\n"
            '    expect status = "overflow_risk" if (is_narrow_dtype and not promoted_to_f64) else "exact_f64_parity"\n'
        ),
        provenance="prism-library vol-004 Vol.024 L32-36; oss-prism-lab pyspeckit_460",
    ),
    _make_scar(
        id="discrete_int_rational_probes",
        title="Small [0, 1] discrete ints spawn phantom rational probes",
        topology="numeric_law",
        tags=("discrete-int", "empty-space", "rationals"),
        doctor_code="DISCRETE_INT_TRAP",
        preflight_rule="Use `[false, true]` or string enums for finite states; reserve ints for arithmetic quantities to avoid rational midpoint probes.",
        symptom="Modeling flags as `[0, 1]` caused `probe_empty_space` to emit `-1`, `1/2`, `2` probes (up to 36 phantom traps).",
        bad_ac=(
            "domain state_depth\n"
            "  law dispatch\n"
            "    for depth in [0, 1]\n"
            "    for nested in [0, 1]\n"
            "    expect resolve = depth == 1 or nested == 1\n"
        ),
        good_ac=(
            "domain state_depth\n"
            "  law dispatch\n"
            "    for has_depth in [false, true]\n"
            "    for nested in [false, true]\n"
            "    expect resolve = has_depth or nested\n"
        ),
        provenance="oss-prism-lab python-statemachine#752 / traceml_767; thin_prism_abi.ac",
    ),
    _make_scar(
        id="compound_or_axis_name",
        title="Compound _or_ / _and_ axis hides independent mechanisms",
        topology="bool_cube",
        tags=("axis-naming", "orthogonality"),
        doctor_code="COMPOUND_AXIS_NAME",
        preflight_rule="Split `_or_`/`_and_` compound axis names into orthogonal atomic axes so interactions surface.",
        symptom="Conflating two causes into one `a_or_b` axis hid precedence conflicts and burned Round-1 DHSPL revisions.",
        bad_ac=(
            "domain ddc_adapt\n"
            "  law local_override\n"
            "    for local_schedule_or_bisac in [false, true]\n"
            "    for post_2017 in [false, true]\n"
            '    expect mode = "adapted" if local_schedule_or_bisac else ("continuous_2017" if post_2017 else "edition_23")\n'
        ),
        good_ac=(
            "domain ddc_adapt\n"
            "  law local_override\n"
            "    for local_200_modified in [false, true]\n"
            "    for bisac_adopted in [false, true]\n"
            "    for post_2017 in [false, true]\n"
            '    expect mode = "bisac" if bisac_adopted else ("local_200" if local_200_modified else ("continuous_2017" if post_2017 else "edition_23"))\n'
        ),
        provenance="prism-library Vol.009 L121, Vol.011 L142; vol-004 Vol.017/022",
    ),
    _make_scar(
        id="trivial_conjunction_theater",
        title="4-Boolean rubber-stamp AND gate buries failure modes",
        topology="state_gate",
        tags=("conjunction", "failure-modes", "theater"),
        doctor_code="TRIVIAL_CONJUNCTION_THEATER",
        preflight_rule="Model distinct failure modes or precedence branches instead of collapsing invariants into `a and b and c and d`.",
        symptom="139/141 contracts collapsed to single-law 4-way AND gates with real bug invariants left only in `#` comments.",
        bad_ac=(
            "domain codec_safety\n"
            "  law gate\n"
            "    for op_valid in [false, true]\n"
            "    for len_ok in [false, true]\n"
            "    for aligned in [false, true]\n"
            "    for cap_ok in [false, true]\n"
            "    expect allow_exec = op_valid and len_ok and aligned and cap_ok\n"
        ),
        good_ac=(
            "domain codec_safety\n"
            "  law gate\n"
            "    for op_valid in [false, true]\n"
            "    for len_ok in [false, true]\n"
            "    for aligned in [false, true]\n"
            "    for cap_ok in [false, true]\n"
            '    expect status = "err_op" if not op_valid else ("err_len" if not len_ok else ("err_align" if not aligned else ("err_cap" if not cap_ok else "ok_exec")))\n'
        ),
        provenance="prism-package-private 139/141 contracts (d3d88f2)",
    ),
    _make_scar(
        id="empty_space_missing_cell",
        title="Asymmetric sibling laws leave uncovered Cartesian cells",
        topology="bool_cube",
        tags=("cartesian", "empty-space", "symmetry"),
        doctor_code="EMPTY_SPACE_HOLES",
        preflight_rule="Cover the full Cartesian product across sibling laws (symmetric guards on all operands) so `probe_empty_space` returns 0 holes.",
        symptom="Handling `a_zero=true` without symmetric `b_zero=true` left `(false, true)` uncovered and missed real bugs.",
        bad_ac=(
            "domain cosine_zero_guard\n"
            "  law a_zero\n"
            "    for a_zero in [true]\n"
            "    for b_zero in [false, true]\n"
            '    expect out = "zero_norm"\n'
            "  law neither_zero\n"
            "    for a_zero in [false]\n"
            "    for b_zero in [false]\n"
            '    expect out = "compute_cos"\n'
        ),
        good_ac=(
            "domain cosine_zero_guard\n"
            "  law zero_guard\n"
            "    for a_zero in [false, true]\n"
            "    for b_zero in [false, true]\n"
            '    expect out = "zero_norm" if (a_zero or b_zero) else "compute_cos"\n'
        ),
        provenance="oss-prism-lab pymzML#454 / eliot#469 / nurbs_python_174",
    ),
    _make_scar(
        id="where_not_runtime_guard",
        title="Using `where` to hide reachable runtime states creates holes",
        topology="state_gate",
        tags=("empty-space", "where-clause"),
        doctor_code="EMPTY_SPACE_HOLES",
        preflight_rule="Never exclude reachable runtime states with `where`; model excluded combinations explicitly as outcomes instead.",
        symptom="Filtering `(false, true)` via `where` turned a reachable edge case into an unobserved empty-space hole.",
        bad_ac=(
            "domain sink_sub\n"
            "  law sub_rule\n"
            "    for sub_changes_outdir in [false, true]\n"
            "    for cross_boundary_regex in [false, true]\n"
            "    where sub_changes_outdir or (not cross_boundary_regex)\n"
            '    expect mkdir_mode = "lazy_after_sub" if sub_changes_outdir else "no_change"\n'
        ),
        good_ac=(
            "domain sink_sub\n"
            "  law sub_rule\n"
            "    for sub_changes_outdir in [false, true]\n"
            "    for cross_boundary_regex in [false, true]\n"
            '    expect mkdir_mode = "lazy_after_sub" if (sub_changes_outdir or cross_boundary_regex) else "no_change"\n'
        ),
        provenance="oss-prism-lab nipype_3498.ac (empty_space_3)",
    ),
    _make_scar(
        id="grammar_in_membership",
        title="Python `in [...]` membership is forbidden in `.ac` expressions",
        topology="categorical_dispatch",
        tags=("grammar", "syntax"),
        doctor_code="SYNTAX_FIX",
        preflight_rule='Expand Python `x in ["a", "b"]` into explicit `(x == "a" or x == "b")` comparisons (`.ac` forbids `in`).',
        symptom="Python-fluent authors hit terse `unsupported expression` syntax errors on `in [...]` filters.",
        bad_ac=(
            "domain tok\n"
            "  law match\n"
            '    for kind in ["a", "b", "c"]\n'
            "    for strict in [false, true]\n"
            '    expect ok = (kind in ["a", "b"]) and strict\n'
        ),
        good_ac=(
            "domain tok\n"
            "  law match\n"
            '    for kind in ["a", "b", "c"]\n'
            "    for strict in [false, true]\n"
            '    expect ok = (kind == "a" or kind == "b") and strict\n'
        ),
        provenance="oss-prism-lab nurbs_python_174.ac L760",
    ),
    _make_scar(
        id="grammar_string_concat",
        title="String concatenation `+` is unsupported (numeric-only `+`)",
        topology="categorical_dispatch",
        tags=("grammar", "strings", "syntax"),
        doctor_code="SYNTAX_FIX",
        preflight_rule="Use nested `if ... else ...` ternaries returning explicit string literals; `+` in `.ac` is strictly numeric.",
        symptom="Building outcome labels via `prefix + suffix` crashed parsing with `arithmetic needs numbers`.",
        bad_ac=(
            "domain tag\n"
            "  law label\n"
            "    for attested in [false, true]\n"
            "    for valid in [false, true]\n"
            '    expect out = ("hist_" if attested else "cf_") + ("ok" if valid else "err")\n'
        ),
        good_ac=(
            "domain tag\n"
            "  law label\n"
            "    for attested in [false, true]\n"
            "    for valid in [false, true]\n"
            '    expect out = ("hist_ok" if valid else "hist_err") if attested else ("cf_ok" if valid else "cf_err")\n'
        ),
        provenance="oss-prism-lab py2many_843.ac L785",
    ),
    _make_scar(
        id="grammar_prior_expect_ref",
        title="Chaining to an earlier `expect` output inside `expect` fails",
        topology="bool_cube",
        tags=("expect", "grammar", "syntax"),
        doctor_code="SYNTAX_FIX",
        preflight_rule="Reference only `for`/`given` inputs inside `expect` expressions; never chain to an earlier `expect` output name.",
        symptom="Referencing an earlier `expect` name failed with `unknown field` because outputs are evaluated independently.",
        bad_ac=(
            "domain guard\n"
            "  law check\n"
            "    for has_key in [false, true]\n"
            "    for expired in [false, true]\n"
            "    expect valid = has_key and not expired\n"
            "    expect reject = not valid\n"
        ),
        good_ac=(
            "domain guard\n"
            "  law check\n"
            "    for has_key in [false, true]\n"
            "    for expired in [false, true]\n"
            "    expect valid = has_key and not expired\n"
            "    expect reject = (not has_key) or expired\n"
        ),
        provenance="oss-prism-lab geomstats_1884.ac L105",
    ),
    _make_scar(
        id="expr_headroom_ternary_bloat",
        title="Single-line ternary `expect` exceeds 768-char headroom warning",
        topology="knowledge_contract",
        tags=("headroom", "readability", "ternary"),
        doctor_code="HEADROOM_WARNING",
        preflight_rule="Keep single-line `expect` ternaries <768 chars / <112 AST nodes by shortening outcome slugs or pairing typed Boolean predicates.",
        symptom="Long descriptive outcome labels pushed 5 rich knowledge contracts to 774-919 chars (near the 1024-char hard cap).",
        bad_ac=(
            "domain huge_dispatch\n"
            "  law bloated_one_liner\n"
            "    for a in [false, true]\n"
            "    for b in [false, true]\n"
            "    for c in [false, true]\n"
            '    expect outcome = (("very_long_descriptive_outcome_label_cell_111_with_extra_provenance_notes_and_padding_aaa" if c else '
            '"very_long_descriptive_outcome_label_cell_110_with_extra_provenance_notes_and_padding_bbb") if b else '
            '("very_long_descriptive_outcome_label_cell_101_with_extra_provenance_notes_and_padding_ccc" if c else '
            '"very_long_descriptive_outcome_label_cell_100_with_extra_provenance_notes_and_padding_ddd")) if a else '
            '(("very_long_descriptive_outcome_label_cell_011_with_extra_provenance_notes_and_padding_eee" if c else '
            '"very_long_descriptive_outcome_label_cell_010_with_extra_provenance_notes_and_padding_fff") if b else '
            '("very_long_descriptive_outcome_label_cell_001_with_extra_provenance_notes_and_padding_ggg" if c else '
            '"very_long_descriptive_outcome_label_cell_000_with_extra_provenance_notes_and_padding_hhh"))\n'
        ),
        good_ac=(
            "domain huge_dispatch\n"
            "  law compact_cube\n"
            "    for a in [false, true]\n"
            "    for b in [false, true]\n"
            "    for c in [false, true]\n"
            "    expect passes_gate = a and (b or c)\n"
            '    expect outcome = ("t_bc" if c else "t_b") if (a and b) else ("t_c" if (a and c) else ("t_only" if a else ("f_bc" if (b and c) else ("f_b" if b else ("f_c" if c else "f_none")))))\n'
        ),
        provenance="prism-library Vol.014/019/022-mendel/023-treaty/023-levantine",
    ),
    _make_scar(
        id="uppercase_axis_identifier",
        title="Uppercase symbol names in `.ac` headers/clauses fail parsing",
        topology="all",
        tags=("grammar", "identifiers", "syntax"),
        doctor_code="SYNTAX_FIX",
        preflight_rule="Use strictly lowercase `snake_case` for all `domain`, `law`, `for`, `given`, and `expect` identifiers (even for symbols like R, L, dT, CO2).",
        symptom="Uppercase math/grammar letters (`has_R`, `CO2`) were rejected by `.ac`'s `[a-z][a-z0-9_]*` identifier rule (Vol. 024 Panini).",
        bad_ac=(
            "domain shiva_sutra\n"
            "  law pratyahara_span\n"
            "    for has_R in [false, true]\n"
            "    for has_L in [false, true]\n"
            '    expect mode = "both" if (has_R and has_L) else ("r_only" if has_R else ("l_only" if has_L else "none"))\n'
        ),
        good_ac=(
            "domain shiva_sutra\n"
            "  law pratyahara_span\n"
            "    for has_r in [false, true]\n"
            "    for has_l in [false, true]\n"
            '    expect mode = "both" if (has_r and has_l) else ("r_only" if has_r else ("l_only" if has_l else "none"))\n'
        ),
        provenance="prism-library blind-spots-corpus Vol.024 Panini (e331667)",
    ),
    # --- 7 Non-Mechanizable Epistemic / Structural Scars ---
    _make_scar(
        id="untagged_counterfactual_cells",
        title="Untagged counterfactual Cartesian cells & prior-memory leaks",
        topology="knowledge_contract",
        tags=("counterfactual", "epistemic", "provenance"),
        doctor_code=None,
        preflight_rule="Prefix non-attested Cartesian completions `counterfactual_`/`deduced_` and cite verbatim source lines in the review packet.",
        symptom="Unmarked counterfactual cells or parametric memory not in the cited text caused 2-4 rounds of REVISE (Vols. 005/011/012/013/017).",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vols.005/011/012/013/017; R1 HOLDS on Vols.006-008/016",
    ),
    _make_scar(
        id="secondary_translation_and_dataset_drift",
        title="Secondary translations & raw datasets drift from primary claims",
        topology="knowledge_contract",
        tags=("dataset", "epistemic", "primary-source"),
        doctor_code=None,
        preflight_rule="Run SPL over raw datasets and primary-language texts before drafting `.ac` outcomes; never leak `dataset_`/`empirical_` counts into `textual_` cells.",
        symptom="Wikipedia/Wikisource inverted Hangul yin-yang & Chinese directions and drifted from live PubChem/UCD rows (Vols. 020/022/030).",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.020 SPL#3022, Vol.022 SPL#3032, Vol.030 SPL#3023/#3034",
    ),
    _make_scar(
        id="mixed_unit_and_model_vocabulary_leak",
        title="Mixed observation units & partisan vocabulary across rival models",
        topology="knowledge_contract",
        tags=("epistemic", "modeling", "units"),
        doctor_code=None,
        preflight_rule="Pin every domain to one uniform observation unit and use theory-neutral axis names when contrasting rival models in one law.",
        symptom="Mixing seeds vs plants, pooled vs conditional df, or partisan labels burned 10-13 R1/R2 catches (Vol. 022 Mendel & PubChem).",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.022 Mendel (59074ad) & PubChem (ebb9c3b)",
    ),
    _make_scar(
        id="boolean_prefix_identifier_trap",
        title="Identifiers starting with `true_`/`false_` break naive translators",
        topology="all",
        tags=("axis-naming", "downstream-safety", "identifiers"),
        doctor_code=None,
        preflight_rule="Avoid `true_`/`false_` identifier prefixes in `.ac` axes (prefer `actual_`/`observed_`/`is_`) so downstream regex evaluators never mangle them.",
        symptom="Naming an axis `true_f2_dominant_genotype` caused downstream stdlib translation to mangle `true_` into `True_` NameError.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.022 Mendel (59074ad) SPL#3017",
    ),
    _make_scar(
        id="disjoint_grab_bag_domain",
        title="Grab-bag domain packing laws with disjoint input schemas",
        topology="multi_domain",
        tags=("domain-design", "multi-domain", "schema"),
        doctor_code="DISJOINT_GRAB_BAG_DOMAIN",
        preflight_rule="One `domain` = one shared input-space schema; split laws with disjoint input keys into separate `domain` blocks and avoid `[\"yes\", \"no\"]` string Booleans.",
        symptom="Bundling unrelated laws with 0 shared keys broke Cartesian completeness and hid all-constant sibling laws in oss-prism-lab #69-#75.",
        bad_ac=(
            "domain auth_gate\n"
            "  law auth_policy\n"
            "    for has_token in [false, true]\n"
            "    for is_admin in [false, true]\n"
            '    expect auth_ok = "admin" if (has_token and is_admin) else ("user" if has_token else "deny")\n'
            "  law cache_policy\n"
            "    for is_warm in [false, true]\n"
            "    for is_fresh in [false, true]\n"
            '    expect cache_out = "hit" if (is_warm and is_fresh) else ("stale" if is_warm else "miss")\n'
        ),
        good_ac=(
            "domain auth_gate\n"
            "  law auth_policy\n"
            "    for has_token in [false, true]\n"
            "    for is_admin in [false, true]\n"
            '    expect auth_ok = "admin" if (has_token and is_admin) else ("user" if has_token else "deny")\n'
            "\n"
            "domain cache_gate\n"
            "  law cache_policy\n"
            "    for is_warm in [false, true]\n"
            "    for is_fresh in [false, true]\n"
            '    expect cache_out = "hit" if (is_warm and is_fresh) else ("stale" if is_warm else "miss")\n'
        ),
        provenance="oss-prism-lab #69 morph_kgc, #70 gql, #72-#75 crosshair/dolma",
    ),
    _make_scar(
        id="join_ids_not_labels_and_pin_sha",
        title="Mutable version labels & display-title joins hide upstream drift",
        topology="knowledge_contract",
        tags=("dataset", "foreign-keys", "pinning"),
        doctor_code=None,
        preflight_rule="Pin datasets by exact commit/SHA-256 (never mutable version labels), join on foreign keys rather than display titles, and reconcile internal counts first.",
        symptom="NCBI `gc.prt` v4.6 silently added Table 34 without bumping version; PHOIBLE mapped \"Lebanese Arabic\" to `liby1240`; Treaty Wiki contradicted itself.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.021/031 gc.prt, Vol.023 Levantine SPL#3048, Vol.023 Treaty SPL#3057",
    ),
    _make_scar(
        id="ordered_vs_set_equivalence_false_refutation",
        title="Script equivalence assumption (tuple vs set) causes false refutation",
        topology="knowledge_contract",
        tags=("epistemic", "equivalence", "spl"),
        doctor_code=None,
        preflight_rule="Before recording a source refutation in `.ac`, verify equivalence semantics (ordered tuple vs unordered set, unit/regime symmetry) in SPL.",
        symptom="Deduplicating Panini pratyaharas as ordered tuples (281) falsely refuted Wikipedia's 280 unordered-set count until 180-deg review caught it.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.024 Panini SPL#3065; Vol.022 Ice Core SPL#3073",
    ),
    # --- 7 Wave-2 Epistemic Scars (Prism Library Vols. 047-063 + PDS Vol. 037) ---
    _make_scar(
        id="conference_flip_unsat_and_zero_ttl_clause",
        title="Piecewise inequality UNSAT gap & missing sunset TTL clause",
        topology="numeric_law",
        tags=("boundary", "epistemic", "inequality", "ttl", "unsat"),
        doctor_code=None,
        preflight_rule="Solve piecewise inequality bounds over the full domain for UNSAT gaps and check TTL/sunset clauses explicitly before encoding statutory or threshold laws.",
        symptom="Swapping 'more'->'less' made Original Art. 1 mathematically UNSAT for every P in (8M, 10M), and missing sunset TTL let Art. 2 ratify 74,016 days later.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.057 Bill of Rights (9878d39) SPL#3362",
    ),
    _make_scar(
        id="tutorial_subset_class_drop_and_mnar_missingness",
        title="Tutorial subset class drop & MNAR missingness bias",
        topology="knowledge_contract",
        tags=("dataset", "epistemic", "missingness", "sampling"),
        doctor_code=None,
        preflight_rule="Reconcile benchmark subset totals against primary population denominators and test missingness stratification across strata (MNAR vs MCAR) before encoding rates.",
        symptom="The 891-row Kaggle/Seaborn Titanic CSV drops 885/885 crew (+6.08 pp fake survival 32.30% -> 38.38%) and has 77.22% MNAR missing decks (19.0% 1st vs 97.6% 3rd).",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.060 Titanic (8d6470d) SPL#3370",
    ),
    _make_scar(
        id="initial_ramp_min_trap_and_stale_prose",
        title="Startup ramp extrema trap & stale encyclopedia prose",
        topology="knowledge_contract",
        tags=("epistemic", "extrema", "sentinels", "timeseries"),
        doctor_code=None,
        preflight_rule="Exclude startup/fill transients and sentinel strings ('---'/'') before computing operational extrema, and check primary time-series tails against stale prose dates.",
        symptom="Naive min() over 92-yr USBR Lake Mead data returns 701.70 ft (1935-03 canyon fill) instead of the 1,037.80 ft drought record (2026-09, -33.75 ft vs 2021 FA).",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.061 Hoover Dam (155f78a) SPL#3381",
    ),
    _make_scar(
        id="five_digit_catalog_wall_and_silent_zero_fallback",
        title="Fixed 5-digit catalog overflow & silent zero fallback",
        topology="knowledge_contract",
        tags=("boundary", "checksum", "overflow", "parsing"),
        doctor_code=None,
        preflight_rule="Test legacy fixed-column parsers past 99,999/Alpha-5 boundaries, cross-check modern XML/mmCIF exports against line formats, and verify non-digit checksum rules.",
        symptom="5-digit catalog walls drop 6/17 (35.3%) active crewed spacecraft in .tle, Biopython PDBParser silently writes serial_number=0, and TLE mod-10 misses '-'==1.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.050 Myoglobin (69785bb) SPL#3283; Vol.052 TLE (4a3c584) SPL#3298",
    ),
    _make_scar(
        id="ieee754_ulp_swallowed_slope_and_spice_unit_trap",
        title="IEEE-754 ULP-swallowed slope & domain SI unit trap",
        topology="numeric_law",
        tags=("floating-point", "numerical", "ulp", "units"),
        doctor_code=None,
        preflight_rule="Check ulp(base) whenever adding linear terms to large exponentials, damp Newton updates, and verify domain-specific SI suffix conventions (SPICE '1M'=1e-3 vs '1MEG'=1e6).",
        symptom="exp(70)+10*x in ahkab_diode.py has exact zero slope through x=1e12 (ulp=2.81e14), SPICE 'M' vs 'MEG' is a 10^9x trap, and undamped NR overshoots 1.85e63 A.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.054 SPICE (4add585) SPL#3337",
    ),
    _make_scar(
        id="omitted_zero_divisor_and_unfloored_quota_bug",
        title="Omitted zero-seat divisor & unfloored quota allocation bug",
        topology="numeric_law",
        tags=("apportionment", "boundary", "divisor", "floor"),
        doctor_code=None,
        preflight_rule="Pin boundary base cases (d(0)=0, zero-population/empty groups, floor vs float division) explicitly across divisor and quota allocation laws.",
        symptom="Omitting d(0)=0 in CRAN electoral erases 5 U.S. states to 0 seats (21 seats wrong), unfloored Droop flips seats, and apportR gives 1 seat to 0-population states.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.059 Apportionment (b186f0c) SPL#3365",
    ),
    _make_scar(
        id="inline_markers_headerless_nan_csvs_and_silent_graph_drops",
        title="Inline comments, headerless NaN CSVs & silent tree drops",
        topology="knowledge_contract",
        tags=("csv", "epistemic", "graph", "parsing"),
        doctor_code=None,
        preflight_rule="Strip inline comments/glued markers, verify headers before DictReader, audit literal 'NaN'/LaTeX fractions, and assert round-trip node/row counts on tree conversions.",
        symptom="CMUdict inline '#', glued Nebseni/Bekker markers, conllu to_tree().to_list() dropping 218 MWT/cyclic rows, and headerless CIE CSVs corrupted downstream totals.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.063 CMUdict (e323671), Vol.062 conllu (249f8c2), Vol.037 CIE (1b6f6ac)",
    ),
    # --- 5 Wave-3 Epistemic Scars (Prism Library Vols. 064-072) ---
    _make_scar(
        id="pbdb_taxonomic_tree_split_and_stage_straddle",
        title="Taxonomic parent split & chronostratigraphic stage straddle",
        topology="knowledge_contract",
        tags=("boundary", "dataset", "epistemic", "taxonomy"),
        doctor_code=None,
        preflight_rule="Cross-check taxonomic parent filters against direct taxon queries and test interval midpoint vs [max_ma, min_ma] stage bounds for boundary-straddling leaks.",
        symptom="PBDB Paraves query omitted Archaeopteryx despite class=Reptilia rows inside Paraves; Cretaceous stage-straddle queries leaked 12 rows spanning 72.2-61.66 Ma (midpoint 66.93 Ma, crossing 66 Ma into Paleocene).",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.064 Archaeopteryx (216e326)",
    ),
    _make_scar(
        id="raw_vs_canonical_and_antipodal_serial_order",
        title="Raw vs canonical representation & antipodal serial-number non-totality",
        topology="numeric_law",
        tags=("boundary", "canonicalization", "epistemic", "modular-order"),
        doctor_code=None,
        preflight_rule="Canonicalize identifiers/IPs (RFC 5952) before string equality, check zombie registry entries, and guard antipodal 2^(n-1) ties in modular serial arithmetic (RFC 1982).",
        symptom="13/13 DNS root IPv6 strings differed from RFC 5952 canonical form, 11 PSL/root divergences included special-use .onion (RFC 7686) plus undelegated/zombie TLDs, and RFC 1982 antipodal serial pairs are non-comparable.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.065 DNS Root Zone (216e326)",
    ),
    _make_scar(
        id="silent_api_query_drop_and_page1_relevance_inversion",
        title="Silent API query-clause drop & page-1 relevance inversion",
        topology="knowledge_contract",
        tags=("api", "epistemic", "pagination", "provenance"),
        doctor_code=None,
        preflight_rule="Verify returned API totals and fields against query predicates (never trust page-1 relevance order as authoritative) and preserve modal qualifiers on primary analyses.",
        symptom="Museum APIs silently dropped unsupported filter clauses and inverted page-1 relevance; secondary summaries dropped modal qualifiers ('might not have sunk') from causes-of-sinking analyses distinct from the 1628 inquest transcript.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.069 Vasa Ship (216e326)",
    ),
    _make_scar(
        id="existential_import_empty_term_collapse",
        title="Empty-term Boolean models shatter Aristotelian existential import",
        topology="bool_cube",
        tags=("boolean", "empty-domain", "epistemic", "logic"),
        doctor_code=None,
        preflight_rule="Always include empty-set / zero-member boundary models when encoding universal vs particular quantification laws so vacuous-truth failures surface explicitly.",
        symptom="Empty subject terms S=emptyset broke all 4 outer Square-of-Opposition edges (subalternation, contraries, subcontraries) while only contradictory diagonals held 16/16.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.070 Aristotle Syllogistics (216e326)",
    ),
    _make_scar(
        id="geodesy_elevation_drop_int32_epoch_and_antimeridian",
        title="2D elevation drop, signed int32 epoch wrap & antimeridian split",
        topology="numeric_law",
        tags=("boundary", "geodesy", "overflow", "units"),
        doctor_code=None,
        preflight_rule="Check 3D elevation retention in geodesic distance helpers, signed 32-bit epoch boundaries (1901/2038), and +-180 deg antimeridian MultiPolygon splits.",
        symptom="WGS84 2D distance helpers silently dropped 3D elevation, GPX timestamps hit 1901 int32 wrap artifacts, and +-180 deg polygons split across the antimeridian.",
        bad_ac=None,
        good_ac=None,
        provenance="prism-library Vol.072 Geodesy WGS84 (216e326)",
    ),
)


def _strict_json_loads(line: str) -> Any:
    def _no_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError(f"duplicate JSON key {k!r}")
            obj[k] = v
        return obj

    def _no_const(tok: str) -> Any:
        raise ValueError(f"non-finite JSON constant {tok!r}")

    return json.loads(line, object_pairs_hook=_no_dups, parse_constant=_no_const)


def _check_path_str(path: str | Path) -> Path:
    if isinstance(path, Path):
        raw = os.fspath(path)
    elif type(path) is str:
        raw = path
    else:
        raise ValueError("path must be a string or Path")
    if not raw.strip() or "\x00" in raw:
        raise ValueError("invalid empty or NUL-containing path")
    return Path(raw)


def _anchor_path(path: str | Path) -> Path:
    """Anchor a relative path to an absolute path once without resolving symlinks."""
    fp = _check_path_str(path)
    if not fp.is_absolute():
        if os.name == "nt" and (fp.drive or fp.root):  # pragma: no cover - Windows drive/root relative
            fp = Path(os.path.abspath(os.fspath(fp)))
        else:
            fp = Path(os.getcwd()) / fp
    return fp


def _parse_ledger_text(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for lineno, raw_line in enumerate(text.removeprefix("\ufeff").split("\n"), 1):
        line = raw_line.strip()
        if not line:
            continue
        if len(raw_line.encode("utf-8")) > MAX_RECORD_BYTES:
            raise ValueError(f"ledger line {lineno} exceeds {MAX_RECORD_BYTES}-byte record cap")
        try:
            obj = _strict_json_loads(line)
        except (ValueError, json.JSONDecodeError, RecursionError) as exc:
            raise ValueError(f"ledger line {lineno}: invalid JSON ({exc})") from exc
        errs = _validate_scar_record(obj, context=f"ledger:{lineno}")
        if errs:
            raise ValueError("; ".join(errs))
        records.append(_clone_scar(obj))
        if len(records) > MAX_LEDGER_SCARS:
            raise ValueError(f"ledger exceeds MAX_LEDGER_SCARS ({MAX_LEDGER_SCARS})")
    return records


def _read_ledger_dir_fd(dir_fd: int, name: str, label: Path) -> list[dict[str, Any]]:
    """Read and validate ledger *name* strictly relative to locked *dir_fd* (zero pathname re-resolution)."""
    try:
        st_entry = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise ValueError(f"cannot stat ledger {label}: {exc}") from exc
    if stat.S_ISLNK(st_entry.st_mode):
        raise ValueError(f"ledger path must not be a symlink: {label}")
    if not stat.S_ISREG(st_entry.st_mode):
        raise ValueError(f"ledger path is not a regular file: {label}")

    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise ValueError(f"cannot open ledger {label}: {exc}") from exc

    try:
        st_fd = os.fstat(fd)
        if not stat.S_ISREG(st_fd.st_mode):
            raise ValueError(f"ledger path is not a regular file: {label}")
        if st_fd.st_size > MAX_LEDGER_BYTES:
            raise ValueError(f"ledger {label} exceeds {MAX_LEDGER_BYTES} B cap")
        buf = bytearray()
        limit = MAX_LEDGER_BYTES + 1
        while len(buf) < limit:
            chunk = os.read(fd, min(65536, limit - len(buf)))
            if not chunk:
                break
            buf.extend(chunk)
        if len(buf) > MAX_LEDGER_BYTES:
            raise ValueError(f"ledger {label} exceeds {MAX_LEDGER_BYTES} B cap")
        try:
            text = buf.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError(f"cannot decode ledger {label}: {exc}") from exc
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    return _parse_ledger_text(text.replace("\r\n", "\n").replace("\r", "\n"))


def load_ledger(path: str | Path, *, allow_missing: bool = False) -> list[dict[str, Any]]:
    """Fail-closed reader for a `prism-ac-scar-v1` JSONL scar ledger."""
    fp = _anchor_path(path)
    try:
        st = os.lstat(fp)
    except FileNotFoundError as exc:
        if allow_missing:
            return []
        raise ValueError(f"ledger not found: {fp}") from exc
    except OSError as exc:
        raise ValueError(f"cannot stat ledger {fp}: {exc}") from exc

    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"ledger path must not be a symlink: {fp}")
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"ledger path is not a regular file: {fp}")

    text, _, err = safe_read_regular_file(
        fp,
        max_bytes=MAX_LEDGER_BYTES,
        follow_symlink=False,
        strict_utf8=True,
    )
    if err is not None or text is None:
        raise ValueError(f"cannot read ledger: {err or fp}")

    return _parse_ledger_text(text)


def _shared_domain_diff_summary(
    before_text: str,
    after_text: str,
    diag_before: Mapping[str, Any],
    diag_after: Mapping[str, Any],
) -> tuple[list[str], list[str], dict[str, list[str]]]:
    """Compute per-shared-domain invariants gained/lost and changed formulas via `evidence.diff_releases`."""
    invariants_gained: list[str] = []
    invariants_lost: list[str] = []
    changed_formulas: dict[str, list[str]] = {}
    try:
        doms_before = parse_domains(before_text)
        doms_after = parse_domains(after_text)
    except ValueError:
        return invariants_gained, invariants_lost, changed_formulas

    for dname in sorted(set(doms_before) & set(doms_after)):
        if not (
            diag_before["domains"].get(dname, {}).get("ok")
            and diag_after["domains"].get(dname, {}).get("ok")
        ):
            continue
        _, old_laws = parse(doms_before[dname])
        _, new_laws = parse(doms_after[dname])
        rep = diff_releases(compile_release(old_laws), old_laws, compile_release(new_laws), new_laws, limit=4)
        invariants_gained.extend(rep["invariants"]["gained"])
        invariants_lost.extend(rep["invariants"]["lost"])
        changed_keys = sorted(
            set(rep["formulas"]["added"]) | set(rep["formulas"]["removed"]) | set(rep["formulas"]["changed"])
        )
        if changed_keys:
            changed_formulas[dname] = changed_keys
    return sorted(invariants_gained), sorted(invariants_lost), changed_formulas


def _is_continuous_numeric_probe(finding: Mapping[str, Any], diag: Mapping[str, Any]) -> bool:
    """Return True iff *finding* is purely a continuous-space probe on a numeric algebraic law."""
    if finding.get("code") != "EMPTY_SPACE_HOLES":
        return False
    dname = finding.get("domain")
    if not dname:
        return False
    drep = (diag.get("domains") or {}).get(dname)
    if not isinstance(drep, Mapping) or not drep.get("ok"):
        return False
    outs = drep.get("outputs") or {}
    if not any(st.get("form") in _NUMERIC_LAW_FORMS for st in outs.values()):
        return False
    probes = drep.get("probes") or ()
    if not probes:
        return False
    return not any(
        pr.get("kind") == "cartesian_swap" or bool(pr.get("unknown_holes"))
        for pr in probes
    )


def _check_pair_regression(diag_before: Mapping[str, Any], diag_after: Mapping[str, Any]) -> list[str]:
    """Unified fail-closed regression guard shared by `record_scar` and `verify_scar`."""
    after_fail = diag_after["summary"]["fail_count"]
    if after_fail > 0:
        return [f"good_ac has {after_fail} FAIL finding(s)"]
    before_fail = diag_before["summary"]["fail_count"]
    if before_fail > 0:
        struct_warns = sorted({
            f["code"]
            for f in diag_after["findings"]
            if f["severity"] == "WARN" and not _is_continuous_numeric_probe(f, diag_after)
        })
        if struct_warns:
            return [
                f"after FAIL fix must have 0 discrete/structural WARNs (got {', '.join(struct_warns)})"
            ]
        return []
    before_warn = diag_before["summary"]["warn_count"]
    after_warn = diag_after["summary"]["warn_count"]
    holes_before = diag_before["summary"]["holes"]
    holes_after = diag_after["summary"]["holes"]
    if after_warn > before_warn or holes_after > holes_before:
        return [
            f"regressed warnings/holes (WARN {before_warn}->{after_warn}, holes {holes_before}->{holes_after})"
        ]
    return []


def verify_scar(scar: Mapping[str, Any]) -> dict[str, Any]:
    """Mechanically verify schema integrity and (when present) bad_ac -> good_ac catch/clear."""
    errs = _validate_scar_record(scar, context="verify_scar")
    sid = str(scar.get("id", "")) if isinstance(scar, Mapping) else ""
    sha = str(scar.get("sha256", "")) if isinstance(scar, Mapping) else ""
    if errs:
        return {
            "ok": False,
            "id": sid,
            "sha256": sha,
            "bad_codes": [],
            "good_codes": [],
            "errors": errs,
        }

    bad_ac = scar["bad_ac"]
    good_ac = scar["good_ac"]
    dcode = scar["doctor_code"]

    if bad_ac is None and good_ac is None:
        return {
            "ok": True,
            "id": sid,
            "sha256": sha,
            "bad_codes": [],
            "good_codes": [],
            "errors": [],
        }

    verify_errors: list[str] = []
    if bad_ac.strip() == good_ac.strip():
        verify_errors.append("bad_ac and good_ac are identical")
        return {
            "ok": False,
            "id": sid,
            "sha256": sha,
            "bad_codes": [],
            "good_codes": [],
            "errors": verify_errors,
        }

    rep_bad = diagnose_ac(bad_ac)
    rep_good = diagnose_ac(good_ac)
    bad_codes = sorted({f["code"] for f in rep_bad["findings"]})
    good_codes = sorted({f["code"] for f in rep_good["findings"]})

    verify_errors.extend(_check_pair_regression(rep_bad, rep_good))
    try:
        doms_bad = parse_domains(bad_ac)
    except ValueError:
        doms_bad = {}
    try:
        doms_good = parse_domains(good_ac)
    except ValueError:
        doms_good = {}
    dropped = sorted(set(doms_bad) - set(doms_good))
    if dropped:
        verify_errors.append(f"good_ac dropped domain(s): {', '.join(dropped)}")
    if dcode is not None:
        if dcode not in bad_codes:
            verify_errors.append(f"bad_ac did not trigger doctor_code {dcode!r} (got {bad_codes})")
        if dcode in good_codes:
            verify_errors.append(f"good_ac still triggers doctor_code {dcode!r}")
    else:
        cleared_fail = (
            rep_bad["summary"]["fail_count"] > 0
            and rep_good["summary"]["fail_count"] == 0
        )
        bad_sev = rep_bad["summary"]["fail_count"] + rep_bad["summary"]["warn_count"]
        good_sev = rep_good["summary"]["fail_count"] + rep_good["summary"]["warn_count"]
        invs_gained, _, _ = _shared_domain_diff_summary(bad_ac, good_ac, rep_bad, rep_good)
        if (
            not cleared_fail
            and bad_sev <= good_sev
            and rep_bad["summary"]["holes"] <= rep_good["summary"]["holes"]
            and not invs_gained
        ):
            verify_errors.append("bad_ac did not produce strictly more FAIL/WARN findings, holes, or fewer invariants than good_ac")

    return {
        "ok": not verify_errors,
        "id": sid,
        "sha256": sha,
        "bad_codes": bad_codes,
        "good_codes": good_codes,
        "errors": verify_errors,
    }


def _infer_domain_topology(dsrc: str, drep: Mapping[str, Any], dom_findings: Sequence[Mapping[str, Any]]) -> str:
    if not drep.get("ok"):
        return "all"
    if _EPISTEMIC_PREFIX_RE.search(dsrc):
        return "knowledge_contract"
    outs = drep.get("outputs") or {}
    forms = {st.get("form") for st in outs.values()}
    codes = {f.get("code") for f in dom_findings}
    if any(f in _NUMERIC_LAW_FORMS for f in forms) or "DISCRETE_INT_TRAP" in codes:
        return "numeric_law"
    if "TRIVIAL_CONJUNCTION_THEATER" in codes or "where " in dsrc:
        return "state_gate"
    if forms == {"predicate"} and len(outs) == 1:
        return "state_gate"
    # Detect categorical string enums vs pure boolean cubes from source clauses
    if re.search(r'\bfor\s+[a-z][a-z0-9_]*\s+in\s+\[[^\]]*"', dsrc):
        return "categorical_dispatch"
    if re.search(r"\bfor\s+[a-z][a-z0-9_]*\s+in\s+\[\s*(?:false|true)", dsrc):
        return "bool_cube"
    return "all"


def _infer_contract_topology(text: str, diag: Mapping[str, Any]) -> str:
    if diag["summary"]["domains_ok"] == 0:
        return "all"
    if len(diag["domains"]) > 1:
        if _EPISTEMIC_PREFIX_RE.search(text):
            return "knowledge_contract"
        return "multi_domain"
    dom_name, drep = next(iter(diag["domains"].items()))
    dom_findings = [f for f in diag["findings"] if f.get("domain") == dom_name]
    try:
        dom_src = parse_domains(text).get(dom_name, text)
    except ValueError:
        dom_src = text
    return _infer_domain_topology(dom_src, drep, dom_findings)


def _est_tokens(text: str) -> int:
    """Conservative stdlib BPE token estimator (no third-party tokenizer dependency)."""
    units = 0
    for tok in _TOKEN_UNIT_RE.findall(text):
        if not tok.isascii():
            units += len(tok.encode("utf-8"))
        elif tok[0].isalpha() or (len(tok) > 1 and tok[0] == " " and tok[1].isalpha()):
            units += max(1, math.ceil(len(tok) / 4.0))
        elif tok[0].isspace():
            units += len(tok)
        else:
            units += 1
    return max(math.ceil(len(text.encode("utf-8")) / 4.0), units)


def advise_ac(
    *,
    topology: str = "all",
    text: str | None = None,
    domain: str | None = None,
    ledger_path: str | Path | None = None,
    limit: int = 7,
    max_tokens: int = 450,
) -> dict[str, Any]:
    """Return a compact, deterministic pre-flight hindsight card within `est_tokens <= max_tokens`.

    Token budgeting enforces `est_tokens <= max_tokens` using `_est_tokens()`, a
    conservative stdlib BPE heuristic (accounting for ASCII words, digits,
    punctuation, whitespace, and UTF-8 bytes) without third-party dependencies.
    """
    req_topology = _normalize_topology(topology)
    if type(limit) is not int or not (1 <= limit <= 64):
        raise ValueError("limit must be an integer between 1 and 64")
    if type(max_tokens) is not int or not (64 <= max_tokens <= 8192):
        raise ValueError("max_tokens must be an integer between 64 and 8192")
    if text is not None and type(text) is not str:
        raise ValueError("text must be a string")

    ledger_scars: list[dict[str, Any]] = []
    if ledger_path is not None:
        ledger_scars = load_ledger(ledger_path, allow_missing=False)
        for rec in ledger_scars:
            vrep = verify_scar(rec)
            if not vrep["ok"]:
                raise ValueError(
                    f"ledger scar {rec['id']!r} failed mechanical verification: "
                    f"{'; '.join(vrep['errors'])}"
                )

    # Merge ledger scars ahead of BUILTIN_SCARS, deduplicating by canonical sha256
    merged: list[tuple[bool, int, dict[str, Any]]] = []
    seen_sha: set[str] = set()
    idx_counter = 0
    for rec in ledger_scars:
        if rec["sha256"] not in seen_sha:
            seen_sha.add(rec["sha256"])
            merged.append((True, idx_counter, _clone_scar(rec)))
            idx_counter += 1
    for rec in BUILTIN_SCARS:
        if rec["sha256"] not in seen_sha:
            seen_sha.add(rec["sha256"])
            merged.append((False, idx_counter, _clone_scar(rec)))
            idx_counter += 1

    active_codes: list[str] = []
    inferred_topology = req_topology
    if text is not None:
        diag = diagnose_ac(text, domain=domain)
        if domain is not None:
            unk = next((f for f in diag["findings"] if f["code"] == "UNKNOWN_DOMAIN"), None)
            if unk is not None:
                raise ValueError(f"{unk['message']} {unk['fix']}")
        active_codes = sorted({
            f["code"] for f in diag["findings"]
            if f["code"] != "POSTURE_CALIBRATION"
        })
        if req_topology == "all":
            inferred_topology = _infer_contract_topology(text, diag)

    active_set = set(active_codes)

    def _rank_key(item: tuple[bool, int, dict[str, Any]]) -> tuple[int, int, int, int, int]:
        from_ledger, order_idx, sc = item
        dcode = sc["doctor_code"]
        active_hit = 0 if (dcode is not None and dcode in active_set) else 1
        if inferred_topology == "all":
            topo_rank = 0
        elif sc["topology"] == inferred_topology:
            topo_rank = 0
        elif sc["topology"] == "all":
            topo_rank = 1
        else:
            topo_rank = 2
        ledger_rank = 0 if from_ledger else 1
        mech_rank = 0 if dcode is not None else 1
        return (active_hit, topo_rank, ledger_rank, mech_rank, order_idx)

    # When filtering explicitly by topology with no draft text, keep relevant scars first
    if req_topology != "all" and text is None:
        relevant = [it for it in merged if it[2]["topology"] in (req_topology, "all")]
        pool = relevant if relevant else merged
    else:
        pool = merged

    ranked = sorted(pool, key=_rank_key)
    total_candidates = len(ranked)

    # Pack complete bullets strictly within `max_tokens` using conservative stdlib BPE heuristic
    active_s = ",".join(active_codes) if active_codes else "none"

    def _render(items: list[dict[str, Any]], active_label: str = active_s) -> str:
        hdr = (
            f"PRISM AC HINDSIGHT | topology={inferred_topology} | "
            f"active={active_label} | showing={len(items)}/{total_candidates}"
        )
        lines = [hdr]
        for i, sc in enumerate(items, 1):
            tag = sc["doctor_code"] or "epistemic"
            lines.append(f"{i}. [{sc['id']}] ({tag}): {sc['preflight_rule']}")
        return "\n".join(lines) + "\n"

    active_label = active_s
    if _est_tokens(_render([], active_label)) > max_tokens:
        active_label = f"{len(active_codes)}_codes"

    selected: list[dict[str, Any]] = []
    for _, _, sc in ranked:
        if len(selected) >= limit:
            break
        trial = [*selected, sc]
        if _est_tokens(_render(trial, active_label)) <= max_tokens:
            selected = trial

    card_text = _render(selected, active_label)
    est_tokens = _est_tokens(card_text)

    return {
        "schema": ADVICE_SCHEMA,
        "inferred_topology": inferred_topology,
        "active_codes": active_codes,
        "total_candidates": total_candidates,
        "scars": selected,
        "card_text": card_text,
        "est_tokens": est_tokens,
    }


def _slugify_id(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    if not s or not s[0].isalpha():
        s = "scar_" + s if s else "scar_entry"
    s = s[:64]
    if len(s) < 2:
        s = s + "_1"
    return s


def _check_parent_dir(ledger_path: Path) -> Path:
    parent = ledger_path.parent
    try:
        st_parent = os.lstat(parent)
    except OSError as exc:
        raise ValueError(f"ledger parent directory does not exist: {parent}") from exc
    if stat.S_ISLNK(st_parent.st_mode):
        raise ValueError(f"ledger parent directory must not be a symlink: {parent}")
    if not stat.S_ISDIR(st_parent.st_mode):
        raise ValueError(f"ledger parent is not a directory: {parent}")
    return parent


def _validate_ledger_filename(ledger_path: Path) -> None:
    name = ledger_path.name
    if (
        not name
        or name in (".", "..")
        or os.sep in name
        or (os.altsep is not None and os.altsep in name)
    ):
        raise ValueError(f"invalid ledger filename: {name!r}")
    if unicodedata.normalize("NFC", name).casefold() == _WIN_LOCK_FILENAME:
        raise ValueError(f"invalid ledger filename (reserved lock filename): {name!r}")


@contextmanager
def _ledger_dir_lock(
    parent: Path,
    *,
    timeout: float = _LOCK_TIMEOUT_SEC,
    allow_unlocked: bool = False,
) -> Iterator[tuple[int | None, tuple[int, int] | None]]:
    """Kernel-managed exclusive directory lock for atomic ledger updates.

    - POSIX primary: ``fcntl.flock(dir_fd, LOCK_EX | LOCK_NB)`` directly on the
      parent directory fd (zero lockfiles on disk; immune to APFS NFC/NFD
      equivalence, container PID namespaces, arbitrary pauses, and SIGKILL).
      Fails closed on ``ENOSYS``/``EOPNOTSUPP``/other errors by default.
    - Explicit ``allow_unlocked=True`` opt-out: single-writer sandboxes without
      kernel ``flock`` only (e.g. ``CONFIG_FILE_LOCKING=n`` micro-VMs); unsafe
      for concurrent multi-process writers. Bypasses ``flock`` ONLY on
      ``errno.ENOSYS`` while retaining ``_INPROC_LOCK`` and ``dir_fd``-pinned
      atomic ``os.rename``.
    - Windows: never-unlinked ``.prism_ac_ledger.ac_lock`` with ``msvcrt.locking``.
    """
    if timeout <= 0:
        raise ValueError("lock timeout must be positive")
    if type(allow_unlocked) is not bool:
        raise ValueError("allow_unlocked must be a boolean")
    deadline = time.monotonic() + timeout
    lock_ref = _INPROC_LOCK
    if not lock_ref.acquire(timeout=timeout):
        raise ValueError(f"timed out waiting for ledger directory lock on {parent}")

    try:
        if os.name == "posix":
            if fcntl is None:
                raise ValueError("POSIX ledger locking requires fcntl")
            dflags = (
                os.O_RDONLY
                | getattr(os, "O_CLOEXEC", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_DIRECTORY", 0)
            )
            with _FD_REGISTRY_LOCK:
                try:
                    dir_fd = os.open(os.fspath(parent), dflags)
                except OSError as exc:
                    raise ValueError(f"cannot open ledger directory {parent}: {exc}") from exc
                _ACTIVE_LOCK_FDS.add(dir_fd)

            flocked = False
            try:
                st_dir = os.fstat(dir_fd)
                if not stat.S_ISDIR(st_dir.st_mode):
                    raise ValueError(f"ledger parent is not a directory: {parent}")
                parent_id = (st_dir.st_dev, st_dir.st_ino)
                _verify_parent_inode(parent, parent_id)

                while True:
                    try:
                        fcntl.flock(dir_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        flocked = True
                        break
                    except BlockingIOError:
                        pass
                    except OSError as exc:
                        if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                            pass
                        elif exc.errno == errno.ENOSYS and allow_unlocked:
                            break
                        else:
                            raise ValueError(
                                f"cannot lock ledger directory {parent}: {exc}"
                            ) from exc

                    if time.monotonic() >= deadline:
                        raise ValueError(f"timed out waiting for ledger directory lock on {parent}")
                    time.sleep(0.01)

                # Re-verify parent directory path still points to the locked inode after lock acquisition
                _verify_parent_inode(parent, parent_id)
                yield dir_fd, parent_id
            finally:
                with _FD_REGISTRY_LOCK:
                    if dir_fd in _ACTIVE_LOCK_FDS:
                        if flocked:
                            try:
                                fcntl.flock(dir_fd, fcntl.LOCK_UN)
                            except OSError:
                                pass
                        _ACTIVE_LOCK_FDS.discard(dir_fd)
                        try:
                            os.close(dir_fd)
                        except OSError:
                            pass
        elif os.name == "nt":  # pragma: no cover - Windows byte-range lock
            if msvcrt is None:
                raise ValueError("Windows ledger locking requires msvcrt")
            lock_path = parent / _WIN_LOCK_FILENAME
            try:
                st_l = os.lstat(lock_path)
            except FileNotFoundError:
                st_l = None
            except OSError as exc:
                raise ValueError(f"cannot stat Windows lock file {lock_path}: {exc}") from exc
            if st_l is not None and (stat.S_ISLNK(st_l.st_mode) or not stat.S_ISREG(st_l.st_mode)):
                raise ValueError(f"Windows lock path is not a regular file: {lock_path}")

            lflags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0)
            try:
                lfd = os.open(os.fspath(lock_path), lflags, 0o600)
            except OSError as exc:
                raise ValueError(f"cannot open Windows lock file {lock_path}: {exc}") from exc

            locked = False
            try:
                st_fd = os.fstat(lfd)
                if not stat.S_ISREG(st_fd.st_mode):
                    raise ValueError(f"Windows lock path is not a regular file: {lock_path}")
                try:
                    st_cur = os.lstat(lock_path)
                except OSError as exc:
                    raise ValueError(f"cannot re-stat Windows lock file {lock_path}: {exc}") from exc
                if stat.S_ISLNK(st_cur.st_mode) or not stat.S_ISREG(st_cur.st_mode):
                    raise ValueError(f"Windows lock path changed concurrently: {lock_path}")
                if st_cur.st_ino and st_fd.st_ino and (st_cur.st_dev, st_cur.st_ino) != (st_fd.st_dev, st_fd.st_ino):
                    raise ValueError(f"Windows lock path changed concurrently: {lock_path}")

                retry_errnos = (
                    errno.EACCES,
                    errno.EDEADLK,
                    errno.EAGAIN,
                    getattr(errno, "EWOULDBLOCK", errno.EAGAIN),
                )
                while True:
                    try:
                        os.lseek(lfd, 0, os.SEEK_SET)
                        msvcrt.locking(lfd, msvcrt.LK_NBLCK, 1)
                        locked = True
                        break
                    except OSError as exc:
                        if exc.errno not in retry_errnos:
                            raise ValueError(
                                f"cannot lock Windows ledger lock {lock_path}: {exc}"
                            ) from exc
                    if time.monotonic() >= deadline:
                        raise ValueError(f"timed out waiting for Windows ledger lock {lock_path}")
                    time.sleep(0.01)

                _check_parent_dir(lock_path)
                try:
                    st_post = os.lstat(lock_path)
                except OSError as exc:
                    raise ValueError(f"cannot verify Windows lock file {lock_path}: {exc}") from exc
                if stat.S_ISLNK(st_post.st_mode) or not stat.S_ISREG(st_post.st_mode):
                    raise ValueError(f"Windows lock path changed concurrently: {lock_path}")
                if st_post.st_ino and st_fd.st_ino and (st_post.st_dev, st_post.st_ino) != (st_fd.st_dev, st_fd.st_ino):
                    raise ValueError(f"Windows lock path changed concurrently: {lock_path}")
                yield None, None
            finally:
                if locked:
                    try:
                        os.lseek(lfd, 0, os.SEEK_SET)
                        msvcrt.locking(lfd, msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                try:
                    os.close(lfd)
                except OSError:
                    pass
        else:  # pragma: no cover - unsupported OS
            raise ValueError(f"unsupported platform for ledger locking: {os.name}")
    finally:
        lock_ref.release()


def _verify_parent_inode(parent: Path, expected_parent_id: tuple[int, int] | None) -> None:
    if expected_parent_id is None:
        return
    try:
        st_cur = os.lstat(parent)
    except OSError as exc:
        raise ValueError(f"ledger parent directory disappeared: {parent}") from exc
    if stat.S_ISLNK(st_cur.st_mode) or (st_cur.st_dev, st_cur.st_ino) != expected_parent_id:
        raise ValueError(f"ledger parent directory changed concurrently: {parent}")


def _serialize_scar_jsonl(rec: Mapping[str, Any]) -> str:
    """Serialize a scar record as a compact UTF-8 JSONL line (escaping U+2028/U+2029)."""
    return (
        json.dumps(
            rec,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _build_pr_snippet(scar: Mapping[str, Any], delta: Mapping[str, Any]) -> str:
    jsonl_line = _serialize_scar_jsonl(scar)
    cleared = delta.get("cleared_codes") or ["none"]
    is_verified = (
        bool(delta.get("verified", True))
        and scar.get("bad_ac") is not None
        and scar.get("good_ac") is not None
    )
    delta_label = "Verified Delta" if is_verified else "Unverified Delta (epistemic)"
    return (
        f"### Prism `.ac` Hindsight Scar: `{scar['id']}`\n"
        f"- **Topology:** `{scar['topology']}` | **Doctor code:** `{scar['doctor_code'] or 'epistemic'}`\n"
        f"- **Rule:** {scar['preflight_rule']}\n"
        f"- **{delta_label}:** {delta['before_verdict']} -> {delta['after_verdict']} "
        f"(cleared={cleared}, holes {delta['holes_before']}->{delta['holes_after']})\n"
        f"```json\n{jsonl_line}\n```\n"
    )


def _atomic_write_ledger(
    ledger_path: Path,
    records: list[dict[str, Any]],
    *,
    dir_fd: int | None = None,
    expected_parent_id: tuple[int, int] | None = None,
) -> None:
    ledger_path = _anchor_path(ledger_path)
    parent = _check_parent_dir(ledger_path)
    _verify_parent_inode(parent, expected_parent_id)

    if len(records) > MAX_LEDGER_SCARS:
        raise ValueError(f"ledger exceeds MAX_LEDGER_SCARS ({MAX_LEDGER_SCARS})")

    encoded_lines: list[bytes] = []
    for rec in records:
        line_str = _serialize_scar_jsonl(rec)
        line_bytes = line_str.encode("utf-8")
        if len(line_bytes) > MAX_RECORD_BYTES:
            raise ValueError(f"scar record {rec['id']!r} exceeds {MAX_RECORD_BYTES}-byte line cap")
        encoded_lines.append(line_bytes)

    payload = b"\n".join(encoded_lines) + (b"\n" if encoded_lines else b"")
    if len(payload) > MAX_LEDGER_BYTES:
        raise ValueError(f"ledger exceeds MAX_LEDGER_BYTES ({MAX_LEDGER_BYTES})")

    use_dir_fd = dir_fd is not None and _SUPPORTS_DIR_FD
    fd = -1
    tmp_name = ""
    tmp_path: Path | None = None
    tmp_created = False
    replaced = False
    try:
        if use_dir_fd:
            open_flags = (
                os.O_CREAT
                | os.O_EXCL
                | os.O_WRONLY
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_CLOEXEC", 0)
            )
            for _ in range(16):
                cand = f".ac_scars_{secrets.token_hex(8)}.tmp"
                try:
                    fd = os.open(cand, open_flags, 0o600, dir_fd=dir_fd)
                    tmp_name = cand
                    tmp_created = True
                    break
                except FileExistsError:
                    continue
            if not tmp_created:
                raise ValueError(f"could not create unique temporary ledger file in {parent}")
            tmp_path = parent / tmp_name
        else:
            fd, full_tmp = tempfile.mkstemp(
                dir=os.fspath(parent),
                prefix=".ac_scars_",
                suffix=".tmp",
            )
            tmp_path = Path(full_tmp)
            tmp_name = tmp_path.name
            tmp_created = True

        if hasattr(os, "fchmod"):
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
        fh = os.fdopen(fd, "wb")
        fd = -1
        with fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        _verify_parent_inode(parent, expected_parent_id)
        try:
            st_dest = (
                os.stat(ledger_path.name, dir_fd=dir_fd, follow_symlinks=False)
                if use_dir_fd
                else os.lstat(ledger_path)
            )
        except FileNotFoundError:
            st_dest = None
        except OSError as exc:
            raise ValueError(f"cannot stat ledger {ledger_path}: {exc}") from exc
        if st_dest is not None:
            if stat.S_ISLNK(st_dest.st_mode):
                raise ValueError(f"ledger path must not be a symlink: {ledger_path}")
            if not stat.S_ISREG(st_dest.st_mode):
                raise ValueError(f"ledger path is not a regular file: {ledger_path}")
        if use_dir_fd:
            os.rename(tmp_name, ledger_path.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        else:
            assert tmp_path is not None
            os.replace(tmp_path, ledger_path)
        replaced = True
        if dir_fd is not None:
            try:
                os.fsync(dir_fd)
            except OSError:
                pass
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_created and not replaced:
            try:
                if use_dir_fd:
                    os.unlink(tmp_name, dir_fd=dir_fd)
                elif tmp_path is not None:
                    os.unlink(tmp_path)
            except OSError:
                pass


def record_scar(
    *,
    before_text: str,
    after_text: str,
    title: str,
    preflight_rule: str,
    ledger_path: str | Path,
    scar_id: str | None = None,
    topology: str = "all",
    tags: Sequence[str] = (),
    symptom: str | None = None,
    provenance: str = "local",
    allow_unverified: bool = False,
    allow_unlocked: bool = False,
) -> dict[str, Any]:
    """Mechanically diff (before_text, after_text), verify improvement, and atomically record a scar.

    Pass ``allow_unlocked=True`` ONLY inside single-writer sandboxes without kernel
    ``flock`` (e.g. ``CONFIG_FILE_LOCKING=n`` micro-VMs); it bypasses ``flock`` only on
    ``errno.ENOSYS`` and is unsafe for concurrent multi-process writers.
    """
    if type(allow_unlocked) is not bool:
        raise ValueError("allow_unlocked must be a boolean")
    if type(before_text) is not str or type(after_text) is not str:
        raise ValueError("before_text and after_text must be strings")
    before_norm = before_text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    after_norm = after_text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not (1 <= len(before_norm) <= MAX_SNIPPET_CHARS) or "\x00" in before_norm:
        raise ValueError(f"before_text must be 1..{MAX_SNIPPET_CHARS} chars without NUL")
    if not (1 <= len(after_norm) <= MAX_SNIPPET_CHARS) or "\x00" in after_norm:
        raise ValueError(f"after_text must be 1..{MAX_SNIPPET_CHARS} chars without NUL")
    if before_norm.strip() == after_norm.strip():
        raise ValueError("before_text and after_text must differ")

    norm_topology = _normalize_topology(topology)
    raw_fp = _check_path_str(ledger_path)
    _validate_ledger_filename(raw_fp)
    fp = _anchor_path(raw_fp)
    _validate_ledger_filename(fp)
    parent = _check_parent_dir(fp)

    diag_before = diagnose_ac(before_norm)
    diag_after = diagnose_ac(after_norm)
    if diag_after["summary"]["fail_count"] > 0:
        first_fail = next(
            (f["message"] for f in diag_after["findings"] if f["severity"] == "FAIL"),
            "parse/compile failure",
        )
        raise ValueError(f"after_text has FAIL findings ({first_fail}); fix before recording scar")

    try:
        doms_before = parse_domains(before_norm)
    except ValueError:
        doms_before = {}
    try:
        doms_after = parse_domains(after_norm)
    except ValueError:
        doms_after = {}
    dropped_domains = sorted(set(doms_before) - set(doms_after))
    if dropped_domains and not allow_unverified:
        raise ValueError(
            f"after_text dropped domain(s) {', '.join(dropped_domains)}; fix domains in place instead of deleting them"
        )

    before_codes_list = [
        f["code"] for f in diag_before["findings"]
        if f["code"] != "POSTURE_CALIBRATION"
    ]
    after_codes_list = [
        f["code"] for f in diag_after["findings"]
        if f["code"] != "POSTURE_CALIBRATION"
    ]
    before_codes_set = set(before_codes_list)
    after_codes_set = set(after_codes_list)
    cleared_codes = sorted(before_codes_set - after_codes_set)

    holes_before = diag_before["summary"]["holes"]
    holes_after = diag_after["summary"]["holes"]
    holes_closed = max(0, holes_before - holes_after)

    # Per-shared-domain semantic diff via evidence.diff_releases (no duplicated diff logic)
    invariants_gained, invariants_lost, changed_formulas = _shared_domain_diff_summary(
        before_norm, after_norm, diag_before, diag_after
    )

    before_fail = diag_before["summary"]["fail_count"]
    before_sev = before_fail + diag_before["summary"]["warn_count"]
    after_sev = diag_after["summary"]["fail_count"] + diag_after["summary"]["warn_count"]
    if not allow_unverified:
        reg_errs = _check_pair_regression(diag_before, diag_after)
        if reg_errs:
            raise ValueError("; ".join(reg_errs))
    improved = (
        bool(cleared_codes)
        or holes_closed > 0
        or bool(invariants_gained)
        or (before_sev > after_sev)
    )
    if not improved and not allow_unverified:
        raise ValueError(
            "no measurable improvement between before_text and after_text "
            "(no finding cleared, no invariant gained, no empty-space hole closed); "
            "pass allow_unverified=True to record an epistemic/prose catch"
        )

    # Choose canonical cleared doctor_code (guaranteed present in before and absent in after)
    chosen_code: str | None = None
    for cand in _DOCTOR_CODE_PRIORITY:
        if cand in cleared_codes:
            chosen_code = cand
            break
    if chosen_code is None and cleared_codes:
        chosen_code = cleared_codes[0]

    # Auto-infer topology if caller kept default "all"
    final_topology = (
        _infer_contract_topology(after_norm, diag_after)
        if norm_topology == "all"
        else norm_topology
    )

    if isinstance(tags, (str, bytes, bytearray)):
        raise ValueError("tags must be a sequence of tag strings, not a bare string")
    raw_tags = list(tags)
    if any(type(t) is not str or not t.strip() for t in raw_tags):
        raise ValueError("every tag must be a non-empty string")
    norm_tags = sorted({t.strip().lower() for t in raw_tags})
    if not norm_tags:
        norm_tags = [final_topology]

    final_id = scar_id if scar_id is not None else _slugify_id(title)
    if symptom is not None:
        final_symptom = symptom
    else:
        parts = []
        if cleared_codes:
            parts.append("Cleared " + ", ".join(cleared_codes))
        if holes_closed > 0:
            parts.append(f"closed {holes_closed} empty-space hole(s)")
        if invariants_gained:
            parts.append(f"gained {len(invariants_gained)} invariant(s)")
        if not parts:
            parts.append("Recorded manual/epistemic refinement")
        final_symptom = ("; ".join(parts) + ".")[:240]

    scar = {
        "schema": SCAR_SCHEMA,
        "id": final_id,
        "title": title,
        "topology": final_topology,
        "tags": norm_tags,
        "doctor_code": chosen_code,
        "preflight_rule": preflight_rule,
        "symptom": final_symptom,
        "bad_ac": before_norm,
        "good_ac": after_norm,
        "provenance": provenance,
        "sha256": "",
    }
    scar["sha256"] = _compute_scar_sha256(scar)
    errs = _validate_scar_record(scar, context="record_scar")
    if errs:
        raise ValueError("; ".join(errs))

    vrep = verify_scar(scar)
    if not vrep["ok"]:
        if not allow_unverified:
            raise ValueError("recorded scar failed self-verification: " + "; ".join(vrep["errors"]))
        # Under allow_unverified=True, downgrade non-verifying pairs to epistemic records so
        # `hindsight verify --ledger` never breaks on an unverified/renamed-domain entry.
        scar["doctor_code"] = None
        scar["bad_ac"] = None
        scar["good_ac"] = None
        scar["sha256"] = _compute_scar_sha256(scar)
        errs2 = _validate_scar_record(scar, context="record_scar")
        if errs2:
            raise ValueError("; ".join(errs2))

    delta = {
        "verified": bool(vrep["ok"]) and scar["bad_ac"] is not None and scar["good_ac"] is not None,
        "before_verdict": diag_before["verdict"],
        "after_verdict": diag_after["verdict"],
        "cleared_codes": cleared_codes,
        "holes_before": holes_before,
        "holes_after": holes_after,
        "holes_closed": holes_closed,
        "invariants_gained": invariants_gained,
        "invariants_lost": invariants_lost,
        "changed_formulas": changed_formulas,
    }

    with _ledger_dir_lock(parent, allow_unlocked=allow_unlocked) as (dir_fd, parent_id):
        _verify_parent_inode(parent, parent_id)
        if dir_fd is not None and _SUPPORTS_DIR_FD:
            existing = _read_ledger_dir_fd(dir_fd, fp.name, fp)
        else:
            existing = load_ledger(fp, allow_missing=True)
        existing_match = next((r for r in existing if r["sha256"] == scar["sha256"]), None)
        if existing_match is not None:
            persisted = _clone_scar(existing_match)
            return {
                "recorded": False,
                "duplicate": True,
                "scar": persisted,
                "delta": delta,
                "pr_snippet": _build_pr_snippet(persisted, delta),
            }

        _atomic_write_ledger(
            fp,
            [*existing, scar],
            dir_fd=dir_fd,
            expected_parent_id=parent_id,
        )
    persisted = _clone_scar(scar)
    return {
        "recorded": True,
        "duplicate": False,
        "scar": persisted,
        "delta": delta,
        "pr_snippet": _build_pr_snippet(persisted, delta),
    }


def _is_harvest_excluded_dir(cur_dir: Path) -> bool:
    name = cur_dir.name
    if name in ("", ".", ".."):
        name = Path(os.path.abspath(os.fspath(cur_dir))).name
    if (
        name.casefold() in _HARVEST_SKIP_DIRS
        or (name.startswith(".") and name not in (".", ".."))
        or name.casefold() in _HARVEST_PACKAGE_DIRS
    ):
        return True
    for marker in ("pyvenv.cfg", "conda-meta"):
        try:
            os.lstat(cur_dir / marker)
            return True
        except OSError:
            pass
    return False


def _collect_harvest_candidates(
    paths: Sequence[str | Path],
    *,
    max_files: int = MAX_HARVEST_FILES,
) -> tuple[list[tuple[str, Path]], list[str], bool]:
    """Streaming bounded-memory `os.scandir` walk selecting the top-`max_files` lexicographical `.ac` inodes.

    Never materializes full directory filename lists; retains at most ``max_files``
    candidates/inodes and a bounded sorted frontier of ``_MAX_HARVEST_DIRS`` directories,
    producing order-independent deterministic selection across any `os.scandir` permutation.
    Rejects symlinks, Windows reparse points, skip/package dirs, and virtualenvs
    uniformly on both explicit roots and discovered entries.
    """
    kept_by_key: dict[str, tuple[Path, tuple[int, int] | None]] = {}
    inode_to_key: dict[tuple[int, int], str] = {}
    worst_key: str | None = None
    unreadable: list[str] = []
    unreadable_seen: set[str] = set()
    visited_dirs: set[tuple[int, int]] = set()
    pending_dirs: list[tuple[str, Path, tuple[int, int] | None]] = []
    pending_keys: set[str] = set()
    pending_by_inode: dict[tuple[int, int], tuple[str, Path]] = {}
    dirs_visited = 0
    truncated = False

    def _note_unreadable(entry: str) -> None:
        if entry not in unreadable_seen and len(unreadable) < _MAX_HARVEST_UNREADABLE:
            unreadable_seen.add(entry)
            unreadable.append(entry)

    def _consider_file(fp: Path, st_obj: os.stat_result) -> None:
        nonlocal worst_key, truncated
        key = fp.as_posix()
        if key in kept_by_key:
            return
        inode_key = (st_obj.st_dev, st_obj.st_ino) if st_obj.st_ino else None
        if inode_key is not None and inode_key in inode_to_key:
            old_key = inode_to_key[inode_key]
            if key < old_key:
                del kept_by_key[old_key]
                kept_by_key[key] = (fp, inode_key)
                inode_to_key[inode_key] = key
                if worst_key == old_key:
                    worst_key = max(kept_by_key)
            return
        if len(kept_by_key) < max_files:
            kept_by_key[key] = (fp, inode_key)
            if inode_key is not None:
                inode_to_key[inode_key] = key
            if worst_key is None or key > worst_key:
                worst_key = key
            return
        truncated = True
        if worst_key is not None and key < worst_key:
            _, evicted_inode = kept_by_key.pop(worst_key)
            if evicted_inode is not None:
                inode_to_key.pop(evicted_inode, None)
            kept_by_key[key] = (fp, inode_key)
            if inode_key is not None:
                inode_to_key[inode_key] = key
            worst_key = max(kept_by_key)

    def _enqueue_dir(dpath: Path, st_obj: os.stat_result) -> None:
        nonlocal truncated
        if _is_harvest_excluded_dir(dpath):
            return
        key = dpath.as_posix()
        if key in pending_keys:
            return
        inode_key = (st_obj.st_dev, st_obj.st_ino) if st_obj.st_ino else None
        if inode_key is not None and inode_key in visited_dirs:
            return
        if inode_key is not None and inode_key in pending_by_inode:
            old_key, _ = pending_by_inode[inode_key]
            if key < old_key:
                idx = bisect.bisect_left(pending_dirs, (old_key,))  # type: ignore[type-var]
                if idx < len(pending_dirs) and pending_dirs[idx][0] == old_key:
                    pending_dirs.pop(idx)
                pending_keys.discard(old_key)
                bisect.insort(pending_dirs, (key, dpath, inode_key))
                pending_keys.add(key)
                pending_by_inode[inode_key] = (key, dpath)
            return
        remaining = _MAX_HARVEST_DIRS - dirs_visited
        if remaining <= 0:
            truncated = True
            return
        if len(pending_dirs) < remaining:
            bisect.insort(pending_dirs, (key, dpath, inode_key))
            pending_keys.add(key)
            if inode_key is not None:
                pending_by_inode[inode_key] = (key, dpath)
            return
        truncated = True
        if key < pending_dirs[-1][0]:
            ev_key, _, ev_inode = pending_dirs.pop()
            pending_keys.discard(ev_key)
            if ev_inode is not None:
                pending_by_inode.pop(ev_inode, None)
            bisect.insort(pending_dirs, (key, dpath, inode_key))
            pending_keys.add(key)
            if inode_key is not None:
                pending_by_inode[inode_key] = (key, dpath)

    for raw_p in paths:
        if isinstance(raw_p, (bytes, bytearray)):
            _note_unreadable(repr(raw_p))
            continue
        raw_s = os.fspath(raw_p) if isinstance(raw_p, Path) else raw_p
        if not isinstance(raw_s, str) or not raw_s.strip() or "\x00" in raw_s:
            _note_unreadable(repr(raw_p))
            continue
        p = Path(raw_s)
        try:
            st_root = p.lstat()
        except (OSError, ValueError):
            _note_unreadable(str(raw_p))
            continue

        if stat.S_ISLNK(st_root.st_mode) or getattr(st_root, "st_reparse_tag", 0) != 0:
            _note_unreadable(f"{raw_p} (symlink/reparse point not allowed)")
            continue
        if stat.S_ISREG(st_root.st_mode):
            if p.suffix.lower() != ".ac":
                continue
            _consider_file(p, st_root)
        elif stat.S_ISDIR(st_root.st_mode):
            _enqueue_dir(p, st_root)
        else:
            _note_unreadable(f"{raw_p} (not a regular file or directory)")

    while pending_dirs and dirs_visited < _MAX_HARVEST_DIRS:
        cur_key, cur_dir, cur_inode = pending_dirs.pop(0)
        pending_keys.discard(cur_key)
        if cur_inode is not None:
            pending_by_inode.pop(cur_inode, None)
            if cur_inode in visited_dirs:
                continue
            visited_dirs.add(cur_inode)
        dirs_visited += 1
        if _is_harvest_excluded_dir(cur_dir):
            continue
        try:
            scandir_it = os.scandir(cur_dir)
        except OSError as exc:
            _note_unreadable(f"{cur_dir} ({type(exc).__name__})")
            continue
        with scandir_it:
            try:
                for entry in scandir_it:
                    try:
                        if entry.is_symlink():
                            continue
                        st_l = entry.stat(follow_symlinks=False)
                        if st_l.st_ino == 0:
                            st_l = os.lstat(entry.path)
                    except (OSError, ValueError):
                        _note_unreadable(entry.path)
                        continue
                    if stat.S_ISLNK(st_l.st_mode) or getattr(st_l, "st_reparse_tag", 0) != 0:
                        continue
                    if stat.S_ISDIR(st_l.st_mode):
                        _enqueue_dir(Path(entry.path), st_l)
                    elif stat.S_ISREG(st_l.st_mode):
                        if Path(entry.name).suffix.lower() != ".ac":
                            continue
                        _consider_file(Path(entry.path), st_l)
            except OSError as exc:
                _note_unreadable(f"{cur_dir} ({type(exc).__name__})")

    ordered = [(key, kept_by_key[key][0]) for key in sorted(kept_by_key)]
    return ordered, unreadable, truncated


def harvest_patterns(
    paths: Sequence[str | Path],
    *,
    max_files: int = MAX_HARVEST_FILES,
) -> dict[str, Any]:
    """Read-only bounded-memory corpus harvester over `.ac` files producing deterministic shape stats.

    Streams directory entries via `os.scandir` and retains only the lexicographically
    smallest ``max_files`` distinct `.ac` inodes in memory (setting ``truncated=True``
    and ``files_total_found=len(candidates)`` when more exist or ``_MAX_HARVEST_DIRS``
    is exceeded; rendered as ``files=N/N+`` by ``format_harvest_report``).
    """
    if isinstance(paths, (str, bytes, bytearray, Path)):
        raise ValueError("paths must be a sequence of path strings/Path objects, not a bare str/bytes/Path")
    if type(max_files) is not int or not (1 <= max_files <= MAX_HARVEST_FILES):
        raise ValueError(f"max_files must be an integer between 1 and {MAX_HARVEST_FILES}")

    selected, unreadable, truncated = _collect_harvest_candidates(paths, max_files=max_files)
    unreadable_seen: set[str] = set(unreadable)
    files_total_found = len(selected)

    files_scanned = 0
    files_ok = 0
    files_failed = 0
    domains_total = 0
    domains_ok = 0
    domains_failed = 0
    laws_total = 0
    records_total = 0
    topology_counts: dict[str, int] = {}
    posture_counts: dict[str, int] = {}
    finding_code_counts: dict[str, int] = {}
    axis_arity_histogram: dict[str, int] = {}
    clean_templates: list[dict[str, Any]] = []
    seen_open_inodes: set[tuple[int, int]] = set()

    for fpath, fp in selected:
        text, open_inode, err = safe_read_regular_file(
            fp,
            max_bytes=MAX_AC_FILE_BYTES,
            follow_symlink=False,
            strict_utf8=True,
        )
        if err is not None or text is None:
            entry = err or str(fp)
            if entry not in unreadable_seen and len(unreadable) < _MAX_HARVEST_UNREADABLE:
                unreadable_seen.add(entry)
                unreadable.append(entry)
            continue
        if open_inode is not None and open_inode[1]:
            if open_inode in seen_open_inodes:
                continue
            seen_open_inodes.add(open_inode)
        files_scanned += 1
        diag = diagnose_ac(text)
        if diag["verdict"] == "FAIL":
            files_failed += 1
        else:
            files_ok += 1
        domains_total += len(diag["domains"])
        domains_ok += sum(1 for d in diag["domains"].values() if d["ok"])
        domains_failed += sum(1 for d in diag["domains"].values() if not d["ok"])
        laws_total += diag["summary"]["laws"]
        records_total += diag["summary"]["records"]

        try:
            dom_srcs = parse_domains(text)
        except ValueError:
            dom_srcs = {}

        for f in diag["findings"]:
            code = f["code"]
            finding_code_counts[code] = finding_code_counts.get(code, 0) + 1

        for dname, drep in sorted(diag["domains"].items()):
            dom_findings = [f for f in diag["findings"] if f.get("domain") == dname]
            dsrc = dom_srcs.get(dname, text)
            topo = _infer_domain_topology(dsrc, drep, dom_findings)
            topology_counts[topo] = topology_counts.get(topo, 0) + 1
            if not drep["ok"]:
                continue

            sens = drep.get("axis_sensitivity") or {}
            arity_key = str(len(sens))
            axis_arity_histogram[arity_key] = axis_arity_histogram.get(arity_key, 0) + 1

            outs = drep.get("outputs") or {}
            for st in outs.values():
                pos = st["posture"]
                posture_counts[pos] = posture_counts.get(pos, 0) + 1

            has_warn_or_fail = any(f["severity"] in ("FAIL", "WARN") for f in dom_findings)
            if not has_warn_or_fail and len(drep.get("probes") or ()) == 0 and len(sens) >= 2:
                clean_templates.append({
                    "path": fpath,
                    "domain": dname,
                    "topology": topo,
                    "laws": drep["laws"],
                    "records": drep["records"],
                    "axes": sorted(sens.keys()),
                    "outputs": sorted(outs.keys()),
                })

    clean_templates.sort(key=lambda item: (-item["records"], item["domain"], item["path"]))

    return {
        "files_scanned": files_scanned,
        "files_total_found": files_total_found,
        "files_ok": files_ok,
        "files_failed": files_failed,
        "truncated": truncated,
        "domains_total": domains_total,
        "domains_ok": domains_ok,
        "domains_failed": domains_failed,
        "laws_total": laws_total,
        "records_total": records_total,
        "topology_counts": dict(sorted(topology_counts.items())),
        "posture_counts": dict(sorted(posture_counts.items())),
        "finding_code_counts": dict(sorted(finding_code_counts.items())),
        "axis_arity_histogram": dict(sorted(axis_arity_histogram.items(), key=lambda kv: int(kv[0]))),
        "top_clean_templates": clean_templates[:8],
        "unreadable": sorted(dict.fromkeys(unreadable)),
    }


def format_harvest_report(report: Mapping[str, Any]) -> str:
    """Render a compact plain-text corpus harvest summary."""
    total_label = f"{report['files_total_found']}+" if report.get("truncated") else f"{report['files_total_found']}"
    lines = [
        f"PRISM AC HARVEST | files={report['files_scanned']}/{total_label} "
        f"| domains={report['domains_total']} (ok={report['domains_ok']}, fail={report['domains_failed']}) "
        f"| laws={report['laws_total']} | records={report['records_total']}"
    ]
    if report.get("topology_counts"):
        topos = ", ".join(f"{k}={v}" for k, v in report["topology_counts"].items())
        lines.append(f"  topologies: {topos}")
    if report.get("posture_counts"):
        postures = ", ".join(f"{k}={v}" for k, v in report["posture_counts"].items())
        lines.append(f"  postures: {postures}")
    if report.get("axis_arity_histogram"):
        arities = ", ".join(f"{k}D={v}" for k, v in report["axis_arity_histogram"].items())
        lines.append(f"  axis_arity: {arities}")
    if report.get("finding_code_counts"):
        finds = ", ".join(f"{k}={v}" for k, v in report["finding_code_counts"].items())
        lines.append(f"  findings: {finds}")
    if report.get("top_clean_templates"):
        lines.append(f"  clean_templates ({len(report['top_clean_templates'])}):")
        for tpl in report["top_clean_templates"]:
            lines.append(
                f"    - {tpl['domain']} [{tpl['topology']}, {len(tpl['axes'])}D, "
                f"laws={tpl['laws']}, recs={tpl['records']}] ({tpl['path']})"
            )
    if report.get("unreadable"):
        lines.append(f"  unreadable ({len(report['unreadable'])}): {', '.join(report['unreadable'][:5])}")
    return "\n".join(lines) + "\n"
