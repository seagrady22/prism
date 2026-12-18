"""Skeleton extractors for Tier-42 universal OSS languages (stdlib only):
Cython (`.pyx`, `.pxd`, `.pxi`), Circom (`.circom`), Stan (`.stan`),
FAUST DSP (`.dsp`), and YANG (`.yang`).

Expands Prism v8.9 to 196 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _attach_leading_comments
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_cython_skeleton",
    "extract_circom_skeleton",
    "extract_stan_skeleton",
    "extract_faust_skeleton",
    "extract_yang_skeleton",
]


def _attach_c_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//` and `/* ... */` comment blocks, tolerating blank lines after license headers."""
    cur = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if s.startswith("//"):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. Cython (.pyx, .pxd, .pxi — Python-to-C/C++ Compiler Extension Language)
# =============================================================================

_CY_IMP_RX = re.compile(r"^\s*(?:from\s+\S+\s+c?import\b|c?import\b|include\s+['\"])")
_CY_EXTERN_RX = re.compile(r"^\s*cdef\s+extern\s+from\b")
_CY_CLS_RX = re.compile(
    r"^\s*(?:(?:cdef|cpdef)\s+)?(?:public\s+|readonly\s+|packed\s+|final\s+)*"
    r"(?:class|struct|union|enum|cppclass|fused)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_CY_CTYPE_RX = re.compile(r"^\s*ctypedef\s+(?:struct|union|enum|fused|class)?\s*.*?\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[.*?\])?\s*:?\s*$")
