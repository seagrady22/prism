"""Prism Tier-199 zero-dependency skeleton extractors (#977-#981 -> 981 Universal Languages, Prism v24.6):
1. Metamath Zero Formal Proof Specs (.mm0/.mm1, #977)
2. OCaml Eliom Web & OCP/Camlp4 (.eliom/.eliomi/.ocp/.ml4, #978)
3. Fortran Fypp Preprocessor & CUDA Fortran (.fypp/.fpp/.cuf/.hpf, #979)
4. CakePHP Views & Ruby Builder XML (.ctp/.builder/.rjs, #980)
5. Erlang Escript & Stata SMCL Help (.escript/.sthlp/.smcl, #981)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    chunk_fallback_part as _chunk_fallback,
    emit_anchored as _emit_anchored,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "METAMATH_MM0_MM1_SUFFIXES",
    "OCAML_ELIOM_OCP_SUFFIXES",
    "FORTRAN_FYPP_CUF_SUFFIXES",
    "CAKEPHP_CTP_RUBY_BUILDER_SUFFIXES",
    "ERLANG_ESCRIPT_STATA_SMCL_SUFFIXES",
    "extract_metamath_mm0_mm1_skeleton",
    "extract_ocaml_eliom_ocp_skeleton",
    "extract_fortran_fypp_cuf_skeleton",
    "extract_cakephp_ctp_ruby_builder_skeleton",
    "extract_erlang_escript_stata_smcl_skeleton",
]

METAMATH_MM0_MM1_SUFFIXES: frozenset[str] = frozenset({
    ".mm0", ".mm1",
})

OCAML_ELIOM_OCP_SUFFIXES: frozenset[str] = frozenset({
    ".eliom", ".eliomi", ".ocp", ".ml4",
})

FORTRAN_FYPP_CUF_SUFFIXES: frozenset[str] = frozenset({
    ".fypp", ".fpp", ".cuf", ".hpf",
})

CAKEPHP_CTP_RUBY_BUILDER_SUFFIXES: frozenset[str] = frozenset({
    ".ctp", ".builder", ".rjs",
})

ERLANG_ESCRIPT_STATA_SMCL_SUFFIXES: frozenset[str] = frozenset({
    ".escript", ".sthlp", ".smcl",
})


# ---------------------------------------------------------------------------
# 1. Metamath Zero Formal Proof Specs (.mm0/.mm1, #977)
# ---------------------------------------------------------------------------
_MM0_DECL_RX = re.compile(
    r"^\s*(?:(?:pure|strict|provable|free|abstract|local|pub)\s+)*"
    r"(import|sort|term|axiom|theorem|def|delimiter|infixl|infixr|prefix|notation|coercion|do)\b\s*([^\s:;{]*)"
)


def extract_metamath_mm0_mm1_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "mm0"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("--"):
            continue
        m = _MM0_DECL_RX.match(ln)
        if m:
            kw, nm = m.group(1), m.group(2)
            if kw in ("import", "sort", "term", "axiom", "theorem", "def", "do") or not anchors or (idx - anchors[-1][0]) >= 8:
                kind = "imports" if kw == "import" else ("class" if kw == "sort" else "function")
                anchors.append((idx, kind, f"{kw}_{_slug(nm or str(idx))}", s))
    return _emit_anchored(lines, path, pfx, band or "FORMAL", anchors)


# ---------------------------------------------------------------------------
# 2. OCaml Eliom Web & OCP/Camlp4 (.eliom/.eliomi/.ocp/.ml4, #978)
# ---------------------------------------------------------------------------
_ELIOM_SECT_RX = re.compile(r"^\s*\[%%(shared|client|server)\b")
_ELIOM_DECL_RX = re.compile(r"^\s*(module|type|val|let(?:\s+rec)?|external|exception|open|begin\s+(?:library|program|syntax|objects))\s+([A-Za-z0-9_'\"]+)")


def extract_ocaml_eliom_ocp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "eliom"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("(*"):
            continue
        m_s = _ELIOM_SECT_RX.match(ln)
        if m_s:
            anchors.append((idx, "class", f"sec_{m_s.group(1)}_L{idx}", s))
            continue
        m_d = _ELIOM_DECL_RX.match(ln)
        if m_d:
            kw, nm = m_d.group(1), m_d.group(2)
            if kw != "open" or not anchors or (idx - anchors[-1][0]) >= 10:
                kind = "class" if kw.startswith(("module", "begin")) else ("imports" if kw == "open" else "function")
                anchors.append((idx, kind, f"{_slug(kw)}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)


# ---------------------------------------------------------------------------
# 3. Fortran Fypp Preprocessor & CUDA Fortran (.fypp/.fpp/.cuf/.hpf, #979)
# ---------------------------------------------------------------------------
_FYPP_DIR_RX = re.compile(r"^\s*#:(def|for|if|include|set)\b(.*)$")
_FTN_DECL_RX = re.compile(
    r"^\s*(?:(?:pure|elemental|recursive|impure|attributes\s*\([^)]*\)|real|integer|logical|complex|double\s+precision|type\s*\([^)]*\))\s+)*"
    r"(program|module|submodule|subroutine|function|interface|type)\s+(?:::)?\s*([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)


def extract_fortran_fypp_cuf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "fypp"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("!"):
            continue
        m_y = _FYPP_DIR_RX.match(ln)
        if m_y and m_y.group(1) in ("def", "include"):
            kw, rest = m_y.group(1), m_y.group(2).strip()
            tok = _slug(rest.split("(")[0].split()[0]) if rest else str(idx)
            anchors.append((idx, "imports" if kw == "include" else "function", f"fypp_{kw}_{tok}", s))
            continue
        m_f = _FTN_DECL_RX.match(ln)
        if m_f:
            kw, nm = m_f.group(1).lower(), m_f.group(2)
            if nm.lower() not in ("procedure", "is"):
                kind = "class" if kw in ("program", "module", "submodule", "type", "interface") else "function"
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 4. CakePHP Views & Ruby Builder XML (.ctp/.builder/.rjs, #980)
# ---------------------------------------------------------------------------
_CTP_DECL_RX = re.compile(r"^\s*(?:<\?php\s+)?(function|class|namespace|use|\$this->(?:start|end|extend|element|Html|Form))\b(.*)$")
_BLD_DECL_RX = re.compile(r"^\s*(xml\.[A-Za-z0-9_!?]+|page\.[A-Za-z0-9_!?]+|def\s+[A-Za-z0-9_?!]+|class\s+[A-Za-z0-9_:]+)\b(.*)$")


def extract_cakephp_ctp_ruby_builder_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "ctp"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "//", "<!--")):
            continue
        if ext in (".builder", ".rjs"):
            m = _BLD_DECL_RX.match(ln)
            if m and (not anchors or (idx - anchors[-1][0]) >= 6 or " do" in s):
                anchors.append((idx, "function" if m.group(1).startswith("def") else "block", f"{_slug(m.group(1))}_L{idx}", s))
            continue
        m_c = _CTP_DECL_RX.match(ln)
        if m_c and (m_c.group(1) in ("function", "class") or not anchors or (idx - anchors[-1][0]) >= 8):
            kw, rest = m_c.group(1), m_c.group(2).strip()
            tok = _slug(rest.split("(")[0].split()[0]) if rest else str(idx)
            kind = "class" if kw == "class" else ("function" if kw == "function" else "block")
            anchors.append((idx, kind, f"{_slug(kw)}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "WEB", anchors)


# ---------------------------------------------------------------------------
# 5. Erlang Escript & Stata SMCL Help (.escript/.sthlp/.smcl, #981)
# ---------------------------------------------------------------------------
_ESC_FN_RX = re.compile(r"^([a-z][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?:when\b.*)?->")
_ESC_ATTR_RX = re.compile(r"^-(module|export|import|include|include_lib|record|define|mode)\s*\(([^)]*)\)")
_SMCL_SEC_RX = re.compile(r"^\s*\{(title|marker|synoptset|cmd|p_end|bf):([^}]*)\}")


def extract_erlang_escript_stata_smcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "escript"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("%", "*")):
            continue
        if ext in (".sthlp", ".smcl"):
            m = _SMCL_SEC_RX.match(ln)
            if m and m.group(1) in ("title", "marker", "synoptset"):
                anchors.append((idx, "class" if m.group(1) == "title" else "block", f"{m.group(1)}_{_slug(m.group(2) or str(idx))}", s))
            continue
        m_a = _ESC_ATTR_RX.match(ln)
        if m_a:
            kw, arg = m_a.group(1), m_a.group(2)
            anchors.append((idx, "imports" if kw in ("import", "include", "include_lib") else "config", f"{kw}_{_slug(arg or str(idx))}", s))
            continue
        m_f = _ESC_FN_RX.match(ln)
        if m_f:
            anchors.append((idx, "function", f"fn_{_slug(m_f.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)
