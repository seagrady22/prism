"""Prism Tier-228 zero-dependency skeleton extractors (#1122-#1126 -> 1,126 Universal Languages, Prism v27.5):
1. ASIC STA Timing & Magic VLSI Tech Specs (.aocv/.pocv/.lvf/.tech/.rsim/.tmax/.atpg/.fdo/.udo, #1122)
2. Seismology IRIS RESP, PoleZero & Hypocenter Specs (.resp/.pz/.pha/.hypo/.bln/.vel, #1123)
3. HSPICE Measurement & Circuit Sim Tables (.mt0/.ms0/.tr0/.ac0/.dc0/.sw0/.ic0/.pa0/.st0/.lis, #1124)
4. DokuWiki, Trac, Weave.jl & Typst Alt-Ext Docs (.doku/.trac/.jlmd/.texw/.typst, #1125)
5. JMeter JTL, Adobe F4M & Karaoke KRC Specs (.jtl/.f4m/.krc/.vermap/.abidiff, #1126)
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
    "ASIC_STA_MAGIC_SUFFIXES",
    "SEISMO_IRIS_RESP_SUFFIXES",
    "HSPICE_MEAS_TBL_SUFFIXES",
    "DOKU_TRAC_WEAVE_SUFFIXES",
    "JTL_F4M_ABIDIFF_SUFFIXES",
    "extract_asic_sta_magic_skeleton",
    "extract_seismo_iris_resp_skeleton",
    "extract_hspice_meas_tbl_skeleton",
    "extract_doku_trac_weave_skeleton",
    "extract_jtl_f4m_abidiff_skeleton",
]

ASIC_STA_MAGIC_SUFFIXES: frozenset[str] = frozenset({
    ".aocv", ".pocv", ".lvf", ".tech", ".rsim", ".tmax", ".atpg", ".fdo", ".udo",
})

SEISMO_IRIS_RESP_SUFFIXES: frozenset[str] = frozenset({
    ".resp", ".pz", ".pha", ".hypo", ".bln", ".vel",
})

HSPICE_MEAS_TBL_SUFFIXES: frozenset[str] = frozenset({
    ".mt0", ".ms0", ".tr0", ".ac0", ".dc0", ".sw0", ".ic0", ".pa0", ".st0", ".lis",
})

DOKU_TRAC_WEAVE_SUFFIXES: frozenset[str] = frozenset({
    ".doku", ".trac", ".jlmd", ".texw", ".typst",
})

JTL_F4M_ABIDIFF_SUFFIXES: frozenset[str] = frozenset({
    ".jtl", ".f4m", ".krc", ".vermap", ".abidiff",
})


_STA_RX = re.compile(r"^\s*(?:(tech|planes|types|contact|styles|compose|connect|cifoutput|cifinput|mzrouter|drc|extract|wiring|router|plot|end)\s*$|(object_spec|derate_type|rf_type|delay_type|path_type|depth|table)\s*:\s*(.+)|(vcom|vlog|vsim|run|add\s+wave)\b)")
_SEI_RX = re.compile(r"^\s*(?:(B050F\d+|B052F\d+|B053F\d+|B058F\d+)\s+|(ZEROS|POLES|CONSTANT)\b|#\s+(\d{4}\s+\d+\s+\d+))")
_HSP_RX = re.compile(r"^\s*(?:(\$DATA1|TITLE|alter#|\*{4,}\s+([A-Za-z0-9_ -]+))|^\.TITLE\s+(.+))", re.I)
_DOC_RX = re.compile(r"^\s*(?:(={2,6})\s*([^=]+?)\s*\1|(#{1,4})\s+(.+)|#let\s+([A-Za-z_][A-Za-z0-9_-]*)|\\(?:section|subsection|chapter)\{([^}]+)\})")
_JTL_RX = re.compile(r"^\s*(?:<(manifest|media|bootstrapInfo|httpSample|sample)\b|([A-Za-z_][A-Za-z0-9_.-]*)\s*\{\s*$|(?:Functions|Variables|Types)\s+changes\s+summary:|(timeStamp,elapsed))")


def extract_asic_sta_magic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "tech"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _STA_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{m.group(1).lower()}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"{m.group(2)}_{_slug(m.group(3)[:20])}", ln))
            else:
                anchors.append((i, "func", f"sim_{_slug(m.group(4))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_seismo_iris_resp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "resp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _SEI_RX.match(ln)
        if m:
            tok = m.group(1) or m.group(2) or f"ev_{_slug(m.group(3))}"
            anchors.append((i, "block", f"sei_{tok.lower()}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_hspice_meas_tbl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mt0"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40 and (i - anchors[-1][0]) < 120:
            continue
        m = _HSP_RX.match(ln)
        if m:
            tok = m.group(2) or m.group(3) or m.group(1) or "sec"
            anchors.append((i, "block", f"sp_{_slug(tok[:28].lower())}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_doku_trac_weave_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "doku"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 50 and (i - anchors[-1][0]) < 120:
            continue
        m = _DOC_RX.match(ln)
        if m:
            if m.group(2):
                anchors.append((i, "block", f"h_{_slug(m.group(2)[:32])}", ln))
            elif m.group(4):
                anchors.append((i, "block", f"h_{_slug(m.group(4)[:32])}", ln))
            elif m.group(5):
                anchors.append((i, "func", f"let_{_slug(m.group(5))}", ln))
            else:
                anchors.append((i, "block", f"sec_{_slug(m.group(6)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_jtl_f4m_abidiff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jtl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _JTL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"xml_{m.group(1).lower()}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"ver_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"hdr_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
