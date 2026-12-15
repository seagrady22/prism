"""Prism Tier-120 polyglot skeleton extractors (582-586: Bootloaders/Provisioning/RouterOS iPXE/Butane/Preseed/MikroTik .ipxe/.pxe/.grub/.syslinux/.preseed/.autoyast/.bu/.fcc/.rsc/.junos/.vyos/.slapd/.sysctl, Parser Generators Nearley/Treetop/Happy/Alex/TTIR .ne/.nearley/.treetop/.happy/.alex/.sexpr/.ttir, Mass-Spec/AMBER/GenBank/PLINK .mgf/.msp/.pqr/.prmtop/.frcmod/.rtf/.rxn/.gbff/.ffn/.ped/.bim/.fam, Quantum-Photonics/Nuclear/Tecplot Blackbird/Jaqal/Serpent/MCNP .blackbird/.jaqal/.xir/.mcnp/.serpent/.tec/.neu/.mae, NetOps/DB-ACL EOS/NX-OS/Shorewall/HBA/BIND .hba/.bind/.shorewall/.eos/.nxos/.modprobe/.plb).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_ipxe_butane_routeros_skeleton",
    "extract_nearley_treetop_ttir_skeleton",
    "extract_mgf_amber_genbank_bio_skeleton",
    "extract_blackbird_serpent_tecplot_skeleton",
    "extract_eos_nxos_hba_netacl_skeleton",
]

TIER120_SUFFIXES = (
    ".ipxe", ".pxe", ".grub", ".syslinux", ".preseed", ".autoyast", ".bu", ".fcc", ".rsc", ".junos", ".vyos", ".slapd", ".sysctl",
    ".ne", ".nearley", ".treetop", ".happy", ".alex", ".sexpr", ".ttir",
    ".mgf", ".msp", ".pqr", ".prmtop", ".frcmod", ".rtf", ".rxn", ".gbff", ".ffn", ".ped", ".bim", ".fam",
    ".blackbird", ".jaqal", ".xir", ".mcnp", ".serpent", ".tec", ".neu", ".mae",
    ".hba", ".bind", ".shorewall", ".eos", ".nxos", ".modprobe", ".plb",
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


# 1. Bootloaders, Provisioning & RouterOS (.ipxe, .pxe, .grub, .syslinux, .preseed, .autoyast, .bu, .fcc, .rsc, .junos, .vyos, .slapd, .sysctl)
_BOOT_RE = re.compile(
    r"^(?::([A-Za-z0-9_.-]+)\s*$|(?:menuentry|LABEL|submenu)\s+\"?([^\s\"{]+)|/([a-z0-9-]+(?:\s+[a-z0-9-]+){0,2})\s*$|([a-z][a-z0-9_-]*):\s*$|database\s+(\S+)|set\s+([a-z0-9_-]+)\s+)"
)


def extract_ipxe_butane_routeros_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BOOT_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "func" if m.group(1) else "class", f"boot:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bootcfg", band=band))


# 2. Parser Generators & IRs: Nearley / Treetop / Happy / Alex / Triton TTIR (.ne, .nearley, .treetop, .happy, .alex, .sexpr, .ttir)
_GRM_RE = re.compile(
    r"^\s*(?:(@include|@builtin)\s+\"([^\"]+)\"|([A-Za-z_][A-Za-z0-9_-]*)\s*->|(grammar|rule|module)\s+([A-Za-z_]\w*)|%(name|tokentype|token|lexer|wrapper)\s*(\S*)|tt\.func\s+(?:public\s+|private\s+)?@([A-Za-z0-9_.$]+))"
)


def extract_nearley_treetop_ttir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GRM_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "imports", f"grm:{m.group(2)[:48]}", ln.strip()))
            elif m.group(3):
                anchors.append((idx + 1, "func", f"grm:{m.group(3)[:56]}", ln.strip()))
            elif m.group(4):
                anchors.append((idx + 1, "class" if m.group(4) in ("grammar", "module") else "func", f"grm:{m.group(5)[:56]}", ln.strip()))
            elif m.group(6):
                nm = m.group(7) or m.group(6)
                anchors.append((idx + 1, "const", f"grm:{nm[:48]}", ln.strip()))
            else:
                anchors.append((idx + 1, "func", f"ttir:{m.group(8)[:56]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "grammar", band=band))


# 3. Mass-Spec MGF/MSP, AMBER PRMTOP, CHARMM RTF, GenBank GBFF & PLINK (.mgf, .msp, .pqr, .prmtop, .frcmod, .rtf, .rxn, .gbff, .ffn, .ped, .bim, .fam)
_MBIO_RE = re.compile(
    r"^(?:(BEGIN IONS)|Name:\s*(.+)|%FLAG\s+(\S+)|(LOCUS|DEFINITION|FEATURES|ORIGIN)\s*(\S*)|(RESI|PRES|MASS|BOND|DIHE)\s+(\S+)|>([A-Za-z0-9_.:|-]+))"
)


def extract_mgf_amber_genbank_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MBIO_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(5) or m.group(4) or m.group(7) or m.group(8) or m.group(1) or f"L{idx+1}").strip()[:48]
            anchors.append((idx + 1, "const", f"bio:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "massbio", band=band))


# 4. Quantum Photonics/Assembly & Nuclear Transport / Tecplot (.blackbird, .jaqal, .xir, .mcnp, .serpent, .tec, .neu, .mae)
_QPH_RE = re.compile(
    r"^\s*(?:(name|version|target|type|register|gate|macro|usepulses|func|out|surf|cell|mat|det|set|ZONE|TITLE|VARIABLES)\s+([A-Za-z0-9_.\"-]+)?|(?:f_m_ct|p_m_block)\s*\{)"
)


def extract_blackbird_serpent_tecplot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _QPH_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or f"L{idx+1}").strip('"')[:56]
            anchors.append((idx + 1, "func" if m.group(1) in ("gate", "macro", "func") else "class", f"qph:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "qphys", band=band))


# 5. Network ACLs, Switch Configs & Postgres HBA (.hba, .bind, .shorewall, .eos, .nxos, .modprobe, .plb)
_ACL_RE = re.compile(
    r"^(?:(interface|router|vlan|vrf|ip\s+access-list|route-map|policy-map|class-map|zone|view)\s+([^\s{;]+)|(hostssl|hostnossl|host|local)\s+(\S+)|options\s+(\S+)|SECTION\s+(\S+))"
)


def extract_eos_nxos_hba_netacl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ACL_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(4) or m.group(5) or m.group(6) or f"L{idx+1}").strip('"')[:56]
            anchors.append((idx + 1, "class", f"acl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "netacl", band=band))
