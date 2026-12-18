"""Prism Tier-211 zero-dependency skeleton extractors (#1037-#1041 -> 1,041 Universal Languages, Prism v25.8):
1. Raku / Perl 6 Scripts & Test Suites (.pl6/.rakutest, #1037)
2. Puppet EPP Templates & Salt/Ansible Specs (.epp/.salt/.ansible, #1038)
3. Borgo, Myrddin, Chapel & SISAL Systems Source (.borgo/.myr/.chapel/.sisal, #1039)
4. Nim Config, Foreman Proc & Systemd Unit Specs (.nimcfg/.foreman/.systemd, #1040)
5. VASP CONTCAR Geometry & Turbomole Quantum Chem (.contcar/.turbomole, #1041)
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
    "RAKU_PL6_TEST_SUFFIXES",
    "PUPPET_EPP_OPS_SUFFIXES",
    "BORGO_MYR_CHAPEL_SUFFIXES",
    "NIMCFG_SYSTEMD_SUFFIXES",
    "CONTCAR_TURBOMOLE_SUFFIXES",
    "extract_raku_pl6_test_skeleton",
    "extract_puppet_epp_ops_skeleton",
    "extract_borgo_myr_chapel_skeleton",
    "extract_nimcfg_systemd_skeleton",
    "extract_contcar_turbomole_skeleton",
]

RAKU_PL6_TEST_SUFFIXES: frozenset[str] = frozenset({
    ".pl6", ".rakutest",
})

PUPPET_EPP_OPS_SUFFIXES: frozenset[str] = frozenset({
    ".epp", ".salt", ".ansible",
})

BORGO_MYR_CHAPEL_SUFFIXES: frozenset[str] = frozenset({
    ".borgo", ".myr", ".chapel", ".sisal",
})

NIMCFG_SYSTEMD_SUFFIXES: frozenset[str] = frozenset({
    ".nimcfg", ".foreman", ".systemd",
})

CONTCAR_TURBOMOLE_SUFFIXES: frozenset[str] = frozenset({
    ".contcar", ".turbomole",
})


_RAKU_RX = re.compile(
    r"^\s*(?:(use|need|unit\s+module)\s+([A-Za-z0-9_:-]+)|"
    r"(?:our|my|multi|proto)?\s*(class|role|grammar|module|enum|subset)\s+([A-Za-z_][\w:-]*)|"
    r"(?:our|my|multi|proto)?\s*(sub|method|submethod|token|rule|regex|subtest)\s+['\"]?([A-Za-z_][\w:-]*))"
)
_EPP_RX = re.compile(
    r"^\s*(?:<%[-=]?\s*(?:\|\s*([^|]+)\|)?\s*(if|unless|each|case|def)\b|-\s+name:\s*(.+)|([A-Za-z0-9_.-]+)\s*:\s*$)"
)
_SYS_RX = re.compile(
    r"^\s*(?:(use|import|pkg)\s+([A-Za-z0-9_.:/-]+)|"
    r"(?:pub\s+|export\s+)?(struct|enum|trait|module|record|class|type)\s+([A-Za-z_]\w*)|"
    r"(?:pub\s+|export\s+|iter\s+)?(fn|proc|function|const)\s+([A-Za-z_]\w*))"
)
_CFG_RX = re.compile(
    r"^\s*(?:\[([^\]]+)\]|@(if|elif|else|end)\b(.*)|([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.+))"
)
_QM_RX = re.compile(
    r"^\s*(?:\$([A-Za-z0-9_.-]+)|(Direct|Cartesian|Selective\s+dynamics)\b)",
    re.I,
)


def extract_raku_pl6_test_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pl6"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RAKU_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"use_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"{m.group(3)}_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(5)}_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_puppet_epp_ops_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "epp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _EPP_RX.match(ln)
        if m:
            if m.group(2):
                anchors.append((i, "block", f"epp_{m.group(2)}_L{i}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"task_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "block", f"sec_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_borgo_myr_chapel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "borgo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _SYS_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"{m.group(3)}_{_slug(m.group(4))}", ln))
            else:
                kind = "const" if m.group(5) == "const" else "func"
                anchors.append((i, kind, f"{m.group(5)}_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_nimcfg_systemd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nimcfg"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CFG_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"cond_{m.group(2)}_L{i}", ln))
            else:
                anchors.append((i, "func", f"proc_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_contcar_turbomole_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "contcar"
    anchors: list[tuple[int, str, str, str]] = []
    if ext == "contcar" and len(lines) >= 2:
        anchors.append((1, "block", "lattice_header", lines[0] or "CONTCAR"))
    for i, ln in enumerate(lines, 1):
        m = _QM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"grp_{_slug(m.group(1))}", ln))
            else:
                anchors.append((i, "block", f"coords_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
