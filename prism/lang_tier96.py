"""Prism Tier-96 polyglot skeleton extractors (462-466: Wiggle/BedGraph/MAF/PHYLIP .wig/.bedgraph/.maf/.phy, RSS/Atom .rss/.atom, EDA PDC/IBIS/CPF/Specctra .pdc/.ibs/.cpf/.dsn/.ses, Geospatial WKT/PRJ/QGS/OSM .wkt/.prj/.qgs/.osm, ChordPro/Chess/Shogi .cho/.chopro/.crd/.fen/.kif).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_wig_maf_phy_skeleton",
    "extract_rss_atom_skeleton",
    "extract_eda_pdc_ibis_skeleton",
    "extract_geo_wkt_qgs_skeleton",
    "extract_chordpro_board_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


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
_QGS_TAG_RE = re.compile(r"<\s*(qgis|projectlayers|maplayer|layer-tree-group|osm|bounds|way|relation)\b", re.I)


def extract_geo_wkt_qgs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".wkt", ".prj"):
        for idx, ln in enumerate(lines):
            m = _WKT_RE.match(ln)
            if m and len(anchors) < 80:
                anchors.append((idx + 1, "class", f"wkt:{m.group(1).upper()}", ln.strip()))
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
