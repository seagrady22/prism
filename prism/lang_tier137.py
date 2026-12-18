"""Prism Tier-137 polyglot skeleton extractors (667-671: Amateur Radio, Seismology & Water Networks ADIF/Cabrillo/QuakeML/StationXML/EPANET .adif/.adi/.cabrillo/.cbr/.quakeml/.stationxml/.fdsn/.epanet, Retro 68k/8080 Assembly & Chiptune MML .s68/.x68/.m68/.a80/.i80/.asm68k/.vasm/.ppmck/.tic, Process Algebra, Model Checking & SyGuS mCRL2/LNT/SVL/FullMaude/HOL/Z3/SyGuS .mcrl2/.lnt/.svl/.fm/.hol/.z3/.sygus, Interactive Fiction & Narrative ZIL/TADS3/Twine2/ChoiceScript/QSP .zil/.t3/.tw2/.cscript/.chscript/.quest/.qsp/.inform/.mud, Network Router OS & P4Info/RPKI Cisco-IOS/Quagga/MikroTik/P4Info/ROA .ios/.quagga/.mikrotik/.p4info/.rpki/.roa).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    apply_band as _apply_band,
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_radio_seismo_epanet_skeleton",
    "extract_retro_68k_8080_chiptune_skeleton",
    "extract_process_calc_mcrl2_sygus_skeleton",
    "extract_if_zil_tads3_narrative_skeleton",
    "extract_net_ios_mikrotik_p4info_skeleton",
]

TIER137_SUFFIXES = (
    ".adif", ".adi", ".cabrillo", ".cbr", ".quakeml", ".stationxml", ".fdsn", ".epanet",
    ".s68", ".x68", ".m68", ".a80", ".i80", ".asm68k", ".vasm", ".ppmck", ".tic",
    ".mcrl2", ".lnt", ".svl", ".fm", ".hol", ".z3", ".sygus",
    ".zil", ".t3", ".tw2", ".cscript", ".chscript", ".quest", ".qsp", ".inform", ".mud",
    ".ios", ".quagga", ".mikrotik", ".p4info", ".rpki", ".roa",
)


# 667: Amateur Radio, Seismology & Water Networks (.adif/.adi/.cabrillo/.cbr/.quakeml/.stationxml/.fdsn/.epanet)
_RSE_XML_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(FDSNStationXML|Network|Station|Channel|Response|Stage|quakeml|eventParameters|event|origin|magnitude|focalMechanism|pick)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_RSE_ATTR_RE = re.compile(r"""\b(?:code|publicID|locationCode|id|name)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_RSE_TEXT_RE = re.compile(
    r"^\s*(?:"
    r"\[([A-Z][A-Z0-9_ -]{1,40})\]\s*$"
    r"|(START-OF-LOG|CONTEST|CALLSIGN|CATEGORY-[A-Z-]+|OPERATORS|END-OF-LOG)\s*:\s*(.*)"
    r"|(QSO)\s*:\s*(\S+\s+\S+\s+\S+)"
    r"|<ADIF_VER:\d+>([^<\s]+)|<EOH>|<CALL:\d+>([^<\s]+)"
    r")",
    re.IGNORECASE,
)


