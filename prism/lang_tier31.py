"""Skeleton extractors for Tier-31 universal OSS languages (stdlib only):
CoffeeScript (`.coffee`), MoonScript (`.moon`), XQuery (`.xq`, `.xqy`, `.xquery`, `.xqm`, `.xql`),
ATS2 (`.dats`, `.sats`), and Ceylon (`.ceylon`).

Expands Prism v7.8 to 141 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_coffeescript_skeleton",
    "extract_moonscript_skeleton",
    "extract_xquery_skeleton",
    "extract_ats_skeleton",
    "extract_ceylon_skeleton",
]


def _indent_block_end(lines: Sequence[str], start_i: int, base_ind: int, end_lim: int, comment_pfx: str) -> int:
    """Find 0-based inclusive end line of an indentation-scoped block starting at `start_i`."""
    last = start_i
    for j in range(start_i + 1, end_lim):
        s = lines[j].strip()
        if not s:
            continue
        ind = len(lines[j]) - len(lines[j].lstrip(" \t"))
        if ind > base_ind:
            last = j
            continue
        if s.startswith(comment_pfx):
            # Only swallow comment if indented deeper than base
            break
        break
    return last


# =============================================================================
# 1. CoffeeScript (.coffee)
# =============================================================================

_CF_IMP_RX = re.compile(r"^(?:import\b|export\s+\*|.*=\s*require\s*[\(\s'\"])")
_CF_CLS_RX = re.compile(r"^(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][A-Za-z0-9_$.]*)")
_CF_METHOD_RX = re.compile(r"^\s*(@?[A-Za-z_$][A-Za-z0-9_$]*)\s*:\s*(?:\([^)]*\)\s*)?[-=]>")
_CF_FN_RX = re.compile(r"^(?:export\s+)?([A-Za-z_$][A-Za-z0-9_$.]*)\s*=\s*(?:async\s+)?(?:\([^)]*\)\s*)?[-=]>")
_CF_ASSIGN_RX = re.compile(r"^(?:export\s+(?:default\s+)?)?([A-Za-z_$][A-Za-z0-9_$.]*)\s*=")


def extract_coffeescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CoffeeScript (`.coffee`): `import`/`require`, `class` containers with methods, `->`/`=>` functions, top-level assigns."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_cf_doc(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, ("#",))
        return st

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            if s.startswith("###") and s.count("###") == 1:
                i += 1
                while i < n and "###" not in lines[i]:
                    i += 1
            i += 1
            continue
        if ln[0].isspace():
            i += 1
            continue

        if _CF_IMP_RX.match(s) and "->" not in s and "=>" not in s:
            st = _attach_cf_doc(i, floor)
            end_i = _indent_block_end(lines, i, 0, n, "#")
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1; continue
                if not lines[j][0].isspace() and _CF_IMP_RX.match(js) and "->" not in js and "=>" not in js:
                    end_i = _indent_block_end(lines, j, 0, n, "#")
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        mc = _CF_CLS_RX.match(s)
        if mc:
            nm = mc.group(1)
            st = _attach_cf_doc(i, floor)
            end_i = _indent_block_end(lines, i, 0, n, "#")
            sym = unique(nm, i + 1)
            # Extract methods at minimal inner indent
            inner_inds = [
                len(lines[k]) - len(lines[k].lstrip(" \t"))
                for k in range(i + 1, end_i + 1)
                if lines[k].strip() and not lines[k].lstrip().startswith("#")
            ]
            min_ind = min(inner_inds) if inner_inds else 2
            before = len(events)
            m_floor = i + 1
            k = i + 1
            while k <= end_i:
                ks = lines[k].strip()
                if not ks or ks.startswith("#"):
                    k += 1; continue
                kind_ind = len(lines[k]) - len(lines[k].lstrip(" \t"))
                if kind_ind == min_ind:
                    mm = _CF_METHOD_RX.match(lines[k])
                    if mm:
                        mst = _attach_cf_doc(k, m_floor)
                        mend = _indent_block_end(lines, k, min_ind, end_i + 1, "#")
                        mnm = mm.group(1).lstrip("@")
                        events.append(_mk(lines, path, mst, mend, "method", unique(f"{sym}.{mnm}", k + 1), b, _sig_from_line(lines[k])))
                        m_floor = mend + 1
                        k = m_floor
                        continue
                k += 1
            if len(events) > before:
                head_end = max(i, events[before].start_line - 2)
                while head_end > i and not lines[head_end].strip():
                    head_end -= 1
                if head_end >= st and head_end < events[before].start_line - 1:
                    events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(ln), container_end_line=end_i + 1))
            else:
                events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        mf = _CF_FN_RX.match(s)
        if mf:
            st = _attach_cf_doc(i, floor)
            end_i = _indent_block_end(lines, i, 0, n, "#")
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        ma = _CF_ASSIGN_RX.match(s)
        if ma:
            st = _attach_cf_doc(i, floor)
            end_i = _indent_block_end(lines, i, 0, n, "#")
            kind = "block" if (end_i - st >= 30) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(ma.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        # Top-level CoffeeScript expression / export block
        st = _attach_cf_doc(i, floor)
        end_i = _indent_block_end(lines, i, 0, n, "#")
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(ln)))
        floor = end_i + 1
        i = floor
        continue

    return tuple(events)


# =============================================================================
# 2. MoonScript (.moon — Whitespace-Significant Compile-to-Lua)
# =============================================================================

_MN_IMP_RX = re.compile(r"^(?:import\b|export\s+[A-Za-z_][A-Za-z0-9_,\s]*$|.*=\s*require\b)")
_MN_CLS_RX = re.compile(r"^(?:export\s+|local\s+)?class\s+([A-Za-z_][A-Za-z0-9_.]*)")
_MN_METHOD_RX = re.compile(r"^\s*(@?[A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:\([^)]*\)\s*)?[-=]>")
_MN_FN_RX = re.compile(r"^(?:export\s+|local\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*=\s*(?:\([^)]*\)\s*)?[-=]>")
_MN_ASSIGN_RX = re.compile(r"^(?:export\s+|local\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*=")


def extract_moonscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """MoonScript (`.moon`): `import`/`require`, `class` containers with `:` methods, `->`/`=>` functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("--"):
            i += 1
            continue
        if ln[0].isspace():
            i += 1
            continue

        if _MN_IMP_RX.match(s) and "->" not in s and "=>" not in s:
            st = _attach_leading_comments(lines, i, floor, ("--",))
            end_i = _indent_block_end(lines, i, 0, n, "--")
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("--"):
                    j += 1; continue
                if not lines[j][0].isspace() and _MN_IMP_RX.match(js) and "->" not in js and "=>" not in js:
                    end_i = _indent_block_end(lines, j, 0, n, "--")
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        mc = _MN_CLS_RX.match(s)
        if mc:
            nm = mc.group(1)
            st = _attach_leading_comments(lines, i, floor, ("--",))
            end_i = _indent_block_end(lines, i, 0, n, "--")
            sym = unique(nm, i + 1)
            inner_inds = [
                len(lines[k]) - len(lines[k].lstrip(" \t"))
                for k in range(i + 1, end_i + 1)
                if lines[k].strip() and not lines[k].lstrip().startswith("--")
            ]
            min_ind = min(inner_inds) if inner_inds else 2
            before = len(events)
            m_floor = i + 1
            k = i + 1
            while k <= end_i:
                ks = lines[k].strip()
                if not ks or ks.startswith("--"):
                    k += 1; continue
                kind_ind = len(lines[k]) - len(lines[k].lstrip(" \t"))
                if kind_ind == min_ind:
                    mm = _MN_METHOD_RX.match(lines[k])
                    if mm:
                        mst = _attach_leading_comments(lines, k, m_floor, ("--",))
                        mend = _indent_block_end(lines, k, min_ind, end_i + 1, "--")
                        mnm = mm.group(1).lstrip("@")
                        events.append(_mk(lines, path, mst, mend, "method", unique(f"{sym}.{mnm}", k + 1), b, _sig_from_line(lines[k])))
                        m_floor = mend + 1
                        k = m_floor
                        continue
                k += 1
            if len(events) > before:
                head_end = max(i, events[before].start_line - 2)
                while head_end > i and not lines[head_end].strip():
                    head_end -= 1
                if head_end >= st and head_end < events[before].start_line - 1:
                    events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(ln), container_end_line=end_i + 1))
            else:
                events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        mf = _MN_FN_RX.match(s)
        if mf:
            st = _attach_leading_comments(lines, i, floor, ("--",))
            end_i = _indent_block_end(lines, i, 0, n, "--")
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        ma = _MN_ASSIGN_RX.match(s)
        if ma:
            st = _attach_leading_comments(lines, i, floor, ("--",))
            end_i = _indent_block_end(lines, i, 0, n, "--")
            kind = "block" if (end_i - st >= 30) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(ma.group(1), i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_leading_comments(lines, i, floor, ("--",))
        end_i = _indent_block_end(lines, i, 0, n, "--")
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(ln)))
        floor = end_i + 1
        i = floor
        continue

    return tuple(events)


