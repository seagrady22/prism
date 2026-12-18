"""Prism Tier-220 zero-dependency skeleton extractors (#1082-#1086 -> 1,086 Universal Languages, Prism v26.7):
1. PCB IDF Mechanical Exchange & HyperLynx SI (.emn/.emp/.hyp, #1082)
2. x86/AMD64 Arch Assembly & Test Vectors (.i386/.amd64/.vec, #1083)
3. Libtool Object Metadata & Autoinstall Specs (.lo/.autoinstall, #1084)
4. Quantum Chemistry NBO & VASP Density Specs (.nbo/.elfcar/.locpot, #1085)
5. Formatter & Linter RC Config Specs (.rustfmt/.scalafmt/.isort/.mypy/.ruff/.condarc, #1086)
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
    "IDF_HYPERLYNX_PCB_SUFFIXES",
    "ARCH_ASM_VEC_SUFFIXES",
    "LIBTOOL_AUTOINSTALL_SUFFIXES",
    "NBO_VASP_DENSITY_SUFFIXES",
    "FORMATTER_LINTER_RC_SUFFIXES",
    "extract_idf_hyperlynx_pcb_skeleton",
    "extract_arch_asm_vec_skeleton",
    "extract_libtool_autoinstall_skeleton",
    "extract_nbo_vasp_density_skeleton",
    "extract_formatter_linter_rc_skeleton",
]

IDF_HYPERLYNX_PCB_SUFFIXES: frozenset[str] = frozenset({
    ".emn", ".emp", ".hyp",
})

ARCH_ASM_VEC_SUFFIXES: frozenset[str] = frozenset({
    ".i386", ".amd64", ".vec",
})

LIBTOOL_AUTOINSTALL_SUFFIXES: frozenset[str] = frozenset({
    ".lo", ".autoinstall",
})

NBO_VASP_DENSITY_SUFFIXES: frozenset[str] = frozenset({
    ".nbo", ".elfcar", ".locpot",
})

FORMATTER_LINTER_RC_SUFFIXES: frozenset[str] = frozenset({
    ".rustfmt", ".scalafmt", ".isort", ".mypy", ".ruff", ".condarc",
})


_IDF_RX = re.compile(r"^\s*(?:\.(HEADER|BOARD_OUTLINE|DRILLED_HOLES|PLACEMENT|ELECTRICAL|MECHANICAL)\b|\{(BOARD|STACKUP|DEVICES|NET|PADSTACK)\b)")
_ASM_RX = re.compile(r"^\s*(?:([A-Za-z_.][A-Za-z0-9_.$]*)\s*:|\.(globl|global|section|text|data)\s+([A-Za-z0-9_.-]+)|(radix|vname|io|tunit)\s+(.+))")
_LO_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*=|([a-z][a-z0-9_-]*):\s*$)")
_NBO_RX = re.compile(r"^\s*(?:\$(NBO|GENNBO|COORD|BASIS|CONTRACT|OVERLAP|DENSITY|END)\b|Direct\b|Cartesian\b)")
_RC_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=])")


def extract_idf_hyperlynx_pcb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "emn"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _IDF_RX.match(ln)
        if m:
            sec = (m.group(1) or m.group(2) or "sec").lower()
            anchors.append((i, "block", f"pcb_{sec}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_arch_asm_vec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "amd64"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ASM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"lbl_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"{m.group(2)}_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "const", f"vec_{m.group(4)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_libtool_autoinstall_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _LO_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2)
            anchors.append((i, "block" if m.group(2) else "const", f"k_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_nbo_vasp_density_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nbo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _NBO_RX.match(ln)
        if m:
            sec = (m.group(1) or "grid").lower()
            anchors.append((i, "block", f"qc_{sec}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_formatter_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ruff"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif len(anchors) < 40 and not ln[0].isspace():
                anchors.append((i, "const", f"opt_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
