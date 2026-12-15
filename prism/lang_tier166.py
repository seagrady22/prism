"""Prism Tier-166 polyglot skeleton extractors (812-816 -> 816 UNIVERSAL LANGUAGES!!):
- #812: Visual Studio Natvis, IDA Pro IDC, WinDbg/Rizin & YARA-L/ThreatModel (.natvis/.natstepfilter/.idc/.rz/.wds/.yaral/.tm7/.wazuh)
- #813: Pentaho Kettle ETL, SSIS, Tableau, WS-BPEL & Grafana TraceQL (.ktr/.kjb/.dtsx/.twb/.tds/.bpel/.wsbpel/.traceql)
- #814: QGIS Layout, tldraw Canvas, TileJSON, OpenShot & Houdini/3DTiles (.qpt/.tldraw/.tilejson/.osp/.3dtiles/.bgeo/.hda)
- #815: IEC 61850 Substation ICD, IEEE HLA FOM/OMD & PX4 uORB/PDX (.icd/.fom/.omd/.uorb/.pdx)
- #816: ORNL XACC Quantum XASM & MIT Meep/MPB Photonics (.xasm/.meep/.mpb)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import os
import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_natvis_idc_yaral_re_dbg_skeleton",
    "extract_kettle_tableau_bpel_traceql_skeleton",
    "extract_qgis_tldraw_tilejson_vfx_skeleton",
    "extract_iec61850_hla_uorb_industrial_skeleton",
    "extract_xasm_meep_mpb_quantum_em_skeleton",
]

TIER166_SUFFIXES = (
    ".natvis", ".natstepfilter", ".idc", ".rz", ".wds", ".yaral", ".tm7", ".wazuh",
    ".ktr", ".kjb", ".dtsx", ".twb", ".tds", ".bpel", ".wsbpel", ".traceql",
    ".qpt", ".tldraw", ".tilejson", ".osp", ".3dtiles", ".bgeo", ".hda",
    ".icd", ".fom", ".omd", ".uorb", ".pdx",
    ".xasm", ".meep", ".mpb",
)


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
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    anchors.sort(key=lambda a: a[0])
    dedup_a: List[Tuple[int, str, str, str]] = []
    for a in anchors:
        if not dedup_a or a[0] != dedup_a[-1][0]:
            dedup_a.append(a)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (s, kind, eid, sig) in enumerate(dedup_a):
        e = (dedup_a[idx + 1][0] - 1) if idx + 1 < len(dedup_a) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        e = max(s, e)
        if e - s + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, e, sig))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, s + max_chunk - 1, sig))
            events.extend(_emit_chunks(lines, path, s + max_chunk, e, "const", f"{eid}_cont", seen, max_chunk))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# --- #812: Visual Studio Natvis, IDA Pro IDC, WinDbg/Rizin & YARA-L ---
_NATVIS_TAG_RE = re.compile(r"^\s*<(AutoVisualizer|Type|UIVisualizer|CustomVisualizer|Function|Module|ThreatModel|DrawingSurfaceModel|group|rule)\b([^>]*)")
_IDC_FN_RE = re.compile(r"^(?:static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?:\{|$)")
_IDC_INC_RE = re.compile(r"^#(include|define)\s+([A-Za-z0-9_./\"<>-]+)")
_YARAL_RULE_RE = re.compile(r"^(rule)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{")
_YARAL_SEC_RE = re.compile(r"^\s{2,4}(meta|events|match|outcome|condition|options)\s*:")


def extract_natvis_idc_yaral_re_dbg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".idc":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            mi = _IDC_INC_RE.match(raw)
            if mi:
                anchors.append((idx, "imports" if mi.group(1) == "include" else "const", f"idc:{mi.group(1)}_{_clean_ident(mi.group(2))}", st))
                continue
            mf = _IDC_FN_RE.match(raw)
            if mf and mf.group(1) not in ("if", "for", "while", "switch", "return"):
                anchors.append((idx, "func", f"idc:{_clean_ident(mf.group(1))}", st))
    elif ext == ".yaral":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            mr = _YARAL_RULE_RE.match(raw)
            if mr:
                anchors.append((idx, "type", f"yaral:rule_{_clean_ident(mr.group(2))}", st))
                continue
            ms = _YARAL_SEC_RE.match(raw)
            if ms:
                anchors.append((idx, "block", f"yaral:{ms.group(1)}", st))
    elif ext in (".rz", ".wds"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if st and (st.startswith((".", "$", "(", "f ", "af", "s ")) or idx == 1):
                if len(anchors) < 100:
                    anchors.append((idx, "block", f"dbg:{_clean_ident(st.split()[0])}_L{idx}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            mt = _NATVIS_TAG_RE.match(raw)
            if mt:
                tag, attrs = mt.group(1), mt.group(2) or ""
                nm = re.search(r'\b(?:Name|name|id|Id)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("Type", "rule", "AutoVisualizer", "ThreatModel") else "block", f"re:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "re_dbg"), band)


# --- #813: Pentaho Kettle ETL, SSIS, Tableau, WS-BPEL & TraceQL ---
_ETL_XML_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(transformation|job|info|connection|order|step|entry|entries|hops|workbook|datasource|worksheet|dashboard|style|process|partnerLinks|variables|sequence|flow|scope|invoke|receive|reply|pick|Executable|ConnectionManager|Pipeline)\b([^>]*)"
)
_TRACEQL_BLK_RE = re.compile(r"^(\{|\|\s*[a-zA-Z_]+|\w+\s*=)")


def extract_kettle_tableau_bpel_traceql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".traceql":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#") or st.startswith("//"):
                continue
            if _TRACEQL_BLK_RE.match(st):
                anchors.append((idx, "block", f"traceql:L{idx}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            mx = _ETL_XML_RE.match(raw)
            if not mx:
                continue
            tag, attrs = mx.group(1), mx.group(2) or ""
            nm = re.search(r'\b(?:name|caption|DTS:ObjectName)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            if not nm and tag in ("step", "entry", "connection"):
                for look in range(idx, min(len(lines), idx + 4)):
                    mn = re.search(r"<name>([^<]+)</name>", lines[look])
                    if mn:
                        lbl = f"{tag}_{_clean_ident(mn.group(1))}"
                        break
            anchors.append((idx, "type" if tag in ("transformation", "job", "step", "entry", "workbook", "datasource", "worksheet", "dashboard", "process") else "block", f"etl:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "etl_bi"), band)


# --- #814: QGIS Layout, tldraw Canvas, TileJSON, OpenShot & Houdini/3DTiles ---
_QPT_TAG_RE = re.compile(r"^\s*<(Layout|PageCollection|LayoutItem|LayoutMultiFrame|customproperties|Atlas)\b([^>]*)")
_JSON_TOP_RE = re.compile(r'^\s{1,4}"([^"]{1,60})"\s*:\s*[\[{"]')


def extract_qgis_tldraw_tilejson_vfx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".qpt":
        for idx, raw in enumerate(lines, 1):
            mq = _QPT_TAG_RE.match(raw)
            if mq:
                tag, attrs = mq.group(1), mq.group(2) or ""
                nm = re.search(r'\b(?:id|name|templateUuid|type)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("Layout", "LayoutItem") else "block", f"qgis:{lbl}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_TOP_RE.match(raw)
            if mj and len(anchors) < 120:
                anchors.append((idx, "block", f"canvas:{_clean_ident(mj.group(1))}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "gis_vfx"), band)


# --- #815: IEC 61850 Substation ICD, IEEE HLA FOM/OMD & PX4 uORB ---
_IND_XML_RE = re.compile(
    r"^\s*<(SCL|Header|Substation|Communication|IED|AccessPoint|Server|LDevice|LN0|LN|DataTypeTemplates|LNodeType|DOType|DAType|EnumType|objectModel|objects|objectClass|interactions|interactionClass|dataTypes|dimensions)\b([^>]*)"
)
_UORB_FIELD_RE = re.compile(r"^(uint(?:8|16|32|64)|int(?:8|16|32|64)|float(?:32|64)|bool|char|byte)(?:\[\d*\])?\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_iec61850_hla_uorb_industrial_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".uorb":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            mf = _UORB_FIELD_RE.match(st)
            if mf:
                anchors.append((idx, "const", f"uorb:{mf.group(2)}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            mx = _IND_XML_RE.match(raw)
            if mx:
                tag, attrs = mx.group(1), mx.group(2) or ""
                nm = re.search(r'\b(?:id|name|inst|lnClass)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("SCL", "IED", "LDevice", "LNodeType", "objectModel", "objectClass", "interactionClass") else "block", f"ind:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ind_sim"), band)


# --- #816: ORNL XACC Quantum XASM & MIT Meep/MPB Photonics ---
_XASM_QPU_RE = re.compile(r"^(__qpu__|void|int|double)\s+(?:void\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_SCHEME_DEF_RE = re.compile(r"^\(\s*(define|define-param|set!|set-param!|run-sources|run-k-points|run-tm|run-te)\s+\(?([A-Za-z0-9_?!*+-]+)")


def extract_xasm_meep_mpb_quantum_em_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".xasm":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("//"):
                continue
            mq = _XASM_QPU_RE.match(raw)
            if mq:
                anchors.append((idx, "func", f"xasm:{_clean_ident(mq.group(2))}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith(";"):
                continue
            ms = _SCHEME_DEF_RE.match(st)
            if ms:
                kw, nm = ms.group(1), _clean_ident(ms.group(2))
                anchors.append((idx, "func" if kw.startswith(("define", "run")) else "const", f"em:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "q_em_sim"), band)
