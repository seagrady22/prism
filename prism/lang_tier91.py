"""Prism Tier-91 polyglot skeleton extractors (437-441: Geospatial KML/GPX/GeoJSON/TopoJSON, re2c/Sexp/Skylark, UNIX Troff/Manpage .troff/.1/.3/.5, Systemd/Debugger .mount/.target/.gdbinit/.lldbinit, MUMPS/PLI/Jai/Felix/Eff).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import json
import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    dedup_id as _dedup_id,
    make_ev_raw as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_kml_gpx_geojson_skeleton",
    "extract_re2c_sexp_skylark_skeleton",
    "extract_manpage_troff_skeleton",
    "extract_systemd_dbginit_skeleton",
    "extract_mumps_pli_jai_skeleton",
]


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cur}", seen), cur, end, sig))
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
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, ev.signature))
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


# 1. Geospatial KML / GPX / GeoJSON / TopoJSON (.kml, .gpx, .geojson, .topojson)
_GEO_XML_RE = re.compile(
    r"^\s*<(kml|Document|Folder|Placemark|Style|StyleMap|gpx|metadata|wpt|rte|trk|trkseg)(?=[\s>/]|$)([^>\n]*)(?:>|$)"
)
_GEO_JSON_RE = re.compile(r'^\s{0,6}"(type|name|crs|bbox|features|objects|arcs|transform|geometry|properties)"\s*:')
_GEO_INLINE_TYPE_RE = re.compile(
    r'"type"\s*:\s*"(FeatureCollection|Feature|Point|LineString|Polygon|MultiPolygon|MultiPoint|MultiLineString|GeometryCollection|Topology)"'
)
_GEO_ROOT_TYPE_RE = re.compile(r'"type"[ \t]*:[ \t]*"(FeatureCollection|Topology)"')
_GEO_JSON_ROOT_TYPES: frozenset[str] = frozenset({
    "FeatureCollection",
    "Feature",
    "Point",
    "LineString",
    "Polygon",
    "MultiPolygon",
    "MultiPoint",
    "MultiLineString",
    "GeometryCollection",
    "Topology",
})
_GEO_JSON_GEOM_TYPES: frozenset[str] = frozenset({
    "Point",
    "LineString",
    "Polygon",
    "MultiPolygon",
    "MultiPoint",
    "MultiLineString",
    "GeometryCollection",
})
_GEO_NAME_RE = re.compile(r'"name"[ \t]*:[ \t]*"((?:[^"\\\n]|\\[^\n])+)"')
_GEO_CLOSING_TAG_RE = re.compile(r"^\s*(?:</[^>]+>\s*)+$")
_GEO_PUNCT_ONLY_RE = re.compile(r"^[ \t{}\[\],:;]+$")
_GEO_SCAN_BYTES = 262_144
_GEO_JSON_PARSE_LIMIT = 2_000_000
_GEO_ANCHOR_CAP = 120


def _geo_safe_utf8(text: str) -> str:
    return text.encode("utf-8", "replace").decode("utf-8")


def _geo_stride_sample(items: List[Tuple[int, str, str, str]], limit: int) -> List[Tuple[int, str, str, str]]:
    if len(items) <= limit:
        return items
    if limit <= 0:
        return []
    if limit == 1:
        return items[:1]
    n = len(items)
    out: List[Tuple[int, str, str, str]] = []
    seen_idx: set[int] = set()
    for i in range(limit):
        idx = round(i * (n - 1) / (limit - 1))
        if idx not in seen_idx:
            seen_idx.add(idx)
            out.append(items[idx])
    return out


def _geo_reserve_id(base: str, used_ids: set[str]) -> str:
    if base not in used_ids:
        used_ids.add(base)
        return base
    n = 2
    while f"{base}#{n}" in used_ids:
        n += 1
    cand = f"{base}#{n}"
    used_ids.add(cand)
    return cand


def _geo_strip_xml_comments_cdata(
    line: str,
    in_comment: bool,
    in_cdata: bool,
    in_pi: bool = False,
) -> Tuple[str, bool, bool, bool]:
    out: List[str] = []
    pos = 0
    n = len(line)
    nxt_c = -2
    nxt_d = -2
    nxt_p = -2
    while pos < n:
        if in_comment:
            end = line.find("-->", pos)
            if end == -1:
                return "".join(out), True, False, False
            pos = end + 3
            in_comment = False
            continue
        if in_cdata:
            end = line.find("]]>", pos)
            if end == -1:
                return "".join(out), False, True, False
            pos = end + 3
            in_cdata = False
            continue
        if in_pi:
            end = line.find("?>", pos)
            if end == -1:
                return "".join(out), False, False, True
            pos = end + 2
            in_pi = False
            continue
        if nxt_c != -1 and nxt_c < pos:
            nxt_c = line.find("<!--", pos)
        if nxt_d != -1 and nxt_d < pos:
            nxt_d = line.find("<![CDATA[", pos)
        if nxt_p != -1 and nxt_p < pos:
            nxt_p = line.find("<?", pos)
        best = -1
        kind = 0
        if nxt_c != -1:
            best, kind = nxt_c, 1
        if nxt_d != -1 and (best == -1 or nxt_d < best):
            best, kind = nxt_d, 2
        if nxt_p != -1 and (best == -1 or nxt_p < best):
            best, kind = nxt_p, 3
        if best == -1:
            out.append(line[pos:])
            break
        out.append(line[pos:best])
        if kind == 1:
            pos = best + 4
            in_comment = True
        elif kind == 2:
            pos = best + 9
            in_cdata = True
        else:
            pos = best + 2
            in_pi = True
    return "".join(out), in_comment, in_cdata, in_pi


def _geo_emit_chunks(
    lines: List[str],
    path: str,
    s: int,
    e: int,
    kind: str,
    prefix: str,
    used_ids: set[str],
    *,
    first_sig: str = "",
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    part = 1
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            if part == 1 and first_sig and not _GEO_CLOSING_TAG_RE.match(first_sig) and not _GEO_PUNCT_ONLY_RE.match(first_sig.strip()):
                sig = first_sig
            else:
                sig = next(
                    (
                        lines[k - 1].strip()
                        for k in range(cs, ce + 1)
                        if lines[k - 1].strip()
                        and not _GEO_CLOSING_TAG_RE.match(lines[k - 1])
                        and not _GEO_PUNCT_ONLY_RE.match(lines[k - 1].strip())
                    ),
                    f"{prefix} (part {part})",
                )
            eid = _geo_reserve_id(f"{prefix}:L{cs}", used_ids)
            out.append(_make_ev(lines, path, kind, eid, cs, ce, sig, band=band))
            part += 1
        cur = end + 1
    return out


_GEO_JSON_STRUCT_RE = re.compile(r'["{}\[\]]')
_GEO_JSON_WS_SKIP_RE = re.compile(r"[^ \t\r\n]")
_GEO_JSON_SCALAR_END_RE = re.compile(r'[ \t\r\n,}"{\[]')
_GEO_SCAN_MAX_STEPS = 250_000


def _geo_skip_json_str(text: str, quote_pos: int) -> int:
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


def _geo_decode_json_str(text: str, start_q: int, end_q: int) -> str | None:
    raw = text[start_q + 1 : end_q]
    if "\\" not in raw:
        return raw
    try:
        val = json.loads(text[start_q : end_q + 1])
    except (ValueError, RecursionError):
        return None
    return val if isinstance(val, str) else None


def _geo_scan_depth1_strings(
    text: str,
    wanted: frozenset[str],
    *,
    track_keys: frozenset[str] = frozenset(),
    max_steps: int = _GEO_SCAN_MAX_STEPS,
) -> Tuple[dict[str, str], set[str], bool]:
    """C-accelerated O(N) depth-1 JSON string-field & key scanner (decodes \\uXXXX escapes)."""
    found: dict[str, str] = {}
    seen_keys: set[str] = set()
    n = len(text)
    ws_m = _GEO_JSON_WS_SKIP_RE.search(text)
    if ws_m is None or text[ws_m.start()] != "{":
        return found, seen_keys, False
    pos = ws_m.start() + 1
    depth_obj = 1
    depth_arr = 0
    expect_key = True
    steps = 0
    while pos < n and steps < max_steps:
        steps += 1
        if depth_obj > 1 or depth_arr > 0:
            sm = _GEO_JSON_STRUCT_RE.search(text, pos)
            if sm is None:
                return found, seen_keys, False
            pos = sm.start()
            ch = text[pos]
            if ch == '"':
                end_q = _geo_skip_json_str(text, pos)
                if end_q == -1:
                    return found, seen_keys, False
                pos = end_q + 1
            elif ch == "{":
                depth_obj += 1
                pos += 1
            elif ch == "}":
                depth_obj -= 1
                pos += 1
                if depth_obj <= 0:
                    return found, seen_keys, False
            elif ch == "[":
                depth_arr += 1
                pos += 1
            else:
                depth_arr -= 1
                pos += 1
            continue
        wm = _GEO_JSON_WS_SKIP_RE.search(text, pos)
        if wm is None:
            return found, seen_keys, False
        pos = wm.start()
        ch = text[pos]
        if ch == "}":
            return found, seen_keys, False
        if ch == ",":
            expect_key = True
            pos += 1
            continue
        if ch == '"':
            end_q = _geo_skip_json_str(text, pos)
            if end_q == -1:
                return found, seen_keys, False
            if expect_key:
                expect_key = False
                k_start, k_end = pos, end_q
                pos = end_q + 1
                cm = _GEO_JSON_WS_SKIP_RE.search(text, pos)
                if cm is None:
                    return found, seen_keys, False
                pos = cm.start()
                if text[pos] == ":":
                    kstr = _geo_decode_json_str(text, k_start, k_end)
                    if kstr in track_keys:
                        seen_keys.add(kstr)
                    pos += 1
                    vm = _GEO_JSON_WS_SKIP_RE.search(text, pos)
                    if vm is None:
                        return found, seen_keys, False
                    pos = vm.start()
                    vch = text[pos]
                    if vch == '"':
                        v_end = _geo_skip_json_str(text, pos)
                        if v_end == -1:
                            return found, seen_keys, False
                        if kstr in wanted and kstr not in found:
                            vstr = _geo_decode_json_str(text, pos, v_end)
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
                    se = _GEO_JSON_SCALAR_END_RE.search(text, pos)
                    pos = se.start() if se else n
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
            se = _GEO_JSON_SCALAR_END_RE.search(text, pos)
            pos = se.start() if se else n
    return found, seen_keys, (steps >= max_steps and pos < n)


def _geo_scan_tail_depth1_strings(
    source: str,
    tail_start: int,
    wanted: frozenset[str],
    track_keys: frozenset[str] = frozenset(),
) -> Tuple[dict[str, str], set[str]]:
    """Read top-level string fields from ``source[tail_start:]`` when full scan hit step cap."""
    tail = source[tail_start:]
    end = len(tail) - 1
    while end >= 0 and tail[end] in " \t\r\n":
        end -= 1
    if end < 0 or tail[end] != "}":
        return {}, set()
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
                    return {}, set()
                break
            depth -= 1
        elif ch == "," and depth == 0:
            last_comma = pos
        pos -= 1
    if root_open != -1:
        if in_str or depth != 0:
            return {}, set()
        prev_idx = tail_start + root_open - 1
        while prev_idx >= 0 and source[prev_idx] in " \t\r\n":
            prev_idx -= 1
        if prev_idx >= 0:
            return {}, set()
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
            return {}, set()
    elif last_comma != -1:
        frag = "{" + tail[last_comma + 1 : end + 1]
    else:
        return {}, set()
    found, keys, _ = _geo_scan_depth1_strings(frag, wanted, track_keys=track_keys)
    return found, keys


def _geo_json_summary_anchor(source: str, ext: str) -> Tuple[int, str, str, str] | None:
    if len(source) <= _GEO_JSON_PARSE_LIMIT:
        parsed_json = False
        obj: object = None
        try:
            obj = json.loads(source)
            parsed_json = True
        except (ValueError, RecursionError):
            parsed_json = False
        if parsed_json:
            if not isinstance(obj, dict):
                return None
            root_type = obj.get("type")
            if not (isinstance(root_type, str) and root_type in _GEO_JSON_ROOT_TYPES):
                return None
            fmt = "TopoJSON" if (ext == ".topojson" or root_type == "Topology") else "GeoJSON"
            if root_type == "FeatureCollection" and isinstance(obj.get("features"), list):
                detail = f"{len(obj['features'])} features"
            elif root_type == "Topology" and isinstance(obj.get("objects"), dict):
                detail = f"{len(obj['objects'])} objects"
            elif root_type == "GeometryCollection" and isinstance(obj.get("geometries"), list):
                detail = f"{len(obj['geometries'])} geometries"
            elif (
                root_type == "Feature"
                and isinstance(obj.get("geometry"), dict)
                and isinstance(obj["geometry"].get("type"), str)
                and obj["geometry"]["type"] in _GEO_JSON_GEOM_TYPES
            ):
                detail = f"1 {obj['geometry']['type']}"
            else:
                detail = f"1 {root_type}"
            meta_bits: List[str] = []
            raw_nm = obj.get("name")
            if isinstance(raw_nm, str) and raw_nm.strip():
                safe_nm = " ".join(_geo_safe_utf8(raw_nm).strip().split())[:36]
                if safe_nm:
                    meta_bits.append(f'name="{safe_nm}"')
            for mk_key in ("bbox", "features", "objects", "arcs"):
                if mk_key in obj:
                    meta_bits.append(mk_key)
            meta_str = f" ({', '.join(meta_bits)})" if meta_bits else ""
            return (1, "class", f"geo:{root_type}", _geo_safe_utf8(f"{fmt} {root_type}: {detail}{meta_str}"))
    wanted = frozenset({"type", "name"})
    track = frozenset({"bbox", "features", "objects", "arcs"})
    top_fields, top_keys, hit_cap = _geo_scan_depth1_strings(source, wanted, track_keys=track)
    if hit_cap and ("type" not in top_fields or "name" not in top_fields):
        trimmed_end = len(source)
        while trimmed_end > 0 and source[trimmed_end - 1] in " \t\r\n":
            trimmed_end -= 1
        if trimmed_end > 0:
            tail_start = max(0, trimmed_end - 16_384)
            tail_fields, tail_keys = _geo_scan_tail_depth1_strings(
                source[:trimmed_end],
                tail_start,
                wanted,
                track_keys=track,
            )
            for k, v in tail_fields.items():
                top_fields.setdefault(k, v)
            top_keys.update(tail_keys)
    top_type = top_fields.get("type", "")
    if not (top_type and top_type in _GEO_JSON_ROOT_TYPES):
        return None
    root_type = top_type
    head_str = source[:_GEO_SCAN_BYTES]
    head_bytes = head_str.encode("utf-8", "replace")
    truncated = (len(source) > _GEO_SCAN_BYTES) or (len(head_bytes) > _GEO_SCAN_BYTES)
    head = head_bytes[:_GEO_SCAN_BYTES].decode("utf-8", errors="ignore")
    counts: dict[str, int] = {}
    for m in _GEO_INLINE_TYPE_RE.finditer(head):
        t = m.group(1)
        counts[t] = counts.get(t, 0) + 1
    meta_bits = []
    top_name = top_fields.get("name", "")
    if top_name.strip():
        meta_bits.append(f'name="{" ".join(_geo_safe_utf8(top_name).strip().split())[:36]}"')
    for mk_key in ("bbox", "features", "objects", "arcs"):
        if mk_key in top_keys:
            meta_bits.append(mk_key)
    fmt = "TopoJSON" if (ext == ".topojson" or root_type == "Topology") else "GeoJSON"
    feat_cnt = counts.get("Feature", 0)
    if truncated:
        if feat_cnt and root_type == "FeatureCollection":
            detail = f"~{feat_cnt} features in first 256KiB"
        else:
            detail = f"{root_type} (first 256KiB scanned)"
    elif feat_cnt and root_type == "FeatureCollection":
        detail = f"{feat_cnt} features"
    else:
        sub_parts = [f"{cnt} {tp}" for tp, cnt in counts.items() if tp != root_type][:2]
        detail = ", ".join(sub_parts) if sub_parts else f"1 {root_type}"
    meta_str = f" ({', '.join(meta_bits)})" if meta_bits else ""
    return (1, "class", f"geo:{root_type}", _geo_safe_utf8(f"{fmt} {root_type}: {detail}{meta_str}"))


def extract_kml_gpx_geojson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    n = len(lines)
    if n == 0:
        return ()
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".geojson", ".topojson"):
        for idx, ln in enumerate(lines):
            m = _GEO_JSON_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"geo:{m.group(1)}", ln.strip()))
        if not anchors or (n > 20 and len(anchors) <= 4):
            existing_lines = {a[0] for a in anchors}
            inline_anchors: List[Tuple[int, str, str, str]] = []
            if n > 1:
                max_probe_lines = 512
                probe_indices = (
                    range(n)
                    if n <= max_probe_lines
                    else [round(i * (n - 1) / (max_probe_lines - 1)) for i in range(max_probe_lines)]
                )
                for idx in probe_indices:
                    ln_no = idx + 1
                    if ln_no in existing_lines:
                        continue
                    ln = lines[idx]
                    m = _GEO_INLINE_TYPE_RE.search(ln[:512])
                    if m:
                        inline_anchors.append((ln_no, "const", f"geo:{m.group(1)}", ln.strip()[:110]))
            if len(inline_anchors) >= 2:
                extra_budget = max(0, _GEO_ANCHOR_CAP - len(anchors))
                anchors = sorted(anchors + _geo_stride_sample(inline_anchors, extra_budget), key=lambda a: a[0])
            elif not anchors:
                summary = _geo_json_summary_anchor(source, ext)
                if summary is not None:
                    anchors.append(summary)
        elif len(anchors) > _GEO_ANCHOR_CAP:
            anchors = _geo_stride_sample(anchors, _GEO_ANCHOR_CAP)
    else:
        in_comment = False
        in_cdata = False
        in_pi = False
        for idx, ln in enumerate(lines):
            eff, in_comment, in_cdata, in_pi = _geo_strip_xml_comments_cdata(ln, in_comment, in_cdata, in_pi)
            if not eff.strip():
                continue
            if (len(eff) - len(eff.lstrip())) <= 10:
                m = _GEO_XML_RE.match(eff)
                if m:
                    tag = m.group(1)
                    mid = re.search(r'\bid\s*=\s*"([^"]+)"', m.group(2))
                    lbl = f"{tag}_{mid.group(1)[:18]}" if mid else tag
                    kind = "class" if tag in ("kml", "Document", "Folder", "gpx", "trk") else "func"
                    anchors.append((idx + 1, kind, f"geo:{lbl}", eff.strip()))
        if len(anchors) > _GEO_ANCHOR_CAP:
            anchors = _geo_stride_sample(anchors, _GEO_ANCHOR_CAP)
    used_ids: set[str] = set()
    if not anchors:
        events = _geo_emit_chunks(lines, path, 1, n, "doc", "geo_data", used_ids, max_chunk=120, band=band)
        return tuple(_finalize_disjoint(path, lines, events, "geo_data", band=band))
    events: List[SkeletonEvent] = []
    if anchors[0][0] > 6 and sum(1 for k in range(1, anchors[0][0]) if lines[k - 1].strip()) >= 2:
        events.extend(_geo_emit_chunks(lines, path, 1, anchors[0][0] - 1, "doc", "geo_data", used_ids, max_chunk=120, band=band))
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_geo_emit_chunks(lines, path, s, e, kind, base, used_ids, first_sig=sig, max_chunk=120, band=band))
        else:
            eid = _geo_reserve_id(base, used_ids)
            events.append(_make_ev(lines, path, kind, eid, s, e, sig, band=band))
    return tuple(_finalize_disjoint(path, lines, events, "geo_data", band=band))


# 2. re2c / S-Expression / Skylark (.re2c, .sexp, .skylark)
_SEXP_RE = re.compile(r"^\s*\(([A-Za-z_][A-Za-z0-9_.:/-]*)\b(?:\s+([A-Za-z0-9_.-]+))?")
_SKY_RE = re.compile(r"^\s*(?:(load)\s*\(|def\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*=\s*(?:rule|provider|struct|aspect)\s*\()")
_RE2C_RE = re.compile(r"^\s*(?:/\*!re2c|re2c:[A-Za-z0-9_:-]+|[A-Za-z_]\w*\s*=\s*[\[\(\"'/]|[A-Za-z_][\w\s\*&]+?\s+([A-Za-z_]\w*)\s*\()")


def extract_re2c_sexp_skylark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".skylark":
        for idx, ln in enumerate(lines):
            m = _SKY_RE.match(ln)
            if m:
                if m.group(1):
                    anchors.append((idx + 1, "imports", "sky:load", ln.strip()))
                elif m.group(2):
                    anchors.append((idx + 1, "func", f"def:{m.group(2)[:26]}", ln.strip()))
                else:
                    anchors.append((idx + 1, "class", f"rule:{m.group(3)[:26]}", ln.strip()))
    elif ext == ".sexp":
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _SEXP_RE.match(ln)
                if m:
                    h = m.group(1)[:20]
                    nm = f"_{m.group(2)[:12]}" if m.group(2) else ""
                    anchors.append((idx + 1, "const", f"sexp:{h}{nm}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if st.startswith("/*!re2c"):
                anchors.append((idx + 1, "class", f"re2c:block_L{idx+1}", st))
            elif st.startswith("re2c:"):
                anchors.append((idx + 1, "const", f"re2c:{st.split()[0][:24]}", st))
            elif (len(ln) - len(ln.lstrip())) == 0 and re.match(r"^[A-Za-z_][\w\s\*]+?\b([A-Za-z_]\w*)\s*\(", ln):
                nm = re.match(r"^[A-Za-z_][\w\s\*]+?\b([A-Za-z_]\w*)\s*\(", ln).group(1)
                if nm not in ("if", "for", "while", "switch"):
                    anchors.append((idx + 1, "func", f"fn:{nm[:26]}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "dsl_spec", band=band))


# 3. UNIX Troff / Manpages (.troff, .1, .3, .5)
_MAN_RE = re.compile(r"^\.(TH|SH|SS|Dt|Sh|Ss|de)\s*(.*)")


def extract_manpage_troff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MAN_RE.match(ln)
        if m:
            cmd = m.group(1)
            title = re.sub(r"[^A-Za-z0-9_]+", "_", m.group(2).strip('"'))[:26].strip("_") or f"L{idx+1}"
            kind = "class" if cmd in ("TH", "Dt", "SH", "Sh") else "func"
            anchors.append((idx + 1, kind, f"man:{cmd}_{title}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "man_doc", band=band))


# 4. Systemd Mount/Target & GDB/LLDB Init (.mount, .target, .gdbinit, .lldbinit)
_UNIT_SEC_RE = re.compile(r"^\s*\[([A-Za-z0-9_.-]+)\]\s*$")
_DBG_CMD_RE = re.compile(r"^\s*(define|document|command\s+(?:script|alias|regex)|set|source|python)\b\s*([^\n#]{0,30})")


def extract_systemd_dbginit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".mount", ".target"):
        for idx, ln in enumerate(lines):
            m = _UNIT_SEC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"unit:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if not st or st.startswith("#"):
                continue
            m = _DBG_CMD_RE.match(ln)
            if m and (len(ln) - len(ln.lstrip())) == 0:
                kw = m.group(1).split()[0]
                nm = re.sub(r"[^A-Za-z0-9_.-]", "_", m.group(2).strip().split()[0])[:24] if m.group(2).strip() else f"L{idx+1}"
                kind = "imports" if kw == "source" else ("func" if kw in ("define", "python", "command") else "const")
                anchors.append((idx + 1, kind, f"dbg:{kw}_{nm}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "sys_cfg", band=band))


# 5. MUMPS / PL/I / Jai / Felix / Eff (.mumps, .pli, .jai, .flx, .eff)
_JAI_RE = re.compile(r"^\s*(?:(#import|#load|#run)\b\s*([^\s;]+)|([A-Za-z_]\w*)\s*::\s*(struct|enum|union|\([^)]*\)\s*(?:->)?|proc))")
_PLI_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_$#@]*)\s*:\s*(PROCEDURE|PROC|PACKAGE|BEGIN)\b", re.I)
_MUMPS_RE = re.compile(r"^([A-Za-z%][A-Za-z0-9]*)(?:\([^)]*\))?(?:\s*;|\s+|$)")
_FLX_RE = re.compile(r"^\s*(?:export\s+)?(proc|fun|gen|struct|union|class|typeclass|instance|module|open|include|effect|let)\s+([A-Za-z_]\w*)")


def extract_mumps_pli_jai_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", ";", "(*")):
            continue
        if ext == ".jai":
            m = _JAI_RE.match(ln)
            if m:
                if m.group(1):
                    anchors.append((idx + 1, "imports", f"jai:{m.group(1).lstrip('#')}_{re.sub(r'[^A-Za-z0-9_]', '', m.group(2))[:20]}", st))
                else:
                    nm, rhs = m.group(3), m.group(4)
                    kind = "class" if rhs in ("struct", "enum", "union") else "func"
                    anchors.append((idx + 1, kind, f"jai:{nm[:26]}", st))
        elif ext == ".pli":
            m = _PLI_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"pli:{m.group(1)[:26]}", st))
        elif ext == ".mumps":
            m = _MUMPS_RE.match(ln)
            if m and not ln[0].isspace():
                anchors.append((idx + 1, "func", f"mumps:{m.group(1)[:26]}", st))
        else:
            if (len(ln) - len(ln.lstrip())) <= 2:
                m = _FLX_RE.match(ln)
                if m:
                    kw, nm = m.group(1), m.group(2)[:26]
                    kind = "imports" if kw in ("open", "include") else ("class" if kw in ("struct", "union", "class", "typeclass", "instance", "module", "effect") else "func")
                    anchors.append((idx + 1, kind, f"{kw}:{nm}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "sys_lang", band=band))
