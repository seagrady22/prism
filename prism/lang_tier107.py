"""Prism Tier-107 polyglot skeleton extractors (517-521 — HISTORIC 10,000-REPO WAVE 113!: Assembly Dialects MASM/GAS/YASM/ARM/RISCV .masm/.gas/.yasm/.arm/.riscv/.inc, Ops/Query SPL/YQ/XDG/Netlist .spl/.yq/.directory/.menu/.net/.ent, PCB/CAM Gerber/BOM/CPL .bom/.cpl/.pos/.ncd/.gerber/.gto/.gbo/.gko/.gm1, Bio/Bib Newick/Nexus/GenBank/MEDLINE .newick/.nexus/.tre/.tree/.broadpeak/.sth/.genbank/.nbib/.medline/.endnote, Classic Scripting Raku/Rack/Tk/F#-Script/FlatZinc .p6/.pm6/.ru/.tk/.itcl/.expect/.ltx/.fsx/.lidr/.fzn).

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
    "extract_asm_dialect_inc_skeleton",
    "extract_spl_yq_xdg_skeleton",
    "extract_pcb_cam_bom_skeleton",
    "extract_phylo_medline_skeleton",
    "extract_raku_rack_fsx_fzn_skeleton",
]

TIER107_SUFFIXES = (
    ".masm", ".gas", ".yasm", ".arm", ".riscv", ".inc",
    ".spl", ".yq", ".directory", ".menu", ".net", ".ent",
    ".bom", ".cpl", ".pos", ".ncd", ".gerber", ".gto", ".gbo", ".gko", ".gm1",
    ".newick", ".nexus", ".tre", ".tree", ".broadpeak", ".sth", ".genbank", ".nbib", ".medline", ".endnote",
    ".p6", ".pm6", ".ru", ".tk", ".itcl", ".expect", ".ltx", ".fsx", ".lidr", ".fzn",
)


# 1. Assembly Dialects & Includes (.masm, .gas, .yasm, .arm, .riscv, .inc)
_ASM_LBL_RE = re.compile(r"^(?:([A-Za-z_][A-Za-z0-9_]*)\s+(?:PROC|MACRO|STRUCT)\b|(%macro|section|SECTION|\.(?:globl|global|section|macro|text|data))\s+([^\s,;]+)|([A-Za-z_][A-Za-z0-9_]*):\s*(?:$|;|#|//)|(?:function|procedure|class|sub)\s+([A-Za-z_]\w*))")


def extract_asm_dialect_inc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ASM_LBL_RE.match(ln)
        if m and len(anchors) < 120:
            nm = m.group(1) or m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}"
            kind = "const" if m.group(2) and "section" in m.group(2).lower() else "func"
            anchors.append((idx + 1, kind, f"asm:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "asm", band=band))


# 2. Ops/Query/Desktop (.spl, .yq, .directory, .menu, .net, .ent)
_OPS_RE = re.compile(r"^\s*(?:\[([^\]]+)\]|<!ENTITY\s+([A-Za-z0-9_.-]+)|<(Menu|Name|Directory|Include|Exclude|net|comp|export)\b|\|\s*(stats|eval|search|where|rex|table|timechart|lookup)\b|\(\s*(components|nets|libparts|libraries)\b)")


def extract_spl_yq_xdg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _OPS_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), f"L{idx+1}")
            anchors.append((idx + 1, "class", f"ops:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ops", band=band))


# 3. PCB/CAM ASCII Schematics & Gerber/BOM (.asc, .bom, .cpl, .pos, .ncd, .gerber, .gto, .gbo, .gko, .gm1)
_CAM_RE = re.compile(r"^(?:Version\s+\d+|SHEET\s+|SYMBOL\s+(\S+)|WIRE\s+|TEXT\s+|%ADD(\d+)|%LN([^%*]+)|G04\s+(.+)|T(\d+)C)")


def extract_pcb_cam_bom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _CAM_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 8):
            nm = next((g for g in m.groups() if g), ln.split()[0])[:24]
            anchors.append((idx + 1, "const", f"cam:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "cam", band=band))


# 4. Phylogenetics / MEDLINE / EndNote (.newick, .nexus, .tre, .tree, .broadpeak, .sth, .genbank, .nbib, .medline, .endnote)
_BIOBIB_RE = re.compile(r"^\s*(?:BEGIN\s+([A-Za-z0-9_]+)|#NEXUS|tree\s+([A-Za-z0-9_.-]+)\s*=|(PMID|TI|AU|AB|MH|LOCUS|FEATURES|ORIGIN)\s*[- ]+|%0\s+(.+))", re.IGNORECASE)


def extract_phylo_medline_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BIOBIB_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), "sec")[:24]
            anchors.append((idx + 1, "doc", f"bio:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "biobib", band=band))


# 5. Classic Scripting Raku/Rack/Tk/F#-Script/FlatZinc (.p6, .pm6, .ru, .tk, .itcl, .expect, .ltx, .fsx, .lidr, .fzn)
_SCR_RE = re.compile(r"^\s*(?:(?:my|our|multi|export|public|private)?\s*(open|sub|method|class|role|module|grammar|proc|def|let|type|predicate|constraint|solve|map|run|use)\s+([A-Za-z_][A-Za-z0-9_.:-]*)|\\(section|subsection|chapter|begin)\{([^}]+)\}|>\s*(module|data|record|interface|[a-z][A-Za-z0-9_']*)\b)")


def extract_raku_rack_fsx_fzn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SCR_RE.match(ln)
        if m and len(anchors) < 120:
            kw = m.group(1) or m.group(3) or m.group(5) or "item"
            nm = m.group(2) or m.group(4) or m.group(5) or f"L{idx+1}"
            kind = "imports" if kw in ("use", "open") else ("class" if kw in ("class", "role", "module", "grammar", "type", "data", "record") else "func")
            anchors.append((idx + 1, kind, f"scr:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "script", band=band))
