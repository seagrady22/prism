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

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_sorted as _anchors_to_events,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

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
