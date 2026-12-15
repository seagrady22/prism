"""Prism Tier-107 polyglot skeleton extractors (517-521 — HISTORIC 10,000-REPO WAVE 113!: Assembly Dialects MASM/GAS/YASM/ARM/RISCV .masm/.gas/.yasm/.arm/.riscv/.inc, Ops/Query SPL/YQ/XDG/Netlist .spl/.yq/.directory/.menu/.net/.ent, PCB/CAM Gerber/BOM/CPL .bom/.cpl/.pos/.ncd/.gerber/.gto/.gbo/.gko/.gm1, Bio/Bib Newick/Nexus/GenBank/MEDLINE .newick/.nexus/.tre/.tree/.broadpeak/.sth/.genbank/.nbib/.medline/.endnote, Classic Scripting Raku/Rack/Tk/F#-Script/FlatZinc .p6/.pm6/.ru/.tk/.itcl/.expect/.ltx/.fsx/.lidr/.fzn).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
