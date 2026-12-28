"""Prism Tier-91 polyglot skeleton extractors (437-441: Geospatial KML/GPX/GeoJSON/TopoJSON, re2c/Sexp/Skylark, UNIX Troff/Manpage .troff/.1/.3/.5, Systemd/Debugger .mount/.target/.gdbinit/.lldbinit, MUMPS/PLI/Jai/Felix/Eff).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

from collections import Counter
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
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, ev.signature, band=band or ev.band))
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


# 1. Geospatial KML / GPX / OGC GML / GeoJSON / TopoJSON (.kml, .gpx, .gml [XML], .geojson, .topojson)
_GEO_XML_RE = re.compile(
    r"^\s*<(kml|Document|Folder|Placemark|Style|StyleMap|gpx|metadata|wpt|rte|trk|trkseg)(?=\s|>|/|$)([^>]*)"
)
_OGC_GML_RE = re.compile(
    r"^\s*<(?:([A-Za-z_][\w.-]*):)?(FeatureCollection|featureMember|featureMembers|member|boundedBy|Envelope|Box|Polygon|MultiPolygon|MultiSurface|Point|LineString|Curve|Surface)(?=\s|>|/|$)([^>]*)"
)
_OGC_GML_ID_TAG_RE = re.compile(
    r'^\s*<([A-Za-z_][\w.:-]*)\b[^>]*\bgml:id\s*=\s*"([^"]+)"'
)
_GEO_JSON_TOP_RE = re.compile(
    r'^\s{0,6}"(type|name|crs|bbox|features|objects|arcs|transform)"\s*:\s*(.*)'
)
_GEO_JSON_FEAT_RE = re.compile(r'^\s*"type"\s*:\s*"(Feature|Topology)"')
_GEO_JSON_PROP_NAME_RE = re.compile(r'"(?:name|NAME|Name|title|id|ADMIN|SOVEREIGNT)"\s*:\s*"([^"]{1,36})"')
_GEO_JSON_GEOM_RE = re.compile(r'"type"\s*:\s*"(Point|MultiPoint|LineString|MultiLineString|Polygon|MultiPolygon|GeometryCollection)"')


def _summarize_minified_geojson(source: str, n_lines: int) -> Tuple[str, str]:
    """Build a concise structural signature for minified GeoJSON/TopoJSON (stdlib json with regex fallback)."""
    try:
        obj = json.loads(source)
    except (ValueError, RecursionError):
        obj = None
    if isinstance(obj, dict):
        gtype = str(obj.get("type") or "GeoJSON")
        name = obj.get("name")
        if gtype == "FeatureCollection" and isinstance(obj.get("features"), list):
            feats = obj["features"]
            geoms = Counter(
                (f.get("geometry") or {}).get("type", "null")
                for f in feats
                if isinstance(f, dict)
            )
            geom_txt = ",".join(f"{k}:{v}" for k, v in geoms.most_common(3))
            label = f"({name[:18]})" if isinstance(name, str) and name else ""
            geom_part = f" [{geom_txt}]" if geom_txt else ""
            return f"geo:{gtype}", f"{gtype}{label}: {len(feats)} feats{geom_part} [minified {n_lines}L]"
        if gtype == "Topology" and isinstance(obj.get("objects"), dict):
            objs = ",".join(list(obj["objects"].keys())[:3])
            arcs = len(obj["arcs"]) if isinstance(obj.get("arcs"), list) else 0
            return "geo:Topology", f"TopoJSON Topology: objects=[{objs}] arcs={arcs} [minified {n_lines}L]"
        keys = ",".join(list(obj.keys())[:5])
        return f"geo:{gtype}", f"GeoJSON {gtype}: keys=[{keys}] [minified {n_lines}L]"
    m_type = re.search(r'"type"\s*:\s*"([A-Za-z]+)"', source[:256])
    gtype = m_type.group(1) if m_type else "GeoJSON"
    feat_cnt = len(re.findall(r'"type"\s*:\s*"Feature"', source))
    extra = f": ~{feat_cnt} features" if feat_cnt else ""
    return f"geo:{gtype}", f"GeoJSON {gtype}{extra} [minified {n_lines}L]"


def _collect_xml_open_sig(lines: List[str], idx: int) -> str:
    """Join a multi-line XML opening tag (up to 6 lines) into one compact signature string."""
    parts = [lines[idx].strip()]
    if ">" not in parts[0]:
        for k in range(idx + 1, min(len(lines), idx + 6)):
            st = lines[k].strip()
            if not st:
                continue
            parts.append(st)
            if ">" in st:
                break
    return " ".join(parts)


def extract_kml_gpx_geojson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    n = len(lines)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".geojson", ".topojson"):
        is_minified = n > 0 and n <= 5 and max((len(ln) for ln in lines), default=0) >= 256
        if is_minified:
            base, sig = _summarize_minified_geojson(source, n)
            anchors.append((1, "class", base, sig))
        else:
            feat_anchors: List[Tuple[int, str, str, str]] = []
            for idx, ln in enumerate(lines):
                m_top = _GEO_JSON_TOP_RE.match(ln)
                if m_top:
                    anchors.append((idx + 1, "const", f"geo:{m_top.group(1)}", ln.strip()))
                    continue
                m_ft = _GEO_JSON_FEAT_RE.match(ln)
                if m_ft:
                    window = " ".join(lines[idx : min(n, idx + 8)])
                    mn = _GEO_JSON_PROP_NAME_RE.search(window)
                    mg = _GEO_JSON_GEOM_RE.search(window)
                    lbl = re.sub(r"[^A-Za-z0-9_]+", "_", mn.group(1)).strip("_")[:20] if mn else f"L{idx + 1}"
                    gtxt = f" [{mg.group(1)}]" if mg else ""
                    ntxt = f" {mn.group(1)}" if mn else ""
                    feat_anchors.append((idx + 1, "section", f"geo:feature_{lbl}", f"Feature{ntxt}{gtxt}"))
            if len(feat_anchors) > 48:
                target_windows = 32
                base_sz, rem = divmod(len(feat_anchors), target_windows)
                pos = 0
                for w in range(target_windows):
                    sz = base_sz + (1 if w < rem else 0)
                    chunk = feat_anchors[pos : pos + sz]
                    pos += sz
                    first_s, _, _, first_sig = chunk[0]
                    last_sig = chunk[-1][3]
                    sig = f"{len(chunk)} features: {first_sig} .. {last_sig}" if len(chunk) > 1 else first_sig
                    anchors.append((first_s, "section", f"geo:features_L{first_s}", sig))
            else:
                anchors.extend(feat_anchors)
            anchors.sort(key=lambda a: a[0])
            if not anchors and n > 0 and source.lstrip().startswith("{"):
                base, sig = _summarize_minified_geojson(source, n)
                anchors.append((1, "class", base, sig))
    elif ext == ".gml":
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) > 14:
                continue
            m = _OGC_GML_RE.match(ln)
            if m:
                ns, tag, attrs = m.group(1), m.group(2), m.group(3)
                full_tag = f"{ns}:{tag}" if ns else tag
                mid = re.search(r'\b(?:gml:)?id\s*=\s*"([^"]+)"', attrs)
                msrs = re.search(r'\bsrsName\s*=\s*"([^"]+)"', attrs)
                mret = re.search(r'\bnumberReturned\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{mid.group(1)[:18]}" if mid else tag
                kind = "class" if tag in ("FeatureCollection", "featureMember", "featureMembers", "member") else "func"
                bits = [full_tag]
                if mid:
                    bits.append(f"id={mid.group(1)[:24]}")
                if mret:
                    bits.append(f"returned={mret.group(1)}")
                if msrs:
                    bits.append(f"srs={msrs.group(1).rsplit(':', 1)[-1][:16]}")
                anchors.append((idx + 1, kind, f"gml:{lbl}", " ".join(bits)))
                continue
            m_id = _OGC_GML_ID_TAG_RE.match(ln)
            if m_id:
                qtag, gid = m_id.group(1), m_id.group(2)
                short_tag = qtag.rsplit(":", 1)[-1]
                anchors.append((idx + 1, "section", f"gml:{short_tag}_{gid[:18]}", f"<{qtag} gml:id=\"{gid[:28]}\">"))
    else:
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 10:
                m = _GEO_XML_RE.match(ln)
                if m:
                    tag = m.group(1)
                    sig_full = _collect_xml_open_sig(lines, idx)
                    mid = re.search(r'\bid\s*=\s*"([^"]+)"', sig_full)
                    lbl = f"{tag}_{mid.group(1)[:18]}" if mid else tag
                    kind = "class" if tag in ("kml", "Document", "Folder", "gpx", "trk") else "func"
                    anchors.append((idx + 1, kind, f"geo:{lbl}", sig_full))
    # Attach leading XML prolog/comments (e.g. <?xml ...>, <!-- ... -->) to the root XML anchor at L1
    # so lossless span coverage begins cleanly at line 1 without dropping short headers.
    if ext in (".kml", ".gpx", ".gml") and anchors and 1 < anchors[0][0] <= 5:
        first_s = anchors[0][0]
        if all(
            not lines[k].strip() or lines[k].lstrip().startswith(("<?xml", "<!--", "<!DOCTYPE"))
            for k in range(first_s - 1)
        ):
            _, akind, abase, asig = anchors[0]
            anchors[0] = (1, akind, abase, asig)
    return tuple(_anchors_to_events(path, lines, anchors, "geo_data", band=band))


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
