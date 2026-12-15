"""Prism Tier-192 zero-dependency skeleton extractors (#942-#946 -> 946 Universal Languages, Prism v23.9):
1. SEGGER Embedded Studio (.emproject) & Questa/ModelSim Scripts (.emproject/.dofile/.rdo, #942)
2. OPC-UA Industrial NodeSets & BACnet EDE Specs (.uanodeset/.ede, #943)
3. OSF/Motif UIL User Interface Language (.uil, #944)
4. InstallShield InstallScript (.rul) & AIMMS Optimization Models (.rul/.ams, #945)
5. Miranda Functional Language & ASCII Mesh Geometry (.mira/.stl_ascii/.fur, #946)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "SEGGER_EMPROJECT_DOFILE_SUFFIXES",
    "OPCUA_NODESET_BACNET_SUFFIXES",
    "MOTIF_UIL_SUFFIXES",
    "INSTALLSHIELD_AIMMS_SUFFIXES",
    "MIRANDA_MESH_SUFFIXES",
    "extract_segger_emproject_dofile_skeleton",
    "extract_opcua_nodeset_bacnet_skeleton",
    "extract_motif_uil_skeleton",
    "extract_installshield_aimms_skeleton",
    "extract_miranda_mesh_skeleton",
]

SEGGER_EMPROJECT_DOFILE_SUFFIXES: frozenset[str] = frozenset({
    ".emproject", ".dofile", ".rdo",
})

OPCUA_NODESET_BACNET_SUFFIXES: frozenset[str] = frozenset({
    ".uanodeset", ".ede",
})

MOTIF_UIL_SUFFIXES: frozenset[str] = frozenset({
    ".uil",
})

INSTALLSHIELD_AIMMS_SUFFIXES: frozenset[str] = frozenset({
    ".rul", ".ams",
})

MIRANDA_MESH_SUFFIXES: frozenset[str] = frozenset({
    ".mira", ".stl_ascii", ".fur",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. SEGGER Embedded Studio (.emproject) & Questa/ModelSim Scripts (#942)
# ---------------------------------------------------------------------------
_EMPRJ_TAG_RX = re.compile(r"^\s*<(solution|project|configuration|folder)\b([^>]*)>")
_NAME_ATTR_RX = re.compile(r'\b(?:Name|name|BrowseName|NodeId)="([^"]+)"')
_DOFILE_CMD_RX = re.compile(r"^\s*(vlib|vmap|vlog|vcom|vsim|vopt|add\s+wave|run|proc|source|quit|onbreak|onerror)\b(.*)$")


def extract_segger_emproject_dofile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "emproject"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "<!--")):
            continue
        if ext == ".emproject":
            m = _EMPRJ_TAG_RX.match(ln)
            if m:
                tag, attrs = m.group(1), m.group(2)
                am = _NAME_ATTR_RX.search(attrs)
                nm = am.group(1) if am else tag
                kind = "class" if tag in ("solution", "project") else "config"
                anchors.append((idx, kind, f"{tag}_{_slug(nm)}", s))
            continue
        m_d = _DOFILE_CMD_RX.match(ln)
        if m_d:
            cmd = _slug(m_d.group(1))
            rest = m_d.group(2).strip()
            tok = _slug(rest.split()[0]) if rest else cmd
            if cmd in ("proc", "vsim", "vopt", "run", "source") or not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "function" if cmd in ("proc", "vsim", "run") else "config", f"{cmd}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "BUILD", anchors)


# ---------------------------------------------------------------------------
# 2. OPC-UA Industrial NodeSets & BACnet EDE Specs (#943)
# ---------------------------------------------------------------------------
_OPCUA_TAG_RX = re.compile(
    r"^\s*<(UANodeSet|NamespaceUris|Models|Aliases|UAObject|UAVariable|UAMethod|UADataType|UAObjectType|UAVariableType|UAReferenceType)\b([^>]*)>"
)


def extract_opcua_nodeset_bacnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "uanodeset"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("<!--", "#")):
            continue
        m = _OPCUA_TAG_RX.match(ln)
        if m:
            tag, attrs = m.group(1), m.group(2)
            am = _NAME_ATTR_RX.search(attrs)
            nm = am.group(1) if am else tag
            kind = "class" if tag in ("UANodeSet", "UAObject", "UAObjectType", "UADataType") else ("function" if tag == "UAMethod" else "type")
            anchors.append((idx, kind, f"{tag.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "SCHEMA", anchors)


# ---------------------------------------------------------------------------
# 3. OSF/Motif UIL User Interface Language (.uil, #944)
# ---------------------------------------------------------------------------
_UIL_DECL_RX = re.compile(
    r"^\s*(module|include|value|identifier|procedure|object|list|end\s+module)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?",
    re.IGNORECASE,
)
_UIL_OBJ_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:exported\s+|private\s+|imported\s+)?(Xm[A-Za-z0-9_]+|user_defined|arguments|callbacks|controls|procedures)\b")


def extract_motif_uil_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("!", "/*", "*")):
            continue
        m_o = _UIL_OBJ_RX.match(ln)
        if m_o:
            anchors.append((idx, "class", f"obj_{_slug(m_o.group(1))}", s))
            continue
        m_d = _UIL_DECL_RX.match(ln)
        if m_d:
            kw = m_d.group(1).lower()
            if kw.startswith("end"):
                continue
            nm = m_d.group(2) or kw
            kind = "imports" if kw == "include" else ("class" if kw in ("module", "object") else ("function" if kw == "procedure" else "config"))
            anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, "uil", band or "UI", anchors)


# ---------------------------------------------------------------------------
# 4. InstallShield InstallScript (.rul) & AIMMS Optimization Models (#945)
# ---------------------------------------------------------------------------
_RUL_DECL_RX = re.compile(
    r"^\s*(?:export\s+)?(function|prototype)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(",
    re.IGNORECASE,
)
_RUL_INC_RX = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]')
_AMS_DECL_RX = re.compile(
    r"^\s*(MainModel|Section|DeclarationSection|Procedure|Function|LibraryModule|Module|Set|Parameter|Variable|Constraint|MathematicalProgram)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{"
)


def extract_installshield_aimms_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "rul"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "!")):
            continue
        if ext == ".ams":
            m = _AMS_DECL_RX.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)
                kind = "class" if kw in ("MainModel", "Section", "DeclarationSection", "LibraryModule", "Module", "MathematicalProgram") else ("function" if kw in ("Procedure", "Function") else "type")
                anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
            continue
        m_i = _RUL_INC_RX.match(ln)
        if m_i and (not anchors or anchors[-1][1] != "imports"):
            anchors.append((idx, "imports", f"inc_{_slug(m_i.group(1))}", s))
            continue
        m_r = _RUL_DECL_RX.match(ln)
        if m_r:
            kw, nm = m_r.group(1).lower(), m_r.group(2)
            anchors.append((idx, "function" if kw == "function" else "type", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "BUILD", anchors)


# ---------------------------------------------------------------------------
# 5. Miranda Functional Language & ASCII Mesh Geometry (#946)
# ---------------------------------------------------------------------------
_MIRA_DIR_RX = re.compile(r"^\s*%(include|export|free|insert|abstype)\b(.*)$")
_MIRA_TYPE_RX = re.compile(r"^([a-z_][a-zA-Z0-9_']*)\s*(?:::|::=|==)")
_MIRA_FN_RX = re.compile(r"^([a-z_][a-zA-Z0-9_']*)\s+[^=|]*=")
_STL_SOLID_RX = re.compile(r"^\s*solid\s+([A-Za-z0-9_.-]+)?")


def extract_miranda_mesh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "mira"
    anchors: list[tuple[int, str, str, str]] = []
    seen_fn: set[str] = set()
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("||"):
            continue
        if ext == ".stl_ascii":
            m = _STL_SOLID_RX.match(ln)
            if m:
                anchors.append((idx, "class", f"solid_{_slug(m.group(1) or 'mesh')}", s))
            continue
        m_d = _MIRA_DIR_RX.match(ln)
        if m_d:
            kw = m_d.group(1)
            tok = _slug(m_d.group(2).strip().split()[0]) if m_d.group(2).strip() else kw
            anchors.append((idx, "imports" if kw in ("include", "insert", "export") else "type", f"{kw}_{tok}", s))
            continue
        m_t = _MIRA_TYPE_RX.match(ln)
        if m_t:
            nm = m_t.group(1)
            seen_fn.add(nm)
            anchors.append((idx, "type", f"sig_{_slug(nm)}", s))
            continue
        m_f = _MIRA_FN_RX.match(ln)
        if m_f:
            nm = m_f.group(1)
            if nm not in seen_fn:
                seen_fn.add(nm)
                anchors.append((idx, "function", f"fn_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)
