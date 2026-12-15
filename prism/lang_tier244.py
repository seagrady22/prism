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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_CANVAS_WIKI_RX = re.compile(
    r"^\s*(?:"
    r"\"(nodes|edges|id|type|file|text|fromNode|toNode)\"\s*:\s*(.{0,60})"
    r"|(\*{1,6}\s+.{1,80})"
    r"|(={2,6}\s*[^=]{1,80}={2,6})"
    r"|(---\+*\s*.{1,80})"
    r"|(title|tags|created|modified|type)\s*:\s*(.{0,70})"
    r")",
    re.I,
)


def extract_canvas_wiki_archive_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _CANVAS_WIKI_RX.match(line)
        if not m:
            continue
        if m.group(1):
            k = m.group(1).lower()
            kind = "section" if k in ("nodes", "edges") else "const"
            nm = _slug(f"{k}_{m.group(2)[:24]}", f"c_{idx}")
        elif m.group(3):
            kind, nm = "section", _slug(m.group(3)[:36], f"org_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(m.group(4).strip("= ")[:36], f"wiki_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(m.group(5)[:36], f"fos_{idx}")
        else:
            kind, nm = "const", _slug(f"{m.group(6)}_{m.group(7)[:24]}", f"tid_{idx}")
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


def extract_geojsonl_spatial_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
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
