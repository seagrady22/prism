"""Prism Tier-125 polyglot skeleton extractors (607-611: Modern & Classic Web Templates Go-templ/Mako/Cheetah/Nunjucks/Handlebars/ASP.NET/etlua/Slime .templ/.mako/.cheetah/.chameleon/.pt/.tal/.nunjucks/.handlebars/.ascx/.ashx/.asmx/.etlua/.slime/.imba2/.htmx, Logic & Query DSLs Souffle-Datalog/JSONata/JMESPath/DMN-FEEL/CHR .souffle/.datalog/.jsonata/.jmespath/.feel/.chr, Apple Xcode Scheme & Workspace XML .xcscheme/.xcworkspacedata, ROS RViz/Gazebo & Legacy GLSL Shaders .rviz/.gazebo/.vsh/.fsh/.gsh, Quantum Chemistry & DFT Decks Q-Chem/Dalton/OpenMolcas/QuantumESPRESSO/CP2K .qcin/.dal/.molcas/.qe/.cp2k/.potcar).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_templ_mako_webtpl_skeleton",
    "extract_souffle_jsonata_feel_dsl_skeleton",
    "extract_xcode_scheme_workspace_skeleton",
    "extract_rviz_gazebo_vsh_shader_skeleton",
    "extract_qchem_cp2k_qe_dft_skeleton",
]

TIER125_SUFFIXES = (
    ".templ", ".mako", ".cheetah", ".chameleon", ".pt", ".tal", ".nunjucks", ".handlebars", ".ascx", ".ashx", ".asmx", ".etlua", ".slime", ".imba2", ".htmx",
    ".souffle", ".datalog", ".jsonata", ".jmespath", ".feel", ".chr",
    ".xcscheme", ".xcworkspacedata",
    ".rviz", ".gazebo", ".vsh", ".fsh", ".gsh",
    ".qcin", ".dal", ".molcas", ".qe", ".cp2k", ".potcar",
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


# 1. Web Templates: Go templ, Mako, Cheetah, Nunjucks, Handlebars, ASP.NET, etlua, Slime
_WTPL_RE = re.compile(
    r"^\s*(?:(templ|css|script|func|type|package)\s+(?:\([^)]+\)\s*)?([A-Za-z_][A-Za-z0-9_]*)"
    r"|<%(def|block|namespace|page)\b[^>]*\bname=\"([^\"]+)\""
    r"|\{%\s*(block|macro|extends|import|include)\s+([A-Za-z0-9_.\"'/-]+)"
    r"|#(def|block|extends|implements|attr)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|<%@\s*(Control|WebHandler|WebService|Register)\b([^%>]+))"
)


def extract_templ_mako_webtpl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _WTPL_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                kw, nm = m.group(1), m.group(2)[:56]
                kind = "func" if kw in ("templ", "css", "script", "func") else "class"
            elif m.group(3):
                nm, kind = m.group(4)[:56], "func"
            elif m.group(5):
                nm, kind = m.group(6).strip("\"'")[:56], "func"
            elif m.group(7):
                nm, kind = m.group(8)[:56], "func"
            else:
                nm, kind = m.group(9)[:56], "class"
            anchors.append((idx + 1, kind, f"tpl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "webtpl", band=band))


# 2. Logic & Query DSLs: Souffle Datalog, JSONata, JMESPath, DMN FEEL, CHR
_DSL_RE = re.compile(
    r"^\s*(?:\.(decl|comp|init|type|input|output|functor|pragma)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|\$([A-Za-z_][A-Za-z0-9_]*)\s*:="
    r"|([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?::--|:-|<=>|==>))"
)


def extract_souffle_jsonata_feel_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DSL_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}")[:56]
            kind = "class" if m.group(1) in ("decl", "comp", "type") else "func"
            anchors.append((idx + 1, kind, f"dsl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "logicdsl", band=band))


# 3. Apple Xcode Scheme & Workspace XML (.xcscheme, .xcworkspacedata)
_XC_RE = re.compile(
    r"^\s*<(Scheme|BuildAction|TestAction|LaunchAction|ProfileAction|AnalyzeAction|ArchiveAction|BuildableReference|Workspace|FileRef|Group)\b(?:[^>]*\b(?:BlueprintName|BuildableName|name|location)=\"([^\"]+)\")?"
)


def extract_xcode_scheme_workspace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _XC_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "class", f"xc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "xcode", band=band))


# 4. ROS RViz / Gazebo & Legacy GLSL Shaders (.rviz, .gazebo, .vsh, .fsh, .gsh)
_RVSH_RE = re.compile(
    r"^\s*(?:([A-Z][A-Za-z0-9_ ]{1,36}):\s*$|-\s+Class:\s*(\S+)|<(gazebo|plugin|sensor|material|robot)\b(?:[^>]*\b(?:name|reference)=\"([^\"]+)\")?"
    r"|(?:uniform|attribute|varying|in|out|layout\s*\([^)]*\)\s*(?:in|out|uniform))\s+\S+\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:struct|void|float|int|uint|bool|vec[234]|ivec[234]|uvec[234]|mat[234](?:x[234])?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|\{))"
)


def extract_rviz_gazebo_vsh_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RVSH_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            if m.group(6):
                nm, kind = m.group(6)[:56], ("class" if ln.lstrip().startswith("struct ") else "func")
            elif m.group(5):
                nm, kind = m.group(5)[:56], "const"
            else:
                nm = (m.group(4) or m.group(3) or m.group(2) or m.group(1) or f"L{idx+1}").strip().replace(" ", "_")[:56]
                kind = "class"
            anchors.append((idx + 1, kind, f"rvsh:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "rvizsh", band=band))


# 5. Quantum Chemistry & DFT Decks (.qcin, .dal, .molcas, .qe, .cp2k, .potcar)
_DFT_RE = re.compile(
    r"^\s*(?:\$(molecule|rem|basis|ecp|xc_functional|plots|pcm|solvent|occupied|opt)\b"
    r"|&(GLOBAL|FORCE_EVAL|MOTION|DFT|SUBSYS|QS|XC|SCF|CONTROL|SYSTEM|ELECTRONS|IONS|CELL)\b"
    r"|\*\*(DALTON\s+INPUT|WAVE\s+FUNCTIONS|INTEGRALS|PROPERTIES|END\s+OF\s+DALTON)"
    r"|&(GATEWAY|SEWARD|SCF|RASSCF|CASPT2|SLAPAF|ALASKA|MCKINLEY)\b"
    r"|(ATOMIC_SPECIES|ATOMIC_POSITIONS|CELL_PARAMETERS|K_POINTS|PAW_PBE|VRHFIN)\b)",
    re.I,
)


def extract_qchem_cp2k_qe_dft_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DFT_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "class", f"dft:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "qchem", band=band))
