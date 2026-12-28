"""Prism Tier-244 zero-dependency skeleton extractors (#1202-#1206 -> 1,206 Universal Languages, Prism v29.1):
1. Obsidian Canvas, Org-Archive & Knowledge-Graph Wiki DSLs (.canvas/.org_archive/.wikitext/.foswiki/.tiddler, #1202)
2. cc65/6502 Linker Scripts & Retro Assembly Includes (.ld65/.cfg65/.i65/.inc65/.linker, #1203)
3. Streaming GeoJSONSeq & Garmin GPXX Spatial Specs (.geojsonl/.ndgeojson/.gpxx/.geohash, #1204)
4. CDISC ODM Clinical Trial XML & Proto2/Yanger Schemas (.odm/.cdisc/.proto2/.yanger, #1205)
5. EsAC Ethnomusicology & Guitar Chord-Sheet DSLs (.esac/.chord/.ug/.tux, #1206)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_part as _anchors_to_events,
    append_anchor_dedup as _append_anchor,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "CANVAS_WIKI_ARCHIVE_SUFFIXES",
    "CC65_LINKER_RETRO_SUFFIXES",
    "GEOJSONL_SPATIAL_SUFFIXES",
    "CDISC_ODM_PROTO2_SUFFIXES",
    "ESAC_CHORD_MUSIC_SUFFIXES",
    "extract_canvas_wiki_archive_skeleton",
    "extract_cc65_linker_retro_skeleton",
    "extract_geojsonl_spatial_skeleton",
    "extract_cdisc_odm_proto2_skeleton",
    "extract_esac_chord_music_skeleton",
]

CANVAS_WIKI_ARCHIVE_SUFFIXES: frozenset[str] = frozenset({
    ".canvas", ".org_archive", ".wikitext", ".foswiki", ".tiddler",
})

CC65_LINKER_RETRO_SUFFIXES: frozenset[str] = frozenset({
    ".ld65", ".cfg65", ".i65", ".inc65", ".linker",
})

GEOJSONL_SPATIAL_SUFFIXES: frozenset[str] = frozenset({
    ".geojsonl", ".ndgeojson", ".gpxx", ".geohash",
})

CDISC_ODM_PROTO2_SUFFIXES: frozenset[str] = frozenset({
    ".odm", ".cdisc", ".proto2", ".yanger",
})

ESAC_CHORD_MUSIC_SUFFIXES: frozenset[str] = frozenset({
    ".esac", ".chord", ".ug", ".tux",
})


_CANVAS_JSON_RX = re.compile(
    r'^\s*"(nodes|edges|id|type|file|text|fromNode|toNode)"\s*:\s*(.{0,60})',
    re.I,
)
_ORG_ARCHIVE_RX = re.compile(r"^\s*(\*{1,6}\s+.{1,80})")
_WIKITEXT_HEAD_RX = re.compile(r"^\s*(={2,6})\s*([^=\n]{1,100}?)\s*={2,6}\s*$")
_FOSWIKI_HEAD_RX = re.compile(r"^\s*(---\+*\s*.{1,80})")
_TIDDLER_META_RX = re.compile(r"^\s*(title|tags|created|modified|type)\s*:\s*(.{0,70})", re.I)


def extract_canvas_wiki_archive_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    anchors: list[tuple[int, str, str, str]] = []
    if ext == ".wikitext":
        for idx, line in enumerate(lines, start=1):
            m = _WIKITEXT_HEAD_RX.match(line)
            if m:
                heading = m.group(2).strip()
                anchors.append((idx, "section", _slug(heading[:36], f"wiki_{idx}"), line.strip()))
        return _anchors_to_events(lines, path, "wiki", anchors, band)
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        if ext == ".canvas":
            m = _CANVAS_JSON_RX.match(line)
            if not m:
                continue
            k = m.group(1).lower()
            kind = "section" if k in ("nodes", "edges") else "const"
            nm = _slug(f"{k}_{m.group(2)[:24]}", f"c_{idx}")
        elif ext == ".org_archive":
            m = _ORG_ARCHIVE_RX.match(line)
            if not m:
                continue
            kind, nm = "section", _slug(m.group(1)[:36], f"org_{idx}")
        elif ext == ".foswiki":
            m = _FOSWIKI_HEAD_RX.match(line)
            if not m:
                continue
            kind, nm = "section", _slug(m.group(1)[:36], f"fos_{idx}")
        elif ext == ".tiddler":
            m = _TIDDLER_META_RX.match(line)
            if not m:
                continue
            kind, nm = "const", _slug(f"{m.group(1)}_{m.group(2)[:24]}", f"tid_{idx}")
        else:
            m = (
                _CANVAS_JSON_RX.match(line)
                or _ORG_ARCHIVE_RX.match(line)
                or _WIKITEXT_HEAD_RX.match(line)
                or _FOSWIKI_HEAD_RX.match(line)
                or _TIDDLER_META_RX.match(line)
            )
            if not m:
                continue
            kind, nm = "section", _slug(st[:36], f"cnv_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "cnv", anchors, band)


_CC65_RX = re.compile(
    r"^\s*(?:"
    r"(MEMORY|SEGMENTS|FILES|FORMATS|FEATURES|SYMBOLS|SECTIONS|PHDRS|VERSION)\s*\{"
    r"|(\.macro|\.proc|\.scope|\.struct|\.enum|\.include|\.import|\.export|\.define)\s+([\"A-Za-z0-9_./-]+)"
    r"|([A-Za-z_][A-Za-z0-9_.-]{1,40})\s*:\s*(?:load|start|type|define|run)\s*="
    r")",
    re.I,
)


def extract_cc65_linker_retro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", ";", "//")):
            continue
        m = _CC65_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1).lower(), f"blk_{idx}")
        elif m.group(2):
            kw = m.group(2).lower()
            kind = "imports" if kw in (".include", ".import") else ("func" if kw in (".macro", ".proc") else "class")
            nm = _slug(m.group(3), f"asm_{idx}")
        else:
            kind, nm = "const", _slug(m.group(4), f"seg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "ld65", anchors, band)


_GEOJSONL_RX = re.compile(
    r"^\s*(?:"
    r"\x1e?\s*\{\s*\"type\"\s*:\s*\"(FeatureCollection|Feature|Point|LineString|Polygon|MultiPolygon)\""
    r"|<(gpx|trk|rte|wpt|gpxx:[A-Za-z0-9_]+)\b([^>]{0,80})>"
    r"|([0-9b-hjkmnp-z]{4,12})\s*[,:\t]\s*(.{0,60})"
    r")",
    re.I,
)


_GEOJSONL_PROP_NAME_RX = re.compile(r'"(?:name|NAME|Name|title|id|ADMIN|SOVEREIGNT)"\s*:\s*"([^"]{1,32})"')
_GEOJSONL_GEOM_TYPE_RX = re.compile(
    r'"geometry"\s*:\s*\{\s*"type"\s*:\s*"(Point|MultiPoint|LineString|MultiLineString|Polygon|MultiPolygon|GeometryCollection)"'
)


def _geojsonl_label(line: str, ftype: str, idx: int) -> str:
    mn = _GEOJSONL_PROP_NAME_RX.search(line)
    mg = _GEOJSONL_GEOM_TYPE_RX.search(line)
    name = mn.group(1) if mn else f"{ftype}#{idx}"
    return f"{name} [{mg.group(1)}]" if mg else name


def extract_geojsonl_spatial_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".geojsonl", ".ndgeojson"):
        feats: list[tuple[int, str, str]] = []
        for idx, line in enumerate(lines, start=1):
            st = line.strip()
            if not st or st.startswith("#"):
                continue
            m = _GEOJSONL_RX.match(line)
            if m and m.group(1):
                feats.append((idx, m.group(1), _geojsonl_label(st, m.group(1), idx)))
        anchors: list[tuple[int, str, str, str]] = []
        if len(feats) <= 45:
            for idx, ftype, lbl in feats:
                anchors.append((idx, "section", _slug(f"{ftype.lower()}_{idx}", f"geo_{idx}"), f"{ftype}: {lbl}"))
        else:
            # Partition large streams into balanced windows (divmod avoids a 1-line orphan tail or cap-45 cliff).
            target_windows = min(24, max(1, len(feats) // 4))
            base_sz, rem = divmod(len(feats), target_windows)
            pos = 0
            for w in range(target_windows):
                sz = base_sz + (1 if w < rem else 0)
                chunk = feats[pos : pos + sz]
                pos += sz
                s_ln, _, first_lbl = chunk[0]
                e_ln, _, last_lbl = chunk[-1]
                sig = f"{len(chunk)} features (L{s_ln}-L{e_ln}): {first_lbl} .. {last_lbl}" if len(chunk) > 1 else first_lbl
                anchors.append((s_ln, "section", f"batch_L{s_ln}", sig))
        return _anchors_to_events(lines, path, "geo", anchors, band)

    anchors = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _GEOJSONL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(f"{m.group(1).lower()}_{idx}", f"geo_{idx}")
        elif m.group(2):
            kind, nm = "class", _slug(f"{m.group(2)}_{idx}", f"gpx_{idx}")
        else:
            kind, nm = "const", _slug(m.group(4), f"gh_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "geo", anchors, band)


_CDISC_ODM_RX = re.compile(
    r"^\s*(?:"
    r"<(ODM|Study|GlobalVariables|MetaDataVersion|Protocol|StudyEventDef|FormDef|ItemGroupDef|ItemDef|CodeList|ClinicalData|SubjectData)\b([^>]{0,90})>"
    r"|(syntax|package|import|message|enum|service|rpc|extend|option)\s+([\"A-Za-z0-9_./-]+)"
    r"|(module|submodule|container|list|leaf|typedef|grouping|rpc|notification)\s+([A-Za-z0-9_.-]+)"
    r")",
    re.I,
)


def extract_cdisc_odm_proto2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#")):
            continue
        m = _CDISC_ODM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            kind = "class" if tag in ("ODM", "Study", "MetaDataVersion", "FormDef", "ItemGroupDef") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "imports" if kw == "import" else ("func" if kw == "rpc" else "class")
            nm = _slug(m.group(4), f"p2_{idx}")
        else:
            kw = m.group(5).lower()
            kind = "func" if kw == "rpc" else "class"
            nm = _slug(m.group(6), f"yg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "odm", anchors, band)


_ESAC_CHORD_RX = re.compile(
    r"^\s*(?:"
    r"(CUT|REG|TRD|KEY|MEL|TXT|FCT|CMT|BEM|CND)\[(.{0,70})"
    r"|(\[(?:Intro|Verse|Chorus|Bridge|Pre-Chorus|Outro|Solo|Interlude|Refrain|Coda)[^\]]{0,30}\])"
    r"|\{(title|t|subtitle|st|artist|key|capo|tempo|start_of_chorus|soc|start_of_verse|sov|start_of_bridge|sob)\s*(?::\s*([^}]{0,60}))?\}"
    r")",
    re.I,
)


def extract_esac_chord_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _ESAC_CHORD_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1).upper()
            kind = "const" if k in ("CUT", "REG", "KEY") else "section"
            nm = _slug(f"{k.lower()}_{m.group(2)[:24]}", f"es_{idx}")
        elif m.group(3):
            kind, nm = "section", _slug(m.group(3), f"sec_{idx}")
        else:
            k = m.group(4).lower()
            kind = "const" if k in ("title", "t", "artist", "key", "capo", "tempo") else "section"
            nm = _slug(f"{k}_{m.group(5) or idx}", k)
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "mus", anchors, band)