_CY_FN_RX = re.compile(
    r"^\s*(?:async\s+)?(?:def|cdef|cpdef)\s+(?:inline\s+|static\s+|api\s+|public\s+|extern\s+|nogil\s+)*"
    r"(?:[A-Za-z_][A-Za-z0-9_.*\[\], \t<>:]*?\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_CY_DECOR_RX = re.compile(r"^\s*@")


def extract_cython_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Cython (`.pyx`, `.pxd`, `.pxi`): `cimport`/`import`, `cdef extern from`, `cdef class`/`cppclass`/`struct`, `cdef`/`cpdef`/`def`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _ind(idx: int) -> int:
        return len(lines[idx]) - len(lines[idx].lstrip(" \t"))

    def _block_end(start_i: int, end_lim: int, base_ind: int) -> int:
        # First close multi-line signature parens `(...)` if open on start_i
        pdepth = 0
        j = start_i
        while j < end_lim:
            code = lines[j].split("#", 1)[0]
            pdepth += code.count("(") - code.count(")") + code.count("[") - code.count("]")
            if pdepth <= 0 and (code.rstrip().endswith(":") or j > start_i):
                break
            j += 1
        last = min(j, end_lim - 1)
        for k in range(last + 1, end_lim):
            ks = lines[k].strip()
            if not ks or ks.startswith("#"):
                continue
            if _ind(k) > base_ind:
                last = k
            else:
                break
        return last

    def _attach_cy_leading(idx: int, floor: int, target_ind: int, *, allow_blank: bool = False) -> int:
        cur = idx
        k = idx - 1
        while k >= floor:
            ks = lines[k].strip()
            if not ks:
                if allow_blank:
                    k -= 1
                    continue
                break
            if ks.startswith("#") or (_CY_DECOR_RX.match(ks) and _ind(k) == target_ind):
                cur = k
                k -= 1
                continue
            break
        return cur

    def _walk(start_i: int, end_lim: int, prefix: str, target_ind: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            s = lines[i].strip()
            if not s or s.startswith("#") or _CY_DECOR_RX.match(s):
                i += 1
                continue
            ind = _ind(i)
            if ind != target_ind:
                i += 1
                continue

            # Module/class triple-quoted docstring
            if not prefix and i <= 5 and (s.startswith('"""') or s.startswith("'''")):
                delim = s[:3]
                end_i = i
                if s.count(delim) == 1:
                    k = i + 1
                    while k < end_lim and delim not in lines[k]:
                        k += 1
                    end_i = min(k, end_lim - 1)
                events.append(_mk(lines, path, i, end_i, "doc", unique("__doc__", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            if not prefix and _CY_IMP_RX.match(s):
                st = _attach_cy_leading(i, floor, target_ind, allow_blank=not events)
                end_i = i
                j = i + 1
                while j < end_lim:
                    js = lines[j].strip()
                    if not js or js.startswith("#"):
                        j += 1
                        continue
                    if _ind(j) == target_ind and _CY_IMP_RX.match(js):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            if _CY_EXTERN_RX.match(s):
                st = _attach_cy_leading(i, floor, target_ind)
                end_i = _block_end(i, end_lim, ind)
                m_hdr = re.search(r"""["']([^"']+)["']""", s)
                nm = "extern_" + re.sub(r"[^A-Za-z0-9_]+", "_", m_hdr.group(1)).strip("_") if m_hdr else "extern"
                events.append(_mk(lines, path, st, end_i, "class", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _CY_CLS_RX.match(s)
            if mc:
                cname = mc.group(1)
                qname = f"{prefix}{cname}"
                st = _attach_cy_leading(i, floor, target_ind)
                close_l = _block_end(i, end_lim, ind)
                if s.rstrip().endswith(":") and close_l > i:
                    inner_ind = next(
                        (_ind(k) for k in range(i + 1, close_l + 1) if lines[k].strip() and not lines[k].strip().startswith("#")),
                        None,
                    )
                    has_fns = inner_ind is not None and any(
                        _ind(k) == inner_ind and _CY_FN_RX.match(lines[k].strip())
                        for k in range(i + 1, close_l + 1)
                    )
                    if has_fns and inner_ind is not None:
                        hdr_idx = len(events)
                        sym = unique(qname, i + 1)
                        events.append(_mk(lines, path, st, close_l, "class", sym, b, _sig_from_line(lines[i])))
                        _walk(i + 1, close_l + 1, f"{qname}.", inner_ind)
                        if len(events) > hdr_idx + 1:
                            hdr_end = max(st, events[hdr_idx + 1].start_line - 2)
                            events[hdr_idx] = _mk(lines, path, st, hdr_end, "class", sym, b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                        floor = close_l + 1
                        i = floor
                        continue
                events.append(_mk(lines, path, st, close_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            mf = _CY_FN_RX.match(s)
            if mf:
                st = _attach_cy_leading(i, floor, target_ind)
                # Close multi-line signatures up to 60 lines (e.g. QuantLib/pyql Cython ctors)
                has_colon = s.split("#", 1)[0].rstrip().endswith(":")
                if not has_colon:
                    pd = 0
                    for ck in range(i, min(i + 60, end_lim)):
                        cc = lines[ck].split("#", 1)[0]
                        pd += cc.count("(") - cc.count(")") + cc.count("[") - cc.count("]")
                        if pd <= 0:
                            has_colon = cc.rstrip().endswith(":")
                            break
                end_i = _block_end(i, end_lim, ind) if has_colon else i
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mt = _CY_CTYPE_RX.match(s)
            if mt:
                st = _attach_cy_leading(i, floor, target_ind)
                end_i = _block_end(i, end_lim, ind) if s.rstrip().endswith(":") else i
                events.append(_mk(lines, path, st, end_i, "type", unique(f"{prefix}{mt.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            # Top-level const / cdef variable / assignment
            if not prefix and (s.startswith("cdef ") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", s)):
                st = _attach_cy_leading(i, floor, target_ind)
                end_i = i
                pdepth = 0
                for j in range(i, end_lim):
                    code = lines[j].split("#", 1)[0]
                    pdepth += code.count("(") - code.count(")") + code.count("[") - code.count("]") + code.count("{") - code.count("}")
                    end_i = j
                    if pdepth <= 0 and not code.rstrip().endswith("\\"):
                        break
                m_nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*=", s) or re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", s)
                nm = m_nm.group(1) if m_nm else "decl"
                kind = "block" if (end_i - st >= 25) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)


# =============================================================================
# 2. Circom (.circom — Zero-Knowledge SNARK Arithmetic Circuits)
# =============================================================================

_CIR_IMP_RX = re.compile(r"^\s*(?:pragma\s+circom|include\b)")
_CIR_TPL_RX = re.compile(r"^\s*(?:template|bus)\s+(?:parallel\s+)?([A-Za-z_][A-Za-z0-9_]*)")
_CIR_FN_RX = re.compile(r"^\s*function\s+([A-Za-z_][A-Za-z0-9_]*)")
_CIR_MAIN_RX = re.compile(r"^\s*component\s+main\b")


def extract_circom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Circom (`.circom`): `pragma`/`include`, `template`/`bus`, `function`, `component main`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}", ";"):
            i += 1
            continue

        if _CIR_IMP_RX.match(ms):
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _CIR_IMP_RX.match(jm):
                    _, end_i, _ = _find_open_brace_or_semi(masked, j, n)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mt = _CIR_TPL_RX.match(ms)
        if mt:
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "class", unique(mt.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _CIR_FN_RX.match(ms)
        if mf:
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _CIR_MAIN_RX.match(ms):
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "const", unique("main", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_c_doc_blank(lines, i, floor)
        _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
        events.append(_mk(lines, path, st, end_i, "const", unique("decl", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 3. Stan (.stan — Probabilistic Bayesian MCMC Statistical Modeling)
# =============================================================================

_STAN_BLK_RX = re.compile(
    r"^\s*(functions|data|transformed\s+data|parameters|transformed\s+parameters|model|generated\s+quantities)\b"
)
_STAN_FN_RX = re.compile(r"^\s*(?:void|[A-Za-z_][A-Za-z0-9_\[\], ]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_STAN_INC_RX = re.compile(r"^\s*#include\b")


def extract_stan_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Stan (`.stan`): `functions` container (with inner functions), `data`, `parameters`, `model`, `generated quantities`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_funcs(start_i: int, end_lim: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";"):
                i += 1
                continue
            mf = _STAN_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_blank(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_i, "method", unique(f"functions.{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            i += 1

    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}", ";"):
            i += 1
            continue

        if _STAN_INC_RX.match(ms):
            st = _attach_c_doc_blank(lines, i, floor)
            events.append(_mk(lines, path, st, i, "imports", unique("include", i + 1), b, _sig_from_line(lines[i])))
            floor = i + 1
            i = floor
            continue

        mb = _STAN_BLK_RX.match(ms)
        if mb:
            st = _attach_c_doc_blank(lines, i, floor)
            bname = re.sub(r"\s+", "_", mb.group(1))
            open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, n)
            if has_b and bname == "functions" and close_l > open_l + 1:
                events.append(
                    _mk(lines, path, st, open_l, "class", unique(bname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                )
                _walk_funcs(open_l + 1, close_l)
            else:
                events.append(_mk(lines, path, st, close_l, "class", unique(bname, i + 1), b, _sig_from_line(lines[i])))
            floor = close_l + 1
            i = floor
            continue

        # Standalone Stan function library (included via `#include`)
        mf = _STAN_FN_RX.match(ms)
        if mf:
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. FAUST (.dsp — Functional Audio Stream DSP Compiler Language)
# =============================================================================

_FAUST_IMP_RX = re.compile(r"^\s*(?:declare\b|import\s*\(|component\s*\(|library\s*\()")
_FAUST_DEF_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*=")


def extract_faust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """FAUST DSP (`.dsp`): `declare`/`import(...)`, DSP signal definitions `name(args) = expr;`, `process = ...;`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _faust_semi(start_i: int) -> int:
        depth = 0
        for k in range(start_i, n):
            for ch in masked[k]:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth = max(0, depth - 1)
                elif ch == ";" and depth == 0:
                    return k
        return n - 1

    while i < n:
        ms = masked[i].strip()
        if not ms or ms == ";":
            i += 1
            continue

        if _FAUST_IMP_RX.match(ms):
            st = _attach_c_doc_blank(lines, i, floor)
            end_i = _faust_semi(i)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _FAUST_IMP_RX.match(jm):
                    end_i = _faust_semi(j)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _FAUST_DEF_RX.match(ms)
        if md:
            st = _attach_c_doc_blank(lines, i, floor)
            end_i = _faust_semi(i)
            nm = md.group(1)
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_c_doc_blank(lines, i, floor)
        end_i = _faust_semi(i)
        events.append(_mk(lines, path, st, end_i, "const", unique("expr", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 5. YANG (.yang — IETF RFC 7950 Network Data Modeling Language)
# =============================================================================

_YANG_MOD_RX = re.compile(r"^\s*(module|submodule)\s+([A-Za-z_][A-Za-z0-9_.-]*)")
_YANG_IMP_RX = re.compile(r"^\s*(?:import|include|namespace|prefix|yang-version|belongs-to|organization|contact|revision)\b")
_YANG_DECL_RX = re.compile(
    r"^\s*(typedef|grouping|container|list|leaf|leaf-list|choice|rpc|action|notification|augment|identity|feature|extension|deviation)\s+"
    r"([A-Za-z0-9_.:/-]+|\"[^\"]+\")"
)


def extract_yang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """YANG (`.yang`): `module`/`submodule` container, `import`/`revision` headers, `typedef`/`grouping`/`container`/`list`/`rpc`/`augment`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth_lvl: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";"):
                i += 1
                continue

            mm = _YANG_MOD_RX.match(ms)
            if mm and not prefix:
                st = _attach_c_doc_blank(lines, i, floor)
                mname = re.sub(r"[^A-Za-z0-9_]+", "_", mm.group(2)).strip("_")
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b and close_l > open_l + 1:
                    events.append(
                        _mk(lines, path, st, open_l, "class", unique(mname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                    )
                    _walk(open_l + 1, close_l, f"{mname}.", depth_lvl + 1)
                else:
                    events.append(_mk(lines, path, st, close_l, "class", unique(mname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            if _YANG_IMP_RX.match(ms):
                st = _attach_c_doc_blank(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _YANG_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}meta", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _YANG_DECL_RX.match(ms)
            if md:
                st = _attach_c_doc_blank(lines, i, floor)
                kw = md.group(1)
                raw_nm = md.group(2).strip('"')
                nm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_")[:40] or kw
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "type" if kw in ("typedef", "identity", "feature") else ("func" if kw in ("rpc", "action", "notification") else "class")
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
            events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}stmt", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor

    _walk(0, n, "", 0)
    return tuple(events)
