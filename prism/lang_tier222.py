"""Prism Tier-222 zero-dependency skeleton extractors (#1092-#1096 -> 1,096 Universal Languages, Prism v26.9):
1. PowerShell CliXML & Advanced Installer Specs (.clixml/.aip, #1092)
2. Dreamweaver Template/Library & Entity Developer (.dwt/.lbi/.edml, #1093)
3. LaTeX Glossaries/Backref & Libtool Installed Meta (.glg/.brf/.lai, #1094)
4. Chemical Canonical SMILES & InChIKey Specs (.can/.inchikey, #1095)
5. ASP.NET HTTP Handlers & Geospatial Legend/DTED (.axd/.legend/.cnv, #1096)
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
    "CLIXML_AIP_XML_SUFFIXES",
    "DWT_LBI_EDML_SUFFIXES",
    "LATEX_GLG_BRF_LAI_SUFFIXES",
    "CHEM_CAN_INCHIKEY_SUFFIXES",
    "AXD_LEGEND_CNV_SUFFIXES",
    "extract_clixml_aip_xml_skeleton",
    "extract_dwt_lbi_edml_skeleton",
    "extract_latex_glg_brf_lai_skeleton",
    "extract_chem_can_inchikey_skeleton",
    "extract_axd_legend_cnv_skeleton",
]

CLIXML_AIP_XML_SUFFIXES: frozenset[str] = frozenset({
    ".clixml", ".aip",
})

DWT_LBI_EDML_SUFFIXES: frozenset[str] = frozenset({
    ".dwt", ".lbi", ".edml",
})

LATEX_GLG_BRF_LAI_SUFFIXES: frozenset[str] = frozenset({
    ".glg", ".brf", ".lai",
})

CHEM_CAN_INCHIKEY_SUFFIXES: frozenset[str] = frozenset({
    ".can", ".inchikey",
})

AXD_LEGEND_CNV_SUFFIXES: frozenset[str] = frozenset({
    ".axd", ".legend", ".cnv",
})


_CLI_RX = re.compile(r"^\s*<(Objs|Obj|COMPONENT|ROW|DOCUMENT)\b(?:[^>]*?\b(?:cid|Name|RefId)=\"([^\"]+)\")?")
_DWT_RX = re.compile(r"^\s*(?:<!--\s*TemplateBeginEditable\s+name=\"([^\"]+)\"|<(EntityType|ComplexType|Association|Schema)\s+Name=\"([^\"]+)\")", re.I)
_GLG_RX = re.compile(r"^\s*(?:\\backcite\s*\{([^}]+)\}|([A-Za-z_][A-Za-z0-9_]*)\s*=|(Scanning|Sorting|Generating)\s+)")
_CHM_RX = re.compile(r"^\s*(?:([A-Z]{14}-[A-Z]{10}-[A-Z])|[^\s]+\s+([A-Za-z0-9_.-]+))")
_AXD_RX = re.compile(r"^\s*(?:<%@\s*WebHandler\s+.*?Class=\"([^\"]+)\"|\*\s*(END|NAME|INTERVAL|START_TIME)|([A-Za-z_]\w*)\s+position\s+)")


def extract_clixml_aip_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "clixml"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CLI_RX.match(ln)
        if m and (m.group(1) != "ROW" or len(anchors) < 35):
            nm = m.group(2) or f"{m.group(1)}_L{i}"
            anchors.append((i, "block", f"{m.group(1).lower()}_{_slug(nm[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_dwt_lbi_edml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dwt"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _DWT_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"edit_{_slug(m.group(1))}", ln))
            else:
                anchors.append((i, "class", f"{m.group(2).lower()}_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_latex_glg_brf_lai_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "glg"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GLG_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "const", f"cite_{_slug(m.group(1)[:32])}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"k_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"step_{m.group(3).lower()}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_chem_can_inchikey_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "can"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40:
            break
        m = _CHM_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2)
            anchors.append((i, "const", f"mol_{_slug(nm[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_axd_legend_cnv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cnv"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _AXD_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"handler_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"cnv_{m.group(2).lower()}_L{i}", ln))
            else:
                anchors.append((i, "block", f"hdr_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
