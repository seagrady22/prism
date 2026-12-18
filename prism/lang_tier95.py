"""Prism Tier-95 polyglot skeleton extractors (457-461: BibTeX Style/RIS .bst/.ris/.enw, Expect/WSF/HTA .exp/.wsf/.hta, HLSL Header/MDL .fxh/.mdl, Texinfo/RDoc/Creole .texinfo/.rdoc/.creole/.bbcode, Delphi DPK/4GL/HLASM .dpk/.fmx/.4gl/.hlasm/.clle).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_bst_ris_skeleton",
    "extract_expect_wsf_skeleton",
    "extract_fxh_mdl_skeleton",
    "extract_texinfo_rdoc_skeleton",
    "extract_dpk_4gl_hlasm_skeleton",
]


# 1. BibTeX Style / RIS / EndNote (.bst, .ris, .enw)
_BST_CMD_RE = re.compile(r"^(ENTRY|INTEGERS|STRINGS|FUNCTION|MACRO|READ|EXECUTE|ITERATE|REVERSE|SORT)\b(?:\s*\{([^}]+)\})?", re.I)
_RIS_TY_RE = re.compile(r"^(TY|ER|%0)\s*[- ]")


def extract_bst_ris_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".bst":
        for idx, ln in enumerate(lines):
            m = _BST_CMD_RE.match(ln.strip())
            if m and not ln.startswith((" ", "\t")):
                kw = m.group(1).upper()
                nm = (m.group(2) or kw).strip()
                kind = "func" if kw in ("FUNCTION", "EXECUTE", "ITERATE", "REVERSE", "SORT") else ("class" if kw == "ENTRY" else "const")
                anchors.append((idx + 1, kind, f"bst:{nm}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if _RIS_TY_RE.match(ln) and not ln.startswith("ER"):
                anchors.append((idx + 1, "class", f"ref:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bib", band=band))


# 2. Expect / WSF / HTA (.exp, .wsf, .hta)
_EXP_PROC_RE = re.compile(r"^(?:proc|namespace\s+eval)\s+([A-Za-z0-9_:\.-]+)")
_EXP_IMP_RE = re.compile(r"^(?:source|package\s+require|load_lib)\b")
_WSF_TAG_RE = re.compile(r"<\s*(job|script|component|object|hta:application)\b([^>]*)>", re.I)


def extract_expect_wsf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".exp":
        for idx, ln in enumerate(lines):
            if _EXP_IMP_RE.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "exp:imports", ln.strip()))
                continue
            m = _EXP_PROC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"exp:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _WSF_TAG_RE.search(ln)
            if m:
                tag = m.group(1).lower()
                anchors.append((idx + 1, "class" if tag in ("job", "component") else "func", f"win:{tag}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "script", band=band))


# 3. HLSL Include / NVIDIA MDL (.fxh, .mdl)
_FXH_IMP_RE = re.compile(r"^(?:#include|#define|import|using|mdl\s+[0-9])")
_FXH_TYPE_RE = re.compile(r"^(?:export\s+)?(struct|cbuffer|tbuffer|technique11|technique|enum|annotation|interface)\s+([A-Za-z_][A-Za-z0-9_]*)")
_FXH_FUNC_RE = re.compile(r"^(?:export\s+)?(?:static\s+|inline\s+|uniform\s+|varying\s+)?(?:material|[A-Za-z_][A-Za-z0-9_<>:]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:[:{]|$)")


def extract_fxh_mdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _FXH_IMP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "shd:imports", ln.strip()))
            continue
        m = _FXH_TYPE_RE.match(ln)
        if m:
            anchors.append((idx + 1, "class", f"shd:{m.group(2)}", ln.strip()))
            continue
        m = _FXH_FUNC_RE.match(ln)
        if m and not ln.startswith(("if", "for", "while", "switch", "return", "else", "#")):
            anchors.append((idx + 1, "func", f"shd:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "shader", band=band))


# 4. Texinfo / RDoc / Creole / BBCode (.texinfo, .rdoc, .creole, .bbcode)
_TEXI_RE = re.compile(r"^@(node|chapter|section|subsection|subsubsection|appendix|defun|deffn|defmac|defvar|deftypefn|include)\s+(.+)$")
_RDOC_RE = re.compile(r"^(=+)\s+(.+)$")


def extract_texinfo_rdoc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".texinfo":
        for idx, ln in enumerate(lines):
            m = _TEXI_RE.match(ln)
            if m:
                kw, title = m.group(1), m.group(2).strip()[:50]
                kind = "imports" if kw == "include" else ("func" if kw.startswith("def") else "doc")
                anchors.append((idx + 1, kind, f"texi:{kw}:{title}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _RDOC_RE.match(ln)
            if m:
                anchors.append((idx + 1, "doc", f"doc:{m.group(2).strip()[:50]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "docs", band=band))


# 5. Delphi DPK/FMX / Informix 4GL / HLASM / CLLE (.dpk, .fmx, .4gl, .hlasm, .clle)
_DPK_SEC_RE = re.compile(r"^(package|requires|contains|end\.|object|inherited)\b\s*([A-Za-z0-9_:\.]+)?", re.I)
_FGL_DEF_RE = re.compile(r"^(MAIN|GLOBALS|DATABASE|FUNCTION|REPORT|DEFINE)\b\s*([A-Za-z0-9_]+)?", re.I)
_HLASM_RE = re.compile(r"^([A-Za-z@$#][A-Za-z0-9@$#]*)\s+(CSECT|DSECT|START|MACRO|ENTRY|EXTRN|PGM|SUBR)\b", re.I)


def extract_dpk_4gl_hlasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext in (".dpk", ".fmx"):
            m = _DPK_SEC_RE.match(ln.strip())
            if m and not ln.startswith(("  ", "\t")):
                kw = m.group(1).lower()
                kind = "imports" if kw in ("requires", "contains") else "class"
                anchors.append((idx + 1, kind, f"delphi:{kw}:{m.group(2) or idx+1}", ln.strip()))
        elif ext == ".4gl":
            m = _FGL_DEF_RE.match(ln.strip())
            if m and not ln.startswith((" ", "\t")):
                kw = m.group(1).upper()
                kind = "imports" if kw in ("DATABASE", "GLOBALS") else ("func" if kw in ("MAIN", "FUNCTION", "REPORT") else "const")
                anchors.append((idx + 1, kind, f"4gl:{m.group(2) or kw}", ln.strip()))
        else:  # .hlasm / .clle
            m = _HLASM_RE.match(ln)
            if m:
                kw = m.group(2).upper()
                kind = "imports" if kw in ("EXTRN", "ENTRY") else ("class" if kw in ("CSECT", "DSECT") else "func")
                anchors.append((idx + 1, kind, f"mf:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "legacy", band=band))
