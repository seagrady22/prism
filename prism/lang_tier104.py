"""Prism Tier-104 polyglot skeleton extractors (502-506: Cangjie/Modula-2/Ada/Self .cj/.mod/.ada/.self, Web Server Templates PHTML/JSPX/VBHTML/Eta .phtml/.jspx/.vbhtml/.eta, Oracle/NoSQL DDL/PLSQL/N1QL .ddl/.dml/.pks/.pkb/.trg/.vw/.prc/.fnc/.n1ql/.cyp, FPGA Memory COE/MIF/SREC/SAIF .coe/.mif/.mem/.srec/.saif/.qpf/.ccf, CAD/Plotter 3MF/AMF/HPGL/CSG .3mf/.amf/.hpgl/.plt/.csg/.openscad/.brep).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_cangjie_modula_self_skeleton",
    "extract_phtml_jspx_eta_skeleton",
    "extract_db_ddl_plsql_n1ql_skeleton",
    "extract_fpga_mem_srec_skeleton",
    "extract_cad_hpgl_csg_skeleton",
]

TIER104_SUFFIXES = (
    ".cj", ".mod", ".ada", ".self",
    ".phtml", ".jspx", ".vbhtml", ".eta",
    ".ddl", ".dml", ".pks", ".pkb", ".trg", ".vw", ".prc", ".fnc", ".n1ql", ".cyp",
    ".coe", ".mif", ".mem", ".srec", ".saif", ".qpf", ".ccf",
    ".3mf", ".amf", ".hpgl", ".plt", ".csg", ".openscad", ".brep",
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


# 1. Cangjie / Modula-2 / Ada / Self (.cj, .mod, .ada, .self)
_CJ_RE = re.compile(r"^\s*(?:(?:public|private|protected|internal|open|abstract|override|static|sealed|mut|unsafe)\s+)*(package|import|class|struct|interface|enum|extend|func|macro)\s+([A-Za-z_][A-Za-z0-9_.]*)")
_MOD2_RE = re.compile(r"^\s*(?:(?:DEFINITION|IMPLEMENTATION)\s+)?(MODULE|IMPORT|FROM|PROCEDURE|TYPE|CONST|VAR)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")
_ADA_RE = re.compile(r"^\s*(with|use|package(?:\s+body)?|procedure|function|task(?:\s+body)?|protected(?:\s+body)?|type)\s+([A-Za-z_][A-Za-z0-9_.]*)", re.IGNORECASE)
_SELF_RE = re.compile(r"^\s*(?:\|\s*|addSlots:\s*|define:\s*|[A-Za-z_][A-Za-z0-9_:]*\s*=\s*\()")


def extract_cangjie_modula_self_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".cj":
        for idx, ln in enumerate(lines):
            m = _CJ_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2)
                kind = "imports" if kw in ("package", "import") else ("func" if kw in ("func", "macro") else "class")
                anchors.append((idx + 1, kind, f"cj:{nm[:28]}", ln.strip()))
    elif ext == ".mod":
        for idx, ln in enumerate(lines):
            m = _MOD2_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "imports" if kw in ("IMPORT", "FROM") else ("func" if kw == "PROCEDURE" else "class")
                anchors.append((idx + 1, kind, f"m2:{kw.lower()}:{nm[:24]}", ln.strip()))
    elif ext == ".ada":
        for idx, ln in enumerate(lines):
            m = _ADA_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1).lower(), m.group(2)
                kind = "imports" if kw in ("with", "use") else ("func" if kw in ("procedure", "function") else "class")
                anchors.append((idx + 1, kind, f"ada:{nm[:28]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if _SELF_RE.match(ln) and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"self:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "syslang", band=band))


# 2. PHTML / JSPX / VBHTML / Eta Templates (.phtml, .jspx, .vbhtml, .eta)
_TMPL_RE = re.compile(r"^\s*(?:<\?(?:php)?\s*(?:namespace|use|class|function)\s+([A-Za-z_][A-Za-z0-9_\\]*)|<(?:jsp:root|jsp:directive\.\w+|jsp:declaration|section|header|main|footer|form|div|table)\b([^>]*)|@(?:model|using|code|functions|helper|section)\b\s*([^\r\n{]*)|<%[-~=]?\s*(?:function|include|layout)\b\s*([^%]*))", re.IGNORECASE)


_TMPL_TAG_RE = re.compile(r"^\s*<(jsp:root|jsp:directive\.\w+|jsp:declaration|section|header|main|footer|form|div|table)\b([^>]*)>", re.IGNORECASE)
_TMPL_ATTR_ID_RE = re.compile(r'\b(?:id|name|class)\s*=\s*"([^"<?]+)"')


def extract_phtml_jspx_eta_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _TMPL_RE.match(ln)
        if m and len(anchors) < 100:
            s = ln.strip()
            raw_nm = next((g.strip() for g in m.groups() if g and g.strip()), "")
            tm = _TMPL_TAG_RE.match(ln)
            if tm:
                tag = tm.group(1).lower()
                am = _TMPL_ATTR_ID_RE.search(tm.group(2))
                slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", (am.group(1).split()[0] if am and am.group(1).strip() else f"L{idx+1}")).strip("_")[:24]
                nm = f"{tag}:{slug}" if slug else f"{tag}:L{idx+1}"
            else:
                cleaned = re.sub(r"<\?[^?]*\?>", "", raw_nm)
                nm = re.sub(r"[^A-Za-z0-9_.:-]+", "_", cleaned).strip("_")[:28] or f"L{idx+1}"
            kind = "imports" if any(k in s.lower() for k in ("use ", "@using", "@model", "jsp:directive", "include")) else ("func" if "function" in s.lower() else "class")
            anchors.append((idx + 1, kind, f"tmpl:{nm}", s))
    return tuple(_anchors_to_events(path, lines, anchors, "tmpl", band=band))


# 3. Oracle/DB DDL/DML/PLSQL/N1QL/Cypher (.ddl, .dml, .pks, .pkb, .trg, .vw, .prc, .fnc, .n1ql, .cyp)
_DDL_RE = re.compile(r"^\s*(CREATE(?:\s+OR\s+REPLACE)?\s+(?:TABLE|VIEW|INDEX|TRIGGER|PROCEDURE|FUNCTION|PACKAGE(?:\s+BODY)?|SEQUENCE|TYPE|SCHEMA|MATERIALIZED\s+VIEW)|ALTER\s+TABLE|DROP\s+\w+|PROCEDURE|FUNCTION|MATCH|SELECT|INSERT|UPDATE|MERGE)\b(?:\s+([A-Za-z0-9_.\"`\[\]]+))?", re.IGNORECASE)


def extract_db_ddl_plsql_n1ql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DDL_RE.match(ln)
        if m and len(anchors) < 120:
            kw = m.group(1).split()[-1].lower()
            nm = (m.group(2) or f"L{idx+1}").strip('"`[]')[:28]
            kind = "func" if kw in ("procedure", "function", "trigger", "match", "select") else "class"
            anchors.append((idx + 1, kind, f"sql:{kw}:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sqlx", band=band))


# 4. FPGA Memory Images & Netlists (.coe, .mif, .mem, .srec, .saif, .qpf, .ccf)
_FPGA_MEM_RE = re.compile(r"^\s*(?:(memory_initialization_radix|memory_initialization_vector|WIDTH|DEPTH|ADDRESS_RADIX|DATA_RADIX|CONTENT\s+BEGIN|SAIFILE|DESIGN|INSTANCE|TIMESCALE|PROJECT_REVISION|QUARTUS_VERSION|Net|Pin_in|Pin_out|Pin_inout)\b|(S[0-9]|@[0-9A-Fa-f]+))", re.IGNORECASE)


def extract_fpga_mem_srec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    last_srec = ""
    for idx, ln in enumerate(lines):
        m = _FPGA_MEM_RE.match(ln)
        if m and len(anchors) < 100:
            tok = m.group(1) or m.group(2)
            if m.group(2) and tok.startswith("S"):
                if tok == last_srec:
                    continue
                last_srec = tok
            anchors.append((idx + 1, "const", f"hw:{tok[:24]}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "hwmem", band=band))


# 5. CAD / 3D Print / Plotter (.3mf, .amf, .hpgl, .plt, .csg, .openscad, .brep)
_CAD_XML_RE = re.compile(r'^\s*<(model|resources|object|mesh|vertices|triangles|build|amf|material|metadata)\b([^>]*)')
_CSG_RE = re.compile(r"^\s*(module|function|use|include|group|union|difference|intersection|multmatrix|polyhedron|linear_extrude|rotate_extrude)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")
_HPGL_RE = re.compile(r"^\s*(IN|SP\d+|PU|PD|PA|PR|LT|VS|PG)\b")
_BREP_RE = re.compile(r"^(DBRep_DrawableShape|CASCADE|Curves2d|Curves|Polygon3D|Triangulations|Surfaces|Locations|TShapes)\b")


def extract_cad_hpgl_csg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".3mf", ".amf"):
        for idx, ln in enumerate(lines):
            m = _CAD_XML_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"cad:{m.group(1)}:L{idx+1}", ln.strip()))
    elif ext in (".csg", ".openscad"):
        for idx, ln in enumerate(lines):
            m = _CSG_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "imports" if kw in ("use", "include") else ("func" if kw in ("module", "function") else "class")
                anchors.append((idx + 1, kind, f"csg:{kw}:{nm[:24]}", ln.strip()))
    elif ext == ".brep":
        for idx, ln in enumerate(lines):
            m = _BREP_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"brep:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _HPGL_RE.match(ln)
            if m and len(anchors) < 60 and (not anchors or idx + 1 - anchors[-1][0] >= 25):
                anchors.append((idx + 1, "const", f"hpgl:{m.group(1)}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "cad", band=band))
