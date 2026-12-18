"""Prism Tier-125 polyglot skeleton extractors (607-611: Modern & Classic Web Templates Go-templ/Mako/Cheetah/Nunjucks/Handlebars/ASP.NET/etlua/Slime .templ/.mako/.cheetah/.chameleon/.pt/.tal/.nunjucks/.handlebars/.ascx/.ashx/.asmx/.etlua/.slime/.imba2/.htmx, Logic & Query DSLs Souffle-Datalog/JSONata/JMESPath/DMN-FEEL/CHR .souffle/.datalog/.jsonata/.jmespath/.feel/.chr, Apple Xcode Scheme & Workspace XML .xcscheme/.xcworkspacedata, ROS RViz/Gazebo & Legacy GLSL Shaders .rviz/.gazebo/.vsh/.fsh/.gsh, Quantum Chemistry & DFT Decks Q-Chem/Dalton/OpenMolcas/QuantumESPRESSO/CP2K .qcin/.dal/.molcas/.qe/.cp2k/.potcar).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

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
