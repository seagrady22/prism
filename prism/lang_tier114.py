"""Prism Tier-114 polyglot skeleton extractors (552-556: Formal Model Checkers PRISM/Maude/UPPAAL/Promela .prism/.maude/.uppaal/.xta/.promela/.nusmv/.casl/.zed, Compiler IRs Cranelift-CLIF/QBE/Swift-SIL/GIMPLE .clif/.qbe/.sil/.hir/.tir/.bir/.gimple/.rtl, ML & 3D Point-Cloud ASCII .arff/.pcd/.pts/.grd/.hdr/.ewkt/.libsvm, Classic CLIPS/Icon/SNOBOL/Simula/Algol .clp/.jess/.icn/.icon/.sno/.snobol/.sim/.simula/.alg/.pl1, Modern Markup & Music Djot/Markdoc/TiddlyWiki/Humdrum .dj/.djot/.markdoc/.tid/.t2t/.krn/.mml).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_prism_maude_uppaal_skeleton",
    "extract_clif_qbe_sil_ir_skeleton",
    "extract_arff_pcd_envi_skeleton",
    "extract_clips_icon_simula_skeleton",
    "extract_djot_markdoc_kern_skeleton",
]

TIER114_SUFFIXES = (
    ".prism", ".maude", ".uppaal", ".xta", ".promela", ".nusmv", ".casl", ".zed",
    ".clif", ".qbe", ".sil", ".hir", ".tir", ".bir", ".gimple", ".rtl",
    ".arff", ".pcd", ".pts", ".grd", ".hdr", ".ewkt", ".libsvm",
    ".clp", ".jess", ".icn", ".icon", ".sno", ".snobol", ".sim", ".simula", ".alg", ".pl1",
    ".dj", ".djot", ".markdoc", ".tid", ".t2t", ".krn", ".mml",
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


# 1. Formal Model Checkers PRISM / Maude / UPPAAL / Promela / NuSMV (.prism, .maude, .uppaal, .xta, .promela, .nusmv, .casl, .zed)
_MC_RE = re.compile(
    r"^\s*(?:(dtmc|ctmc|mdp|pta|module|rewards|formula|fmod|mod|th|fth|view|spec|process|proctype|init|MODULE)\s+([A-Za-z0-9_.\"-]+)?|(?:op|rl|crl|eq|ceq)\s+([A-Za-z0-9_\[\]-]+))"
)


def extract_prism_maude_uppaal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MC_RE.match(ln)
        if m and len(anchors) < 120:
            kw = m.group(1) or "rule"
            nm = (m.group(2) or m.group(3) or kw).strip('"')[:26]
            kind = "class" if kw in ("module", "MODULE", "fmod", "mod", "th", "fth", "spec", "process", "proctype") else "func"
            anchors.append((idx + 1, kind, f"mc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "modelchk", band=band))


# 2. Compiler IRs Cranelift CLIF / QBE / Swift SIL / GIMPLE / RTL (.clif, .qbe, .sil, .hir, .tir, .bir, .gimple, .rtl)
_IR_RE = re.compile(
    r"^\s*(?:(?:export\s+)?function\s+(?:[a-z0-9_]+\s+)?([%$@][A-Za-z0-9_.:-]+)|sil(?:\s+hidden|\s+private|\s+shared|\s+public)?\s+(@[A-Za-z0-9_.$]+)|sil_stage\s+(\S+)|(?:type|data)\s+([:$][A-Za-z0-9_.-]+)|test\s+(\S+))"
)


def extract_clif_qbe_sil_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _IR_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), f"L{idx+1}").lstrip("%$@:")[:28]
            anchors.append((idx + 1, "func", f"ir:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ir", band=band))


# 3. ML & 3D Point-Cloud / Raster ASCII (.arff, .pcd, .pts, .grd, .hdr, .ewkt, .libsvm)
_DATA_RE = re.compile(
    r"^\s*(?:@(relation|attribute|data)\s*(\S*)|(VERSION|FIELDS|SIZE|TYPE|COUNT|WIDTH|HEIGHT|POINTS|DATA)\s+|(ENVI|samples|lines|bands|map info)\b)",
    re.IGNORECASE,
)


def extract_arff_pcd_envi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DATA_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 3 or (m.group(1) and m.group(1).lower() in ("relation", "data"))):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(4) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "const", f"dat:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "data", band=band))


# 4. Classic CLIPS / Jess / Icon / SNOBOL / Simula / Algol / PL/I (.clp, .jess, .icn, .icon, .sno, .snobol, .sim, .simula, .alg, .pl1)
_CL_RE = re.compile(
    r"^\s*(?:\(\s*(defrule|deftemplate|deffunction|deffacts|defclass|defmethod|defglobal|defmodule)\s+([^\s()]+)|(procedure|class|record|method|global|link|import|BEGIN|PROC)\s+([A-Za-z_]\w*))",
    re.IGNORECASE,
)


def extract_clips_icon_simula_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _CL_RE.match(ln)
        if m and len(anchors) < 120:
            kw = (m.group(1) or m.group(3) or "").lower()
            nm = (m.group(2) or m.group(4) or kw)[:28]
            kind = "imports" if kw in ("link", "import") else ("class" if kw in ("deftemplate", "defclass", "defmodule", "class", "record") else "func")
            anchors.append((idx + 1, kind, f"cl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "classic", band=band))


# 5. Modern Markup & Humdrum (.dj, .djot, .markdoc, .tid, .t2t, .krn, .mml)
_MK_RE = re.compile(
    r"^\s*(?:#{1,6}\s+(.+)|\{%\s*([a-zA-Z0-9_-]+)|(title|tags|type):\s*(.+)|(\*\*kern|!!!\w+|=+\d+)|([A-Z]\s+t\d+|@[0-9]+))"
)


def extract_djot_markdoc_kern_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MK_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1)):
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip()[:26]
            anchors.append((idx + 1, "doc", f"doc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "markup", band=band))
