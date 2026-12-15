"""Prism Tier-210 zero-dependency skeleton extractors (#1032-#1036 -> 1,036 Universal Languages, Prism v25.7):
1. C-- Portable Compiler Intermediate Language (.c--, #1032)
2. Maxima CAS / Octave / Julia Pluto Notebooks (.max/.oct/.pluto, #1033)
3. LDAP Schema & ASN.1 OID Registry Specs (.ldap/.oid, #1034)
4. Salesforce Visualforce Pages & Oracle PL/SQL Libraries (.vfp/.pll, #1035)
5. Standalone Elixir Modules & Wolfram Language Tests (.elixir/.wlt, #1036)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "CMINUSMINUS_SUFFIXES",
    "CAS_MAXIMA_PLUTO_SUFFIXES",
    "LDAP_OID_SPEC_SUFFIXES",
    "VFP_PLSQL_PLL_SUFFIXES",
    "ELIXIR_WLT_SUFFIXES",
    "extract_cminusminus_skeleton",
    "extract_cas_maxima_pluto_skeleton",
    "extract_ldap_oid_spec_skeleton",
    "extract_vfp_plsql_pll_skeleton",
    "extract_elixir_wlt_skeleton",
]

CMINUSMINUS_SUFFIXES: frozenset[str] = frozenset({
    ".c--",
})

CAS_MAXIMA_PLUTO_SUFFIXES: frozenset[str] = frozenset({
    ".max", ".oct", ".pluto",
})

LDAP_OID_SPEC_SUFFIXES: frozenset[str] = frozenset({
    ".ldap", ".oid",
})

VFP_PLSQL_PLL_SUFFIXES: frozenset[str] = frozenset({
    ".vfp", ".pll",
})

ELIXIR_WLT_SUFFIXES: frozenset[str] = frozenset({
    ".elixir", ".wlt",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_CMM_RX = re.compile(
    r"^\s*(?:(import|export)\s+([A-Za-z0-9_.,\s]+);|(section)\s+\"([^\"]+)\"|([A-Za-z_]\w*)\s*\([^)]*\)\s*\{)"
)
_CAS_RX = re.compile(
    r"^\s*(?:#\s*╔═╡\s*([0-9a-fA-F-]+)|function\s+(?:[^=]+=\s*)?([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*\([^)]*\)\s*:=)"
)
_LDAP_RX = re.compile(
    r"^\s*(?:(attributetype|objectclass|objectidentifier|dn)\s*[:(]?\s*([A-Za-z0-9_.,=-]+)|([0-9]+(?:\.[0-9]+)+)\s+([A-Za-z0-9_.-]+))",
    re.I,
)
_VFP_RX = re.compile(
    r"^\s*(?:<apex:(page|component|form|pageBlock|actionFunction)\b[^>]*|"
    r"(?:CREATE\s+(?:OR\s+REPLACE\s+)?)?(PACKAGE(?:\s+BODY)?|PROCEDURE|FUNCTION|TRIGGER)\s+([A-Za-z_][\w.$]*))",
    re.I,
)
_EXWLT_RX = re.compile(
    r"^\s*(?:(defmodule|defprotocol|defimpl|def|defp|defmacro)\s+([A-Za-z0-9_.?!]+)|(VerificationTest|BeginTestSection)\s*\[)"
)


def extract_cminusminus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CMM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"sec_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "func", f"proc_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, "cmm", anchors, band)


def extract_cas_maxima_pluto_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "max"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CAS_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"cell_{_slug(m.group(1)[:12])}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"fn_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"def_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_ldap_oid_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ldap"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _LDAP_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "const", f"oid_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_vfp_plsql_pll_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vfp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VFP_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"apex_{m.group(1).lower()}_L{i}", ln))
            else:
                kw = m.group(2).lower().replace(" ", "_")
                kind = "class" if kw.startswith("package") else "func"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_elixir_wlt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "elixir"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _EXWLT_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) in ("defmodule", "defprotocol", "defimpl") else "func"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"test_{_slug(m.group(3))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
