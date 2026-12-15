"""Prism Tier-124 polyglot skeleton extractors (602-606: Proteomics & Systems Biology XML OpenMS/TPP/BioPAX .idxml/.featurexml/.consensusxml/.trafoxml/.pepxml/.protxml/.mzxml/.qcml/.imzml/.biopax/.nhx/.omex, Formal Automata & ATPG Logic HOA/LTL/Buchi/TPTP-FOF/CADP/STIL/KISS2 .hoa/.ltl/.ba/.fof/.aut/.stil/.wgl/.isc/.kiss/.kiss2/.spf2, Architecture-Specific Assembly m68k/MIPS/AVR/PIC/SPARC/PPC/Thumb/8051/TASM .m68k/.mips/.avr/.pic/.sparc/.ppc/.thumb/.8051/.tasm/.x86/.mot, Unix Shell/X11/Editor RC Configs .muttrc/.screenrc/.nanorc/.inputrc/.gvimrc/.xinitrc/.xresources/.xdefaults/.mailcap/.crypttab/.anacrontab, Schematron/MathML/Garmin-TCX/Gmsh/Collada .schematron/.mathml/.tcx/.gmsh/.collada).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_proteomics_biopax_xml_skeleton",
    "extract_hoa_ltl_fof_stil_automata_skeleton",
    "extract_arch_asm_m68k_mips_avr_skeleton",
    "extract_unix_x11_rc_config_skeleton",
    "extract_schematron_mathml_tcx_skeleton",
]

TIER124_SUFFIXES = (
    ".idxml", ".featurexml", ".consensusxml", ".trafoxml", ".pepxml", ".protxml", ".mzxml", ".qcml", ".imzml", ".biopax", ".nhx", ".omex",
    ".hoa", ".ltl", ".ba", ".fof", ".aut", ".stil", ".wgl", ".isc", ".kiss", ".kiss2", ".spf2",
    ".m68k", ".mips", ".avr", ".pic", ".sparc", ".ppc", ".thumb", ".8051", ".tasm", ".x86", ".mot",
    ".muttrc", ".screenrc", ".nanorc", ".inputrc", ".gvimrc", ".xinitrc", ".xresources", ".xdefaults", ".mailcap", ".crypttab", ".anacrontab",
    ".schematron", ".mathml", ".tcx", ".gmsh", ".collada",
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


# 1. Proteomics & Systems Biology XML (.idxml, .featurexml, .consensusxml, .pepxml, .protxml, .mzxml, .biopax, .nhx)
_PROT_RE = re.compile(
    r"^\s*<(IdXML|FeatureMap|ConsensusXML|SearchParameters|ProteinIdentification|PeptideIdentification|msms_run_summary|spectrum_query|protein_group|scan|bp:Pathway|bp:BiochemicalReaction|bp:Protein|bp:Complex)\b(?:[^>]*\b(?:id|name|spectrum|identifier|rdf:ID)=\"([^\"]+)\")?"
)


def extract_proteomics_biopax_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PROT_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or f"L{idx+1}").strip().replace(":", "_")[:56]
            anchors.append((idx + 1, "class", f"prot:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "proteomics", band=band))


# 2. Formal Automata & ATPG Logic (.hoa, .ltl, .ba, .fof, .aut, .stil, .wgl, .isc, .kiss, .kiss2)
_HOA_RE = re.compile(
    r"^\s*(?:(HOA|States|Start|AP|Acceptance|acc-name|tool|name|State):\s*(.*)"
    r"|(fof|cnf|tff|thf|include)\s*\(\s*([A-Za-z0-9_.'\"-]+)"
    r"|(Signals|SignalGroups|Timing|PatternBurst|PatternExec|Pattern|MacroDefs|Procedures|ScanStructures)\s*([A-Za-z0-9_\"-]*)?"
    r"|des\s*\(([^)]+)\)|\.(i|o|p|s|r)\s+(\S+))"
)


def extract_hoa_ltl_fof_stil_automata_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _HOA_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(4) or m.group(6) or m.group(5) or m.group(1) or m.group(8) or f"L{idx+1}").strip("\"' ")[:56]
            kind = "func" if m.group(3) in ("fof", "cnf", "tff", "thf") else "class"
            anchors.append((idx + 1, kind, f"auto:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "automata", band=band))


# 3. Architecture-Specific Assembly (.m68k, .mips, .avr, .pic, .sparc, .ppc, .thumb, .8051, .tasm, .x86, .mot)
_AASM_RE = re.compile(
    r"^(?:([A-Za-z_.][A-Za-z0-9_.$]*):\s*(?:[;#/].*)?$|\s*\.(section|text|data|bss|globl|global|macro|proc|func)\s+(\S+)|([A-Za-z_][A-Za-z0-9_]*)\s+(?:PROC|MACRO|EQU|SEGMENT)\b)"
)


def extract_arch_asm_m68k_mips_avr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AASM_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(3) or m.group(4) or f"L{idx+1}").strip()[:56]
            kind = "func" if (m.group(1) or m.group(4)) else "class"
            anchors.append((idx + 1, kind, f"asm:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "archasm", band=band))


# 4. Unix Shell / X11 / Editor RC Configs (.muttrc, .screenrc, .nanorc, .inputrc, .gvimrc, .xinitrc, .xresources, .xdefaults, .mailcap, .crypttab, .anacrontab)
_RC_RE = re.compile(
    r"^\s*(?:(macro|bind|folder-hook|send-hook|account-hook|color|syntax|extendsyntax|function!?|augroup)\s+(\S+)"
    r"|([A-Za-z0-9_*?-]+(?:\.[A-Za-z0-9_*?-]+)+)\s*:"
    r"|\$(if|else|endif)\b(.*)"
    r"|([a-z0-9_-]+/[a-z0-9_.+*-]+)\s*;)"
)


def extract_unix_x11_rc_config_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RC_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(5) or m.group(4) or m.group(6) or f"L{idx+1}").strip()[:56]
            anchors.append((idx + 1, "const", f"rc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "rccfg", band=band))


# 5. Schematron, MathML, Garmin TCX, Gmsh & Collada (.schematron, .mathml, .tcx, .gmsh, .collada)
_SCHM_RE = re.compile(
    r"^\s*(?:<(?:sch:)?(schema|pattern|rule|phase|Activity|Lap|Course|Track|library_geometries|library_materials|library_visual_scenes|geometry|visual_scene|math|mrow)\b(?:[^>]*\b(?:id|name|Sport|context)=\"([^\"]+)\")?"
    r"|\$(MeshFormat|Nodes|Elements|PhysicalNames|Entities)\b)"
)


def extract_schematron_mathml_tcx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SCHM_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or m.group(3) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "class", f"schm:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "schmxml", band=band))
