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

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_sorted as _anchors_to_events,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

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
