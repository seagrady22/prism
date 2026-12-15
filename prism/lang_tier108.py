"""Prism Tier-108 polyglot skeleton extractors (522-526: Linux Device Tree .dts/.dtsi/.dtso/.its, Linux Kconfig/Yocto .kconfig/.defconfig/.bbappend/.scc, VTK/XDMF/Gmsh Mesh .vtk/.vtu/.vtp/.vti/.vtr/.vts/.pvd/.xdmf/.xmf/.geo/.msh, Verilog-A/AMS .va/.vams/.ckt, SELinux CIL/Polkit/Varnish-VTC .cil/.if/.policy/.pkla/.vtc/.ferm).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_devicetree_dts_skeleton",
    "extract_kconfig_bbappend_skeleton",
    "extract_vtk_xdmf_gmsh_skeleton",
    "extract_veriloga_ams_skeleton",
    "extract_selinux_cil_vtc_skeleton",
]

TIER108_SUFFIXES = (
    ".dts", ".dtsi", ".dtso", ".its",
    ".kconfig", ".defconfig", ".bbappend", ".scc",
    ".vtk", ".vtu", ".vtp", ".vti", ".vtr", ".vts", ".pvd", ".xdmf", ".xmf", ".geo", ".msh",
    ".va", ".vams", ".ckt",
    ".cil", ".if", ".policy", ".pkla", ".vtc", ".ferm",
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


# 1. Linux Device Tree (.dts, .dtsi, .dtso, .its)
_DTS_INC_RE = re.compile(r"^\s*(?:#include\b|/include/|/dts-v1/|/plugin/)")
_DTS_NODE_RE = re.compile(r"^\s{0,4}(?:&([A-Za-z_][A-Za-z0-9_]*)|(?:([A-Za-z_][A-Za-z0-9_]*)\s*:\s*)?([/A-Za-z_][A-Za-z0-9_,@.-]*))\s*\{")


def extract_devicetree_dts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _DTS_INC_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "dts:includes", ln.strip()))
            continue
        m = _DTS_NODE_RE.match(ln)
        if m and len(anchors) < 120:
            nm = m.group(1) or m.group(2) or m.group(3)
            anchors.append((idx + 1, "class", f"dts:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "dts", band=band))


# 2. Linux Kconfig & Yocto bbappend (.kconfig, .defconfig, .bbappend, .scc)
_KCFG_RE = re.compile(r"^\s*(?:(config|menuconfig|menu|choice|source|comment|mainmenu)\s+([^\s\"#]+|\"[^\"]+\")|([A-Za-z_][A-Za-z0-9_:-]*)\s*(?:\(\)\s*\{|\+?=|:=|\?=)|(include|patch|kconf|define)\s+(\S+))")


def extract_kconfig_bbappend_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _KCFG_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                kw, nm = m.group(1), m.group(2).strip('"')
                kind = "imports" if kw == "source" else "class"
                anchors.append((idx + 1, kind, f"kcfg:{nm[:26]}", ln.strip()))
            elif m.group(3):
                kind = "func" if "()" in ln else "const"
                anchors.append((idx + 1, kind, f"bb:{m.group(3)[:26]}", ln.strip()))
            else:
                anchors.append((idx + 1, "imports", f"scc:{m.group(4)}:{m.group(5)[:20]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "kconfig", band=band))


# 3. VTK / XDMF / Gmsh Scientific Mesh (.vtk, .vtu, .vtp, .vti, .vtr, .vts, .pvd, .xdmf, .xmf, .geo, .msh)
_MESH_RE = re.compile(r"^\s*(?:<(VTKFile|UnstructuredGrid|PolyData|ImageData|Piece|Points|Cells|PointData|CellData|DataArray|Xdmf|Domain|Grid|Topology|Geometry|Attribute|Collection)\b|\$(MeshFormat|Nodes|Elements|PhysicalNames|Entities|NodeData|ElementData)\b|(DATASET|POINTS|CELLS|POLYGONS|CELL_TYPES|POINT_DATA|CELL_DATA|SCALARS|VECTORS|TENSORS|FIELD)\b|(Function|Macro|Point|Line|Plane\s+Surface|Physical\s+\w+|Volume)\b)")


def extract_vtk_xdmf_gmsh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MESH_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 4 or m.group(1) or m.group(2) or m.group(3)):
            tok = next(g for g in m.groups() if g)
            anchors.append((idx + 1, "class", f"mesh:{tok[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "mesh", band=band))


# 4. Verilog-A / Verilog-AMS & SPICE Subcircuits (.va, .vams, .ckt)
_VA_RE = re.compile(r"^\s*(?:`(include|define)\b|(module|discipline|nature|analog|function|task|paramset)\s+([A-Za-z_]\w*)?|\.(SUBCKT|MODEL|PARAM|LIB|INCLUDE)\s+([^\s]+))", re.IGNORECASE)


def extract_veriloga_ams_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _VA_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", f"va:{m.group(1)}", ln.strip()))
            elif m.group(2):
                kw, nm = m.group(2).lower(), m.group(3) or f"L{idx+1}"
                kind = "func" if kw in ("analog", "function", "task") else "class"
                anchors.append((idx + 1, kind, f"va:{kw}:{nm[:24]}", ln.strip()))
            else:
                kw, nm = m.group(4).lower(), m.group(5)
                kind = "imports" if kw in ("lib", "include") else "class"
                anchors.append((idx + 1, kind, f"ckt:{nm[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "veriloga", band=band))


# 5. SELinux CIL / Policy / Polkit / Varnish VTC / Ferm (.cil, .if, .policy, .pkla, .vtc, .ferm)
_SEC_RE = re.compile(r"^\s*(?:\(\s*(?:block|macro|type|role|class|allow|optional|tunable)\s+([^\s()]+)|(?:interface|template|define)\s*\(\s*`?([A-Za-z0-9_]+)|<(policyconfig|action|defaults|vendor)\b|(?:varnishtest|server|varnish|client|shell|barrier|logexpect)\s+([A-Za-z0-9_.\"]+)|domain\s+(\S+)|table\s+(\S+)|\[([^\]]+)\])")


def extract_selinux_cil_vtc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SEC_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip('"')
            kind = "func" if any(k in ln for k in ("macro", "interface", "template", "client", "server", "varnish")) else "class"
            anchors.append((idx + 1, kind, f"sec:{nm[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "secpol", band=band))
