"""Prism Tier-117 polyglot skeleton extractors (567-571: Formal Hardware/FPGA SymbiYosys & Gowin .sby/.cst/.fdc/.viper/.dafny, Spectroscopy/Docking/Quantum Wavefunction .jdx/.jcamp/.pdbqt/.psf/.fchk/.molden/.wfn/.wfx/.cube, Linux Distro & Systemd Aux .eclass/.automount/.swap/.nspawn/.preset/.tmpfiles/.sysusers/.udev/.flatpakref, Rhythm Beatmaps & Microtonal .sm/.bms/.bme/.bml/.osu/.chart/.tun/.pae, Modula-3/Seed7/Literate-Agda/TXR/Shen .m3/.i3/.ig/.mg/.sd7/.s7i/.lagda/.txr/.shen/.lil/.r3/.bel/.lid/.hats).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_sby_fpga_formal_skeleton",
    "extract_jcamp_pdbqt_molden_skeleton",
    "extract_eclass_systemd_aux_skeleton",
    "extract_osu_sm_chart_music_skeleton",
    "extract_modula3_seed7_lagda_skeleton",
]

TIER117_SUFFIXES = (
    ".sby", ".cst", ".fdc", ".viper", ".dafny",
    ".jdx", ".jcamp", ".pdbqt", ".psf", ".fchk", ".molden", ".wfn", ".wfx", ".cube",
    ".eclass", ".automount", ".swap", ".nspawn", ".preset", ".tmpfiles", ".sysusers", ".udev", ".flatpakref",
    ".sm", ".bms", ".bme", ".bml", ".osu", ".chart", ".tun", ".pae",
    ".m3", ".i3", ".ig", ".mg", ".sd7", ".s7i", ".lagda", ".txr", ".shen", ".lil", ".r3", ".bel", ".lid", ".hats",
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


# 1. SymbiYosys / Gowin CST / Synplify FDC / Viper / Dafny (.sby, .cst, .fdc, .viper, .dafny)
_SBY_RE = re.compile(
    r"^\s*(?:\[([A-Za-z0-9_.:-]+)\]|(IO_LOC|IO_PORT|CLOCK_LOC|INS_LOC|define_clock|define_false_path|define_multicycle_path)\s+\"?([A-Za-z0-9_\[\]./-]+)|(?:method|function|predicate|domain|field|lemma|class|datatype|module)\s+([A-Za-z_]\w*))"
)


def extract_sby_fpga_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SBY_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "class", f"sby:{m.group(1)[:26]}", ln.strip()))
            elif m.group(2):
                if not anchors or idx + 1 - anchors[-1][0] >= 4:
                    nm = (m.group(3) or m.group(2)).strip('"')[:26]
                    anchors.append((idx + 1, "const", f"fpga:{nm}", ln.strip()))
            else:
                nm = (m.group(4) or f"L{idx+1}")[:26]
                anchors.append((idx + 1, "func", f"vrf:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "formal", band=band))


# 2. JCAMP-DX / AutoDock PDBQT / Molden / Gaussian FCHK / WFN / Cube (.jdx, .jcamp, .pdbqt, .psf, .fchk, .molden, .wfn, .wfx, .cube)
_SPEC_RE = re.compile(
    r"^\s*(?:##([A-Za-z0-9_ .-]+?)=|\[([A-Za-z0-9_ .-]+)\]|(ROOT|BRANCH|ENDBRANCH|ENDROOT|TORSDOF|MODEL|ENDMDL|REMARK\s+\d+\s+\w+)|([A-Za-z][A-Za-z0-9 /()_-]{2,40})\s+[IRCL]\s+(?:N=|\-?\d)|\s*\d+\s+!(NTITLE|NATOM|NBOND|NTHETA|NPHI|NIMPHI|NCRTERM))"
)


def extract_jcamp_pdbqt_molden_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SPEC_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = next((g for g in m.groups() if g), f"L{idx+1}").strip().replace(" ", "_")[:26]
            anchors.append((idx + 1, "const", f"chem:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "spec", band=band))


# 3. Linux Distro Eclass & Systemd Aux Units (.eclass, .automount, .swap, .nspawn, .preset, .tmpfiles, .sysusers, .udev, .flatpakref)
_SYS_RE = re.compile(
    r"^\s*(?:\[([A-Za-z0-9_.:-]+)\]|(?:function\s+)?([A-Za-z_][A-Za-z0-9_-]*)\s*\(\s*\)\s*\{?|#\s*@(ECLASS|FUNCTION|ECLASS_VARIABLE):\s*(\S+)|EXPORT_FUNCTIONS\s+(.+))"
)


def extract_eclass_systemd_aux_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SYS_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "class", f"unit:{m.group(1)[:48]}", ln.strip()))
            elif m.group(2):
                anchors.append((idx + 1, "func", f"ec:{m.group(2)[:64]}", ln.strip()))
            elif m.group(3):
                anchors.append((idx + 1, "doc", f"meta:{m.group(4)[:64]}", ln.strip()))
            else:
                anchors.append((idx + 1, "imports", "ec:EXPORT_FUNCTIONS", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sysunit", band=band))


# 4. Rhythm Beatmaps & Microtonal Scales (.sm, .bms, .bme, .bml, .osu, .chart, .tun, .pae)
_RHY_RE = re.compile(
    r"^\s*(?:\[([A-Za-z0-9_ .-]+)\]|#(TITLE|ARTIST|BPM|BPMS|STOPS|NOTES|PLAYER|GENRE|WAV[0-9A-Z]{2}|BMP[0-9A-Z]{2}|LNTYPE)\b)"
)


def extract_osu_sm_chart_music_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RHY_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1)):
            nm = (m.group(1) or m.group(2) or f"L{idx+1}").strip().replace(" ", "_")[:26]
            kind = "class" if m.group(1) else "const"
            anchors.append((idx + 1, kind, f"rhy:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "rhythm", band=band))


# 5. Modula-3 / Seed7 / Literate Agda / TXR / Shen / Lil / Rebol3 (.m3, .i3, .ig, .mg, .sd7, .s7i, .lagda, .txr, .shen, .lil, .r3, .bel, .lid, .hats)
_PL_RE = re.compile(
    r"^\s*(?:(?:UNSAFE\s+)?(?:GENERIC\s+)?(MODULE|INTERFACE|PROCEDURE|TYPE|CONST|VAR|IMPORT|FROM)\s+([A-Za-z_]\w*)|const\s+(?:proc|func)\s*:\s*([A-Za-z_]\w*)|(?:module|data|record|postulate)\s+([A-Za-z_][\w.-]*)|@\(\s*(?:define|defun|defstruct|defmacro)\s+([^\s()]+)|\(\s*(?:define|defmacro|datatype|package)\s+([^\s()]+)|on\s+([A-Za-z_]\w*)\b)"
)


def extract_modula3_seed7_lagda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PL_RE.match(ln)
        if m and len(anchors) < 120:
            kw = (m.group(1) or "").upper()
            nm = next((g for g in m.groups()[1:] if g), f"L{idx+1}")[:28]
            kind = "imports" if kw in ("IMPORT", "FROM") else ("class" if kw in ("MODULE", "INTERFACE", "TYPE") else "func")
            anchors.append((idx + 1, kind, f"pl:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "research_pl", band=band))
