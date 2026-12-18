"""Prism Tier-217 zero-dependency skeleton extractors (#1067-#1071 -> 1,071 Universal Languages, Prism v26.4):
1. Noir ZK, Reach & EVM LLL Smart-Contract Langs (.noir/.reach/.lll, #1067)
2. Probabilistic Programming DSLs (.webppl/.church/.anglican/.hakaru/.dice/.psi, #1068)
3. CafeOBJ Algebraic Spec & Mozart/Oz Constraint Lang (.cafeobj/.mozart, #1069)
4. Linux Kernel Module Symvers & AMPL/OSR Solver Specs (.symvers/.nl/.osr, #1070)
5. Full-Name Alt Source Extensions (.pascal/.modula/.smalltalk/.ocaml/.crystal/.vlang/.spitbol, #1071)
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
    "NOIR_REACH_LLL_SUFFIXES",
    "PPL_PROBABILISTIC_SUFFIXES",
    "CAFEOBJ_MOZART_SUFFIXES",
    "SYMVERS_AMPL_NL_SUFFIXES",
    "FULLNAME_ALT_SRC_SUFFIXES",
    "extract_noir_reach_lll_skeleton",
    "extract_ppl_probabilistic_skeleton",
    "extract_cafeobj_mozart_skeleton",
    "extract_symvers_ampl_nl_skeleton",
    "extract_fullname_alt_src_skeleton",
]

NOIR_REACH_LLL_SUFFIXES: frozenset[str] = frozenset({
    ".noir", ".reach", ".lll",
})

PPL_PROBABILISTIC_SUFFIXES: frozenset[str] = frozenset({
    ".webppl", ".church", ".anglican", ".hakaru", ".dice", ".psi",
})

CAFEOBJ_MOZART_SUFFIXES: frozenset[str] = frozenset({
    ".cafeobj", ".mozart",
})

SYMVERS_AMPL_NL_SUFFIXES: frozenset[str] = frozenset({
    ".symvers", ".nl", ".osr",
})

FULLNAME_ALT_SRC_SUFFIXES: frozenset[str] = frozenset({
    ".pascal", ".modula", ".smalltalk", ".ocaml", ".crystal", ".vlang", ".spitbol",
})


_NOIR_RX = re.compile(
    r"^\s*(?:(?:pub\s+)?(?:unconstrained\s+)?(fn|struct|trait|impl|mod)\s+([A-Za-z_]\w*)|"
    r"(?:export\s+)?const\s+([A-Za-z_]\w*)\s*=\s*Reach\.App|"
    r"\(\s*(def|seq|returnlll)\s+([A-Za-z0-9_-]+))"
)
_PPL_RX = re.compile(
    r"^\s*(?:(?:var|const|function|def|fun)\s+([A-Za-z_]\w*)\s*(?:=\s*function|\()|"
    r"\(\s*(define|defquery|defm|defn)\s+\(?([A-Za-z0-9_!?-]+)|"
    r"([A-Za-z_]\w*)\s*::\s*.+|"
    r"def\s+([A-Za-z_]\w*)\s*\()"
)
_CAFE_RX = re.compile(
    r"^\s*(?:(mod[!*]?|module|open|functor|class|proc|fun)\s+([A-Za-z0-9_.-]+)|"
    r"(op|bop|pred|eq|ceq|trans)\s+([^:=]+))"
)
_SYM_RX = re.compile(
    r"^\s*(?:0x[0-9a-fA-F]+\s+([A-Za-z_]\w+)\s+([^\s]+)|"
    r"([gCOFVrxbSkJ])\s*(\d+.*)|"
    r"<(optimization|variables|objectives|constraints)\b)"
)
_ALT_RX = re.compile(
    r"^\s*(?:(?:pub\s+)?(program|unit|module|class|struct|interface|enum|procedure|function|def|fn|let\s+rec|let|val)\s+([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s+subclass:\s*#([A-Za-z_]\w*)|"
    r"([A-Za-z_]\w*)\s+([A-Za-z_]\w*)\s*=)",
    re.I,
)


def extract_noir_reach_lll_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "noir"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _NOIR_RX.match(ln)
        if m:
            if m.group(1):
                kind = "class" if m.group(1) in ("struct", "trait", "impl", "mod") else "func"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"app_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(4)}_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_ppl_probabilistic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "webppl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PPL_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(3) or m.group(4) or m.group(5) or f"model_L{i}"
            anchors.append((i, "func", f"ppl_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cafeobj_mozart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cafeobj"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CAFE_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1).rstrip("!*")
                kind = "class" if kw in ("mod", "module", "functor", "class") else "func"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "func", f"{m.group(3)}_{_slug(m.group(4)[:24])}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_symvers_ampl_nl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "symvers"
    anchors: list[tuple[int, str, str, str]] = []
    seen_mod: set[str] = set()
    for i, ln in enumerate(lines, 1):
        m = _SYM_RX.match(ln)
        if m:
            if m.group(1):
                mod = m.group(2)
                if mod not in seen_mod or len(anchors) < 40:
                    seen_mod.add(mod)
                    anchors.append((i, "const", f"sym_{_slug(m.group(1))}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"nl_{m.group(3)}_L{i}", ln))
            else:
                anchors.append((i, "block", f"osr_{m.group(4)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_fullname_alt_src_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pascal"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ALT_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1).lower().replace(" ", "_")
                kind = "class" if kw in ("program", "unit", "module", "class", "struct", "interface", "enum") else "func"
                anchors.append((i, kind, f"{kw}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "class", f"cls_{_slug(m.group(4))}", ln))
            else:
                anchors.append((i, "const", f"def_{_slug(m.group(5))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
