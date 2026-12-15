"""Prism MILESTONE Tier-250 zero-dependency skeleton extractors (#1232-#1236 -> 1,236 Universal Languages, Prism v29.7 · 24,300 OSS REPOS):
1. Quadratic Programming QPS, COIN-OR OSoL/OSrL & Gretl Econometrics (.qps/.osol/.osrl/.gdt, #1232)
2. Proteomics MS2 Tandem Spectra & Quantum QTAIM/VASP Density (.ms2/.aim/.sum/.chg/.cclib, #1233)
3. Baduk/Go GIB/NGF, Sudoku SDK/SDM, Sokoban LURD & CrossFire (.gib/.ngf/.sdk/.sdm/.lurd/.cfp, #1234)
4. ASN.1 XER/OER, DWARF/Stabs Debug Dumps & DIN 66025 CNC (.xer/.oer/.stabs/.dwarf/.din, #1235)
5. Stage/Lighting Cue Sheets, KNX ETS ESF & FamilyX Genealogy (.show/.esf/.familyx/.ahnen, #1236)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "QPS_OSOL_GRETL_OPT_SUFFIXES",
    "MS2_QTAIM_VASP_CHG_SUFFIXES",
    "GIB_SUDOKU_PUZZLE_SUFFIXES",
    "XER_DWARF_DIN_CNC_SUFFIXES",
    "SHOW_KNX_ESF_GEN_SUFFIXES",
    "extract_qps_osol_gretl_opt_skeleton",
    "extract_ms2_qtaim_vasp_chg_skeleton",
    "extract_gib_sudoku_puzzle_skeleton",
    "extract_xer_dwarf_din_cnc_skeleton",
    "extract_show_knx_esf_gen_skeleton",
]

QPS_OSOL_GRETL_OPT_SUFFIXES: frozenset[str] = frozenset({
    ".qps", ".osol", ".osrl", ".gdt",
})

MS2_QTAIM_VASP_CHG_SUFFIXES: frozenset[str] = frozenset({
    ".ms2", ".aim", ".sum", ".chg", ".cclib",
})

GIB_SUDOKU_PUZZLE_SUFFIXES: frozenset[str] = frozenset({
    ".gib", ".ngf", ".sdk", ".sdm", ".lurd", ".cfp",
})

XER_DWARF_DIN_CNC_SUFFIXES: frozenset[str] = frozenset({
    ".xer", ".oer", ".stabs", ".dwarf", ".din",
})

SHOW_KNX_ESF_GEN_SUFFIXES: frozenset[str] = frozenset({
    ".show", ".esf", ".familyx", ".ahnen",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_QPS_OPT_RX = re.compile(
    r"^\s*(?:"
    r"(NAME|OBJSENSE|OBJNAME|ROWS|COLUMNS|RHS|RANGES|BOUNDS|QUADOBJ|QMATRIX|QSECTION|SOS|ENDATA)\b(.*)"
    r"|<(osol|osrl|gretldata|general|system|service|job|optimization|variables|variable|objectives|constraints|solverOptions|solution|observations|obs)\b([^>]{0,80})>"
    r")",
    re.I,
)


def extract_qps_osol_gretl_opt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("*"):
            continue
        m = _QPS_OPT_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            kind = "class" if kw in {"NAME", "QUADOBJ", "QMATRIX", "ROWS", "COLUMNS"} else "section"
            nm = _slug(f"{kw.lower()}_{(m.group(2) or '').strip()[:20] or idx}", f"qps_{idx}")
        else:
            tag = m.group(3).lower()
            attrs = m.group(4) or ""
            nm_m = re.search(r'name\s*=\s*"([^"]{1,36})"', attrs)
            kind = "class" if tag in {"osol", "osrl", "gretldata", "optimization", "solution"} else "section"
            nm = _slug(f"{tag}_{nm_m.group(1)}" if nm_m else f"{tag}_{idx}", f"opt_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "qps", anchors, band)


_MS2_QTAIM_RX = re.compile(
    r"^\s*(?:"
    r"([HSZI])\t([^\t\n]{1,36})(?:\t([^\t\n]{1,36}))?"
    r"|(CP#|Atom|Nuclear Charges|Critical Points|Molecular Graph|Basin|Integration|Atomic Properties|Direct|Cartesian)\b(.*)"
    r")",
)


def extract_ms2_qtaim_vasp_chg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _MS2_QTAIM_RX.match(line)
        if not m:
            continue
        if m.group(1):
            rec = m.group(1)
            if rec == "I":
                continue
            kind = "class" if rec == "S" else ("const" if rec == "H" else "section")
            nm = _slug(f"{rec.lower()}_{m.group(2)[:24]}", f"ms_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(4).lower()}_{idx}", f"qt_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "ms2", anchors, band)


_PUZZLE_RX = re.compile(
    r"^\s*(?:"
    r"\\\[(GAME[A-Z0-9_]+|HEADER|INIT|GS)\s*=?\s*([^\]]{0,48})\]"
    r"|<(CROSSFIRE|GRID|WORDS|WORD|CLUES|CLUE|TITLE|AUTHOR|COPYRIGHT|NOTES)\b([^>]{0,80})>"
    r"|\[(Puzzle|State|Metadata|Solution)\]"
    r"|#([ADBSCR][a-zA-Z0-9]*)\s+(.*)"
    r")",
    re.I,
)


def extract_gib_sudoku_puzzle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _PUZZLE_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(f"{m.group(1).lower()}_{m.group(2)[:20]}", f"gib_{idx}")
        elif m.group(3):
            tag = m.group(3).lower()
            kind = "class" if tag in {"crossfire", "grid", "words"} else "section"
            nm = _slug(f"{tag}_{idx}", f"cfp_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(m.group(5).lower(), f"sdk_{idx}")
        else:
            kind, nm = "const", _slug(f"{m.group(6).lower()}_{idx}", f"sdk_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "puz", anchors, band)


_XER_DWARF_RX = re.compile(
    r"^\s*(?:"
    r"(?:0x[0-9a-f]+:\s*)?(DW_TAG_[A-Za-z0-9_]+)\b"
    r"|\.(stabs|stabn|stabd|section|globl)\s+(.{1,50})"
    r"|([NO]\d{1,6})\s+([GMT]\d{1,3}\b.*)"
    r"|<([A-Za-z_][A-Za-z0-9_.:-]{1,40})\b([^>]{0,80})>"
    r")",
)


def extract_xer_dwarf_din_cnc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith((";", "#")):
            continue
        m = _XER_DWARF_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            kind = "class" if any(k in tag for k in ("compile_unit", "subprogram", "structure_type", "class_type")) else "section"
            nm = _slug(f"{tag.lower()}_{idx}", f"dw_{idx}")
        elif m.group(2):
            kind, nm = "const", _slug(f"{m.group(2)}_{idx}", f"sb_{idx}")
        elif m.group(4):
            kind, nm = "func", _slug(f"{m.group(4)}_{idx}", f"din_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(6)}_{idx}", f"xer_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "dbg", anchors, band)


_SHOW_ESF_RX = re.compile(
    r"^\s*(?:"
    r"([A-Za-z0-9_-]{1,36}\.[A-Za-z0-9_-]{1,36}\.\d+/\d+/\d+)\t([^\t\n]{1,48})"
    r"|<(Show|Scene|Cue|CueList|Fixture|Patch|FamilyTree|Person|Family|Event|Source)\b([^>]{0,80})>"
    r"|\[(Show|Fixtures|Scenes|Cues|Chases|Audio|Video|Script)\]"
    r"|(CUE|SCENE|FIXTURE|PATCH|GROUP|MACRO)\s+([A-Za-z0-9_.-]+)"
    r")",
    re.I,
)


def extract_show_knx_esf_gen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("#", ";")):
            continue
        m = _SHOW_ESF_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "const", _slug(f"knx_{m.group(2)}", f"esf_{idx}")
        elif m.group(3):
            tag = m.group(3).lower()
            kind = "class" if tag in {"show", "cuelist", "familytree", "person", "family"} else "section"
            nm = _slug(f"{tag}_{idx}", f"sh_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(m.group(5).lower(), f"sh_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(6).lower()}_{m.group(7)}", f"sh_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "shw", anchors, band)
