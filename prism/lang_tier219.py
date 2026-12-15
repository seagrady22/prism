"""Prism Tier-219 zero-dependency skeleton extractors (#1077-#1081 -> 1,081 Universal Languages, Prism v26.6):
1. Alternative Unix Shells (.mksh/.yash/.es/.elvish/.nushell, #1077)
2. Meson WrapDB & LaTeXmk/Beamer Artifacts (.wrap/.fdb_latexmk/.fls/.biber/.snm/.vrb, #1078)
3. Computer Algebra Systems CoCoA-5 & Giac (.cocoa5/.giac/.xwas, #1079)
4. Veusz Scientific Plotting & Gnuplot Alt (.vsz/.veusz/.gnu, #1080)
5. Wannier90 & VASP Electronic Structure Files (.wannier/.wout/.amn/.mmn/.eig/.doscar/.procar/.eigenval/.xdatcar/.oszicar, #1081)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ALT_UNIX_SHELL_SUFFIXES",
    "WRAP_LATEXMK_SUFFIXES",
    "COCOA5_GIAC_CAS_SUFFIXES",
    "VEUSZ_GNUPLOT_SUFFIXES",
    "WANNIER_VASP_ELECTRONIC_SUFFIXES",
    "extract_alt_unix_shell_skeleton",
    "extract_wrap_latexmk_skeleton",
    "extract_cocoa5_giac_cas_skeleton",
    "extract_veusz_gnuplot_skeleton",
    "extract_wannier_vasp_electronic_skeleton",
]

ALT_UNIX_SHELL_SUFFIXES: frozenset[str] = frozenset({
    ".mksh", ".yash", ".es", ".elvish", ".nushell",
})

WRAP_LATEXMK_SUFFIXES: frozenset[str] = frozenset({
    ".wrap", ".fdb_latexmk", ".fls", ".biber", ".snm", ".vrb",
})

COCOA5_GIAC_CAS_SUFFIXES: frozenset[str] = frozenset({
    ".cocoa5", ".giac", ".xwas",
})

VEUSZ_GNUPLOT_SUFFIXES: frozenset[str] = frozenset({
    ".vsz", ".veusz", ".gnu",
})

WANNIER_VASP_ELECTRONIC_SUFFIXES: frozenset[str] = frozenset({
    ".wannier", ".wout", ".amn", ".mmn", ".eig",
    ".doscar", ".procar", ".eigenval", ".xdatcar", ".oszicar",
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


_SH_RX = re.compile(
    r"^\s*(?:(?:export\s+)?(fn|def|function)\s+([A-Za-z0-9_.:/-]+)|"
    r"([A-Za-z_][A-Za-z0-9_-]*)\s*\(\)\s*\{|"
    r"fn\s+([A-Za-z0-9_-]+)\s*=)"
)
_WRAP_RX = re.compile(
    r"^\s*(?:\[([^\]]+)\]|\"([^\"]+)\"\s+\d+|(PWD|INPUT|OUTPUT)\s+([^\s]+)|\\beamer@slide\{([^}]+)\})"
)
_CAS_RX = re.compile(
    r"^\s*(?:(Define|Package|Alias|Func|proc|function)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s*:=\s*(?:proc|func)\b)",
    re.I,
)
_VSZ_RX = re.compile(
    r"^\s*(?:(Add|To|Set|ImportFile|CreateGraph)\s*\(\s*['\"]([^'\"]+)['\"]|"
    r"(set|plot|splot|fit|unset)\s+([A-Za-z0-9_.-]+))"
)
_WAN_RX = re.compile(
    r"^\s*(?:begin\s+([A-Za-z0-9_]+)|"
    r"k-point\s+(\d+)|"
    r"Direct\s+configuration=\s*(\d+)|"
    r"([A-Za-z0-9_]+)\s*[:=]\s*)"
)


def extract_alt_unix_shell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mksh"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _SH_RX.match(ln)
        if m:
            nm = m.group(2) or m.group(3) or m.group(4) or f"fn_L{i}"
            anchors.append((i, "func", f"fn_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_wrap_latexmk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wrap"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _WRAP_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"rule_{_slug(m.group(2))}", ln))
            elif m.group(3) and (len(anchors) < 40 or m.group(3) == "PWD"):
                anchors.append((i, "const", f"{m.group(3).lower()}_{_slug(m.group(4)[:28])}", ln))
            elif m.group(5):
                anchors.append((i, "block", f"slide_{_slug(m.group(5)[:28])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cocoa5_giac_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cocoa5"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CAS_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1).lower() == "package" else "func"
                anchors.append((i, kind, f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"proc_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_veusz_gnuplot_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vsz"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VSZ_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(1).lower()}_{_slug(m.group(2)[:32])}", ln))
            elif m.group(3) in ("plot", "splot", "fit") or len(anchors) < 30:
                anchors.append((i, "block", f"{m.group(3)}_{_slug(m.group(4)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_wannier_vasp_electronic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wannier"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _WAN_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"blk_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"kpt_{m.group(2)}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"cfg_{m.group(3)}", ln))
            elif m.group(4) and len(anchors) < 35:
                anchors.append((i, "const", f"kw_{_slug(m.group(4)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
