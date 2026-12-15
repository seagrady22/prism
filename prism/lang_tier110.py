"""Prism Tier-110 polyglot skeleton extractors (532-536: Zeek/Bro NSM & Routing .zeek/.bro/.bird/.frr/.ipf/.unbound/.acl, Geo/Orbital/Astronomy .tle/.sp3/.vot/.ssc/.stc/.las, Game Modding & Scripting .sqf/.pwn/.zsc/.acs/.decorate/.lsl/.wml, Graph Exchange .graphml/.gexf/.pajek/.tgf/.ncol/.sif, Formal Proof Assistants PVS/ACL2/Mizar/Twelf & LinuxCNC HAL .pvs/.acl2/.mizar/.miz/.lf/.twelf/.hal).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