# =============================================================================
# 3. XQuery (.xq, .xqy, .xquery, .xqm, .xql — W3C Functional XML/JSON Query)
# =============================================================================

_XQ_IMP_RX = re.compile(r"^\s*(?:xquery\s+version|module\s+namespace|import\s+(?:module|schema)|declare\s+(?:namespace|default|boundary-space|base-uri|construction|ordering|copy-namespaces|decimal-format|option))\b")
_XQ_FN_RX = re.compile(r"^\s*declare\s+(?:(?:%[^\s(]+(?:\([^)]*\))?|updating|private|public)\s+)*function\s+([A-Za-z_][A-Za-z0-9_.:-]*)\s*\(")
_XQ_VAR_RX = re.compile(r"^\s*declare\s+(?:(?:%[^\s(]+(?:\([^)]*\))?|private|public)\s+)*variable\s+\$([A-Za-z_][A-Za-z0-9_.:-]*)")


def _mask_xquery_lines(lines: Sequence[str]) -> list[str]:
    """Mask XQuery nested `(: ... :)` comments and quoted strings."""
    out: list[str] = []
    blk = 0
    in_q = ""
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if blk:
                if line.startswith("(:", i):
                    blk += 1; buf.append("  "); i += 2
                elif line.startswith(":)", i):
                    blk -= 1; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if in_q:
                if line[i] == in_q:
                    if i + 1 < n and line[i + 1] == in_q:
                        buf.append("  "); i += 2
                    else:
                        in_q = ""; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith("(:", i):
                blk = 1; buf.append("  "); i += 2; continue
            if line[i] in ('"', "'"):
                in_q = line[i]; buf.append(" "); i += 1; continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def _attach_xq_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    while st > floor:
        prev = lines[st - 1].strip()
        if not prev:
            break
        if prev.endswith(":)"):
            k = st - 1
            while k >= floor and "(:" not in lines[k]:
                k -= 1
            if k >= floor and lines[k].lstrip().startswith("(:"):
                st = k
                continue
        break
    return st


