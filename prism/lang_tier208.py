"""Prism Tier-208 zero-dependency skeleton extractors (#1022-#1026 -> 1,026 Universal Languages, Prism v25.5):
1. Fortran 2018 & Fixed-Form Scientific Source (.f18/.ftn, #1022)
2. C# Script (dotnet-script) & VB.NET Source (.csx/.vbnet, #1023)
3. Racket Load/Datum & Lisp-Python Scripts (.rktl/.rktd/.lpy, #1024)
4. RISC-V / ARM64 / x64 Architecture Assembly (.rv32/.rv64/.arm64/.x64, #1025)
5. CVC5 SMT-LIB2 Extensions & Berkeley Yacc Specs (.cvc5/.byacc, #1026)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "FORTRAN_F18_FTN_SUFFIXES",
    "CSX_VBNET_SUFFIXES",
    "RACKET_DAT_LPY_SUFFIXES",
    "ARCH_ASM_RV_ARM64_SUFFIXES",
    "CVC5_BYACC_SUFFIXES",
    "extract_fortran_f18_ftn_skeleton",
    "extract_csx_vbnet_skeleton",
    "extract_racket_dat_lpy_skeleton",
    "extract_arch_asm_rv_arm64_skeleton",
    "extract_cvc5_byacc_skeleton",
]

FORTRAN_F18_FTN_SUFFIXES: frozenset[str] = frozenset({
    ".f18", ".ftn",
})

CSX_VBNET_SUFFIXES: frozenset[str] = frozenset({
    ".csx", ".vbnet",
})

RACKET_DAT_LPY_SUFFIXES: frozenset[str] = frozenset({
    ".rktl", ".rktd", ".lpy",
})

ARCH_ASM_RV_ARM64_SUFFIXES: frozenset[str] = frozenset({
    ".rv32", ".rv64", ".arm64", ".x64",
})

CVC5_BYACC_SUFFIXES: frozenset[str] = frozenset({
    ".cvc5", ".byacc",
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


_F18_RX = re.compile(
    r"^\s*(?:(?:PURE|ELEMENTAL|IMPURE|RECURSIVE|MODULE|NON_RECURSIVE)\s+)*"
    r"(PROGRAM|MODULE|SUBMODULE|SUBROUTINE|FUNCTION|INTERFACE|TYPE|BLOCK\s+DATA)\b(?:\s*\([^)]*\))?\s*(?:::\s*)?([A-Za-z_]\w*)?",
    re.I,
)
_CSX_RX = re.compile(
    r"^\s*(?:#(r|load|pragma)\s+(.+)|"
    r"(?:public|private|internal|protected|static|async|partial|sealed|abstract|shared|overrides|overridable|\s)*"
    r"(class|struct|record|interface|enum|module|namespace|sub|function)\s+([A-Za-z_]\w*)|"
    r"(?:public|private|static|async|\s)*[A-Za-z_][\w<>,.?\[\]]+\s+([A-Za-z_]\w*)\s*\([^)]*\)\s*(?:\{|=>))",
    re.I,
)
_RKTL_RX = re.compile(
    r"^\s*\(\s*(define(?:/contract|-syntax|-values|-struct|-record)?|struct|module\+?|provide|require|defn|defclass|defmacro)\s+\(?([A-Za-z0-9_:+*/<>?!.-]+)"
)
_ASM_RX = re.compile(
    r"^\s*(?:\.(section|text|data|rodata|bss|globl|global|func|macro)\s+([A-Za-z0-9_.$@-]+)|([A-Za-z_.][A-Za-z0-9_.$]*)\s*:)"
)
_CVC5_RX = re.compile(
    r"^\s*(?:\(\s*(declare-fun|declare-const|declare-sort|declare-datatypes?|define-fun(?:-rec)?|assert|check-sat|set-logic)\b(?:\s+([A-Za-z0-9_.$|+-]+))?|"
    r"%(token|type|left|right|nonassoc|start|union)\b\s*([^\n]*)|"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*$)"
)


def extract_fortran_f18_ftn_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "f18"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if ln.lstrip().startswith("!") or (ext == "ftn" and ln[:1] in ("C", "c", "*")):
            continue
        m = _F18_RX.match(ln)
        if m:
            kw = m.group(1).lower().replace(" ", "_")
            kind = "func" if kw in ("subroutine", "function", "program") else "class" if kw in ("module", "submodule", "type") else "block"
            nm = f"{kw}_{_slug(m.group(2))}" if m.group(2) else f"{kw}_L{i}"
            anchors.append((i, kind, nm, ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_csx_vbnet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "csx"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.lstrip()
        if s.startswith("//") or s.startswith("'"):
            continue
        m = _CSX_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "imports", f"dir_{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                kw = m.group(3).lower()
                kind = "func" if kw in ("sub", "function") else "class"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(4))}", ln))
            elif m.group(5):
                anchors.append((i, "func", f"fn_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_racket_dat_lpy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "rktl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _RKTL_RX.match(ln)
        if m:
            kw = m.group(1)
            kind = "imports" if kw in ("require", "provide") else "class" if kw in ("struct", "defclass", "module", "module+") else "func"
            anchors.append((i, kind, f"{_slug(kw)}_{_slug(m.group(2))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_arch_asm_rv_arm64_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "rv64"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        s = ln.lstrip()
        if s.startswith(("#", ";", "//")):
            continue
        m = _ASM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"dir_{m.group(1)}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"lbl_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cvc5_byacc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cvc5"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CVC5_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1)
                kind = "func" if kw.startswith(("define-", "declare-")) else "block"
                nm = f"{_slug(kw)}_{_slug(m.group(2))}" if m.group(2) else f"{_slug(kw)}_L{i}"
                anchors.append((i, kind, nm, ln))
            elif m.group(3):
                anchors.append((i, "const", f"yacc_{m.group(3)}_L{i}", ln))
            else:
                anchors.append((i, "func", f"rule_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
