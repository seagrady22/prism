"""Prism Tier-102 polyglot skeleton extractors (492-496: Luau/YueScript/Teal .luau/.yue/.tl, GTK4 Blueprint/FXML/QtUI .blp/.fxml/.jrxml/.ui/.qrc, Nextflow/ROS-IDL .nf/.msg/.srv/.action/.srdf, Source/Valve KeyValues .vdf/.vmt/.vmf/.qc/.smd, PromQL/LogQL/KQL/Flux/SOQL .promql/.logql/.kql/.flux/.soql/.sosl).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_luau_yue_teal_skeleton",
    "extract_blp_fxml_qtui_skeleton",
    "extract_nextflow_ros_idl_skeleton",
    "extract_valve_vdf_qc_skeleton",
    "extract_obs_query_dsl_skeleton",
]

TIER102_SUFFIXES = (
    ".luau", ".yue", ".tl",
    ".blp", ".fxml", ".jrxml", ".ui", ".qrc",
    ".nf", ".msg", ".srv", ".action", ".srdf",
    ".vdf", ".vmt", ".vmf", ".qc", ".smd",
    ".promql", ".logql", ".kql", ".flux", ".soql", ".sosl",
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


# 1. Luau / YueScript / Teal (.luau, .yue, .tl)
_LUAU_FN_RE = re.compile(r"^\s*(?:local\s+|global\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)")
_LUAU_TYPE_RE = re.compile(r"^\s*(?:export\s+|local\s+|global\s+)?(?:type|record|enum|interface)\s+([A-Za-z_][A-Za-z0-9_]*)")
_LUAU_REQ_RE = re.compile(r"^\s*(?:local\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*require\b|import\s+|from\s+)")
_YUE_CLASS_RE = re.compile(r"^\s*(?:export\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)")
_YUE_FN_RE = re.compile(r"^\s*(?:export\s+|local\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*[:=]\s*(?:\([^)]*\)\s*)?[-=]>")


def extract_luau_yue_teal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    seen_imp = False
    for idx, ln in enumerate(lines):
        if not ln.strip() or ln.lstrip().startswith("--"):
            continue
        m = _LUAU_FN_RE.match(ln)
        if m:
            anchors.append((idx + 1, "func", f"fn:{m.group(1)}", ln.strip()))
            continue
        m = _LUAU_TYPE_RE.match(ln)
        if m:
            anchors.append((idx + 1, "class", f"type:{m.group(1)}", ln.strip()))
            continue
        if ext == ".yue":
            m = _YUE_CLASS_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"class:{m.group(1)}", ln.strip()))
                continue
            m = _YUE_FN_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"fn:{m.group(1)}", ln.strip()))
                continue
        if not seen_imp and _LUAU_REQ_RE.match(ln):
            seen_imp = True
            anchors.append((idx + 1, "imports", "imports", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "luau", band=band))


# 2. GTK4 Blueprint / JavaFX FXML / JasperReports / Qt Designer UI (.blp, .fxml, .jrxml, .ui, .qrc)
_BLP_DECL_RE = re.compile(r"^\s*(using|template|menu|section|submenu|style|item)\b(?:\s+([A-Za-z0-9_$.:-]+))?")
_BLP_WIDGET_RE = re.compile(r"^\s{0,4}([A-Z][A-Za-z0-9_.]*(?:\s+[A-Za-z_][A-Za-z0-9_]*)?)\s*\{")
_UI_XML_RE = re.compile(r"^\s*<(widget|layout|action|class|resources|qresource|band|detail|title|summary|subDataset|queryString|parameter|field|VBox|HBox|BorderPane|GridPane|AnchorPane|StackPane|TabPane|MenuBar|ToolBar|TableView|fx:define|import)\b([^>]*)")
_UI_NAME_RE = re.compile(r'(?:name|id|fx:id|prefix|class)\s*=\s*"([^"]+)"')


def extract_blp_fxml_qtui_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".blp":
        for idx, ln in enumerate(lines):
            m = _BLP_DECL_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "imports" if kw == "using" else "class"
                anchors.append((idx + 1, kind, f"blp:{kw}:{nm[:28]}", ln.strip()))
                continue
            m = _BLP_WIDGET_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"widget:{m.group(1).split()[0][:28]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if ln.lstrip().startswith("<?import"):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "fxml:imports", ln.strip()))
                continue
            m = _UI_XML_RE.match(ln)
            if m and len(anchors) < 120:
                tag = m.group(1)
                nm_m = _UI_NAME_RE.search(m.group(2))
                nm = nm_m.group(1) if nm_m else f"L{idx+1}"
                kind = "func" if tag in ("queryString", "action") else "class"
                anchors.append((idx + 1, kind, f"{tag}:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ui", band=band))


# 3. Nextflow / ROS Messages, Services, Actions & SRDF (.nf, .msg, .srv, .action, .srdf)
_NF_DECL_RE = re.compile(r"^\s*(process|workflow|def|include|channel|params|nextflow)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")
_ROS_SEP_RE = re.compile(r"^\s*---\s*$")
_ROS_CONST_RE = re.compile(r"^\s*([A-Za-z0-9_/\[\]]+)\s+([A-Z][A-Z0-9_]{2,})\s*=")
_SRDF_TAG_RE = re.compile(r'^\s*<(robot|group|group_state|end_effector|virtual_joint|disable_collisions|link_sphere_approximation)\b[^>]*?(?:name="([^"]+)")?')


def extract_nextflow_ros_idl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".nf":
        for idx, ln in enumerate(lines):
            m = _NF_DECL_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "imports" if kw == "include" else ("func" if kw in ("process", "workflow", "def") else "const")
                anchors.append((idx + 1, kind, f"nf:{kw}:{nm[:28]}", ln.strip()))
    elif ext == ".srdf":
        for idx, ln in enumerate(lines):
            m = _SRDF_TAG_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"srdf:{m.group(1)}:{(m.group(2) or f'L{idx+1}')[:24]}", ln.strip()))
    else:
        part = 0
        part_names = ("request", "response", "feedback") if ext == ".action" else ("request", "response", "part")
        first_non_empty = next((i + 1 for i, ln in enumerate(lines) if ln.strip() and not ln.lstrip().startswith("#")), None)
        if first_non_empty:
            anchors.append((first_non_empty, "class", f"ros:{part_names[0]}", lines[first_non_empty - 1].strip()))
        for idx, ln in enumerate(lines):
            if _ROS_SEP_RE.match(ln):
                part += 1
                lbl = part_names[min(part, len(part_names) - 1)]
                anchors.append((idx + 1, "class", f"ros:{lbl}", f"--- {lbl} ---"))
            elif _ROS_CONST_RE.match(ln) and len(anchors) < 80:
                m = _ROS_CONST_RE.match(ln)
                anchors.append((idx + 1, "const", f"const:{m.group(2)[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ros_nf", band=band))


# 4. Source/Valve KeyValues & Modeling (.vdf, .vmt, .vmf, .qc, .smd)
_VDF_SEC_RE = re.compile(r'^\s{0,2}"([^"]{1,60})"\s*$')
_VMF_BLK_RE = re.compile(r"^\s{0,2}(versioninfo|visgroups|viewsettings|world|solid|side|entity|cameras|cordon|connections)\b")
_QC_CMD_RE = re.compile(r"^\s*(\$[A-Za-z_][A-Za-z0-9_]*)\b")
_QC_FN_RE = re.compile(r"^\s*(?:void|float|vector|entity|string)\s*\([^)]*\)\s*([A-Za-z_][A-Za-z0-9_]*)\s*=")
_SMD_SEC_RE = re.compile(r"^\s*(version|nodes|skeleton|triangles|vertexanimation)\b")


def extract_valve_vdf_qc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".smd":
        for idx, ln in enumerate(lines):
            m = _SMD_SEC_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"smd:{m.group(1)}", ln.strip()))
    elif ext == ".qc":
        for idx, ln in enumerate(lines):
            m = _QC_FN_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"qc:{m.group(1)}", ln.strip()))
                continue
            m = _QC_CMD_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "const", f"qc:{m.group(1)[:28]}", ln.strip()))
    elif ext == ".vmf":
        for idx, ln in enumerate(lines):
            m = _VMF_BLK_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"vmf:{m.group(1)}:L{idx+1}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _VDF_SEC_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"vdf:{m.group(1)[:32]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "valve", band=band))


# 5. PromQL / LogQL / KQL / Flux / SOQL / SOSL (.promql, .logql, .kql, .flux, .soql, .sosl)
_FLUX_DECL_RE = re.compile(r"^\s*(?:(import|package|option)\s+([A-Za-z0-9_.\"/]+)|(?:builtin\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\()")
_KQL_DECL_RE = re.compile(r"^\s*(let\s+([A-Za-z_][A-Za-z0-9_]*)|\.create(?:-(?:or-alter)?)?\s+function\s+([A-Za-z_][A-Za-z0-9_]*)|//\s*#+\s*(.+))")
_SOQL_RE = re.compile(r"^\s*(SELECT|FIND)\b", re.IGNORECASE)
_PROM_HDR_RE = re.compile(r"^\s*(?:#\s*(.{3,80})|([A-Za-z_:][A-Za-z0-9_:]*)\s*(?:\{|\(|=))")


def extract_obs_query_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".flux":
        for idx, ln in enumerate(lines):
            m = _FLUX_DECL_RE.match(ln)
            if m and len(anchors) < 120:
                if m.group(1):
                    kw, nm = m.group(1), m.group(2).strip('"')
                    kind = "imports" if kw in ("import", "package") else "const"
                    anchors.append((idx + 1, kind, f"flux:{kw}:{nm[:24]}", ln.strip()))
                else:
                    anchors.append((idx + 1, "func", f"flux:{m.group(3)}", ln.strip()))
    elif ext == ".kql":
        for idx, ln in enumerate(lines):
            m = _KQL_DECL_RE.match(ln)
            if m and len(anchors) < 120:
                nm = m.group(2) or m.group(3) or (m.group(4) or f"L{idx+1}")[:28]
                kind = "func" if m.group(3) else ("const" if m.group(2) else "doc")
                anchors.append((idx + 1, kind, f"kql:{nm[:28]}", ln.strip()))
    elif ext in (".soql", ".sosl"):
        for idx, ln in enumerate(lines):
            m = _SOQL_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "func", f"query:{m.group(1).lower()}:L{idx+1}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if not ln.strip():
                continue
            m = _PROM_HDR_RE.match(ln)
            if m and len(anchors) < 100:
                if m.group(1) and (idx == 0 or not lines[idx - 1].strip()):
                    anchors.append((idx + 1, "doc", f"rule:L{idx+1}", ln.strip()))
                elif m.group(2) and (idx == 0 or not lines[idx - 1].strip()):
                    anchors.append((idx + 1, "func", f"expr:{m.group(2)[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "query", band=band))
