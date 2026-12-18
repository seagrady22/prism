"""Prism Tier-138 polyglot skeleton extractors (672-676: Cellular Automata & Artificial Life Golly-RLE/Macrocell/Cells/Rule/L-Systems .rle/.mc/.cells/.lif/.life/.lsys/.rule/.apg, Linux Init & Firewall OpenRC/Upstart/dinit/s6/Shepherd/UFW/IPFW .openrc/.runit/.ufw/.ipfw/.upstart/.dinit/.s6/.shepherd/.confd, Aviation Airspace & Flight Plans OpenAir/Garmin-FPL/LittleNavMap/AIXM/IWXXM .openair/.fpl/.lnmpln/.aixm/.iwxxm/.nmea0183/.arinc, Audio DSP GenExpr/Nyquist/ZynAddSubFX .genexpr/.rnbo/.nyq/.xiz/.alga/.orc2/.sco2, MetaPost & PCB Fabrication Excellon/IPC-356/KiCad-Jobset .mpost/.excellon/.ipc356/.kicad_jobset/.gbr2/.drl2).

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
    "extract_cellular_automata_golly_lsys_skeleton",
    "extract_linux_init_openrc_dinit_fw_skeleton",
    "extract_aviation_openair_fpl_aixm_skeleton",
    "extract_audio_genexpr_nyquist_xiz_skeleton",
    "extract_mpost_excellon_ipc356_cam_skeleton",
]

TIER138_SUFFIXES = (
    ".rle", ".mc", ".cells", ".lif", ".life", ".lsys", ".rule", ".apg",
    ".openrc", ".runit", ".ufw", ".ipfw", ".upstart", ".dinit", ".s6", ".shepherd", ".confd",
    ".openair", ".fpl", ".lnmpln", ".aixm", ".iwxxm", ".nmea0183", ".arinc",
    ".genexpr", ".rnbo", ".nyq", ".xiz", ".alga", ".orc2", ".sco2",
    ".mpost", ".excellon", ".ipc356", ".kicad_jobset", ".gbr2", ".drl2",
)


# 672: Cellular Automata & Artificial Life (.rle/.mc/.cells/.lif/.life/.lsys/.rule/.apg)
_CA_RE = re.compile(
    r"^\s*(?:"
    r"@(RULE|TABLE|TREE|COLORS|ICONS|NAMES|NUTSHELL)\s*([^\n]*)"
    r"|#(N|O|R|P|D|Life)\s+([^\n]+)"
    r"|x\s*=\s*(\d+)\s*,\s*y\s*=\s*(\d+)(?:\s*,\s*rule\s*=\s*([^\s,]+))?"
    r"|\[(M2)\]"
    r"|!(Name|Author)\s*:\s*([^\n]+)"
    r"|(axiom|angle|iterations|rule|define)\s*[:=]?\s*([^\n]+)"
    r")"
)


def extract_cellular_automata_golly_lsys_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st:
            continue
        m = _CA_RE.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).lower()
            nm = _clean_ident(m.group(2) or tag)
            anchors.append((idx, "class", f"rule:{tag}_{nm}"[:56], st))
        elif m.group(3):
            anchors.append((idx, "const", f"ca:{m.group(3)}_{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            rule = _clean_ident(m.group(7) or "B3S23")
            anchors.append((idx, "class", f"rle:{m.group(5)}x{m.group(6)}_{rule}"[:56], st))
        elif m.group(8):
            anchors.append((idx, "class", "mc:M2_header", st))
        elif m.group(9):
            anchors.append((idx, "const", f"cells:{m.group(9).lower()}_{_clean_ident(m.group(10))}"[:56], st))
        elif m.group(11):
            anchors.append((idx, "def" if m.group(11) == "rule" else "const", f"lsys:{m.group(11)}_{_clean_ident(m.group(12))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cellular_ca"), band)


# 673: Linux Init & Firewall (.openrc/.runit/.ufw/.ipfw/.upstart/.dinit/.s6/.shepherd/.confd)
_INIT_RE = re.compile(
    r"^\s*(?:"
    r"([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\)\s*\{"
    r"|\[([^\]]+)\]\s*$"
    r"|(description|author|start on|stop on|respawn|exec|pre-start|post-start|pre-stop|post-stop|script|type|command|depends-on|waits-for|restart|logfile)\b\s*[=:]?\s*([^\n]*)"
    r"|\(\s*(define|service|make-forkexec-constructor|make-kill-destructor)\s+([^\s()]+)"
    r"|(allow|deny|reject|limit|add\s+\d+|pipe\s+\d+|table\s+\S+)\s+([^\n]+)"
    r")"
)


def extract_linux_init_openrc_dinit_fw_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith(";"):
            continue
        m = _INIT_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "def", f"init:{_clean_ident(m.group(1))}"[:56], st))
        elif m.group(2):
            anchors.append((idx, "class", f"sec:{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            kw = _clean_ident(m.group(3))
            if anchors and idx - anchors[-1][0] < 4 and kw not in ("script", "pre-start", "post-stop", "command"):
                continue
            anchors.append((idx, "def" if kw in ("script", "exec", "command") else "const", f"svc:{kw}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "def", f"shep:{_clean_ident(m.group(6))}"[:56], st))
        elif m.group(7):
            if anchors and idx - anchors[-1][0] < 6:
                continue
            anchors.append((idx, "def", f"fw:{_clean_ident(m.group(7))}_L{idx}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "linux_init_fw"), band)


# 674: Aviation Airspace & Flight Plans (.openair/.fpl/.lnmpln/.aixm/.iwxxm/.nmea0183/.arinc)
_AVIA_XML_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(flight-plan|waypoint-table|waypoint|route|route-point|Flightplan|Waypoints|Waypoint|"
    r"AIXMBasicMessage|Airspace|AirportHeliport|Runway|Navaid|DesignatedPoint|METAR|SPECI|TAF|SIGMET)\b([^>]*?)(?:/?>|$)",
    re.IGNORECASE,
)
_AVIA_ATTR_RE = re.compile(r"""\b(?:id|gml:id|ident|name|type)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_AVIA_OA_RE = re.compile(r"^\s*(AC|AN)\s+([^\n]+)")


