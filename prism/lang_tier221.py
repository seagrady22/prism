"""Prism Tier-221 zero-dependency skeleton extractors (#1087-#1091 -> 1,091 Universal Languages, Prism v26.8):
1. Zephyr ASDL Abstract Syntax Definitions (.asdl, #1087)
2. AutoHotkey v2 & KiXtart Automation Scripts (.ah2/.kix, #1088)
3. Specialized Unix Manpages (.1p/.3p/.3pm/.3tcl/.3ssl/.3curses/.3x, #1089)
4. Quantum Chemistry Basis/ECP/ORCA/GROMOS96 (.basis/.ecp/.engrad/.hess/.g96, #1090)
5. GSEA Gene-Set & Phylogenetics Specs (.gmt/.gmx/.gct/.codeml/.haps, #1091)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ZEPHYR_ASDL_SUFFIXES",
    "AHK2_KIX_SCRIPT_SUFFIXES",
    "MAN_SPEC_SEC_SUFFIXES",
    "QCHEM_BASIS_ORCA_SUFFIXES",
    "GSEA_PHYLO_BIO_SUFFIXES",
    "extract_zephyr_asdl_skeleton",
    "extract_ahk2_kix_script_skeleton",
    "extract_man_spec_sec_skeleton",
    "extract_qchem_basis_orca_skeleton",
    "extract_gsea_phylo_bio_skeleton",
]

ZEPHYR_ASDL_SUFFIXES: frozenset[str] = frozenset({
    ".asdl",
})

AHK2_KIX_SCRIPT_SUFFIXES: frozenset[str] = frozenset({
    ".ah2", ".kix",
})

MAN_SPEC_SEC_SUFFIXES: frozenset[str] = frozenset({
    ".1p", ".3p", ".3pm", ".3tcl", ".3ssl", ".3curses", ".3x",
})

QCHEM_BASIS_ORCA_SUFFIXES: frozenset[str] = frozenset({
    ".basis", ".ecp", ".engrad", ".hess", ".g96",
})

GSEA_PHYLO_BIO_SUFFIXES: frozenset[str] = frozenset({
    ".gmt", ".gmx", ".gct", ".codeml", ".haps",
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
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_ASDL_RX = re.compile(r"^\s*(?:(module)\s+([A-Za-z_]\w*)|([a-z][A-Za-z0-9_]*)\s*=\s*)")
_AHK2_RX = re.compile(
    r"^\s*(?:(class)\s+([A-Za-z_]\w*)|"
    r"(Function)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s*\([^)]*\)\s*\{|"
    r":([A-Za-z_]\w*)\s*$)",
    re.I,
)
_MANS_RX = re.compile(r"^\.(TH|Dt|SH|Sh|SS|Ss|Fn|Fo)\s+(.+)")
_QCH_RX = re.compile(
    r"^\s*(?:\$(orca_hessian|hessian|vibrational_frequencies|normal_modes|atoms|ir_spectrum)\b|"
    r"(TITLE|POSITION|VELOCITY|BOX|END)\s*$|"
    r"BASIS\s+\"([^\"]+)\"|"
    r"([A-Z][a-z]?)\s+0\s*$)"
)
_GSEA_RX = re.compile(
    r"^\s*(?:([A-Za-z_][A-Za-z0-9_.-]{2,})\t|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*|"
    r"(#1\.[0-9]+)\b)"
)


def extract_zephyr_asdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ASDL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"mod_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "class", f"type_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, "asdl", anchors, band)


def extract_ahk2_kix_script_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ah2"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _AHK2_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"cls_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"fn_{_slug(m.group(4))}", ln))
            elif m.group(5) and m.group(5).lower() not in ("if", "while", "for", "switch", "catch", "loop"):
                anchors.append((i, "func", f"fn_{_slug(m.group(5))}", ln))
            elif m.group(6):
                anchors.append((i, "block", f"lbl_{_slug(m.group(6))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_man_spec_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "man" + (os.path.splitext(path)[1].lower().lstrip(".") or "3p")
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _MANS_RX.match(ln)
        if m:
            kw = m.group(1).lower()
            kind = "func" if kw in ("fn", "fo") else "block"
            anchors.append((i, kind, f"{kw}_{_slug(m.group(2)[:36])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_qchem_basis_orca_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "basis"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _QCH_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"orca_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"g96_{m.group(2).lower()}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"basis_{_slug(m.group(3))}", ln))
            elif m.group(4):
                anchors.append((i, "block", f"elem_{m.group(4)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_gsea_phylo_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gmt"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GSEA_RX.match(ln)
        if m:
            if m.group(1) and len(anchors) < 40:
                anchors.append((i, "const", f"set_{_slug(m.group(1)[:36])}", ln))
            elif m.group(2) and ext == "codeml":
                anchors.append((i, "const", f"opt_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "block", "gct_header", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
