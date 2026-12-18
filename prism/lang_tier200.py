"""Prism Tier-200 zero-dependency skeleton extractors (#982-#986 -> 986 Universal Languages, Prism v24.7):
1. CVC / CVC4 Automated Theorem Prover & SMT Specs (.cvc/.cvc4, #982)
2. Smalltalk STON Object Notation & Slate (.ston/.slate, #983)
3. Groovy Classic Scripts (.gvy/.gy) & Bloop Build Specs (.bloop, #984)
4. YAP Prolog (.yap), Kawa Scheme (.kawa) & Racket Scripts (.rkts, #985)
5. Medical Imaging NRRD / MetaImage Headers (.nrrd/.mhd/.mha) & Stata Dicts (.dct, #986)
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
    "CVC_CVC4_SMT_SUFFIXES",
    "SMALLTALK_STON_SLATE_SUFFIXES",
    "GROOVY_GVY_BLOOP_SUFFIXES",
    "YAP_KAWA_RKTS_SUFFIXES",
    "NRRD_METAIMAGE_STATA_DCT_SUFFIXES",
    "extract_cvc_cvc4_smt_skeleton",
    "extract_smalltalk_ston_slate_skeleton",
    "extract_groovy_gvy_bloop_skeleton",
    "extract_yap_kawa_rkts_skeleton",
    "extract_nrrd_metaimage_stata_dct_skeleton",
]

CVC_CVC4_SMT_SUFFIXES: frozenset[str] = frozenset({
    ".cvc", ".cvc4",
})

SMALLTALK_STON_SLATE_SUFFIXES: frozenset[str] = frozenset({
    ".ston", ".slate",
})

GROOVY_GVY_BLOOP_SUFFIXES: frozenset[str] = frozenset({
    ".gvy", ".gy", ".bloop",
})

YAP_KAWA_RKTS_SUFFIXES: frozenset[str] = frozenset({
    ".yap", ".kawa", ".rkts",
})

NRRD_METAIMAGE_STATA_DCT_SUFFIXES: frozenset[str] = frozenset({
    ".nrrd", ".mhd", ".mha", ".dct",
})


# ---------------------------------------------------------------------------
# 1. CVC / CVC4 Automated Theorem Prover & SMT Specs (.cvc/.cvc4, #982)
# ---------------------------------------------------------------------------
_CVC_DECL_RX = re.compile(
    r"^\s*(?:(DATATYPE|ASSERT|QUERY|CHECKSAT|PUSH|POP|OPTION|INCLUDE)\b\s*([^\s;:(]*)|([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(TYPE|BOOLEAN|INT|REAL|BITVECTOR|ARRAY|\())",
    re.IGNORECASE,
)


def extract_cvc_cvc4_smt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "cvc"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("%"):
            continue
        m = _CVC_DECL_RX.match(ln)
        if m:
            if m.group(1):
                kw = m.group(1).upper()
                if kw in ("DATATYPE", "QUERY", "CHECKSAT", "INCLUDE") or not anchors or (idx - anchors[-1][0]) >= 6:
                    kind = "imports" if kw == "INCLUDE" else ("class" if kw == "DATATYPE" else "function")
                    anchors.append((idx, kind, f"{kw.lower()}_L{idx}", s))
            else:
                nm, ty = m.group(3), m.group(4)
                if ty.upper() == "TYPE" or not anchors or (idx - anchors[-1][0]) >= 6:
                    anchors.append((idx, "class" if ty.upper() == "TYPE" else "config", f"decl_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "FORMAL", anchors)


# ---------------------------------------------------------------------------
# 2. Smalltalk STON Object Notation & Slate (.ston/.slate, #983)
# ---------------------------------------------------------------------------
_STON_OBJ_RX = re.compile(r"^\s*([A-Z][A-Za-z0-9_]*)\s*[\{\[]|^\s*#([A-Za-z0-9_]+)\s*:")
_SLATE_DEF_RX = re.compile(r"^\s*([A-Za-z0-9_]+@[A-Za-z0-9_]+|[A-Za-z0-9_]+\s+define:\s*#[A-Za-z0-9_]+)")


def extract_smalltalk_ston_slate_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "ston"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith('"'):
            continue
        if ext == ".slate":
            m = _SLATE_DEF_RX.match(ln)
            if m:
                anchors.append((idx, "function", f"def_{_slug(m.group(1))}", s))
            continue
        m_s = _STON_OBJ_RX.match(ln)
        if m_s:
            cls_nm, key_nm = m_s.group(1), m_s.group(2)
            if cls_nm or not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "class" if cls_nm else "config", f"{_slug(cls_nm or key_nm)}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "DATA", anchors)


# ---------------------------------------------------------------------------
# 3. Groovy Classic Scripts (.gvy/.gy) & Bloop Build Specs (.bloop, #984)
# ---------------------------------------------------------------------------
_GVY_DECL_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|static|final|abstract|synchronized)\s+)*"
    r"(package|import|class|interface|trait|enum|def|void)\s+([A-Za-z0-9_.*]+)"
)
_BLOOP_KEY_RX = re.compile(r'^\s*"(version|project|sources|classpath|scala|java|test|platform|resolution)"\s*:')


def extract_groovy_gvy_bloop_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "gvy"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "#")):
            continue
        if ext == ".bloop":
            m = _BLOOP_KEY_RX.match(ln)
            if m:
                anchors.append((idx, "class" if m.group(1) == "project" else "config", f"sec_{m.group(1)}", s))
            continue
        m_g = _GVY_DECL_RX.match(ln)
        if m_g:
            kw, nm = m_g.group(1), m_g.group(2)
            if kw != "import" or not anchors or (idx - anchors[-1][0]) >= 10:
                kind = "imports" if kw in ("package", "import") else ("class" if kw in ("class", "interface", "trait", "enum") else "function")
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)


# ---------------------------------------------------------------------------
# 4. YAP Prolog (.yap), Kawa Scheme (.kawa) & Racket Scripts (.rkts, #985)
# ---------------------------------------------------------------------------
_YAP_DIR_RX = re.compile(r"^:-\s*(module|use_module|ensure_loaded|dynamic|multifile|meta_predicate)\s*\(([^)]*)\)")
_YAP_PRED_RX = re.compile(r"^([a-z][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*(?::-|-->)")
_LISP_DEF_RX = re.compile(r"^\s*\(\s*(define(?:-syntax|-record-type|-simple-class|-class|-library|-values)?|module|require|provide|struct|defmacro)\s+\(?([^\s\)]+)")


def extract_yap_kawa_rkts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "yap"
    anchors: list[tuple[int, str, str, str]] = []
    seen_pred: set[str] = set()
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("%", ";", "#;")):
            continue
        if ext in (".kawa", ".rkts"):
            m = _LISP_DEF_RX.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)
                kind = "imports" if kw in ("require", "provide") else ("class" if "class" in kw or kw in ("module", "struct") else "function")
                anchors.append((idx, kind, f"{_slug(kw)}_{_slug(nm)}", s))
            continue
        m_d = _YAP_DIR_RX.match(ln)
        if m_d:
            kw, arg = m_d.group(1), m_d.group(2)
            anchors.append((idx, "imports" if kw in ("use_module", "ensure_loaded") else "class", f"{kw}_{_slug(arg.split(',')[0])}", s))
            continue
        m_p = _YAP_PRED_RX.match(ln)
        if m_p:
            nm = m_p.group(1)
            if nm not in seen_pred or (anchors and (idx - anchors[-1][0]) >= 25):
                seen_pred.add(nm)
                anchors.append((idx, "function", f"pred_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CODE", anchors)


# ---------------------------------------------------------------------------
# 5. Medical Imaging NRRD / MetaImage Headers & Stata Dicts (#986)
# ---------------------------------------------------------------------------
_NRRD_KEY_RX = re.compile(r"^\s*(NRRD\d+|ObjectType|NDims|DimSize|ElementType|ElementSpacing|TransformMatrix|Offset|ElementDataFile|type|dimension|space|sizes|space directions|encoding|data file)\s*[:=]")
_DCT_BLK_RX = re.compile(r"^\s*(infix\s+)?dictionary(?:\s+using\s+\S+)?\s*\{?|^\s*_lines?\s*\(\d+\)", re.IGNORECASE)


def extract_nrrd_metaimage_stata_dct_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "nrrd"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "*", "//")):
            continue
        if ext == ".dct":
            m = _DCT_BLK_RX.match(ln)
            if m:
                anchors.append((idx, "class", f"dct_L{idx}", s))
            continue
        m_n = _NRRD_KEY_RX.match(ln)
        if m_n and (not anchors or (idx - anchors[-1][0]) >= 4 or m_n.group(1) in ("ObjectType", "ElementDataFile", "data file")):
            anchors.append((idx, "config", f"hdr_{_slug(m_n.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "DATA", anchors)
