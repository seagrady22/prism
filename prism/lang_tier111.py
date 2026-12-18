"""Prism Tier-111 polyglot skeleton extractors (537-541: GNU Radio/RF Touchstone/NEC .grc/.s1p/.s2p/.s4p/.snp/.nec/.ez/.sub, DAW/Synth/Microtonal .rpp/.ardour/.mmp/.kbm/.pat, GIS MapCSS/OSM/NMEA/IGC .mapcss/.osc/.nmea/.igc/.proj, Retro CPU Asm Z80/6502/68K/FASM .z80/.6502/.68k/.s65/.a65/.ca65/.rgbds/.dasm/.fasm/.qb, Scientific Publishing XML DocBook/TEI/JATS .docbook/.dbk/.tei/.jats/.nxml/.fb2).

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
