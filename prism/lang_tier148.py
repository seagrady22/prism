"""Prism Tier-148 polyglot skeleton extractors (722-726):
- #722: C++ Template Implementation & COM Type-Library Headers (.ipp/.tpp/.tcc/.icc/.tlh/.tli)
- #723: OSGi Bnd / Bndtools & Eclipse e4 Model (.bnd/.bndrun/.tpd/.e4xmi/.category)
- #724: Sweave Literate R-LaTeX & Econometrics Ox/Dynare (.rnw/.ox/.dynare/.gretl)
- #725: Windows ATL COM Registry Script & Unity Animator State Machine (.rgs/.controller)
- #726: Alternative Lisp Dialects — Arc / PicoLisp / newLISP / Qi (.arc/.picolisp/.newlisp/.qi)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, get_core_extractor, infer_se_band, split_source_lines
from prism._lang_common import (
    apply_band as _apply_band,
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_cpp_template_impl_ipp_tpp_skeleton",
    "extract_osgi_bnd_e4xmi_bundle_skeleton",
    "extract_sweave_rnw_ox_dynare_stat_skeleton",
    "extract_atl_rgs_unity_controller_skeleton",
    "extract_lisp_arc_picolisp_newlisp_skeleton",
]

TIER148_SUFFIXES = (
    ".ipp", ".tpp", ".tcc", ".icc", ".tlh", ".tli",
    ".bnd", ".bndrun", ".tpd", ".e4xmi", ".category",
    ".rnw", ".ox", ".dynare", ".gretl",
    ".rgs", ".controller",
    ".arc", ".picolisp", ".newlisp", ".qi",
)


# ---------------------------------------------------------------------------
# #722: C++ Template Implementation & COM Type-Library Headers (.ipp/.tpp/.tcc/.icc/.tlh/.tli)
# ---------------------------------------------------------------------------
def extract_cpp_template_impl_ipp_tpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Delegate C++ template implementation headers (.ipp/.tpp/.tcc/.icc/.tlh/.tli) to Prism's C++ extractor."""
    _cpp_fn = get_core_extractor("cpp")
    return _cpp_fn(source, path, band=band) if _cpp_fn is not None else ()


# ---------------------------------------------------------------------------
# #723: OSGi Bnd / Bndtools & Eclipse e4 Model (.bnd/.bndrun/.tpd/.e4xmi/.category)
# ---------------------------------------------------------------------------
_BND_KEY_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*[:=]")
_TPD_DECL_RE = re.compile(r"^\s*(target|location|with|include)\s+['\"]?([^'\"{\r\n]{1,56})")
_E4_TAG_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(Application|ModelFragments|fragments|elements|children|commands|handlers|bindings|addons|partDescriptors|site|feature|category-def)(?![A-Za-z0-9_-])([^>]*)",
    re.IGNORECASE,
)


