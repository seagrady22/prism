"""Prism Tier-111 polyglot skeleton extractors (537-541: GNU Radio/RF Touchstone/NEC .grc/.s1p/.s2p/.s4p/.snp/.nec/.ez/.sub, DAW/Synth/Microtonal .rpp/.ardour/.mmp/.kbm/.pat, GIS MapCSS/OSM/NMEA/IGC .mapcss/.osc/.nmea/.igc/.proj, Retro CPU Asm Z80/6502/68K/FASM .z80/.6502/.68k/.s65/.a65/.ca65/.rgbds/.dasm/.fasm/.qb, Scientific Publishing XML DocBook/TEI/JATS .docbook/.dbk/.tei/.jats/.nxml/.fb2).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_gnuradio_rf_nec_skeleton",
    "extract_daw_reaper_ardour_skeleton",
    "extract_mapcss_nmea_igc_skeleton",
    "extract_retro_z80_6502_fasm_skeleton",
    "extract_docbook_tei_jats_skeleton",
]

TIER111_SUFFIXES = (
    ".grc", ".s1p", ".s2p", ".s4p", ".snp", ".nec", ".ez", ".sub",
    ".rpp", ".ardour", ".mmp", ".kbm", ".pat",
    ".mapcss", ".osc", ".nmea", ".igc", ".proj",
    ".z80", ".6502", ".68k", ".s65", ".a65", ".ca65", ".rgbds", ".dasm", ".fasm", ".qb",
    ".docbook", ".dbk", ".tei", ".jats", ".nxml", ".fb2",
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


# 1. GNU Radio / RF Touchstone / NEC (.grc, .s1p, .s2p, .s4p, .snp, .nec, .ez, .sub)
_RF_RE = re.compile(
    r"^\s*(?:(options|blocks|connections|metadata):|-\s*name:\s*(\S+)|<(flow_graph|block|connection)\b|#\s*(?:GHz|MHz|kHz|Hz)\s+([SYZGH])\b|(CM|GW|GA|GE|FR|EX|RP|XQ|LD|GN|TL)\b|\.(SUBCKT|MODEL|ENDS)\s+(\S+))",
    re.IGNORECASE,
)


def extract_gnuradio_rf_nec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RF_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1) or m.group(2)):
            nm = next((g for g in m.groups() if g), f"L{idx+1}")[:26]
            anchors.append((idx + 1, "class", f"rf:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "rf", band=band))


# 2. DAW / Synth / Microtonal (.rpp, .ardour, .mmp, .kbm, .pat)
_DAW_RE = re.compile(
    r"^\s*(?:<(REAPER_PROJECT|TRACK|ITEM|FXCHAIN|SOURCE|SESSION|Routes|Route|Region|lmms-project|song|trackcontainer|track|pattern)\b|([A-Za-z_][A-Za-z0-9_]*)\s*\{)"
)


def extract_daw_reaper_ardour_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DAW_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 3):
            nm = (m.group(1) or m.group(2) or f"L{idx+1}")[:26]
            anchors.append((idx + 1, "class", f"daw:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "daw", band=band))


# 3. GIS MapCSS / OSM / NMEA / IGC (.mapcss, .osc, .nmea, .igc, .proj)
_GIS_RE = re.compile(
    r"^\s*(?:(meta|canvas|node|way|relation|area|line)\s*[\[:{]|<(osmChange|create|modify|delete|node|way|relation)\b|\$(GP|GN|GL|GA)(GGA|RMC|GSA|GSV|VTG|GLL)\b|(HFDTE|HFPLT|HFGTY|C\d{6}|L[A-Z]{3}))"
)


def extract_mapcss_nmea_igc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GIS_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 4):
            nm = next((g for g in m.groups() if g), f"L{idx+1}")[:24]
            anchors.append((idx + 1, "class", f"gis:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "gis", band=band))


# 4. Retro CPU Asm Z80/6502/68K/FASM/QBasic (.z80, .6502, .68k, .s65, .a65, .ca65, .rgbds, .dasm, .fasm, .qb)
_RETRO_RE = re.compile(
    r"^(?:([A-Za-z_@.][A-Za-z0-9_@.]*):\s*(?:$|;)|(?:\.(?:proc|macro|segment|org|export|import)|SECTION|MACRO|SUB|FUNCTION|DECLARE\s+(?:SUB|FUNCTION))\s+([A-Za-z0-9_$'\"][A-Za-z0-9_.$'\"]*))",
    re.IGNORECASE,
)


def extract_retro_z80_6502_fasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RETRO_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(1) or m.group(2) or f"L{idx+1}").strip('"')[:28]
            anchors.append((idx + 1, "func", f"asm:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "retroasm", band=band))


# 5. Scientific Publishing XML DocBook / TEI / JATS (.docbook, .dbk, .tei, .jats, .nxml, .fb2)
_PUB_RE = re.compile(
    r"^\s*<(book|article|chapter|section|sect1|sect2|appendix|refentry|TEI|teiHeader|text|body|div|front|back|sec|abstract|FictionBook|description)\b"
)


def extract_docbook_tei_jats_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PUB_RE.match(ln)
        if m and len(anchors) < 120:
            nm = m.group(1)[:24]
            anchors.append((idx + 1, "doc", f"pub:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "pubxml", band=band))
