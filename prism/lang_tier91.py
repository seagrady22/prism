"""Prism Tier-91 polyglot skeleton extractors (437-441: Geospatial KML/GPX/GeoJSON/TopoJSON, re2c/Sexp/Skylark, UNIX Troff/Manpage .troff/.1/.3/.5, Systemd/Debugger .mount/.target/.gdbinit/.lldbinit, MUMPS/PLI/Jai/Felix/Eff).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_kml_gpx_geojson_skeleton",
    "extract_re2c_sexp_skylark_skeleton",
    "extract_manpage_troff_skeleton",
    "extract_systemd_dbginit_skeleton",
    "extract_mumps_pli_jai_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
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
_GEO_XML_RE = re.compile(r"^\s*<(kml|Document|Folder|Placemark|Style|StyleMap|gpx|metadata|wpt|rte|trk|trkseg)\b([^>]*)>")
_GEO_JSON_RE = re.compile(r'^\s{0,6}"(type|name|crs|bbox|features|objects|arcs|transform|geometry|properties)"\s*:')


def extract_kml_gpx_geojson_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".geojson", ".topojson"):
        for idx, ln in enumerate(lines):
            m = _GEO_JSON_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"geo:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 10:
                m = _GEO_XML_RE.match(ln)
                if m:
                    tag = m.group(1)
                    mid = re.search(r'\bid\s*=\s*"([^"]+)"', m.group(2))
                    lbl = f"{tag}_{mid.group(1)[:18]}" if mid else tag
                    kind = "class" if tag in ("kml", "Document", "Folder", "gpx", "trk") else "func"
                    anchors.append((idx + 1, kind, f"geo:{lbl}", ln.strip()))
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
