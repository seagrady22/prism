"""Prism Tier-213 zero-dependency skeleton extractors (#1047-#1051 -> 1,051 Universal Languages, Prism v26.0):
1. Citation File Format, CodeMeta & BibTeX (.cff/.codemeta/.bibtex, #1047)
2. OpenAPI, Swagger & OSV Vulnerability Specs (.openapi/.swagger/.osv, #1048)
3. Xyce, KiCad & PADS Circuit/PCB Specs (.xyce/.kicad/.pads, #1049)
4. Trelby/Highland Screenplays & Shogi SFEN (.trelby/.highland/.sfen, #1050)
5. LaTeX Auxiliary Cross-Ref & Index Artifacts (.aux/.lof/.lot/.blg/.ilg, #1051)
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
    "CITATION_CFF_BIBTEX_SUFFIXES",
    "OPENAPI_SWAGGER_OSV_SUFFIXES",
    "XYCE_KICAD_PADS_SUFFIXES",
    "TRELBY_HIGHLAND_SFEN_SUFFIXES",
    "LATEX_AUX_INDEX_SUFFIXES",
    "extract_citation_cff_bibtex_skeleton",
    "extract_openapi_swagger_osv_skeleton",
    "extract_xyce_kicad_pads_skeleton",
    "extract_trelby_highland_sfen_skeleton",
    "extract_latex_aux_index_skeleton",
]

CITATION_CFF_BIBTEX_SUFFIXES: frozenset[str] = frozenset({
    ".cff", ".codemeta", ".bibtex",
})

OPENAPI_SWAGGER_OSV_SUFFIXES: frozenset[str] = frozenset({
    ".openapi", ".swagger", ".osv",
})

XYCE_KICAD_PADS_SUFFIXES: frozenset[str] = frozenset({
    ".xyce", ".kicad", ".pads",
})

TRELBY_HIGHLAND_SFEN_SUFFIXES: frozenset[str] = frozenset({
    ".trelby", ".highland", ".sfen",
})

LATEX_AUX_INDEX_SUFFIXES: frozenset[str] = frozenset({
    ".aux", ".lof", ".lot", ".blg", ".ilg",
})


_CFF_RX = re.compile(
    r"^\s*(?:@([A-Za-z]+)\s*\{\s*([^,\s]+)|([A-Za-z][A-Za-z0-9_-]*)\s*:\s*(.*)$)"
)
_OAPI_RX = re.compile(
    r"^\s*(?:\"?(openapi|swagger|info|servers|paths|components|definitions|security|affected|references)\"?\s*:|\"?(/[A-Za-z0-9_./{}-]+)\"?\s*:)"
)
_XYCE_RX = re.compile(
    r"^\s*(?:\.(SUBCKT|MODEL|PARAM|TRAN|DC|AC|INCLUDE|LIB|OPTIONS)\s+([A-Za-z0-9_./-]+)|"
    r"\((kicad_pcb|kicad_sch|module|footprint|symbol|net|zone)\b(?:\s+\"?([^\s()\"]+))?|"
    r"\*([A-Z]+)\*)"
    , re.I
)
_SCR_RX = re.compile(
    r"^\s*(?:(\.(?:INT|EXT|INT\./EXT\.)\s+.+)|((?:INT|EXT|INT/EXT)\.\s+.+)|(#{1,3}\s+.+)|(position\s+(?:sfen|startpos)\b.*))"
)
_AUX_RX = re.compile(
    r"^\s*\\(newlabel|@writefile|bibcite|bibdata|bibstyle|citation|@input|contentsline)\{([^}]*)\}"
)


def extract_citation_cff_bibtex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cff"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if ln.startswith((" ", "\t")) and ext == "cff":
            continue
        m = _CFF_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"bib_{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"key_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_openapi_swagger_osv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "openapi"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _OAPI_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            else:
                anchors.append((i, "func", f"path_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_xyce_kicad_pads_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xyce"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _XYCE_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1).lower()
                kind = "class" if kw in ("subckt", "model") else "imports" if kw in ("include", "lib") else "block"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                nm = f"{m.group(3)}_{_slug(m.group(4))}" if m.group(4) else f"{m.group(3)}_L{i}"
                anchors.append((i, "block", nm, ln))
            else:
                anchors.append((i, "block", f"pads_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_trelby_highland_sfen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "trelby"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _SCR_RX.match(ln)
        if m:
            txt = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"sec_L{i}"
            anchors.append((i, "block", f"scene_{_slug(txt[:32])}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_latex_aux_index_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "aux"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _AUX_RX.match(ln)
        if m:
            anchors.append((i, "block", f"{_slug(m.group(1))}_{_slug(m.group(2)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
