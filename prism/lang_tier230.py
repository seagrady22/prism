"""Prism Tier-230 zero-dependency skeleton extractors (#1132-#1136 -> 1,136 Universal Languages, Prism v27.7):
1. Zope DTML & Thymeleaf Template Specs (.dtml/.thyme, #1132)
2. PRISM/Storm Probabilistic Model & CafeOBJ Specs (.cafe/.eventb/.tra/.lab/.sta/.rew, #1133)
3. ANSYS CFX CCL, Nastran F06/F04 & EnSight CFD Specs (.ccl/.f06/.f04/.ensight/.cse/.trn, #1134)
4. Compiler IR Text Specs (.lir/.sir/.vir/.wir/.eir, #1135)
5. Altera AHDL & Linux Netplan/Networkd/Bake Specs (.ahdl/.qws/.netplan/.networkd/.bake, #1136)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ZOPE_DTML_THYME_SUFFIXES",
    "STORM_CAFEOBJ_FORMAL_SUFFIXES",
    "CFX_NASTRAN_CFD_SUFFIXES",
    "COMPILER_IR_TEXT_SUFFIXES",
    "AHDL_NETPLAN_BAKE_SUFFIXES",
    "extract_zope_dtml_thyme_skeleton",
    "extract_storm_cafeobj_formal_skeleton",
    "extract_cfx_nastran_cfd_skeleton",
    "extract_compiler_ir_text_skeleton",
    "extract_ahdl_netplan_bake_skeleton",
]

ZOPE_DTML_THYME_SUFFIXES: frozenset[str] = frozenset({
    ".dtml", ".thyme",
})

STORM_CAFEOBJ_FORMAL_SUFFIXES: frozenset[str] = frozenset({
    ".cafe", ".eventb", ".tra", ".lab", ".sta", ".rew",
})

CFX_NASTRAN_CFD_SUFFIXES: frozenset[str] = frozenset({
    ".ccl", ".f06", ".f04", ".ensight", ".cse", ".trn",
})

COMPILER_IR_TEXT_SUFFIXES: frozenset[str] = frozenset({
    ".lir", ".sir", ".vir", ".wir", ".eir",
})

AHDL_NETPLAN_BAKE_SUFFIXES: frozenset[str] = frozenset({
    ".ahdl", ".qws", ".netplan", ".networkd", ".bake",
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
        part = 0
        while cur <= e:
            ce = min(e, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_L{cur}"
            cnt = seen.get(base_id, 0)
            seen[base_id] = cnt + 1
            eid = base_id if cnt == 0 else f"{base_id}_{cnt + 1}"
            psig = sig if part == 0 else f"{sig} (cont L{cur})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, psig, band))
            cur = ce + 1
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
    stride: int = 120,
) -> None:
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < stride:
        return
    anchors.append((line_no, kind, name, sig))


_DTML_RX = re.compile(
    r"(?:<dtml-(in|if|let|with|call|var|try|tree|sqlgroup|sqltest|sqlvar|comment)\b\s*([^>]*)|"
    r"th:(fragment|each|if|switch|block)\s*=\s*['\"]([^'\"]+)['\"]|"
    r"<(form|table|section|main|header|footer|nav|script|style|h[1-3])\b([^>]*))"
)


def extract_zope_dtml_thyme_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dtml"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        m = _DTML_RX.search(s)
        if m:
            if m.group(1):
                tag = m.group(1)
                arg = (m.group(2) or "").strip().split()[0] if (m.group(2) or "").strip() else f"L{i}"
                kind = "func" if tag in ("call", "with", "in", "sqlgroup") else "block"
                _append_anchor(anchors, i, kind, _slug(f"dtml_{tag}_{arg}", f"L{i}"), s)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"th_{m.group(3)}_{m.group(4)}", f"L{i}"), s)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(5)}_L{i}", f"L{i}"), s)
    return _anchors_to_events(lines, path, ext, anchors, band)


_STORM_RX = re.compile(
    r"^(?:(mod[!*]?|module[!*]?|open|make|view|machine|context|events|invariants|variables|axioms|theorems)\s+([A-Za-z0-9_.-]+)|"
    r"(op|ops|pred|eq|ceq|trans|ctrans|var|vars|bop|sort|sorts|pr|ex|us|inc)\b\s+([^\n:{]+)|"
    r"#(DECLARATION|END)\b|"
    r"(STATES|TRANSITIONS|CHOICES|REWARDS)\s+\d+|"
    r"(\d+)\s+(\d+)\s+(\d+)(?:\s+[0-9.eE+-]+)?$)"
)


def extract_storm_cafeobj_formal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cafe"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("--", "//", "%")):
            continue
        m = _STORM_RX.match(s)
        if m:
            if m.group(1):
                _append_anchor(anchors, i, "class", _slug(f"{m.group(1)}_{m.group(2)}", f"L{i}"), s)
            elif m.group(3):
                kw = m.group(3)
                kind = "func" if kw in ("op", "ops", "bop", "pred", "trans", "ctrans") else "const"
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{m.group(4)[:24]}", f"L{i}"), s)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(5).lower(), f"L{i}"), s)
            elif m.group(6):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(6).lower()}_L{i}", f"L{i}"), s)
            elif m.group(7) and (not anchors or (i - anchors[-1][0]) >= 100):
                _append_anchor(anchors, i, "block", f"state_{m.group(7)}_L{i}", s)
    return _anchors_to_events(lines, path, ext, anchors, band)


_CFX_RX = re.compile(
    r"^(?:(LIBRARY|FLOW|DOMAIN|BOUNDARY|SOLVER|SIMULATION CONTROL|MATERIAL|EXECUTION CONTROL|EXPRESSION|INITIALISATION|OUTPUT CONTROL|MESH TRANSFORMATION|FORMAT|GEOMETRY|VARIABLE|TIME)\s*:\s*(.*)|"
    r"(SUBCASE|EIGENVALUE|DISPLACEMENT|STRESS|STRAIN|FORCE|SPCFORCE|MPCFORCE|SUMMARY|SOL)\s+([A-Za-z0-9_ .-]{1,36})|"
    r"([A-Z][A-Z0-9_ ]{2,24})\s*:\s*$)"
)


def extract_cfx_nastran_cfd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ccl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "$", "!")):
            continue
        m = _CFX_RX.match(s)
        if m:
            if m.group(1):
                kw = m.group(1)
                nm = (m.group(2) or "").strip() or f"L{i}"
                _append_anchor(anchors, i, "block", _slug(f"{kw.lower()}_{nm[:24]}", f"L{i}"), s)
            elif m.group(3):
                _append_anchor(anchors, i, "block", _slug(f"{m.group(3).lower()}_{m.group(4)[:24]}", f"L{i}"), s)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(5).lower(), f"L{i}"), s)
    return _anchors_to_events(lines, path, ext, anchors, band)


_IR_RX = re.compile(
    r"^(?:(func|function|define|declare|fn|def|module|struct|type|global|const|class|proc|kernel)\s+([@%$A-Za-z_][A-Za-z0-9_.:$-]*)|"
    r"(bb\d+|block\d+|entry|exit|loop\w*|[A-Za-z_][A-Za-z0-9_.]*)\s*:\s*(?:$|;.*|//.*|#.*))"
)


def extract_compiler_ir_text_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lir"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith((";", "//", "#")):
            continue
        m = _IR_RX.match(st)
        if m:
            if m.group(1):
                kw, nm = m.group(1), m.group(2)
                kind = "func" if kw in ("func", "function", "define", "declare", "fn", "def", "proc", "kernel") else ("class" if kw in ("module", "struct", "class") else "const")
                _append_anchor(anchors, i, kind, _slug(nm, f"{kw}_L{i}"), st)
            elif m.group(3) and not s[0].isspace():
                _append_anchor(anchors, i, "block", _slug(m.group(3), f"bb_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)


_AHDL_BAKE_RX = re.compile(
    r"^(?:(SUBDESIGN|TITLE|INCLUDE|CONSTANT|PARAMETERS|FUNCTION|VARIABLE|BEGIN|DEFAULTS|ASSERT)\b\s*([^\n;(]*)|"
    r"(target|group|variable|function)\s+\"([^\"]+)\"|"
    r"\[([A-Za-z0-9_ .-]+)\]\s*$|"
    r"([a-z][a-z0-9_-]{1,28})\s*:\s*$)"
)


def extract_ahdl_netplan_bake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ahdl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.rstrip()
        st = s.strip()
        if not st or st.startswith(("#", "--", "%", "//")):
            continue
        m = _AHDL_BAKE_RX.match(st)
        if m:
            if m.group(1):
                kw = m.group(1)
                nm = (m.group(2) or "").strip() or f"L{i}"
                kind = "class" if kw == "SUBDESIGN" else ("func" if kw == "FUNCTION" else ("const" if kw in ("CONSTANT", "PARAMETERS", "INCLUDE") else "block"))
                _append_anchor(anchors, i, kind, _slug(f"{kw.lower()}_{nm[:24]}", f"L{i}"), st)
            elif m.group(3):
                kw, nm = m.group(3), m.group(4)
                kind = "func" if kw in ("target", "function") else ("const" if kw == "variable" else "block")
                _append_anchor(anchors, i, kind, _slug(f"{kw}_{nm}", f"L{i}"), st)
            elif m.group(5):
                _append_anchor(anchors, i, "block", _slug(m.group(5), f"sec_L{i}"), st)
            elif m.group(6) and not s[0].isspace():
                _append_anchor(anchors, i, "block", _slug(m.group(6), f"k_L{i}"), st)
    return _anchors_to_events(lines, path, ext, anchors, band)