def extract_xquery_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """XQuery (`.xq`, `.xqy`, `.xquery`, `.xqm`, `.xql`): prolog imports, `declare function`, `declare variable`, main query."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_xquery_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _find_xq_decl_end(start_i: int) -> int:
        d_cu = d_pa = d_br = 0
        for j in range(start_i, n):
            for ch in masked[j]:
                if ch == "{": d_cu += 1
                elif ch == "}" and d_cu > 0: d_cu -= 1
                elif ch == "(": d_pa += 1
                elif ch == ")" and d_pa > 0: d_pa -= 1
                elif ch == "[": d_br += 1
                elif ch == "]" and d_br > 0: d_br -= 1
                elif ch == ";" and d_cu == 0 and d_pa == 0 and d_br == 0:
                    return j
        return n - 1

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _XQ_IMP_RX.match(ms):
            st = _attach_xq_doc(lines, i, floor)
            end_i = _find_xq_decl_end(i)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _XQ_IMP_RX.match(jm):
                    end_i = _find_xq_decl_end(j)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Multi-line `declare\n  %rest:path(...) function ...` — join up to 4 lines to match header
        look = " ".join(masked[k].strip() for k in range(i, min(n, i + 6)) if masked[k].strip())
        if ms.startswith("declare"):
            mf = _XQ_FN_RX.match(look)
            if mf:
                st = _attach_xq_doc(lines, i, floor)
                end_i = _find_xq_decl_end(i)
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mf.group(1)).strip("_") or f"fn_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            mv = _XQ_VAR_RX.match(look)
            if mv:
                st = _attach_xq_doc(lines, i, floor)
                end_i = _find_xq_decl_end(i)
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mv.group(1)).strip("_") or f"var_L{i + 1}"
                kind = "block" if (end_i - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

        # Main query body (FLWOR or expression after prolog)
        st = _attach_xq_doc(lines, i, floor)
        end_i = n - 1
        while end_i > i and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, "block", unique("main_query", i + 1), b, _sig_from_line(lines[i])))
        break

    return tuple(events)


# =============================================================================
# 4. ATS2 (.dats, .sats — Dependent & Linear Types Systems Language)
# =============================================================================

_ATS_IMP_RX = re.compile(r"^(?:#include\b|#define\b|staload\b|dynload\b|macdef\b|symintr\b|overload\b|infix[lr]?\b|prefix\b|postfix\b)")
_ATS_TYPE_RX = re.compile(r"^(?:extern\s+)?(sortdef|stadef|typedef|vtypedef|viewtypedef|abstype|absvtype|absvt@ype|abst@ype|datatype|datavtype|dataview|dataprop|absprop|absview|exception)\s+([A-Za-z_][A-Za-z0-9_']*)")
_ATS_FN_RX = re.compile(r"^(?:(?:extern|static|local)\s+)?(fun|fn|fnx|prfun|prfn|praxi|castfn|implement|primplement)\b(?:\s*\{[^}]*\})?(?:\s*<[^>]*>)?\s+([A-Za-z_][A-Za-z0-9_'$]*)")
_ATS_VAL_RX = re.compile(r"^(?:(?:extern|static)\s+)?(val|prval|var)\s+([A-Za-z_][A-Za-z0-9_']*)")


def extract_ats_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ATS2 (`.dats`, `.sats`): `staload`/`#include`, `datatype`/`vtypedef`, `fun`/`implement`/`praxi`, `%{ ... %}` C blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    # Scan top-level (col 0) declarations and inline C `%{ ... %}` blocks
    decls: list[tuple[int, str, str, int]] = []  # (start_idx, kind, name, fixed_end_or_-1)
    in_blk = False
    in_par = 0
    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if in_blk:
            if "*/" in ln:
                in_blk = False
            i += 1
            continue
        if in_par:
            if "*)" in ln:
                in_par = max(0, in_par - ln.count("*)"))
            i += 1
            continue
        if not s or s.startswith("//"):
            i += 1
            continue
        if s.startswith("/*") and "*/" not in s:
            in_blk = True; i += 1; continue
        if s.startswith("(*") and "*)" not in s:
            in_par = 1; i += 1; continue
        if ln.startswith("%{"):
            j = i + 1
            while j < n and not lines[j].startswith("%}"):
                j += 1
            end_c = min(j, n - 1)
            decls.append((i, "block", f"c_inline_L{i + 1}", end_c))
            i = end_c + 1
            continue
        if ln[0].isspace():
            i += 1
            continue
        if _ATS_IMP_RX.match(s):
            decls.append((i, "imports", "imports", -1))
        else:
            mt = _ATS_TYPE_RX.match(s)
            if mt:
                decls.append((i, "class", mt.group(2), -1))
            else:
                mf = _ATS_FN_RX.match(s)
                if mf:
                    decls.append((i, "func", mf.group(2), -1))
                else:
                    mv = _ATS_VAL_RX.match(s)
                    if mv:
                        decls.append((i, "const", mv.group(2), -1))
        i += 1

    if not decls:
        return ()

    events: list[SkeletonEvent] = []
    floor = 0
    idx = 0
    while idx < len(decls):
        li, kind, nm, fixed_end = decls[idx]
        st = _attach_c_doc_ml(lines, li, floor)
        if kind == "imports":
            # Coalesce consecutive import declarations
            last_idx = idx
            while last_idx + 1 < len(decls) and decls[last_idx + 1][1] == "imports":
                last_idx += 1
            end_i = (decls[last_idx + 1][0] - 1) if last_idx + 1 < len(decls) else (n - 1)
            while end_i > decls[last_idx][0] and (not lines[end_i].strip() or lines[end_i].lstrip().startswith(("//", "/*", "(*", "*"))):
                end_i -= 1
            events.append(_mk(lines, path, st, max(li, end_i), "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = max(li, end_i) + 1
            idx = last_idx + 1
            continue

        if fixed_end >= 0:
            end_i = fixed_end
        else:
            nxt_li = decls[idx + 1][0] if idx + 1 < len(decls) else n
            end_i = nxt_li - 1
            if idx + 1 < len(decls):
                nxt_st = _attach_c_doc_ml(lines, nxt_li, li + 1)
                end_i = nxt_st - 1
            while end_i > li and not lines[end_i].strip():
                end_i -= 1
        end_i = max(li, end_i)
        if kind == "const" and (end_i - st >= 30):
            kind = "block"
        events.append(_mk(lines, path, st, end_i, kind, unique(nm, li + 1), band or ("TYPES" if kind == "class" else b), _sig_from_line(lines[li])))
        floor = end_i + 1
        idx += 1

    return tuple(events)


# =============================================================================
# 5. Ceylon (.ceylon — Modular Statically-Typed JVM/JS Language)
# =============================================================================

_CEY_IMP_RX = re.compile(r"^\s*import\s+")
_CEY_CLS_RX = re.compile(
    r"^\s*(?:(?:shared|abstract|formal|default|actual|final|sealed|native|annotation)\s+)*"
    r"(class|interface|object|alias|module|package)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)
_CEY_FN_RX = re.compile(
    r"^\s*(?:(?:shared|formal|default|actual|static|native|suppressWarnings)\s+)*"
    r"(?:void|function|[A-Za-z_][A-Za-z0-9_<>,.?\[\]|&\s]*?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>\s*)?\("
)
_CEY_VAL_RX = re.compile(
    r"^\s*(?:(?:shared|formal|default|actual|variable|late|static)\s+)*"
    r"(?:value|[A-Za-z_][A-Za-z0-9_<>,.?\[\]|&]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|=>|;|\{)"
)
_CEY_SKIP_FN = frozenset({"if", "for", "while", "switch", "case", "try", "catch", "assert", "return", "throw", "else", "exists", "nonempty"})
_CEY_ANN_RX = re.compile(
    r"^\s*(?:shared|abstract|formal|default|actual|final|sealed|native|late|variable|annotation|"
    r"doc|by|license|see|deprecated|tagged|suppressWarnings|route|test|serializable)\b"
)


def _mask_ceylon_lines(lines: Sequence[str]) -> tuple[list[str], list[bool]]:
    """Mask Ceylon `//`, nested `/* ... */`, multi-line `\"\"\"...\"\"\"`, and multi-line `\"...\"` string literals.

    Returns `(masked_lines, is_docstr_line)` where `is_docstr_line[k]` is True when line `k`
    contains only a Ceylon string/docstring literal (or continuation thereof) and whitespace.
    """
    out: list[str] = []
    is_doc: list[bool] = []
    blk_depth = 0
    str_mode = ""  # '"""' or '"'
    for line in lines:
        buf: list[str] = []
        saw_str = False
        saw_code = False
        i, n = 0, len(line)
        while i < n:
            if blk_depth > 0:
                if line.startswith("/*", i):
                    blk_depth += 1; buf.append("  "); i += 2
                elif line.startswith("*/", i):
                    blk_depth -= 1; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if str_mode == '"""':
                saw_str = True
                if line.startswith('"""', i):
                    str_mode = ""; buf.append("   "); i += 3
                else:
                    buf.append(" "); i += 1
                continue
            if str_mode == '"':
                saw_str = True
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  "); i += 2
                elif line[i] == '"':
                    str_mode = ""; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith("//", i):
                buf.append(" " * (n - i))
                break
            if line.startswith("/*", i):
                blk_depth = 1; buf.append("  "); i += 2; continue
            if line.startswith('"""', i):
                str_mode = '"""'; saw_str = True; buf.append("   "); i += 3; continue
            if line[i] == '"':
                str_mode = '"'; saw_str = True; buf.append(" "); i += 1; continue
            if line[i] == "'":
                buf.append(" "); i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  "); i += 2
                    elif line[i] == "'":
                        buf.append(" "); i += 1; break
                    else:
                        buf.append(" "); i += 1
                saw_code = True
                continue
            if not line[i].isspace():
                saw_code = True
            buf.append(line[i]); i += 1
        out.append("".join(buf))
        is_doc.append((saw_str or bool(str_mode)) and not saw_code)
    return out, is_doc


