"""Prism Tier-221 zero-dependency skeleton extractors (#1087-#1091 -> 1,091 Universal Languages, Prism v26.8):
1. Zephyr ASDL Abstract Syntax Definitions (.asdl, #1087)
2. AutoHotkey v2 & KiXtart Automation Scripts (.ah2/.kix, #1088)
3. Specialized Unix Manpages (.1p/.3p/.3pm/.3tcl/.3ssl/.3curses/.3x, #1089)
4. Quantum Chemistry Basis/ECP/ORCA/GROMOS96 (.basis/.ecp/.engrad/.hess/.g96, #1090)
5. GSEA Gene-Set & Phylogenetics Specs (.gmt/.gmx/.gct/.codeml/.haps, #1091)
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
    "ZEPHYR_ASDL_SUFFIXES",
    "AHK2_KIX_SCRIPT_SUFFIXES",
    "MAN_SPEC_SEC_SUFFIXES",
    "QCHEM_BASIS_ORCA_SUFFIXES",
    "GSEA_PHYLO_BIO_SUFFIXES",
    "extract_zephyr_asdl_skeleton",
    "extract_ahk2_kix_script_skeleton",
    "extract_man_spec_sec_skeleton",
    "extract_qchem_basis_orca_skeleton",
    "extract_gsea_phylo_bio_skeleton",
]

ZEPHYR_ASDL_SUFFIXES: frozenset[str] = frozenset({
    ".asdl",
})

AHK2_KIX_SCRIPT_SUFFIXES: frozenset[str] = frozenset({
    ".ah2", ".kix",
})

MAN_SPEC_SEC_SUFFIXES: frozenset[str] = frozenset({
    ".1p", ".3p", ".3pm", ".3tcl", ".3ssl", ".3curses", ".3x",
})

QCHEM_BASIS_ORCA_SUFFIXES: frozenset[str] = frozenset({
    ".basis", ".ecp", ".engrad", ".hess", ".g96",
})

GSEA_PHYLO_BIO_SUFFIXES: frozenset[str] = frozenset({
    ".gmt", ".gmx", ".gct", ".codeml", ".haps",
})


_ASDL_RX = re.compile(r"^\s*(?:(module)\s+([A-Za-z_]\w*)|([a-z][A-Za-z0-9_]*)\s*=\s*)")
_AHK2_RX = re.compile(
    r"^\s*(?:(class)\s+([A-Za-z_]\w*)|"
    r"(Function)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s*\([^)]*\)\s*\{|"
    r":([A-Za-z_]\w*)\s*$)",
    re.I,
)
_MANS_RX = re.compile(r"^\.(TH|Dt|SH|Sh|SS|Ss|Fn|Fo)\s+(.+)")
_QCH_RX = re.compile(
    r"^\s*(?:\$(orca_hessian|hessian|vibrational_frequencies|normal_modes|atoms|ir_spectrum)\b|"
    r"(TITLE|POSITION|VELOCITY|BOX|END)\s*$|"
    r"BASIS\s+\"([^\"]+)\"|"
    r"([A-Z][a-z]?)\s+0\s*$)"
)
_GSEA_RX = re.compile(
    r"^\s*(?:([A-Za-z_][A-Za-z0-9_.-]{2,})\t|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*|"
    r"(#1\.[0-9]+)\b)"
)


def extract_zephyr_asdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ASDL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"mod_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "class", f"type_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, "asdl", anchors, band)


def extract_ahk2_kix_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ah2"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _AHK2_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"cls_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"fn_{_slug(m.group(4))}", ln))
            elif m.group(5) and m.group(5).lower() not in ("if", "while", "for", "switch", "catch", "loop"):
                anchors.append((i, "func", f"fn_{_slug(m.group(5))}", ln))
            elif m.group(6):
                anchors.append((i, "block", f"lbl_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_man_spec_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "man" + (os.path.splitext(path)[1].lower().lstrip(".") or "3p")
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _MANS_RX.match(ln)
        if m:
            kw = m.group(1).lower()
            kind = "func" if kw in ("fn", "fo") else "block"
            anchors.append((i, kind, f"{kw}_{_slug(m.group(2)[:36])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_qchem_basis_orca_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "basis"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _QCH_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"orca_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"g96_{m.group(2).lower()}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"basis_{_slug(m.group(3))}", ln))
            elif m.group(4):
                anchors.append((i, "block", f"elem_{m.group(4)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_gsea_phylo_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gmt"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GSEA_RX.match(ln)
        if m:
            if m.group(1) and len(anchors) < 40:
                anchors.append((i, "const", f"set_{_slug(m.group(1)[:36])}", ln))
            elif m.group(2) and ext == "codeml":
                anchors.append((i, "const", f"opt_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "block", "gct_header", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