def extract_aviation_openair_fpl_aixm_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("*") or st.startswith("<!--"):
            continue
        m = _AVIA_XML_RE.match(line)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            am = _AVIA_ATTR_RE.search(attrs)
            ident = _clean_ident(am.group(1), tag) if am else f"L{idx}"
            if tag in ("waypoint", "route-point") and anchors and anchors[-1][2].startswith(f"av:{tag}") and idx - anchors[-1][0] < 12:
                continue
            kind = "class" if tag in ("flight-plan", "flightplan", "route", "airspace", "airportheliport", "runway", "metar", "taf") else "def"
            anchors.append((idx, kind, f"av:{tag}_{ident}"[:56], st))
            continue
        m = _AVIA_OA_RE.match(line)
        if m:
            if m.group(1) == "AC":
                # Peek next 2 lines for `AN <airspace name>`
                aname = m.group(2).strip()
                for look in lines[idx : min(len(lines), idx + 3)]:
                    lm = re.match(r"^\s*AN\s+([^\n]+)", look)
                    if lm:
                        aname = f"{aname}_{lm.group(1).strip()}"
                        break
                anchors.append((idx, "class", f"oa:{_clean_ident(aname)}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "aviation_fp"), band)


# 675: Audio DSP GenExpr/Nyquist/ZynAddSubFX (.genexpr/.rnbo/.nyq/.xiz/.alga/.orc2/.sco2)
_AUDIO_RE = re.compile(
    r"^\s*(?:"
    r"(Param|History|Delay|Buffer|Data|require)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*\{"
    r"|\(\s*(defun|defmacro|setf|setq)\s+([A-Za-z0-9_*+!?/-]+)"
    r"|;(nyquist\s+plug-in|name|control|action)\s+([^\n]+)"
    r"|<(INSTRUMENT|ADSYNTH|SUBSYNTH|PADSYNTH|VOICE|FILTER|EFFECT|LFO|ENVELOPE)\b([^>]*?)(?:/?>|$)"
    r")"
)


def extract_audio_genexpr_nyquist_xiz_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("//") or st.startswith("/*") or st.startswith("<!--"):
            continue
        m = _AUDIO_RE.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "import" if kw == "require" else "const"
            anchors.append((idx, kind, f"gen:{kw}_{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            if m.group(3) in ("if", "for", "while", "switch", "catch"):
                continue
            anchors.append((idx, "def", f"gen:{_clean_ident(m.group(3))}"[:56], st))
        elif m.group(4):
            anchors.append((idx, "def" if m.group(4) in ("defun", "defmacro") else "const", f"nyq:{_clean_ident(m.group(5))}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "const", f"nyq:{_clean_ident(m.group(6))}_{_clean_ident(m.group(7).split()[0])}"[:56], st))
        elif m.group(8):
            tag = m.group(8).lower()
            anchors.append((idx, "class" if tag in ("instrument", "adsynth", "subsynth", "padsynth") else "def", f"xiz:{tag}_L{idx}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "audio_dsp"), band)


# 676: MetaPost & PCB Fabrication (.mpost/.excellon/.ipc356/.kicad_jobset/.gbr2/.drl2)
_CAM_RE = re.compile(
    r"^\s*(?:"
    r"(beginfig|beginglyph)\s*\(\s*([^)]+)\s*\)"
    r"|(def|vardef|primarydef|secondarydef|tertiarydef|input|prologues)\s+([^\s(=:;]+)"
    r"|(M48|M30|G90|G05|FMAT|METRIC|INCH)\b"
    r"|(T\d{1,3})C([0-9.]+)"
    r"|P\s+(JOB|CODE|UNITS|DIM|VER|IMAGE)\s+([^\n]+)"
    r"|(\d{3})([A-Za-z0-9_/-]{1,16})\s+"
    r")"
)


def extract_mpost_excellon_ipc356_cam_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    last_ipc = -100
    for idx, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("%") and st != "%":
            continue
        m = _CAM_RE.match(line)
        if not m:
            continue
        if m.group(1):
            anchors.append((idx, "class", f"mp:{m.group(1)}_{_clean_ident(m.group(2))}"[:56], st))
        elif m.group(3):
            kw = m.group(3)
            kind = "import" if kw == "input" else ("const" if kw == "prologues" else "def")
            anchors.append((idx, kind, f"mp:{_clean_ident(m.group(4))}"[:56], st))
        elif m.group(5):
            anchors.append((idx, "const", f"exl:{m.group(5)}"[:56], st))
        elif m.group(6):
            anchors.append((idx, "def", f"exl:tool_{m.group(6)}_{_clean_ident(m.group(7))}"[:56], st))
        elif m.group(8):
            anchors.append((idx, "const", f"ipc:{m.group(8).lower()}_{_clean_ident(m.group(9))}"[:56], st))
        elif m.group(10):
            if idx - last_ipc >= 25:
                last_ipc = idx
                anchors.append((idx, "def", f"ipc:{m.group(10)}_{_clean_ident(m.group(11))}"[:56], st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "cam_mpost"), band)


