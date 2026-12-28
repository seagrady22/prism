"""Prism Tier-244 zero-dependency skeleton extractors (#1202-#1206 -> 1,206 Universal Languages, Prism v29.1):
1. Obsidian Canvas, Org-Archive & Knowledge-Graph Wiki DSLs (.canvas/.org_archive/.wikitext/.foswiki/.tiddler, #1202)
2. cc65/6502 Linker Scripts & Retro Assembly Includes (.ld65/.cfg65/.i65/.inc65/.linker, #1203)
3. Streaming GeoJSONSeq & Garmin GPXX Spatial Specs (.geojsonl/.ndgeojson/.gpxx/.geohash, #1204)
4. CDISC ODM Clinical Trial XML & Proto2/Yanger Schemas (.odm/.cdisc/.proto2/.yanger, #1205)
5. EsAC Ethnomusicology & Guitar Chord-Sheet DSLs (.esac/.chord/.ug/.tux, #1206)
"""
from __future__ import annotations

import json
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


_GEOJSONL_TYPES: frozenset[str] = frozenset({
    "FeatureCollection",
    "Feature",
    "Point",
    "LineString",
    "Polygon",
    "MultiPolygon",
    "MultiPoint",
    "MultiLineString",
    "GeometryCollection",
})
_GEOJSONL_GEOM_TYPES: frozenset[str] = frozenset({
    "Point",
    "LineString",
    "Polygon",
    "MultiPolygon",
    "MultiPoint",
    "MultiLineString",
    "GeometryCollection",
})
_GEOJSONL_RX = re.compile(
    r"^(?:"
    r'\{\s*"type"\s*:\s*"(FeatureCollection|Feature|Point|LineString|Polygon|MultiPolygon|MultiPoint|MultiLineString|GeometryCollection)"'
    r"|<(gpx|trk|rte|wpt|gpxx:[A-Za-z0-9_]+)\b([^>\n]{0,80})>"
    r"|([0-9b-hjkmnp-z]{4,12})[ \t]*[,:\t][ \t]*([^\n]{0,60})"
    r")",
    re.I,
)
_GEOJSONL_TYPE_FB_RX = re.compile(
    r'"type"[ \t]*:[ \t]*"(FeatureCollection|Feature|Point|LineString|Polygon|MultiPolygon|MultiPoint|MultiLineString|GeometryCollection)"'
)
_GEOJSONL_NAME_RX = re.compile(r'"(?:name|NAME)"[ \t]*:[ \t]*"((?:[^"\\\n]|\\[^\n])+)"')
_GEOJSONL_ID_RX = re.compile(
    r'"id"[ \t]*:[ \t]*(?:"((?:[^"\\\n]|\\[^\n])+)"|(-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)(?=[,\s}]))'
)
_GEOJSONL_GEOM_RX = re.compile(
    r'"geometry"[ \t]*:[ \t]*\{[ \t]*"type"[ \t]*:[ \t]*"(Point|LineString|Polygon|MultiPoint|MultiLineString|MultiPolygon|GeometryCollection)"'
)
_GEOJSONL_ANCHOR_CAP = 96
_GEOJSONL_MAX_SCAN_LINES = 50_000
_GEOJSONL_PREAMBLE_LINES = 256
_GEOJSONL_JSON_PARSE_LIMIT = 32_768


_GEOJSONL_JSON_STRUCT_RE = re.compile(r'["{}\[\]]')
_GEOJSONL_JSON_WS_SKIP_RE = re.compile(r"[^ \t\r\n]")
_GEOJSONL_JSON_SCALAR_END_RE = re.compile(r'[ \t\r\n,}"{\[]')
_GEOJSONL_SCAN_MAX_STEPS = 250_000


def _geojsonl_safe_utf8(text: str) -> str:
    return text.encode("utf-8", "replace").decode("utf-8")


def _geojsonl_skip_json_str(text: str, quote_pos: int) -> int:
    pos = quote_pos + 1
    n = len(text)
    while pos < n:
        q = text.find('"', pos)
        if q == -1:
            return -1
        bs = 0
        j = q - 1
        while j > quote_pos and text[j] == "\\":
            bs += 1
            j -= 1
        if bs % 2 == 0:
            return q
        pos = q + 1
    return -1


def _geojsonl_decode_json_str(text: str, start_q: int, end_q: int) -> str | None:
    raw = text[start_q + 1 : end_q]
    if "\\" not in raw:
        return raw
    try:
        val = json.loads(text[start_q : end_q + 1])
    except (ValueError, RecursionError):
        return None
    return val if isinstance(val, str) else None


