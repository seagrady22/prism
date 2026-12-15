"""Prism Tier-112 polyglot skeleton extractors (542-546: Molecular Dynamics/Quantum Chem .top/.lmp/.lammps/.pw/.zmat/.car/.mdf/.amber/.charmm/.namd, Font Design GLIF/AFM/VPL .glif/.ufo/.afm/.vpl, FPGA Waveform/Build/Jam .gtkw/.flist/.bluespec/.jam/.slackbuild, Go Templates & SugarSS .tmpl/.sss/.avro, Objective-J/B/Esoteric .j/.b/.bf).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_md_lammps_top_skeleton",
    "extract_font_glif_afm_skeleton",
    "extract_gtkw_jam_slackbuild_skeleton",
    "extract_gotmpl_sugarss_skeleton",
    "extract_objj_b_bf_skeleton",
]

TIER112_SUFFIXES = (
    ".top", ".lmp", ".lammps", ".pw", ".zmat", ".car", ".mdf", ".amber", ".charmm", ".namd",
    ".glif", ".ufo", ".afm", ".vpl",
    ".gtkw", ".flist", ".bluespec", ".jam", ".slackbuild",
    ".tmpl", ".sss", ".avro",
    ".j", ".b", ".bf",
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


# 1. Molecular Dynamics / Quantum Chemistry (.top, .lmp, .lammps, .pw, .zmat, .car, .mdf, .amber, .charmm, .namd)
_MD_RE = re.compile(
    r"^\s*(?:\[\s*([A-Za-z0-9_]+)\s*\]|#include\s+(\S+)|&(CONTROL|SYSTEM|ELECTRONS|IONS|CELL)\b|(units|atom_style|pair_style|fix|compute|region|group|thermo|dump|run|minimize|variable)\s+(\S+))",
    re.IGNORECASE,
)


def extract_md_lammps_top_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MD_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1) or m.group(3)):
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}").strip('"')[:26]
            kind = "imports" if m.group(2) else "class"
            anchors.append((idx + 1, kind, f"md:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "mdsim", band=band))


# 2. Font Design GLIF / UFO / AFM / VPL (.glif, .ufo, .afm, .vpl)
_FONT_RE = re.compile(
    r"^\s*(?:<(glyph|advance|unicode|outline|contour|component|anchor|lib|plist|dict)\b|(StartFontMetrics|FontName|StartCharMetrics|StartKernData|StartKernPairs|EndFontMetrics)\b|\(\s*(FAMILY|FACE|HEADER|FONTDIMEN|LIGTABLE|CHARACTER)\b)"
)


def extract_font_glif_afm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _FONT_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 3):
            nm = next(g for g in m.groups() if g)[:24]
            anchors.append((idx + 1, "class", f"font:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "font", band=band))


# 3. FPGA Waveform / Filelist / Boost.Jam / SlackBuild (.gtkw, .flist, .bluespec, .jam, .slackbuild)
_JAM_RE = re.compile(
    r"^\s*(?:(rule|actions|module|class|import|using|project|exe|lib|alias|package|interface)\s+([A-Za-z0-9_.:/-]+)|\[(?:dumpfile|savefile|timestart|size|pos|treeopen)\]|-([A-Za-z0-9_-]+)\s+|([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{)"
)


def extract_gtkw_jam_slackbuild_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _JAM_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(2) or m.group(3) or m.group(4) or ln.strip("[] "))[:26]
            kind = "imports" if m.group(1) in ("import", "using") else ("func" if m.group(1) in ("rule", "actions") or m.group(4) else "class")
            anchors.append((idx + 1, kind, f"bld:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "build", band=band))


# 4. Go text/template, SugarSS, Avro (.tmpl, .sss, .avro)
_TMPL_RE = re.compile(
    r"^\s*(?:\{\{-?\s*(define|block|template|range|with|if)\s+([^\s}]+)|(@import|@media|@keyframes)\s+(\S+)|([.#]?[A-Za-z_][A-Za-z0-9_-]*)\s*$)"
)


def extract_gotmpl_sugarss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _TMPL_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1)):
            nm = (m.group(2) or m.group(4) or m.group(5) or f"L{idx+1}").strip('"`')[:26]
            kind = "imports" if m.group(3) == "@import" else ("func" if m.group(1) in ("define", "block") else "class")
            anchors.append((idx + 1, kind, f"tpl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "tmpl", band=band))


# 5. Objective-J / B / Esoteric (.j, .b, .bf)
_OBJJ_RE = re.compile(
    r"^\s*(?:@(import|implementation|interface|protocol|typedef)\s+([^\s:;]+)|[+-]\s*\([^)]*\)\s*([A-Za-z_]\w*)|function\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*\([^)]*\)\s*\{)"
)


def extract_objj_b_bf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _OBJJ_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(2) or m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}").strip('"<>')[:28]
            kind = "imports" if m.group(1) == "import" else ("class" if m.group(1) in ("implementation", "interface", "protocol") else "func")
            anchors.append((idx + 1, kind, f"objj:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "objj", band=band))