def extract_radio_seismo_epanet_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    last_qso = -100
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(";") or st.startswith("<!--"):
            continue
        m = _RSE_XML_RE.match(line)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            am = _RSE_ATTR_RE.search(attrs)
            ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
            kind = "class" if tag in ("fdsnstationxml", "network", "station", "quakeml", "eventparameters", "event") else "def"
            anchors.append((idx, kind, f"rse:{tag}_{ident}"[:56], st))
            continue
        m = _RSE_TEXT_RE.match(line)
        if m:
            if m.group(1):
                anchors.append((idx, "class", f"epanet:{_clean_ident(m.group(1))}"[:56], st))
            elif m.group(2):
                anchors.append((idx, "const", f"cbr:{_clean_ident(m.group(2).lower())}"[:56], st))
            elif m.group(4):
                if idx - last_qso >= 25:
                    last_qso = idx
                    anchors.append((idx, "def", f"cbr:qso_L{idx}"[:56], st))
            elif m.group(6):
                anchors.append((idx, "const", f"adif:ver_{_clean_ident(m.group(6))}"[:56], st))
            elif "<eoh>" in st.lower():
                anchors.append((idx, "class", "adif:header_end", st))
            elif m.group(7):
                if idx - last_qso >= 15:
                    last_qso = idx
                    anchors.append((idx, "def", f"adif:call_{_clean_ident(m.group(7))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "radio_seismo"), band)


# 668: Retro 68k/8080 Assembly & Chiptune MML (.s68/.x68/.m68/.a80/.i80/.asm68k/.vasm/.ppmck/.tic)
_RETRO_RE = re.compile(
    r"^(?:"
    r"\s*(SECTION|ORG|INCLUDE|INCBIN|XDEF|PUBLIC|GLOBAL)\s+([^\s;,]+)"
    r"|\s*([A-Za-z_.$][A-Za-z0-9_.$]*)\s+(MACRO|EQU|SET)\b"
    r"|\s*(MACRO)\s+([A-Za-z_.$][A-Za-z0-9_.$]*)"
    r"|([A-Za-z_][A-Za-z0-9_.$]*):(?:\s|$)"
    r"|\s*#(TITLE|COMPOSER|PROGRAMER|EX-DISKFM|EX-VRC6|EX-NAMCO106|BANK-CHANGE)\s+(.*)"
    r"|\s*(@[A-Za-z0-9_]+)\s*="
    r"|\s*(?:local\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)\s*\("
    r")",
    re.IGNORECASE,
)


def extract_retro_68k_8080_chiptune_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith(";") or st.startswith("*") or st.startswith("--"):
            continue
        m = _RETRO_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "import" if kw in ("include", "incbin") else "class"
            anchors.append((idx, kind, f"asm:{kw}_{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            kw = m.group(4).lower()
            anchors.append((idx, "def" if kw == "macro" else "const", f"{kw}:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "def", f"macro:{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            lbl = m.group(7)
            if lbl.startswith(".") and anchors and idx - anchors[-1][0] < 6:
                continue
            anchors.append((idx, "def", f"lbl:{_clean_ident(lbl)}"[:56], st))
        elif m.group(8):
            anchors.append((idx, "const", f"mml:{_clean_ident(m.group(8).lower())}"[:56], st))
        elif m.group(10):
            anchors.append((idx, "const", f"mml:{_clean_ident(m.group(10))}"[:56], st))
        elif m.group(11):
            anchors.append((idx, "def", f"tic:{_clean_ident(m.group(11))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "retro_68k"), band)


# 669: Process Algebra, Model Checking & SyGuS (.mcrl2/.lnt/.svl/.fm/.hol/.z3/.sygus)
_PCALC_RE = re.compile(
    r"^\s*(?:"
    r"(sort|act|map|var|eqn|proc|init|glob)\b"
    r"|(module|type|channel|function|process|fmod|mod|omod|view|theory)\s+([A-Za-z_][A-Za-z0-9_'-]*)"
    r"|\(\s*(set-logic|declare-sort|define-sort|declare-fun|define-fun|synth-fun|synth-inv|declare-var|declare-const|constraint|assert|check-sat|check-synth)\s*([^\s()]*)"
    r"|(Theorem|Lemma|Definition|Inductive|val|let)\s+([A-Za-z_][A-Za-z0-9_']*)"
    r'|"([^"]{1,56}\.bcg)"\s*='
    r")"
)


def extract_process_calc_mcrl2_sygus_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("%") or st.startswith("--") or st.startswith(";") or st.startswith("(*"):
            continue
        m = _PCALC_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1)
            anchors.append((idx, "class" if kw in ("sort", "proc", "init") else "def", f"mcrl2:{kw}_L{idx}"[:56], st))
        elif m.group(2):
            kw = m.group(2)
            kind = "class" if kw in ("module", "type", "fmod", "mod", "omod", "theory") else "def"
            anchors.append((idx, kind, f"{kw}:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            kw = m.group(4)
            nm = _clean_ident(m.group(5) or f"L{idx}")
            if kw in ("constraint", "assert") and anchors and anchors[-1][2].startswith(f"smt:{kw}") and idx - anchors[-1][0] < 12:
                continue
            kind = "def" if kw in ("define-fun", "synth-fun", "synth-inv", "declare-fun") else "const"
            anchors.append((idx, kind, f"smt:{kw}_{nm}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "def", f"hol:{_clean_ident(m.group(7))}"[:56], st))
        elif m.group(8):
            anchors.append((idx, "def", f"svl:{_clean_ident(m.group(8))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "process_calc"), band)


# 670: Interactive Fiction & Narrative (.zil/.t3/.tw2/.cscript/.chscript/.quest/.qsp/.inform/.mud)
_IF_RE = re.compile(
    r"^\s*(?:"
    r"<\s*(ROUTINE|OBJECT|ROOM|GLOBAL|CONSTANT|SYNTAX|VERB|DEFMAC|INSERT-FILE)\s+([A-Za-z0-9_?!-]+)"
    r"|::\s*([^\[\{\n]+)"
    r"|\*(title|author|scene_list|create|temp|label|gosub_scene|finish|ending)\b\s*([^\n]*)"
    r"|#\s*([A-Za-z0-9_ .-]{1,56})\s*$"
    r"|(class|object|Room|Door|Thing|Actor|VerbRule|DefineTAction|DefineIAction)\s*\(?([A-Za-z_][A-Za-z0-9_]*)"
    r"|(Volume|Book|Part|Chapter|Section)\s+\d*\s*[-—:]?\s*([^\n]+)"
    r")",
    re.IGNORECASE,
)


def extract_if_zil_tads3_narrative_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("*comment"):
            continue
        m = _IF_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "import" if kw == "insert-file" else ("class" if kw in ("room", "object") else "def")
            anchors.append((idx, kind, f"zil:{kw}_{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "class", f"twine:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            kw = m.group(4).lower()
            nm = _clean_ident(m.group(5) or kw)
            anchors.append((idx, "def" if kw == "label" else "const", f"cs:{kw}_{nm}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "class", f"qsp:{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            kw = m.group(7)
            kind = "class" if kw.lower() in ("class", "object", "room", "door", "thing", "actor") else "def"
            anchors.append((idx, kind, f"t3:{_clean_ident(m.group(8))}"[:56], st))
        elif m.group(9):
            anchors.append((idx, "class", f"i7:{m.group(9).lower()}_{_clean_ident(m.group(10))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "if_narrative"), band)


# 671: Network Router OS & P4Info/RPKI (.ios/.quagga/.mikrotik/.p4info/.rpki/.roa)
_NETOS_RE = re.compile(
    r"^(?:"
    r"(hostname|interface|router|ip\s+vrf|vrf\s+definition|route-map|ip\s+prefix-list|ip\s+access-list|ipv6\s+access-list|policy-map|class-map|crypto\s+map|line\s+vty|vlan)\s+([^\n!]+)"
    r"|/([a-z][a-z0-9/-]*(?:\s+[a-z][a-z0-9-]*)*)\s*$"
    r"|\s*(pkg_info|tables|actions|action_profiles|counters|direct_counters|meters|direct_meters|controller_packet_metadata|value_sets|registers|digests|type_info)\s*\{"
    r"|\s*(route|route6|roa|aspa|prefix)\s+([^\s{;]+)"
    r")",
    re.IGNORECASE,
)


def extract_net_ios_mikrotik_p4info_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("!") or st.startswith("#") or st.startswith("//"):
            continue
        m = _NETOS_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = re.sub(r"\s+", "_", m.group(1).lower())
            nm = _clean_ident(m.group(2).split()[0], kw)
            anchors.append((idx, "class" if kw in ("interface", "router", "route-map", "policy-map", "class-map") else "const", f"ios:{kw}_{nm}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "class", f"mt:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            sec = m.group(4)
            # Look ahead 5 lines for `name: "..."` in P4Info protobuf text
            p4name = ""
            for look in lines[idx : min(len(lines), idx + 6)]:
                if look.strip().startswith("}"):
                    break
                nm = re.search(r'name\s*:\s*"([^"]+)"', look)
                if nm:
                    p4name = _clean_ident(nm.group(1), "")
                    break
            lbl = f"p4:{sec}.{p4name}" if p4name else f"p4:{sec}_L{idx}"
            anchors.append((idx, "class", lbl[:56], st))
        elif m.group(5):
            if anchors and anchors[-1][2].startswith(f"rpki:{m.group(5).lower()}") and idx - anchors[-1][0] < 15:
                continue
            anchors.append((idx, "const", f"rpki:{m.group(5).lower()}_{_clean_ident(m.group(6))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "net_router_os"), band)