def _geojsonl_scan_depth1_strings(
    text: str,
    wanted: frozenset[str],
    *,
    max_steps: int = _GEOJSONL_SCAN_MAX_STEPS,
) -> tuple[dict[str, str], bool]:
    """C-accelerated O(N) depth-1 JSON string-field scanner (decodes \\uXXXX escapes)."""
    found: dict[str, str] = {}
    n = len(text)
    ws_m = _GEOJSONL_JSON_WS_SKIP_RE.search(text)
    if ws_m is None or text[ws_m.start()] != "{":
        return found, False
    pos = ws_m.start() + 1
    depth_obj = 1
    depth_arr = 0
    expect_key = True
    steps = 0
    while pos < n and steps < max_steps:
        steps += 1
        if depth_obj > 1 or depth_arr > 0:
            sm = _GEOJSONL_JSON_STRUCT_RE.search(text, pos)
            if sm is None:
                return found, False
            pos = sm.start()
            ch = text[pos]
            if ch == '"':
                end_q = _geojsonl_skip_json_str(text, pos)
                if end_q == -1:
                    return found, False
                pos = end_q + 1
            elif ch == "{":
                depth_obj += 1
                pos += 1
            elif ch == "}":
                depth_obj -= 1
                pos += 1
                if depth_obj <= 0:
                    return found, False
            elif ch == "[":
                depth_arr += 1
                pos += 1
            else:
                depth_arr -= 1
                pos += 1
            continue
        wm = _GEOJSONL_JSON_WS_SKIP_RE.search(text, pos)
        if wm is None:
            return found, False
        pos = wm.start()
        ch = text[pos]
        if ch == "}":
            return found, False
        if ch == ",":
            expect_key = True
            pos += 1
            continue
        if ch == '"':
            end_q = _geojsonl_skip_json_str(text, pos)
            if end_q == -1:
                return found, False
            if expect_key:
                expect_key = False
                k_start, k_end = pos, end_q
                pos = end_q + 1
                cm = _GEOJSONL_JSON_WS_SKIP_RE.search(text, pos)
                if cm is None:
                    return found, False
                pos = cm.start()
                if text[pos] == ":":
                    pos += 1
                    vm = _GEOJSONL_JSON_WS_SKIP_RE.search(text, pos)
                    if vm is None:
                        return found, False
                    pos = vm.start()
                    vch = text[pos]
                    if vch == '"':
                        v_end = _geojsonl_skip_json_str(text, pos)
                        if v_end == -1:
                            return found, False
                        kstr = _geojsonl_decode_json_str(text, k_start, k_end)
                        if kstr in wanted and kstr not in found:
                            vstr = _geojsonl_decode_json_str(text, pos, v_end)
                            if vstr is not None:
                                found[kstr] = vstr
                        pos = v_end + 1
                        continue
                    if vch == "{":
                        depth_obj += 1
                        pos += 1
                        continue
                    if vch == "[":
                        depth_arr += 1
                        pos += 1
                        continue
                    se = _GEOJSONL_JSON_SCALAR_END_RE.search(text, pos)
                    val_end = se.start() if se else n
                    kstr = _geojsonl_decode_json_str(text, k_start, k_end)
                    if kstr == "id" and "id" in wanted and "id" not in found and "id_num" not in found:
                        raw_num = text[pos:val_end]
                        if raw_num and raw_num not in ("true", "false", "null"):
                            found["id_num"] = raw_num
                    pos = val_end
                    continue
            else:
                pos = end_q + 1
            continue
        if ch == "{":
            depth_obj += 1
            expect_key = False
            pos += 1
        elif ch == "[":
            depth_arr += 1
            expect_key = False
            pos += 1
        else:
            se = _GEOJSONL_JSON_SCALAR_END_RE.search(text, pos)
            pos = se.start() if se else n
    return found, (steps >= max_steps and pos < n)