def extract_ceylon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ceylon (`.ceylon`): `import`, `module`/`package`/`class`/`interface`/`object`/`alias` containers with docstrings & methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked, is_doc = _mask_ceylon_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_cey_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev_i = st - 1
            # Allow bridging a blank line inside/above docstring or annotation block
            if not lines[prev_i].strip():
                if prev_i > fl and (is_doc[prev_i - 1] or _CEY_ANN_RX.match(masked[prev_i - 1])):
                    prev_i -= 1
                else:
                    break
            if is_doc[prev_i]:
                st = prev_i
                continue
            pm = masked[prev_i].strip()
            if not pm:
                # Pure comment line
                st = _attach_c_doc_ml(lines, prev_i + 1, fl)
                if st == prev_i + 1:
                    break
                continue
            if _CEY_ANN_RX.match(pm) and not pm.endswith((";", "}")):
                st = prev_i
                continue
            # Multi-line annotation closing `)` (e.g. `by(\n  ...\n)`)
            if pm.endswith(")") and not pm.endswith((";", "}")):
                k = prev_i
                bal = 0
                found = -1
                while k >= fl:
                    for ch in reversed(masked[k]):
                        if ch == ")": bal += 1
                        elif ch == "(": bal -= 1
                    if bal <= 0:
                        if _CEY_ANN_RX.match(masked[k].strip()):
                            found = k
                        break
                    k -= 1
                if found >= 0:
                    st = found
                    continue
            break
        return st

    def _walk(start_i: int, end_lim: int, prefix: str, in_cls: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if _CEY_IMP_RX.match(ms) and not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _CEY_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _CEY_CLS_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_cey_doc(i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("class", "interface", "object") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_cls=True)
                    if len(events) > before:
                        head_end = max(open_idx, events[before].start_line - 2)
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    else:
                        events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _CEY_FN_RX.match(ms)
            if mf and mf.group(1) not in _CEY_SKIP_FN and "=" not in ms.split("(", 1)[0]:
                _, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b or "=>" in ms or ";" in ms:
                    st = _attach_cey_doc(i, floor)
                    events.append(_mk(lines, path, st, end_idx, "method" if in_cls else "func", unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_idx + 1
                    i = floor
                    continue

            mv = _CEY_VAL_RX.match(ms)
            if mv and mv.group(1) not in _CEY_SKIP_FN:
                st = _attach_cey_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mv.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)
