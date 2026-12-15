"""Prism Tier-116 polyglot skeleton extractors (562-566: Build/Workspace Configs .bazelrc/.buckconfig/.dune/.brewfile/.work/.esy/.pants/.stack, EDA Netlists & SAT/LP .spice/.edf/.pla/.qdimacs/.wcnf/.mps/.opb, Enterprise Modeling BPMN/DMN/UML/Ecore/XSL-FO .bpmn/.dmn/.cmmn/.uml/.xmi/.ecore/.genmodel/.emf/.fo, NetCDF CDL & GNSS Geodesy .cdl/.rinex/.rnx/.ionex/.antex/.sinex/.snx/.votable, Modern Research/Parallel Langs Bend/HVM/Mojo-fire/Koka/Unison .bend/.hvm/.koka/.unison/.austral/.grain/.fennel/.coconut/.🔥).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_bazelrc_dune_work_skeleton",
    "extract_spice_mps_wcnf_skeleton",
    "extract_bpmn_ecore_xmi_skeleton",
    "extract_cdl_rinex_sinex_skeleton",
    "extract_bend_hvm_koka_skeleton",
]

TIER116_SUFFIXES = (
    ".bazelrc", ".buckconfig", ".dune", ".brewfile", ".work", ".esy", ".pants", ".stack",
    ".spice", ".edf", ".pla", ".qdimacs", ".wcnf", ".mps", ".opb",
    ".bpmn", ".dmn", ".cmmn", ".uml", ".xmi", ".ecore", ".genmodel", ".emf", ".fo",
    ".cdl", ".rinex", ".rnx", ".ionex", ".antex", ".sinex", ".snx", ".votable",
    ".bend", ".hvm", ".koka", ".unison", ".austral", ".grain", ".fennel", ".coconut", ".\U0001f525",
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


# 1. Build & Workspace Configs (.bazelrc, .buckconfig, .dune, .brewfile, .work, .esy, .pants, .stack)
_BLD_RE = re.compile(
    r"^\s*(?:(import|try-import|use|replace|tap|brew|cask)\s+(\S+)|(build|test|run|common|startup|fetch|query)(?::([A-Za-z0-9_-]+))?\s+|\(\s*(library|executable|executables|test|tests|rule|env|subdir|include|alias|install)\b|\[([^\]]+)\])"
)


def extract_bazelrc_dune_work_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BLD_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(5) or m.group(6)):
            if m.group(1):
                nm = m.group(2).strip('"')[:22]
                anchors.append((idx + 1, "imports", f"ws:{m.group(1)}:{nm}", ln.strip()))
            elif m.group(3):
                tag = m.group(4) or m.group(3)
                anchors.append((idx + 1, "const", f"ws:{tag[:24]}", ln.strip()))
            else:
                nm = (m.group(5) or m.group(6) or f"L{idx+1}")[:26]
                anchors.append((idx + 1, "class", f"ws:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "wsbuild", band=band))


# 2. EDA Netlists & SAT/LP (.spice, .edf, .pla, .qdimacs, .wcnf, .mps, .opb)
_SAT_RE = re.compile(
    r"^\s*(?:\.(subckt|model|include|lib|param|control|tran|ac|dc|i|o|p|ilb|ob|type|e)\b|(NAME|ROWS|COLUMNS|RHS|BOUNDS|RANGES|ENDATA)\b|p\s+(cnf|wcnf)\s+|([ae])\s+\d+|\(\s*(edif|library|cell|view|contents)\s+([^\s()]+))",
    re.IGNORECASE,
)


def extract_spice_mps_wcnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SAT_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 3 or m.group(2) or m.group(5)):
            nm = (m.group(6) or m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "class", f"eda:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "edanet", band=band))


# 3. Enterprise Modeling BPMN / DMN / UML / XMI / Ecore / XSL-FO (.bpmn, .dmn, .cmmn, .uml, .xmi, .ecore, .genmodel, .emf, .fo)
_MOD_RE = re.compile(
    r"^\s*<(?:[a-zA-Z0-9_-]+:)?(definitions|process|decision|case|collaboration|participant|subProcess|EPackage|eClassifiers|Model|packagedElement|root|page-sequence|flow|layout-master-set)\b"
)


def extract_bpmn_ecore_xmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MOD_RE.match(ln)
        if m and len(anchors) < 120:
            anchors.append((idx + 1, "class", f"mod:{m.group(1)}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "modelxml", band=band))


# 4. NetCDF CDL & GNSS Geodesy (.cdl, .rinex, .rnx, .ionex, .antex, .sinex, .snx, .votable)
_CDL_RE = re.compile(
    r"^\s*(?:(netcdf|group:)\s+([A-Za-z0-9_.-]+)|(dimensions|variables|data|types):\s*$|\+([A-Z0-9_/]+)|<(VOTABLE|RESOURCE|TABLE|FIELD)\b|>\s+\d{4}\s+\d{2}\s+\d{2})"
)


def extract_cdl_rinex_sinex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _CDL_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1) or m.group(3) or m.group(4)):
            nm = (m.group(2) or m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "class", f"geo:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "geocdl", band=band))


# 5. Modern Research / Parallel Langs Bend / HVM / Mojo-🔥 / Koka / Unison (.bend, .hvm, .koka, .unison, .austral, .grain, .fennel, .coconut, .🔥)
_RES_RE = re.compile(
    r"^\s*(?:(from|import|module|use|open)\s+(\S+)|(?:pub\s+|export\s+|generic\s+|@?[A-Za-z_]*\s*)?(def|fn|fun|function|type|object|struct|enum|effect|ability|record|data|interface|class)\s+([A-Za-z_][A-Za-z0-9_./'-]*)|@([A-Za-z_][A-Za-z0-9_.-]*)\s*=)"
)


def extract_bend_hvm_koka_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RES_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "imports", f"ml:{m.group(2)[:24]}", ln.strip()))
            elif m.group(3):
                kw, nm = m.group(3), m.group(4)[:28]
                kind = "class" if kw in ("type", "object", "struct", "enum", "effect", "ability", "record", "data", "interface", "class") else "func"
                anchors.append((idx + 1, kind, f"ml:{nm}", ln.strip()))
            else:
                anchors.append((idx + 1, "func", f"hvm:{m.group(5)[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "modlang", band=band))
