"""Prism Tier-110 polyglot skeleton extractors (532-536: Zeek/Bro NSM & Routing .zeek/.bro/.bird/.frr/.ipf/.unbound/.acl, Geo/Orbital/Astronomy .tle/.sp3/.vot/.ssc/.stc/.las, Game Modding & Scripting .sqf/.pwn/.zsc/.acs/.decorate/.lsl/.wml, Graph Exchange .graphml/.gexf/.pajek/.tgf/.ncol/.sif, Formal Proof Assistants PVS/ACL2/Mizar/Twelf & LinuxCNC HAL .pvs/.acl2/.mizar/.miz/.lf/.twelf/.hal).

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
    "extract_zeek_bird_routing_skeleton",
    "extract_orbital_astro_las_skeleton",
    "extract_game_zscript_sqf_wml_skeleton",
    "extract_graphml_gexf_pajek_skeleton",
    "extract_pvs_mizar_twelf_hal_skeleton",
]

TIER110_SUFFIXES = (
    ".zeek", ".bro", ".bird", ".frr", ".ipf", ".unbound", ".acl",
    ".tle", ".sp3", ".vot", ".ssc", ".stc", ".las",
    ".sqf", ".pwn", ".zsc", ".acs", ".decorate", ".lsl", ".wml",
    ".graphml", ".gexf", ".pajek", ".tgf", ".ncol", ".sif",
    ".pvs", ".acl2", ".mizar", ".miz", ".lf", ".twelf", ".hal",
)


# 1. Zeek/Bro NSM & Routing Configs (.zeek, .bro, .bird, .frr, .ipf, .unbound, .acl)
_ZEEK_RE = re.compile(
    r"^\s*(?:(@load(?:-\w+)?)\s+(\S+)|(?:global|local|const|redef)?\s*(module|event|hook|function|type|protocol|filter|template|router|route-map|ip\s+prefix-list|server|forward-zone|stub-zone)\s+([A-Za-z0-9_.:-]+)?)"
)


def extract_zeek_bird_routing_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ZEEK_RE.match(ln)
        if m and len(anchors) < 120:
            kw = (m.group(1) or m.group(3) or "rule").lower()
            nm = (m.group(2) or m.group(4) or kw)[:28]
            kind = "imports" if kw.startswith("@load") else ("class" if kw in ("module", "type", "protocol", "template", "server") else "func")
            anchors.append((idx + 1, kind, f"net:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "netcfg", band=band))


# 2. Geo/Orbital/Astronomy Catalogs (.tle, .sp3, .vot, .ssc, .stc, .las)
_ASTRO_RE = re.compile(
    r"^\s*(?:~([A-Za-z][A-Za-z0-9_ ]*)|<(VOTABLE|RESOURCE|TABLE|FIELD|DATA)\b|\"([^\"]+)\"\s+\"[^\"]*\"|([A-Za-z][A-Za-z0-9_.-]*)\s+\"([^\"]+)\"|\*\s+\d{4}\s+\d{1,2}\s+\d{1,2}|0\s+([A-Za-z0-9_.-]+))"
)


def extract_orbital_astro_las_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ASTRO_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 3):
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip()[:24]
            anchors.append((idx + 1, "class", f"astro:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "astro", band=band))


# 3. Game Modding & Scripting DSLs (.sqf, .pwn, .zsc, .acs, .decorate, .lsl, .wml)
_GAME_RE = re.compile(
    r"^\s*(?:(?:class|struct|actor|state|stock|public|forward|script|function)\s+([A-Za-z_][A-Za-z0-9_.:-]*)|default\s*\{|\[([a-z_][a-z0-9_]*)\]|([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{|#define\s+([A-Za-z_]\w*))"
)


def extract_game_zscript_sqf_wml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GAME_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), "default")[:28]
            s = ln.lstrip()
            kind = "class" if s.startswith(("class", "struct", "actor", "state", "default", "[")) else ("const" if s.startswith("#define") else "func")
            anchors.append((idx + 1, kind, f"game:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "gamedsl", band=band))


# 4. Graph Exchange Formats (.graphml, .gexf, .pajek, .tgf, .ncol, .sif)
_GRAPH_RE = re.compile(r"^\s*(?:<(graphml|gexf|graph|key|attributes|nodes|edges|meta)\b|\*(Vertices|Arcs|Edges|Network)\b|#\s*$)", re.IGNORECASE)


def extract_graphml_gexf_pajek_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GRAPH_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(1) or m.group(2) or "edges")[:24]
            anchors.append((idx + 1, "class", f"graph:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "graph", band=band))


# 5. Formal Proof Assistants PVS/ACL2/Mizar/Twelf & LinuxCNC HAL (.pvs, .acl2, .mizar, .miz, .lf, .twelf, .hal)
_PROOF_RE = re.compile(
    r"^\s*(?:([A-Za-z_][A-Za-z0-9_'-]*)\s*:\s*(?:THEORY|LEMMA|THEOREM|AXIOM|DEF|TYPE|type|prop)\b|(theorem|definition|scheme|registration|environ|begin|loadrt|addf|net|setp)\s+([A-Za-z0-9_.:-]+)?|\(\s*(defun|defthm|defaxiom|defmacro|in-package|include-book)\s+([A-Za-z0-9_.:-]+))",
    re.IGNORECASE,
)


def extract_pvs_mizar_twelf_hal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PROOF_RE.match(ln)
        if m and len(anchors) < 120:
            kw = (m.group(2) or m.group(4) or "").lower()
            nm = (m.group(1) or m.group(3) or m.group(5) or kw or f"L{idx+1}")[:28]
            kind = "class" if kw in ("environ", "in-package") or ": THEORY" in ln.upper() else ("const" if kw in ("loadrt", "net", "setp") else "func")
            anchors.append((idx + 1, kind, f"proof:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "proof", band=band))
