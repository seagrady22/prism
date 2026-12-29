"""Prism Tier-96 polyglot skeleton extractors (462-466: Wiggle/BedGraph/MAF/PHYLIP .wig/.bedgraph/.maf/.phy, RSS/Atom .rss/.atom, EDA PDC/IBIS/CPF/Specctra .pdc/.ibs/.cpf/.dsn/.ses, Geospatial WKT/PRJ/QGS/OSM .wkt/.prj/.qgs/.osm, ChordPro/Chess/Shogi .cho/.chopro/.crd/.fen/.kif).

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
    "extract_wig_maf_phy_skeleton",
    "extract_rss_atom_skeleton",
    "extract_eda_pdc_ibis_skeleton",
    "extract_geo_wkt_qgs_skeleton",
    "extract_chordpro_board_skeleton",
]


# 1. Wiggle / BedGraph / MAF / PHYLIP (.wig, .bedgraph, .maf, .phy)
_WIG_HDR_RE = re.compile(r"^(track|browser|fixedStep|variableStep)\b")
_MAF_BLK_RE = re.compile(r"^(##maf|a\s+score=|a$)")


def extract_wig_maf_phy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".wig", ".bedgraph"):
        for idx, ln in enumerate(lines):
            if _WIG_HDR_RE.match(ln):
                kw = ln.split()[0]
                anchors.append((idx + 1, "imports" if kw in ("track", "browser") else "class", f"wig:{kw}", ln.strip()))
    elif ext == ".maf":
        for idx, ln in enumerate(lines):
            if _MAF_BLK_RE.match(ln.strip()) and len(anchors) < 80:
                kind = "imports" if ln.startswith("##") else "class"
                anchors.append((idx + 1, kind, f"maf:L{idx+1}", ln.strip()))
    else:
        if lines:
            anchors.append((1, "const", "phy:matrix", lines[0].strip() or "phylip"))
    return tuple(_anchors_to_events(path, lines, anchors, "genomics", band=band))


# 2. Syndication RSS / Atom (.rss, .atom)
_FEED_TAG_RE = re.compile(r"<\s*(rss|feed|channel|item|entry)\b", re.I)


def extract_rss_atom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _FEED_TAG_RE.search(ln)
        if m and len(anchors) < 80:
            tag = m.group(1).lower()
            kind = "imports" if tag in ("rss", "feed", "channel") else "class"
            anchors.append((idx + 1, kind, f"feed:{tag}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "feed", band=band))


# 3. EDA PDC / IBIS / CPF / Specctra DSN/SES (.pdc, .ibs, .cpf, .dsn, .ses)
_IBIS_SEC_RE = re.compile(r"^\[([A-Za-z0-9_ /.-]+)\]")
_PDC_CMD_RE = re.compile(r"^(set_io|set_location|create_power_domain|create_operating_corner|define_region|set_iobank|source)\b")
_DSN_BLK_RE = re.compile(r"^\s*\((pcb|parser|resolution|structure|placement|library|network|wiring|session|routes)\b", re.I)


def extract_eda_pdc_ibis_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".ibs":
        for idx, ln in enumerate(lines):
            m = _IBIS_SEC_RE.match(ln.strip())
            if m:
                anchors.append((idx + 1, "class", f"ibis:{m.group(1).strip().replace(' ', '_')[:32]}", ln.strip()))
    elif ext in (".dsn", ".ses"):
        for idx, ln in enumerate(lines):
            m = _DSN_BLK_RE.match(ln)
            if m and len(ln) - len(ln.lstrip()) <= 4:
                anchors.append((idx + 1, "class", f"eda:{m.group(1).lower()}", ln.strip()))
    else:
        last_cmd = ""
        for idx, ln in enumerate(lines):
            m = _PDC_CMD_RE.match(ln.strip())
            if m:
                cmd = m.group(1)
                if cmd != last_cmd:
                    anchors.append((idx + 1, "func", f"eda:{cmd}", ln.strip()))
                    last_cmd = cmd
    return tuple(_anchors_to_events(path, lines, anchors, "eda", band=band))


# 4. Geospatial WKT / PRJ / QGIS / OSM (.wkt, .prj, .qgs, .osm)
_WKT_RE = re.compile(r"^\s*(PROJCS|GEOGCS|PROJCRS|GEOGCRS|COMPD_CS|DATUM|SPHEROID|POLYGON|MULTIPOLYGON|LINESTRING|POINT|GEOMETRYCOLLECTION)\s*[\[(]", re.I)
_WKT_NAME_RE = re.compile(r'[\[(]\s*"([^"]{1,36})"')
_QGS_TAG_RE = re.compile(r"<\s*(qgis|projectlayers|maplayer|layer-tree-group|osm|bounds|way|relation)\b", re.I)


def _compact_wkt_sig(kw: str, line: str) -> str:
    """Summarize a WKT/PRJ CRS or geometry declaration concisely without bloating short 1-line files."""
    st = line.strip()
    m_nm = _WKT_NAME_RE.search(st[len(kw) :])
    if m_nm:
        return f'{kw}["{m_nm.group(1)}"]'
    return st if len(st) <= 44 else st[:41] + "..."


def extract_geo_wkt_qgs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".wkt", ".prj"):
        for idx, ln in enumerate(lines):
            m = _WKT_RE.match(ln)
            if m and len(anchors) < 80:
                kw = m.group(1).upper()
                anchors.append((idx + 1, "class", f"wkt:{kw}", _compact_wkt_sig(kw, ln)))
    else:
        for idx, ln in enumerate(lines):
            m = _QGS_TAG_RE.search(ln)
            if m and len(anchors) < 80:
                tag = m.group(1).lower()
                kind = "imports" if tag in ("qgis", "osm", "bounds") else "class"
                anchors.append((idx + 1, kind, f"geo:{tag}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "geospatial", band=band))


# 5. ChordPro Music & Chess/Shogi Notation (.cho, .chopro, .crd, .fen, .kif)
_CHO_DIR_RE = re.compile(r"^\s*\{(title|t|subtitle|st|artist|key|tempo|start_of_chorus|soc|start_of_verse|sov|start_of_bridge|sob|define|comment|c)\b", re.I)


def extract_chordpro_board_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".cho", ".chopro", ".crd"):
        for idx, ln in enumerate(lines):
            m = _CHO_DIR_RE.match(ln)
            if m:
                kw = m.group(1).lower()
                kind = "doc" if kw in ("title", "t", "subtitle", "st", "artist", "comment", "c") else "class"
                anchors.append((idx + 1, kind, f"cho:{kw}", ln.strip()))
    else:
        if lines:
            anchors.append((1, "const", f"{ext.lstrip('.')}:board", lines[0].strip() or "board"))
    return tuple(_anchors_to_events(path, lines, anchors, "music_board", band=band))
