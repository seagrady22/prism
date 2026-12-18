"""Prism Tier-212 zero-dependency skeleton extractors (#1042-#1046 -> 1,046 Universal Languages, Prism v25.9):
1. VHDL Component Instantiation Templates (.vhi/.vha, #1042)
2. Pfam Protein-Family Seed Alignments (.pfam, #1043)
3. GOLD Parser & JFlex Lexical Grammar Specs (.gold/.jf, #1044)
4. GNU COBOL Full-Extension & Itk Megawidgets (.cobol/.itk, #1045)
5. AAFigure ASCII Diagrams, MetaPost TeX & Changelogs (.aafigure/.mpx/.changelog, #1046)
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
    "VHDL_INST_TEMPLATE_SUFFIXES",
    "PFAM_ALIGNMENT_SUFFIXES",
    "GOLD_JFLEX_GRAMMAR_SUFFIXES",
    "COBOL_ITK_SUFFIXES",
    "AAFIG_MPX_CHANGELOG_SUFFIXES",
    "extract_vhdl_inst_template_skeleton",
    "extract_pfam_alignment_skeleton",
    "extract_gold_jflex_grammar_skeleton",
    "extract_cobol_itk_skeleton",
    "extract_aafig_mpx_changelog_skeleton",
]

VHDL_INST_TEMPLATE_SUFFIXES: frozenset[str] = frozenset({
    ".vhi", ".vha",
})

PFAM_ALIGNMENT_SUFFIXES: frozenset[str] = frozenset({
    ".pfam",
})

GOLD_JFLEX_GRAMMAR_SUFFIXES: frozenset[str] = frozenset({
    ".gold", ".jf",
})

COBOL_ITK_SUFFIXES: frozenset[str] = frozenset({
    ".cobol", ".itk",
})

AAFIG_MPX_CHANGELOG_SUFFIXES: frozenset[str] = frozenset({
    ".aafigure", ".mpx", ".changelog",
})


_VHI_RX = re.compile(
    r"^\s*(?:(COMPONENT|ENTITY|ARCHITECTURE|PACKAGE)\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*:\s*([A-Za-z_]\w*)\s+(?:PORT|GENERIC)\s+MAP\b)",
    re.I,
)
_PFAM_RX = re.compile(r"^\s*(?:#=GF\s+(ID|AC|DE|AU|SE)\s+(.+)|//\s*$)")
_GOLD_RX = re.compile(
    r"^\s*(?:<([A-Za-z0-9_ -]+)>\s*::=|"
    r"%(class|unicode|public|state|xstate|init|eofval)\b\s*([^\n]*)|"
    r"([A-Za-z_]\w*)\s*=\s*[^\s=])"
)
_COBITK_RX = re.compile(
    r"^\s*(?:([A-Z0-9-]+)\s+(DIVISION|SECTION)\.|"
    r"(?:itcl::|itk::)?(class|body|method|proc|constructor|destructor)\s+([A-Za-z0-9_:-]+))",
    re.I,
)
_CLOG_RX = re.compile(
    r"^\s*(?:(#{1,3}\s+.+)|([0-9]{4}-[0-9]{2}-[0-9]{2}\s+.+)|(\[?v?[0-9]+\.[0-9]+[^\]]*\]?.*)|beginfig\s*\(([0-9]+)\))"
)


def extract_vhdl_inst_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vhi"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VHI_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"inst_{_slug(m.group(3))}_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_pfam_alignment_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PFAM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"gf_{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"rec_end_L{i}", ln))
    return _anchors_to_events(lines, path, "pfam", anchors, band)


def extract_gold_jflex_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gold"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GOLD_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"prod_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"dir_{m.group(2)}_L{i}", ln))
            else:
                anchors.append((i, "const", f"tok_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cobol_itk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cobol"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _COBITK_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(2).lower()}_{_slug(m.group(1))}", ln))
            else:
                kind = "class" if m.group(3).lower() == "class" else "func"
                anchors.append((i, kind, f"{m.group(3).lower()}_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_aafig_mpx_changelog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "changelog"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CLOG_RX.match(ln)
        if m:
            if m.group(4):
                anchors.append((i, "block", f"fig_{m.group(4)}", ln))
            else:
                txt = m.group(1) or m.group(2) or m.group(3) or f"sec_L{i}"
                anchors.append((i, "block", f"rel_{_slug(txt[:32])}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
