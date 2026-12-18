"""Prism Tier-114 polyglot skeleton extractors (552-556: Formal Model Checkers PRISM/Maude/UPPAAL/Promela .prism/.maude/.uppaal/.xta/.promela/.nusmv/.casl/.zed, Compiler IRs Cranelift-CLIF/QBE/Swift-SIL/GIMPLE .clif/.qbe/.sil/.hir/.tir/.bir/.gimple/.rtl, ML & 3D Point-Cloud ASCII .arff/.pcd/.pts/.grd/.hdr/.ewkt/.libsvm, Classic CLIPS/Icon/SNOBOL/Simula/Algol .clp/.jess/.icn/.icon/.sno/.snobol/.sim/.simula/.alg/.pl1, Modern Markup & Music Djot/Markdoc/TiddlyWiki/Humdrum .dj/.djot/.markdoc/.tid/.t2t/.krn/.mml).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_prism_maude_uppaal_skeleton",
    "extract_clif_qbe_sil_ir_skeleton",
    "extract_arff_pcd_envi_skeleton",
    "extract_clips_icon_simula_skeleton",
    "extract_djot_markdoc_kern_skeleton",
]

TIER114_SUFFIXES = (
    ".prism", ".maude", ".uppaal", ".xta", ".promela", ".nusmv", ".casl", ".zed",
    ".clif", ".qbe", ".sil", ".hir", ".tir", ".bir", ".gimple", ".rtl",
    ".arff", ".pcd", ".pts", ".grd", ".hdr", ".ewkt", ".libsvm",
    ".clp", ".jess", ".icn", ".icon", ".sno", ".snobol", ".sim", ".simula", ".alg", ".pl1",
    ".dj", ".djot", ".markdoc", ".tid", ".t2t", ".krn", ".mml",
)


# 1. Formal Model Checkers PRISM / Maude / UPPAAL / Promela / NuSMV (.prism, .maude, .uppaal, .xta, .promela, .nusmv, .casl, .zed)
_MC_RE = re.compile(
    r"^\s*(?:(dtmc|ctmc|mdp|pta|module|rewards|formula|fmod|mod|th|fth|view|spec|process|proctype|init|MODULE)\s+([A-Za-z0-9_.\"-]+)?|(?:op|rl|crl|eq|ceq)\s+([A-Za-z0-9_\[\]-]+))"
)


def extract_prism_maude_uppaal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MC_RE.match(ln)
        if m and len(anchors) < 120:
            kw = m.group(1) or "rule"
            nm = (m.group(2) or m.group(3) or kw).strip('"')[:26]
            kind = "class" if kw in ("module", "MODULE", "fmod", "mod", "th", "fth", "spec", "process", "proctype") else "func"
            anchors.append((idx + 1, kind, f"mc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "modelchk", band=band))


# 2. Compiler IRs Cranelift CLIF / QBE / Swift SIL / GIMPLE / RTL (.clif, .qbe, .sil, .hir, .tir, .bir, .gimple, .rtl)
_IR_RE = re.compile(
    r"^\s*(?:(?:export\s+)?function\s+(?:[a-z0-9_]+\s+)?([%$@][A-Za-z0-9_.:-]+)|sil(?:\s+hidden|\s+private|\s+shared|\s+public)?\s+(@[A-Za-z0-9_.$]+)|sil_stage\s+(\S+)|(?:type|data)\s+([:$][A-Za-z0-9_.-]+)|test\s+(\S+))"
)


def extract_clif_qbe_sil_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _IR_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), f"L{idx+1}").lstrip("%$@:")[:28]
            anchors.append((idx + 1, "func", f"ir:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ir", band=band))


# 3. ML & 3D Point-Cloud / Raster ASCII (.arff, .pcd, .pts, .grd, .hdr, .ewkt, .libsvm)
_DATA_RE = re.compile(
    r"^\s*(?:@(relation|attribute|data)\s*(\S*)|(VERSION|FIELDS|SIZE|TYPE|COUNT|WIDTH|HEIGHT|POINTS|DATA)\s+|(ENVI|samples|lines|bands|map info)\b)",
    re.IGNORECASE,
)


def extract_arff_pcd_envi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DATA_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 3 or (m.group(1) and m.group(1).lower() in ("relation", "data"))):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(4) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "const", f"dat:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "data", band=band))


# 4. Classic CLIPS / Jess / Icon / SNOBOL / Simula / Algol / PL/I (.clp, .jess, .icn, .icon, .sno, .snobol, .sim, .simula, .alg, .pl1)
_CL_RE = re.compile(
    r"^\s*(?:\(\s*(defrule|deftemplate|deffunction|deffacts|defclass|defmethod|defglobal|defmodule)\s+([^\s()]+)|(procedure|class|record|method|global|link|import|BEGIN|PROC)\s+([A-Za-z_]\w*))",
    re.IGNORECASE,
)


def extract_clips_icon_simula_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _CL_RE.match(ln)
        if m and len(anchors) < 120:
            kw = (m.group(1) or m.group(3) or "").lower()
            nm = (m.group(2) or m.group(4) or kw)[:28]
            kind = "imports" if kw in ("link", "import") else ("class" if kw in ("deftemplate", "defclass", "defmodule", "class", "record") else "func")
            anchors.append((idx + 1, kind, f"cl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "classic", band=band))


# 5. Modern Markup & Humdrum (.dj, .djot, .markdoc, .tid, .t2t, .krn, .mml)
_MK_RE = re.compile(
    r"^\s*(?:#{1,6}\s+(.+)|\{%\s*([a-zA-Z0-9_-]+)|(title|tags|type):\s*(.+)|(\*\*kern|!!!\w+|=+\d+)|([A-Z]\s+t\d+|@[0-9]+))"
)


def extract_djot_markdoc_kern_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MK_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1)):
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip()[:26]
            anchors.append((idx + 1, "doc", f"doc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "markup", band=band))
