"""Prism Tier-240 zero-dependency skeleton extractors (#1182-#1186 -> 1,186 Universal Languages, Prism v28.7):
1. Pedagogical & Classic ISA Assemblies (.mmix/.mixal/.lc3/.spim/.dlx/.y86/.ys, #1182)
2. Funge-98, SUBLEQ OISC & MUMPS/INT Routines (.funge/.sq/.int, #1183)
3. C-CDA Clinical XML, MISMO, EAST-ADL & Eclipse MXSD (.ccda/.mismo/.east-adl/.mxsd, #1184)
4. DAGMan, Torque, Buck2 & Python Task-Runner Specs (.dagman/.torque/.tox/.nox/.invoke/.doit/.buck2/.mlflow/.kedro/.prefect/.dagster/.flyte, #1185)
5. Cartographic YSLD, PROJ.4 & MapInfo Interchange Specs (.ysld/.css-sld/.proj4/.esri/.avl/.mid, #1186)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "PEDAGOGICAL_ISA_ASM_SUFFIXES",
    "FUNGE_SUBLEQ_INT_SUFFIXES",
    "CCDA_EASTADL_MXSD_SUFFIXES",
    "DAGMAN_TASK_RUNNER_SUFFIXES",
    "CARTO_YSLD_PROJ4_SUFFIXES",
    "extract_pedagogical_isa_asm_skeleton",
    "extract_funge_subleq_int_skeleton",
    "extract_ccda_eastadl_mxsd_skeleton",
    "extract_dagman_task_runner_skeleton",
    "extract_carto_ysld_proj4_skeleton",
]

PEDAGOGICAL_ISA_ASM_SUFFIXES: frozenset[str] = frozenset({
    ".mmix", ".mixal", ".lc3", ".spim", ".dlx", ".y86", ".ys",
})

FUNGE_SUBLEQ_INT_SUFFIXES: frozenset[str] = frozenset({
    ".funge", ".sq", ".int",
})

CCDA_EASTADL_MXSD_SUFFIXES: frozenset[str] = frozenset({
    ".ccda", ".mismo", ".east-adl", ".mxsd",
})

DAGMAN_TASK_RUNNER_SUFFIXES: frozenset[str] = frozenset({
    ".dagman", ".torque", ".tox", ".nox", ".invoke", ".doit",
    ".buck2", ".mlflow", ".kedro", ".prefect", ".dagster", ".flyte",
})

CARTO_YSLD_PROJ4_SUFFIXES: frozenset[str] = frozenset({
    ".ysld", ".css-sld", ".proj4", ".esri", ".avl", ".mid",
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


_PED_ASM_RX = re.compile(
    r"^(?:"
    r"([A-Za-z_.$][A-Za-z0-9_.$]*):"
    r"|\s*\.(ORIG|END|pos|align|quad|long|word|text|data|globl|global|section|LOC|IS|GREG|PREFIX|EXTERN)\b([^\r\n]*)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s+(?:IS|EQU|ORIG|LOC|GREG|CON|ALF|OCTA|TETRA|WYDE|BYTE|\.FILL|\.BLKW|\.STRINGZ)\b"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s+(?:LDA|LDX|ADD|SUB|JMP|JSJ|JSR|BR[nzp]*|LD|ST|LEA|TRAP|HLT|HALT|RET|POP|PUSH|SWYM)\b"
    r")",
    re.I,
)


def extract_pedagogical_isa_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1182 Knuth MMIX/MIXAL, LC-3, Y86-64, SPIM & DLX assembly."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ys"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", ";", "%", "*", "//")):
            continue
        m = _PED_ASM_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "func", _slug(m.group(1), f"lbl_L{i}"), st)
            elif m.group(2):
                nm = f"{m.group(2).lower()}_{(m.group(3) or '').strip()[:18]}".strip("_")
                _append_anchor(anchors, i, "block", _slug(nm, f"dir_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(m.group(4), f"sym_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "func", _slug(m.group(5), f"op_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_INT_SQ_RX = re.compile(
    r"^(?:"
    r"([%A-Za-z][A-Za-z0-9_]*)(?:\([^)]*\))?\s*(?:;|[\t ]|$)"
    r"|\s*([A-Za-z_][A-Za-z0-9_]*):"
    r"|\s*\.([A-Za-z_][A-Za-z0-9_]*)\s+([^\r\n]+)"
    r")"
)


def extract_funge_subleq_int_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1183 Funge-98, SUBLEQ OISC & MUMPS/INT routines."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "int"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith((";", "#", "//")):
            continue
        if ext == "funge":
            if not anchors or (i - anchors[-1][0]) >= 25:
                _append_anchor(anchors, i, "block", f"grid_L{i}", st)
            continue
        m = _INT_SQ_RX.match(raw)
        if m:
            if m.group(2):
                _append_anchor(anchors, i, "func", _slug(m.group(2), f"lbl_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "const", _slug(f"{m.group(3)}_{m.group(4)[:18]}", f"L{i}"), st)
            elif m.group(1) and not raw[0].isspace():
                _append_anchor(anchors, i, "func", _slug(m.group(1), f"tag_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_XML_CLIN_RX = re.compile(
    r"^\s*<([A-Za-z_][A-Za-z0-9_.:-]*)\b([^>]*)"
)
_XML_ATTR_RX = re.compile(r'\b(?:name|id|code|displayName|shortName|title|root|extension|classCode)=["\']([^"\']+)["\']')


def extract_ccda_eastadl_mxsd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1184 HL7 C-CDA clinical XML, MISMO, AUTOSAR EAST-ADL & Eclipse MXSD schemas."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ccda"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("<!--", "<?", "<!", "</")):
            continue
        m = _XML_CLIN_RX.match(raw)
        if m:
            tag = m.group(1).split(":")[-1]
            am = _XML_ATTR_RX.search(m.group(2))
            if am or tag.lower() in ("clinicaldocument", "component", "section", "entry", "observation", "element", "complextype", "ar-package", "systemmodel", "message", "deal"):
                nm = f"{tag}_{am.group(1)[:24]}" if am else f"{tag}_L{i}"
                _append_anchor(anchors, i, "block", _slug(nm, f"xml_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_DAG_RUNNER_RX = re.compile(
    r"^\s*(?:"
    r"\[([A-Za-z0-9_.:/-]+)\]\s*$"
    r"|(JOB|PARENT|VARS|RETRY|SCRIPT|SUBDAG|CATEGORY|MAXJOBS|CONFIG|DOT|NODE_STATUS_FILE)\s+([^\r\n]+)"
    r"|#PBS\s+([^\r\n]+)"
    r"|(?:async\s+)?(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|([a-z_][a-z0-9_]*)\s*\(\s*(?:name\s*=\s*[\"']([^\"']+)[\"'])"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*(.*)"
    r")"
)


def extract_dagman_task_runner_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1185 HTCondor DAGMan, Torque PBS, Tox/Nox/Invoke/Doit & Buck2/MLflow/Kedro specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dagman"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or (st.startswith("#") and not st.startswith("#PBS")):
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        m = _DAG_RUNNER_RX.match(raw)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "block", _slug(m.group(1), f"sec_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(2)}_{m.group(3)[:22]}", f"dag_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(f"pbs_{m.group(4)[:22]}", f"pbs_L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "type" if m.group(5) == "class" else "func", _slug(m.group(6), f"L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(7)}_{m.group(8)}", f"rule_L{i}"), st)
            elif m.group(9) and indent == 0:
                _append_anchor(anchors, i, "const", _slug(m.group(9), f"k_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_CARTO_RX = re.compile(
    r"^\s*(?:"
    r"-\s*(?:name|title|filter|symbolizers)\s*:\s*([^\r\n]*)"
    r"|(feature-styles|rules|symbolizers|define|grid|title|name)\s*:"
    r"|(\*|[A-Za-z0-9_.\[\]=\"' -]+)\s*\{"
    r"|<(\d+)>\s*([^\r\n]+)"
    r"|(\+proj=[A-Za-z0-9_+-]+)"
    r"|(PROJCS|GEOGCS|DATUM|SPHEROID|PROJECTION)\[[\"']([^\"']+)[\"']"
    r")"
)


def extract_carto_ysld_proj4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """#1186 GeoServer YSLD/CSS-SLD map styling, PROJ.4, ESRI & MapInfo MID specs."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ysld"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines, 1):
        st = raw.strip()
        if not st or st.startswith(("#", "//", "/*")):
            continue
        m = _CARTO_RX.match(raw)
        if m:
            if m.group(1) is not None and st.startswith("-"):
                _append_anchor(anchors, i, "block", _slug(m.group(1) or f"rule_L{i}", f"rule_L{i}"), st)
            elif m.group(2):
                _append_anchor(anchors, i, "block", _slug(m.group(2), f"sec_L{i}"), st)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(m.group(3)[:28], f"sel_L{i}"), st)
            elif m.group(4):
                _append_anchor(anchors, i, "const", _slug(f"epsg_{m.group(4)}", f"L{i}"), st)
            elif m.group(6):
                _append_anchor(anchors, i, "const", _slug(m.group(6), f"proj_L{i}"), st)
            elif m.group(7):
                _append_anchor(anchors, i, "type", _slug(f"{m.group(7)}_{m.group(8)[:24]}", f"L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
