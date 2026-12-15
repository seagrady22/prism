"""Prism Tier-141 polyglot skeleton extractors (687-691: ARM CMSIS-SVD/ATDF/CMSIS-Pack/MCU IDE Projects .svd/.atdf/.pdsc/.uvprojx/.ewp/.cproject/.syscfg, Industrial Robotics KUKA-KRL/ABB-RAPID/URScript/Fanuc-TP/Yaskawa-JBI .krl/.rapid/.urscript/.urp/.jbi/.tp/.cldata, Hierarchical AI Planning & Constraint Optimization HDDL/STRIPS/XCSP3/PB/Gringo .hddl/.strips/.xcsp/.pb/.gringo/.lp2/.cnf2, Qtractor DAW & OpenType/Adobe-CID Font Metrics .qtr/.song/.otd/.cid/.metrics/.mml2, JVM Enterprise Web Templates JSP-TagX/Facelets/FreeMarker .tagx/.facelet/.freemarker/.jsp2/.xhtml2/.twig2/.njk2).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_arm_cmsis_svd_mcu_desc_skeleton",
    "extract_industrial_robot_krl_rapid_ur_skeleton",
    "extract_planning_hddl_xcsp_gringo_skeleton",
    "extract_daw_qtr_font_cid_metrics_skeleton",
    "extract_jvm_tagx_facelet_freemarker_skeleton",
]

TIER141_SUFFIXES = (
    ".svd", ".atdf", ".pdsc", ".uvprojx", ".ewp", ".cproject", ".syscfg",
    ".krl", ".rapid", ".urscript", ".urp", ".jbi", ".tp", ".cldata",
    ".hddl", ".strips", ".xcsp", ".pb", ".gringo", ".lp2", ".cnf2",
    ".qtr", ".song", ".otd", ".cid", ".metrics", ".mml2",
    ".tagx", ".facelet", ".freemarker", ".jsp2", ".xhtml2", ".twig2", ".njk2",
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
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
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
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# 687: ARM CMSIS-SVD / ATDF / CMSIS-Pack / MCU IDE (.svd/.atdf/.pdsc/.uvprojx/.ewp/.cproject/.syscfg)
_SVD_XML_RE = re.compile(
    r"^\s*<(device|cpu|peripherals|peripheral|registers|register|cluster|interrupt|"
    r"avr-tools-device-file|modules|module|register-group|"
    r"package|releases|devices|family|components|component|"
    r"Targets|Target|Groups|Group|configuration|cconfiguration|storageModule)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_SVD_ATTR_RE = re.compile(r"""\b(?:name|derivedFrom|id|Cclass|Cgroup|Dfamily)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_arm_cmsis_svd_mcu_desc_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("<!--") or st.startswith("//"):
            continue
        m = _SVD_XML_RE.match(line)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            am = _SVD_ATTR_RE.search(attrs)
            ident = _clean_ident(am.group(1), "") if am else ""
            if not ident and tag in ("peripheral", "register", "cluster", "interrupt", "device", "target", "group"):
                for look in lines[idx : min(len(lines), idx + 4)]:
                    nm = re.search(r"<(?:name|TargetName|GroupName)>([^<]+)</", look, re.IGNORECASE)
                    if nm:
                        ident = _clean_ident(nm.group(1), "")
                        break
            if tag == "register" and anchors and anchors[-1][2].startswith("svd:register_") and idx - anchors[-1][0] < 10:
                continue
            lbl = f"svd:{tag}_{ident}" if ident else f"svd:{tag}_L{idx}"
            kind = "class" if tag in ("device", "peripheral", "module", "register-group", "package", "family", "target", "configuration") else "def"
            anchors.append((idx, kind, lbl[:56], st))
            continue
        # SysConfig JS-style `.syscfg`: `const Foo = scripting.addModule("...")`
        sm = re.match(r"^\s*(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:scripting\.addModule|.+?\.addInstance)\s*\(", line)
        if sm:
            anchors.append((idx, "def", f"syscfg:{_clean_ident(sm.group(1))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cmsis_svd"), band)


# 688: Industrial Robotics KRL/RAPID/URScript/JBI/TP (.krl/.rapid/.urscript/.urp/.jbi/.tp/.cldata)
_ROBOT_RE = re.compile(
    r"^\s*(?:"
    r"(?:GLOBAL\s+|LOCAL\s+)?(DEF|DEFFCT|DEFDAT|MODULE|PROC|FUNC|TRAP|RECORD|TASK)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)?([A-Za-z_][A-Za-z0-9_]*)"
    r"|(def|thread|sec)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|/(JOB|PROG|ATTR|MN|POS|END)\b\s*([^\n]*)"
    r"|//(NAME|POS|INST)\s+([^\n]+)"
    r"|(PARTNO|TOOLNO|LOADTL|SPINDL|RAPID|GOTO)\s*/\s*([^\n]+)"
    r")",
    re.IGNORECASE,
)