def extract_osgi_bnd_e4xmi_bundle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    lo = path.lower()
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", "<!--", "<?")):
            continue
        if lo.endswith((".e4xmi", ".category")):
            me = _E4_TAG_RE.match(st)
            if me:
                tag, attrs = me.group(1), me.group(2)
                nm = re.search(r'\b(?:elementId|name|label|id)="([^"]{1,44})"', attrs)
                lbl = f"osgi:{tag}_{_clean_ident(nm.group(1))}" if nm else f"osgi:{tag}_L{i}"
                anchors.append((i, "class", lbl, st))
            continue
        if lo.endswith(".tpd"):
            mt = _TPD_DECL_RE.match(st)
            if mt:
                kw, arg = mt.group(1), _clean_ident(mt.group(2))
                anchors.append((i, "imports" if kw == "include" else "class", f"tpd:{kw}_{arg}", st))
            continue
        mb = _BND_KEY_RE.match(ln)
        if mb:
            key = mb.group(1)
            kind = "imports" if key.startswith(("-include", "-buildpath", "-runbundles", "Import-Package")) else "const"
            anchors.append((i, kind, f"bnd:{_clean_ident(key)}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "osgi_bnd"), band)


# ---------------------------------------------------------------------------
# #724: Sweave Literate R-LaTeX & Econometrics Ox/Dynare (.rnw/.ox/.dynare/.gretl)
# ---------------------------------------------------------------------------
_RNW_SEC_RE = re.compile(r"^\s*\\(section|subsection|subsubsection|chapter|title)\*?\{([^}]{1,56})\}|^\s*<<([^>]*)>>=")
_OX_DECL_RE = re.compile(
    r"^\s*(?:(#include|#import)|class\s+([A-Za-z_][A-Za-z0-9_]*)|(?:static\s+|virtual\s+|decl\s+)?([A-Za-z_][A-Za-z0-9_:]*)\s*\([^;]*\)\s*\{?|function\s+([A-Za-z_][A-Za-z0-9_]*))"
)
_DYNARE_SEC_RE = re.compile(r"^\s*(var|varexo|parameters|model|initval|endval|shocks|steady|check|stoch_simul|estimation|steady_state_model)\b", re.IGNORECASE)


def extract_sweave_rnw_ox_dynare_stat_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    lo = path.lower()
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("%", "//", "/*", "# ")):
            continue
        if lo.endswith(".rnw"):
            mr = _RNW_SEC_RE.match(st)
            if mr:
                if mr.group(1):
                    anchors.append((i, "class", f"rnw:{mr.group(1)}_{_clean_ident(mr.group(2))}", st))
                else:
                    cname = _clean_ident((mr.group(3) or "").split(",")[0] or f"chunk_L{i}")
                    anchors.append((i, "func", f"rnw:chunk_{cname}", st))
            continue
        if lo.endswith(".dynare"):
            md = _DYNARE_SEC_RE.match(st)
            if md:
                kw = md.group(1).lower()
                anchors.append((i, "func" if kw in ("model", "stoch_simul", "estimation") else "class", f"dyn:{kw}_L{i}", st))
            continue
        mo = _OX_DECL_RE.match(ln)
        if mo:
            if mo.group(1):
                anchors.append((i, "imports", f"ox:inc_L{i}", st))
            elif mo.group(2):
                anchors.append((i, "class", f"ox:class_{_clean_ident(mo.group(2))}", st))
            else:
                nm = mo.group(3) or mo.group(4)
                if nm and nm not in ("if", "for", "while", "switch", "return", "catch"):
                    anchors.append((i, "func", f"ox:{_clean_ident(nm)}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "sweave_stat"), band)


# ---------------------------------------------------------------------------
# #725: Windows ATL COM Registry Script & Unity Animator State Machine (.rgs/.controller)
# ---------------------------------------------------------------------------
_RGS_KEY_RE = re.compile(r"^\s*(HKCR|HKLM|HKCU|HKU|NoRemove|ForceRemove)\b\s*([^\r\n{]{0,56})")
_UNITY_DOC_RE = re.compile(r"^--- !u!(\d+)\s+&(\d+)")
_UNITY_CLS_RE = re.compile(r"^(AnimatorController|AnimatorStateMachine|AnimatorState|AnimatorStateTransition|BlendTree):")


def extract_atl_rgs_unity_controller_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_ctrl = path.lower().endswith(".controller")
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", ";", "//")):
            continue
        if is_ctrl:
            md = _UNITY_DOC_RE.match(st)
            if md:
                cls_nm = lines[i].rstrip(":").strip() if i < len(lines) else f"obj_{md.group(1)}"
                name_val = ""
                for k in range(i, min(len(lines), i + 12)):
                    mn = re.match(r"^\s+m_Name:\s*(.+)$", lines[k])
                    if mn and mn.group(1).strip():
                        name_val = mn.group(1).strip()
                        break
                lbl = f"unity:{_clean_ident(cls_nm)}_{_clean_ident(name_val)}" if name_val else f"unity:{_clean_ident(cls_nm)}_{md.group(2)}"
                anchors.append((i, "class", lbl, f"{cls_nm} {name_val}".strip()))
            continue
        mr = _RGS_KEY_RE.match(st)
        if mr:
            kw, arg = mr.group(1), _clean_ident(mr.group(2).strip("'") or f"L{i}")
            anchors.append((i, "class", f"rgs:{kw}_{arg}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "atl_rgs"), band)


# ---------------------------------------------------------------------------
# #726: Alternative Lisp Dialects — Arc / PicoLisp / newLISP / Qi (.arc/.picolisp/.newlisp/.qi)
# ---------------------------------------------------------------------------
_LISP_ALT_RE = re.compile(
    r"^\s*\(\s*(def|mac|defmemo|defop|deftem|de|dm|class|rel|define|define-macro|context|module|load|require|datatype|defprolog)\s+['\"]?([^\s()'\"]{1,48})"
)


def extract_lisp_arc_picolisp_newlisp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "#", "\\")):
            continue
        m = _LISP_ALT_RE.match(st)
        if m:
            kw, nm = m.group(1), _clean_ident(m.group(2))
            kind = "imports" if kw in ("load", "require") else ("class" if kw in ("class", "deftem", "context", "module", "datatype") else "func")
            anchors.append((i, kind, f"lisp:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "alt_lisp"), band)
