"""Prism Tier-220 zero-dependency skeleton extractors (#1082-#1086 -> 1,086 Universal Languages, Prism v26.7):
1. PCB IDF Mechanical Exchange & HyperLynx SI (.emn/.emp/.hyp, #1082)
2. x86/AMD64 Arch Assembly & Test Vectors (.i386/.amd64/.vec, #1083)
3. Libtool Object Metadata & Autoinstall Specs (.lo/.autoinstall, #1084)
4. Quantum Chemistry NBO & VASP Density Specs (.nbo/.elfcar/.locpot, #1085)
5. Formatter & Linter RC Config Specs (.rustfmt/.scalafmt/.isort/.mypy/.ruff/.condarc, #1086)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "IDF_HYPERLYNX_PCB_SUFFIXES",
    "ARCH_ASM_VEC_SUFFIXES",
    "LIBTOOL_AUTOINSTALL_SUFFIXES",
    "NBO_VASP_DENSITY_SUFFIXES",
    "FORMATTER_LINTER_RC_SUFFIXES",
    "extract_idf_hyperlynx_pcb_skeleton",
    "extract_arch_asm_vec_skeleton",
    "extract_libtool_autoinstall_skeleton",
    "extract_nbo_vasp_density_skeleton",
    "extract_formatter_linter_rc_skeleton",
]

IDF_HYPERLYNX_PCB_SUFFIXES: frozenset[str] = frozenset({
    ".emn", ".emp", ".hyp",
})

ARCH_ASM_VEC_SUFFIXES: frozenset[str] = frozenset({
    ".i386", ".amd64", ".vec",
})

LIBTOOL_AUTOINSTALL_SUFFIXES: frozenset[str] = frozenset({
    ".lo", ".autoinstall",
})

NBO_VASP_DENSITY_SUFFIXES: frozenset[str] = frozenset({
    ".nbo", ".elfcar", ".locpot",
})

FORMATTER_LINTER_RC_SUFFIXES: frozenset[str] = frozenset({
    ".rustfmt", ".scalafmt", ".isort", ".mypy", ".ruff", ".condarc",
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


_IDF_RX = re.compile(r"^\s*(?:\.(HEADER|BOARD_OUTLINE|DRILLED_HOLES|PLACEMENT|ELECTRICAL|MECHANICAL)\b|\{(BOARD|STACKUP|DEVICES|NET|PADSTACK)\b)")
_ASM_RX = re.compile(r"^\s*(?:([A-Za-z_.][A-Za-z0-9_.$]*)\s*:|\.(globl|global|section|text|data)\s+([A-Za-z0-9_.-]+)|(radix|vname|io|tunit)\s+(.+))")
_LO_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*=|([a-z][a-z0-9_-]*):\s*$)")
_NBO_RX = re.compile(r"^\s*(?:\$(NBO|GENNBO|COORD|BASIS|CONTRACT|OVERLAP|DENSITY|END)\b|Direct\b|Cartesian\b)")
_RC_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_.-]*)\s*[:=])")


def extract_idf_hyperlynx_pcb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "emn"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _IDF_RX.match(ln)
        if m:
            sec = (m.group(1) or m.group(2) or "sec").lower()
            anchors.append((i, "block", f"pcb_{sec}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_arch_asm_vec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "amd64"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ASM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"lbl_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"{m.group(2)}_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "const", f"vec_{m.group(4)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_libtool_autoinstall_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _LO_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2)
            anchors.append((i, "block" if m.group(2) else "const", f"k_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_nbo_vasp_density_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nbo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _NBO_RX.match(ln)
        if m:
            sec = (m.group(1) or "grid").lower()
            anchors.append((i, "block", f"qc_{sec}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_formatter_linter_rc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ruff"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RC_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif len(anchors) < 40 and not ln[0].isspace():
                anchors.append((i, "const", f"opt_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