def extract_industrial_robot_krl_rapid_ur_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(";") or st.startswith("!") or st.startswith("#"):
            continue
        m = _ROBOT_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "class" if kw in ("module", "defdat", "record", "task") else "def"
            anchors.append((idx, kind, f"rob:{kw}_{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "def", f"ur:{m.group(3).lower()}_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            kw = m.group(5).upper()
            nm = _clean_ident(m.group(6) or kw)
            anchors.append((idx, "class", f"tp:{kw}_{nm}"[:56], st))
        elif m.group(7):
            anchors.append((idx, "class", f"jbi:{m.group(7).lower()}_{_clean_ident(m.group(8))}"[:56], st))
        elif m.group(9):
            if m.group(9).upper() == "GOTO" and anchors and anchors[-1][2].startswith("cl:goto") and idx - anchors[-1][0] < 15:
                continue
            anchors.append((idx, "def", f"cl:{m.group(9).lower()}_{_clean_ident(m.group(10))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ind_robot"), band)


# 689: Hierarchical Planning & Constraint Optimization (.hddl/.strips/.xcsp/.pb/.gringo/.lp2/.cnf2)
_PLAN_RE = re.compile(
    r"^\s*(?:"
    r"\(\s*(define)\s+\(\s*(domain|problem)\s+([^\s()]+)"
    r"|\(\s*:(requirements|types|constants|predicates|functions|task|method|action|durative-action|objects|htn|init|goal)\b\s*([^\s()]*)"
    r"|<(instance|variables|array|var|constraints|intension|extension|allDifferent|sum|objectives|minimize|maximize)\b([^>]*?)(?:/?>|$)"
    r"|#(program|const|show|minimize|maximize|include|script)\s+([^\n.]+)"
    r"|(min|max)\s*:\s*([^\n]+)"
    r")",
    re.IGNORECASE,
)
_PLAN_ATTR_RE = re.compile(r"""\b(?:id|format|type)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_planning_hddl_xcsp_gringo_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(";") or st.startswith("%") or st.startswith("*") or st.startswith("<!--"):
            continue
        m = _PLAN_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "class", f"hddl:{m.group(2).lower()}_{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            kw = m.group(4).lower()
            nm = _clean_ident(m.group(5) or f"L{idx}")
            kind = "def" if kw in ("task", "method", "action", "durative-action") else "class"
            anchors.append((idx, kind, f"hddl:{kw}_{nm}"[:56], st))
        elif m.group(6):
            tag = m.group(6).lower()
            am = _PLAN_ATTR_RE.search(m.group(7) or "")
            ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
            kind = "class" if tag in ("instance", "variables", "constraints", "objectives") else "def"
            anchors.append((idx, kind, f"xcsp:{tag}_{ident}"[:56], st))
        elif m.group(8):
            kw = m.group(8).lower()
            kind = "import" if kw == "include" else ("class" if kw == "program" else "const")
            anchors.append((idx, kind, f"asp:{kw}_{_clean_ident(m.group(9).split('(')[0])}"[:56], st))
        elif m.group(10):
            anchors.append((idx, "def", f"pb:{m.group(10).lower()}_L{idx}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ai_planning"), band)


# 690: Qtractor DAW & OpenType/Adobe-CID Font Metrics (.qtr/.song/.otd/.cid/.metrics/.mml2)
_DAW_FONT_RE = re.compile(
    r"^\s*(?:"
    r"<(session|properties|tracks|track|clips|clip|plugins|plugin|buses|bus|midi-engine|audio-engine)\b([^>]*?)(?:/?>|$)"
    r"|(StartFontMetrics|StartCharMetrics|StartKernData|StartKernPairs|FontName|FullName)\b\s*([^\n]*)"
    r"|(begincmap|begincodespacerange|begincidrange|beginbfrange|beginbfchar|endcmap)\b"
    r"|/([A-Za-z][A-Za-z0-9_.-]*)\s+(?:\d+\s+dict|def)\b"
    r")",
    re.IGNORECASE,
)
_DAW_ATTR_RE = re.compile(r"""\b(?:name|type|id)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_daw_qtr_font_cid_metrics_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("%") or st.startswith("<!--") or st.startswith("Comment "):
            continue
        m = _DAW_FONT_RE.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).lower()
            am = _DAW_ATTR_RE.search(m.group(2) or "")
            ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
            kind = "class" if tag in ("session", "tracks", "track", "buses") else "def"
            anchors.append((idx, kind, f"qtr:{tag}_{ident}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "class", f"afm:{m.group(3)}_{_clean_ident(m.group(4) or 'hdr')}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "class", f"cid:{m.group(5).lower()}_L{idx}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "const", f"cid:{_clean_ident(m.group(6))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "daw_font"), band)


# 691: JVM Enterprise Web Templates (.tagx/.facelet/.freemarker/.jsp2/.xhtml2/.twig2/.njk2)
_JVM_TPL_RE = re.compile(
    r"^\s*(?:"
    r"<(?:jsp|ui|f|h|c|cc):([A-Za-z0-9_.-]+)\b([^>]*?)(?:/?>|$)"
    r"|<#(macro|function|assign|import|include|list|if|attempt)\s+([^\s>]+)"
    r"|\{%\s*(block|macro|extends|include|import|from)\s+([^\s%]+)"
    r")",
    re.IGNORECASE,
)
_JVM_ATTR_RE = re.compile(r"""\b(?:name|id|var|template|src|page)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def extract_jvm_tagx_facelet_freemarker_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("<!--") or st.startswith("<#--") or st.startswith("{#"):
            continue
        m = _JVM_TPL_RE.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).lower()
            am = _JVM_ATTR_RE.search(m.group(2) or "")
            ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
            kind = "class" if tag in ("root", "composition", "interface", "implementation", "component") else "def"
            anchors.append((idx, kind, f"jsf:{tag}_{ident}"[:56], st))
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "import" if kw in ("import", "include") else ("def" if kw in ("macro", "function") else "const")
            anchors.append((idx, kind, f"ftl:{kw}_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            kw = m.group(5).lower()
            kind = "import" if kw in ("extends", "include", "import", "from") else "def"
            anchors.append((idx, kind, f"tpl:{kw}_{_clean_ident(m.group(6))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "jvm_tpl"), band)