def _geojsonl_scan_tail_depth1_strings(
    source: str,
    tail_start: int,
    wanted: frozenset[str],
) -> dict[str, str]:
    """Read top-level string fields from ``source[tail_start:]`` when prefix scan hit step cap."""
    tail = source[tail_start:]
    end = len(tail) - 1
    while end >= 0 and tail[end] in " \t\r\n":
        end -= 1
    if end < 0 or tail[end] != "}":
        return {}
    pos = end - 1
    depth = 0
    in_str = False
    last_comma = -1
    root_open = -1
    while pos >= 0:
        ch = tail[pos]
        if in_str:
            if ch == '"':
                bs = 0
                j = pos - 1
                while j >= 0 and tail[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    in_str = False
            pos -= 1
            continue
        if ch == '"':
            in_str = True
        elif ch in "}]":
            depth += 1
        elif ch in "{[":
            if depth == 0:
                if ch == "{":
                    root_open = pos
                else:
                    return {}
                break
            depth -= 1
        elif ch == "," and depth == 0:
            last_comma = pos
        pos -= 1
    if root_open != -1:
        if in_str or depth != 0:
            return {}
        prev_idx = tail_start + root_open - 1
        while prev_idx >= 0 and source[prev_idx] in " \t\r\n":
            prev_idx -= 1
        if prev_idx >= 0:
            return {}
        frag = tail[root_open : end + 1]
    elif not in_str and depth == 0 and pos < 0:
        prev_idx = tail_start - 1
        while prev_idx >= 0 and source[prev_idx] in " \t\r\n":
            prev_idx -= 1
        if prev_idx >= 0 and source[prev_idx] in ",{":
            frag = "{" + tail[: end + 1]
        elif last_comma != -1:
            frag = "{" + tail[last_comma + 1 : end + 1]
        else:
            return {}
    elif last_comma != -1:
        frag = "{" + tail[last_comma + 1 : end + 1]
    else:
        return {}
    found, _ = _geojsonl_scan_depth1_strings(frag, wanted)
    return found


def _geojsonl_parse_feature(st: str) -> tuple[str, str] | None:
    if not st.startswith("{"):
        return None
    if len(st) <= _GEOJSONL_JSON_PARSE_LIMIT:
        parsed_json = False
        obj: object = None
        try:
            obj = json.loads(st)
            parsed_json = True
        except (ValueError, RecursionError):
            parsed_json = False
        if parsed_json:
            if not isinstance(obj, dict):
                return None
            ftype = obj.get("type")
            if not (isinstance(ftype, str) and ftype in _GEOJSONL_TYPES):
                return None
            props = obj.get("properties")
            name_val = ""
            if isinstance(props, dict):
                raw_nm = props.get("name")
                if not (isinstance(raw_nm, str) and raw_nm.strip()):
                    raw_nm = props.get("NAME")
                if isinstance(raw_nm, str) and raw_nm.strip():
                    name_val = " ".join(_geojsonl_safe_utf8(raw_nm).strip().split())[:48]
            geom = obj.get("geometry")
            gtype = (
                geom.get("type")
                if isinstance(geom, dict)
                and isinstance(geom.get("type"), str)
                and geom.get("type") in _GEOJSONL_GEOM_TYPES
                else ""
            )
            geom_part = f" ({gtype})" if gtype else ""
            if name_val:
                return ftype, _geojsonl_safe_utf8(f'{ftype} "{name_val}"{geom_part}')
            id_val = obj.get("id")
            if id_val is not None and not isinstance(id_val, bool) and isinstance(id_val, (str, int, float)):
                id_str = " ".join(_geojsonl_safe_utf8(str(id_val)).strip().split())[:48]
                if id_str:
                    if isinstance(id_val, str):
                        return ftype, _geojsonl_safe_utf8(f'{ftype} "{id_str}"{geom_part}')
                    return ftype, _geojsonl_safe_utf8(f"{ftype} id={id_str}{geom_part}")
            return ftype, _geojsonl_safe_utf8(f"{ftype}{geom_part}" if gtype else st[:110])
    wanted = frozenset({"type", "id", "name"})
    top_fields, hit_cap = _geojsonl_scan_depth1_strings(st, wanted)
    if hit_cap and "type" not in top_fields:
        trimmed_end = len(st)
        while trimmed_end > 0 and st[trimmed_end - 1] in " \t\r\n":
            trimmed_end -= 1
        if trimmed_end > 0:
            tail_start = max(0, trimmed_end - 16_384)
            tail_fields = _geojsonl_scan_tail_depth1_strings(st[:trimmed_end], tail_start, wanted)
            for k, v in tail_fields.items():
                top_fields.setdefault(k, v)
    ftype = top_fields.get("type", "")
    if not (ftype and ftype in _GEOJSONL_TYPES):
        return None
    probe = st[:8192]
    geom_m = _GEOJSONL_GEOM_RX.search(probe)
    geom_part = f" ({geom_m.group(1)})" if geom_m else ""
    nm_m = _GEOJSONL_NAME_RX.search(probe)
    if nm_m and nm_m.group(1).strip():
        label = " ".join(_geojsonl_safe_utf8(nm_m.group(1)).strip().split())[:48]
        return ftype, _geojsonl_safe_utf8(f'{ftype} "{label}"{geom_part}')
    raw_top_id = top_fields.get("id", "")
    if raw_top_id.strip():
        label = " ".join(_geojsonl_safe_utf8(raw_top_id).strip().split())[:48]
        return ftype, _geojsonl_safe_utf8(f'{ftype} "{label}"{geom_part}')
    raw_top_id_num = top_fields.get("id_num", "")
    if raw_top_id_num:
        return ftype, _geojsonl_safe_utf8(f"{ftype} id={raw_top_id_num[:48]}{geom_part}")
    id_m = _GEOJSONL_ID_RX.search(probe)
    if id_m:
        if id_m.group(1) and id_m.group(1).strip():
            label = " ".join(_geojsonl_safe_utf8(id_m.group(1)).strip().split())[:48]
            return ftype, _geojsonl_safe_utf8(f'{ftype} "{label}"{geom_part}')
        if id_m.group(2):
            return ftype, _geojsonl_safe_utf8(f"{ftype} id={id_m.group(2)[:48]}{geom_part}")
    return ftype, _geojsonl_safe_utf8(f"{ftype}{geom_part}" if geom_part else st[:110])


def _geojsonl_reserve_id(base: str, used_ids: set[str]) -> str:
    if base not in used_ids:
        used_ids.add(base)
        return base
    n = 2
    while f"{base}_{n}" in used_ids:
        n += 1
    cand = f"{base}_{n}"
    used_ids.add(cand)
    return cand


def extract_geojsonl_spatial_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    n_lines = len(lines)
    if n_lines == 0:
        return ()
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    is_geojsonl = ext in (".geojsonl", ".ndgeojson")
    if is_geojsonl and n_lines > _GEOJSONL_MAX_SCAN_LINES:
        pre_end = min(n_lines, _GEOJSONL_PREAMBLE_LINES)
        tail_budget = _GEOJSONL_MAX_SCAN_LINES - pre_end
        tail_span = n_lines - pre_end
        scan_indices = list(range(pre_end)) + [
            pre_end + round(i * (tail_span - 1) / max(1, tail_budget - 1))
            for i in range(tail_budget)
        ]
    else:
        scan_indices = range(n_lines)
    raw_anchors: list[tuple[int, str, str, str]] = []
    for zero_idx in scan_indices:
        idx = zero_idx + 1
        st = lines[zero_idx].strip()
        if not st or st.startswith("#"):
            continue
        if st.startswith("{"):
            parsed = _geojsonl_parse_feature(st)
            if parsed is not None:
                ftype, sig = parsed
                raw_anchors.append((idx, "section", _slug(f"{ftype.lower()}_{idx}", f"geo_{idx}"), sig))
            continue
        m = _GEOJSONL_RX.match(st)
        if not m:
            continue
        if m.group(2):
            raw_anchors.append((idx, "class", _slug(f"{m.group(2)}_{idx}", f"gpx_{idx}"), st[:110]))
        elif m.group(4):
            raw_anchors.append((idx, "const", _slug(m.group(4), f"gh_{idx}"), st[:110]))
    if not raw_anchors:
        return _chunk_fallback(lines, path, "geo", band)
    if len(raw_anchors) > _GEOJSONL_ANCHOR_CAP:
        n_raw = len(raw_anchors)
        sampled: list[tuple[int, str, str, str]] = []
        seen_idx: set[int] = set()
        for i in range(_GEOJSONL_ANCHOR_CAP):
            pos = round(i * (n_raw - 1) / (_GEOJSONL_ANCHOR_CAP - 1))
            if pos not in seen_idx:
                seen_idx.add(pos)
                sampled.append(raw_anchors[pos])
        anchors = sampled
    else:
        anchors = raw_anchors
    out: list[SkeletonEvent] = []
    used_ids: set[str] = set()
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), "geo header")
        out.append(_make_ev(lines, path, "block", _geojsonl_reserve_id("geo:header", used_ids), 1, anchors[0][0] - 1, hsig, band))
    max_span = 160
    for a_idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[a_idx + 1][0] - 1) if a_idx + 1 < len(anchors) else n_lines
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = f"geo:{name}" if part == 1 else f"geo:{name}_L{cur}"
            eid = _geojsonl_reserve_id(base_nm, used_ids)
            if part == 1:
                seg_sig = sig
            else:
                first_st = next((lines[k - 1].strip() for k in range(cur, seg_end + 1) if lines[k - 1].strip()), "")
                parsed_seg = _geojsonl_parse_feature(first_st) if first_st.startswith("{") else None
                if parsed_seg is not None:
                    seg_sig = parsed_seg[1]
                elif first_st:
                    seg_sig = first_st[:110]
                else:
                    seg_sig = f"geo L{cur}-{seg_end}"
            out.append(_make_ev(lines, path, kind, eid, cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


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
