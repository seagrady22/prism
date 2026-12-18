"""Skeleton extractors for Tier-27 universal OSS languages (stdlib only):
Metal Shading Language (`.metal`), Janet (`.janet`), Wren (`.wren`),
ActionScript 3 (`.as`), and Factor (`.factor`).

Expands Prism v7.4 to 121 universal languages (100% Python stdlib, zero external deps).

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
    "extract_metal_skeleton",
    "extract_janet_skeleton",
    "extract_wren_skeleton",
    "extract_actionscript_skeleton",
    "extract_factor_skeleton",
]


# =============================================================================
# 1. Metal Shading Language (.metal — Apple GPU Compute & Graphics Shaders)
# =============================================================================

_MTL_IMP_RX = re.compile(r"^\s*(?:#\s*(?:include|pragma)\b|using\s+namespace\b)")
_MTL_DEF_RX = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_MTL_NS_RX = re.compile(r"^\s*namespace\s+([A-Za-z_][A-Za-z0-9_:]*)?\s*\{?")
_MTL_TYPE_RX = re.compile(r"^\s*(?:template\s*<[^>]*>\s*)?(?:typedef\s+)?(?:struct|class|enum(?:\s+class)?|union)(?:\s+([A-Za-z_][A-Za-z0-9_]*))?\s*(?:\{|:|;|$)")
_MTL_FN_RX = re.compile(
    r"^\s*(?:template\s*<[^>]*>\s*)?"
    r"(?:(?:\[\[[^\]]*\]\]|kernel|vertex|fragment|visible|stitchable|static|inline|constexpr|constant|device|thread|threadgroup|metal::[A-Za-z_][A-Za-z0-9_]*|[A-Z_][A-Z0-9_]*)\s+)*"
    r"(?:const\s+|unsigned\s+|signed\s+|struct\s+|typename\s+)*"
    r"[A-Za-z_][A-Za-z0-9_:<>,\s*&]*?\b([A-Za-z_~][A-Za-z0-9_]*)\s*\("
)
_MTL_CONST_RX = re.compile(
    r"^\s*(?:(?:static|constant|constexpr|const|device|threadgroup|[A-Z_][A-Z0-9_]*)\s+)+"
    r"(?:[A-Za-z_][A-Za-z0-9_:<>*&]*\s+)*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])*\s*="
)
_MTL_SKIP_FN = frozenset({"if", "for", "while", "switch", "return", "sizeof", "alignof", "static_assert", "decltype"})


def extract_metal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Metal Shading Language (`.metal`): `#include`/`using namespace`, `struct`/`class`, `kernel`/`vertex`/`fragment` shaders."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_mtl_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.startswith(("template", "[[")) and not prev.endswith((";", "}")):
                st -= 1
                st = _attach_c_doc_ml(lines, st, fl)
                continue
            break
        return st

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if _MTL_IMP_RX.match(lines[i]):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    if not masked[j].strip():
                        j += 1; continue
                    if _MTL_IMP_RX.match(lines[j]):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _MTL_DEF_RX.match(lines[i])
            if md:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                while end_i + 1 < end_lim and lines[end_i].rstrip().endswith("\\"):
                    end_i += 1
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{md.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            if lines[i].lstrip().startswith("#"):
                i += 1
                continue

            # Skip standalone `template <...>` or `[[...]]` attribute lines so they attach to decl below
            if (ms.startswith("template") and "{" not in ms and ";" not in ms and "(" not in ms) or (ms.startswith("[[") and ms.endswith("]]")):
                i += 1
                continue

            mns = _MTL_NS_RX.match(ms)
            if mns:
                open_idx, end_i, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b and end_i > open_idx + 1:
                    nm = mns.group(1) or "anon"
                    st = _attach_c_doc_ml(lines, i, floor)
                    sym = unique(f"{prefix}{nm}", i + 1)
                    before = len(events)
                    _walk(open_idx + 1, end_i, f"{sym}.")
                    if len(events) > before:
                        head_end = max(open_idx, events[before].start_line - 2)
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue

            mt = _MTL_TYPE_RX.match(ms)
            if mt:
                st = _attach_mtl_doc(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                nm = mt.group(1)
                if not nm:
                    m_alias = re.search(r"\}\s*([A-Za-z_][A-Za-z0-9_]*)\s*;", masked[end_i])
                    nm = m_alias.group(1) if m_alias else f"anon_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "class", unique(f"{prefix}{nm}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _MTL_CONST_RX.match(ms)
            if mc and "(" not in ms.split("=", 1)[0]:
                st = _attach_mtl_doc(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "block" if (end_i - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mc.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _MTL_FN_RX.match(ms)
            if mf and mf.group(1) not in _MTL_SKIP_FN and "=" not in ms.split("(", 1)[0]:
                _, end_i, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b:
                    st = _attach_mtl_doc(i, floor)
                    events.append(_mk(lines, path, st, end_i, "func", unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. Janet (.janet — Functional / Imperative Lisp)
# =============================================================================

_JANET_HEAD_RX = re.compile(r"^\s*\(\s*([A-Za-z0-9_?!*+/<>=.-]+)(?:\s+([A-Za-z0-9_?!*+/<>=.:-]+))?")
_JANET_IMP_KW = frozenset({"import", "use"})
_JANET_FN_KW = frozenset({"defn", "defn-", "defmacro", "defmacro-", "varfn", "defglobal"})
_JANET_CONST_KW = frozenset({"def", "def-", "var", "var-", "defdyn"})


def _mask_janet_lines(lines: Sequence[str]) -> list[str]:
    """Mask Janet `#` comments, `"..."` strings, and `` `...` `` long strings."""
    out: list[str] = []
    in_dq = False
    long_ticks = 0
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if long_ticks:
                if ch == "`":
                    k = i
                    while k < n and line[k] == "`":
                        k += 1
                    cnt = k - i
                    buf.append(" " * cnt)
                    i = k
                    if cnt >= long_ticks:
                        long_ticks = 0
                else:
                    buf.append(" "); i += 1
                continue
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  "); i += 2
                elif ch == '"':
                    buf.append(" "); i += 1; in_dq = False
                else:
                    buf.append(" "); i += 1
                continue
            if ch == "#":
                buf.append(" " * (n - i)); break
            if ch == '"':
                buf.append(" "); i += 1; in_dq = True; continue
            if ch == "`":
                k = i
                while k < n and line[k] == "`":
                    k += 1
                long_ticks = k - i
                buf.append(" " * long_ticks)
                i = k
                continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def _find_matching_paren(masked: Sequence[str], start_i: int, n: int) -> int:
    depth = 0
    started = False
    for j in range(start_i, n):
        for ch in masked[j]:
            if ch == "(":
                depth += 1
                started = True
            elif ch == ")":
                depth -= 1
                if started and depth <= 0:
                    return j
    return n - 1


def extract_janet_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Janet (`.janet`): `(import/use)`, `(defn/defmacro/varfn)`, `(def/var/defdyn)`, and top-level forms."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_janet_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        mh = _JANET_HEAD_RX.match(ms)
        if mh:
            kw, arg = mh.group(1), mh.group(2) or ""
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_matching_paren(masked, i, n)
            if kw in _JANET_IMP_KW:
                j = end_i + 1
                while j < n:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    jmh = _JANET_HEAD_RX.match(jm)
                    if jmh and jmh.group(1) in _JANET_IMP_KW:
                        end_i = _find_matching_paren(masked, j, n)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            elif kw in _JANET_FN_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"{kw}_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            elif kw in _JANET_CONST_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"{kw}_L{i + 1}"
                kind = "block" if (end_i - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            else:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{kw}_{arg}" if arg else kw).strip("_") or f"form_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Wren (.wren — Fiber-Based Embeddable Scripting Language)
# =============================================================================

_WREN_IMP_RX = re.compile(r"^\s*import\s+")
_WREN_CLS_RX = re.compile(r"^\s*(?:foreign\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)")
_WREN_METHOD_RX = re.compile(
    r"^\s*(?:(?:foreign|static|construct)\s+)*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\)|=\s*\([^)]*\))?\s*\{"
)
_WREN_OP_RX = re.compile(r"^\s*(?:static\s+)?(\[[^\]]*\]|[+\-*/%<>!=&|^~]+)\s*(?:\([^)]*\))?\s*\{")
_WREN_FOREIGN_M_RX = re.compile(r"^\s*foreign\s+(?:static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?")
_WREN_VAR_RX = re.compile(r"^\s*var\s+([A-Za-z_][A-Za-z0-9_]*)\s*=")
_WREN_SKIP_M = frozenset({"if", "for", "while", "else", "return"})


def _mask_wren_lines(lines: Sequence[str]) -> list[str]:
    """Mask Wren `//` comments, nested `/* /* */ */` block comments, and `"..."` strings."""
    out: list[str] = []
    blk_depth = 0
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if blk_depth:
                if line.startswith("/*", i):
                    blk_depth += 1; buf.append("  "); i += 2
                elif line.startswith("*/", i):
                    blk_depth -= 1; buf.append("  "); i += 2
                else:
                    buf.append(" "); i += 1
                continue
            if in_dq:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  "); i += 2
                elif line[i] == '"':
                    in_dq = False; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith("//", i):
                buf.append(" " * (n - i)); break
            if line.startswith("/*", i):
                blk_depth = 1; buf.append("  "); i += 2; continue
            if line[i] == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def extract_wren_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Wren (`.wren`): `import`, `class`/`foreign class` containers with nested methods, and `var` bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_wren_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _WREN_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _WREN_IMP_RX.match(jm):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _WREN_CLS_RX.match(ms)
        if mc:
            nm = mc.group(1)
            st = _attach_c_doc_ml(lines, i, floor)
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_idx = i
            sym = unique(nm, i + 1)
            if open_idx >= 0 and end_idx > open_idx + 1:
                before = len(events)
                m_floor = open_idx + 1
                k = open_idx + 1
                while k < end_idx:
                    km = masked[k].strip()
                    if not km:
                        k += 1; continue
                    mm = _WREN_METHOD_RX.match(km)
                    if mm and mm.group(1) not in _WREN_SKIP_M:
                        mst = _attach_c_doc_ml(lines, k, m_floor)
                        _, mend = _find_matching_brace(masked, k, end_idx)
                        events.append(_mk(lines, path, mst, mend, "method", unique(f"{sym}.{mm.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                        m_floor = mend + 1
                        k = m_floor
                        continue
                    mop = _WREN_OP_RX.match(km)
                    if mop:
                        mst = _attach_c_doc_ml(lines, k, m_floor)
                        _, mend = _find_matching_brace(masked, k, end_idx)
                        events.append(_mk(lines, path, mst, mend, "method", unique(f"{sym}.op_L{k + 1}", k + 1), b, _sig_from_line(lines[k])))
                        m_floor = mend + 1
                        k = m_floor
                        continue
                    mfm = _WREN_FOREIGN_M_RX.match(km)
                    if mfm and "{" not in km:
                        mst = _attach_c_doc_ml(lines, k, m_floor)
                        events.append(_mk(lines, path, mst, k, "method", unique(f"{sym}.{mfm.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                        m_floor = k + 1
                        k = m_floor
                        continue
                    k += 1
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

        mv = _WREN_VAR_RX.match(ms)
        if mv:
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            if "{" in ms:
                _, end_i = _find_matching_brace(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "const", unique(mv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. ActionScript 3 (.as — ECMAScript-4 / Apache Royale / Starling)
# =============================================================================

_AS_PKG_RX = re.compile(r"^\s*package(?:\s+([A-Za-z_][A-Za-z0-9_.]*))?\s*\{?")
_AS_IMP_RX = re.compile(r"^\s*(?:import|use\s+namespace|include)\b")
_AS_CLS_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|protected|final|dynamic|mx_internal|override)\s+)*"
    r"(class|interface)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_AS_FN_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|protected|final|override|static|native|mx_internal|[A-Za-z_][A-Za-z0-9_]*)\s+)*"
    r"function\s+(?:(get|set)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_AS_VAR_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|protected|static|mx_internal|[A-Za-z_][A-Za-z0-9_]*)\s+)*"
    r"(const|var)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_actionscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ActionScript 3 (`.as`): `package`, `import`, `class`/`interface` containers with methods/getters/setters."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_as_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.startswith("[") and prev.endswith("]"):
                st -= 1
                st = _attach_c_doc_ml(lines, st, fl)
                continue
            break
        return st

    def _walk(start_i: int, end_lim: int, prefix: str, in_cls: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or (ms.startswith("[") and ms.endswith("]")):
                i += 1
                continue

            mp = _AS_PKG_RX.match(ms)
            if mp and not in_cls:
                open_idx, end_idx = _find_matching_brace(masked, i, end_lim)
                if open_idx >= 0 and end_idx > open_idx + 1:
                    _walk(open_idx + 1, end_idx, prefix, in_cls=False)
                    floor = end_idx + 1
                    i = floor
                    continue

            if _AS_IMP_RX.match(ms) and not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _AS_IMP_RX.match(jm):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _AS_CLS_RX.match(ms)
            if mc:
                nm = mc.group(2)
                st = _attach_as_doc(i, floor)
                open_idx, end_idx = _find_matching_brace(masked, i, end_lim)
                if open_idx < 0:
                    end_idx = i
                sym = unique(f"{prefix}{nm}", i + 1)
                if open_idx >= 0 and end_idx > open_idx + 1:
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

            mf = _AS_FN_RX.match(ms)
            if mf:
                acc, nm = mf.group(1), mf.group(2)
                full_nm = f"{acc}_{nm}" if acc else nm
                st = _attach_as_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method" if in_cls else "func", unique(f"{prefix}{full_nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mv = _AS_VAR_RX.match(ms)
            if mv:
                st = _attach_as_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mv.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. Factor (.factor — Concatenative Stack Programming Language)
# =============================================================================

_FAC_IMP_RX = re.compile(r"^\s*(USING:|IN:|FROM:|EXCLUDE:|QUALIFIED:|QUALIFIED-WITH:|RENAME:|USE:|UNUSE:)(?:\s|$)")
_FAC_SEMI_IMP = frozenset({"USING:", "FROM:", "EXCLUDE:"})
_FAC_TYPE_RX = re.compile(
    r"^\s*(TUPLE:|UNION:|MIXIN:|INTERSECTION:|SINGLETON:|SINGLETONS:|STRUCT:|C-STRUCT:|ENUM:|ERROR:|PREDICATE:)\s+([^\s;]+)"
)
_FAC_WORD_RX = re.compile(
    r"^\s*(::?|M::?|GENERIC#?:|MACRO:|MEMO:|SYNTAX:|HOOK:|METHOD:|FUNCTION:|TYPED::?|C:|MATH:|DEFER:)\s+([^\s(]+)(?:\s+([^\s(]+))?"
)
_FAC_CONST_RX = re.compile(r"^\s*(CONSTANT:|SYMBOL:|SYMBOLS:|VAR:|ALIAS:|SLOT:|SPECIALIZED-ARRAY:)\s+([^\s;]+)")
_FAC_SINGLE_LINE_TYPES = frozenset({"SINGLETON:", "C:", "DEFER:", "SYMBOL:", "VAR:", "ALIAS:", "IN:", "QUALIFIED:", "QUALIFIED-WITH:", "USE:", "UNUSE:", "RENAME:"})


def _mask_factor_lines(lines: Sequence[str]) -> list[str]:
    """Mask Factor `!` line comments (space-delimited) and `"..."` strings."""
    out: list[str] = []
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  "); i += 2
                elif ch == '"':
                    in_dq = False; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if ch == "!" and (i == 0 or line[i - 1].isspace()) and (i + 1 == n or line[i + 1].isspace()):
                buf.append(" " * (n - i)); break
            if ch == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def _find_factor_semi(masked: Sequence[str], start_i: int, n: int) -> int:
    """Find line containing standalone Factor `;` terminator token."""
    for j in range(start_i, n):
        toks = masked[j].split()
        if ";" in toks or any(t == ";" for t in toks):
            return j
    return n - 1


def _find_factor_balanced(masked: Sequence[str], start_i: int, n: int) -> int:
    """Find closing line of a Factor balanced `{ ... }` or `[ ... ]` literal starting on `start_i`."""
    d_brace = d_brack = 0
    started = False
    for j in range(start_i, n):
        for ch in masked[j]:
            if ch == "{":
                d_brace += 1; started = True
            elif ch == "}" and d_brace > 0:
                d_brace -= 1
            elif ch == "[":
                d_brack += 1; started = True
            elif ch == "]" and d_brack > 0:
                d_brack -= 1
        if started and d_brace == 0 and d_brack == 0:
            return j
    return start_i


def extract_factor_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Factor (`.factor`): `USING:`/`IN:`, `TUPLE:`/`STRUCT:`/`UNION:`, `:`/`M:`/`MACRO:`/`GENERIC:` word defs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_factor_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        mi = _FAC_IMP_RX.match(ms)
        if mi:
            st = _attach_leading_comments(lines, i, floor, ("!",))
            kw = mi.group(1)
            end_i = _find_factor_semi(masked, i, n) if kw in _FAC_SEMI_IMP else i
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                jmi = _FAC_IMP_RX.match(jm)
                if jmi:
                    end_i = _find_factor_semi(masked, j, n) if jmi.group(1) in _FAC_SEMI_IMP else j
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mt = _FAC_TYPE_RX.match(ms)
        if mt:
            kw, nm = mt.group(1), mt.group(2)
            st = _attach_leading_comments(lines, i, floor, ("!",))
            end_i = i if kw in _FAC_SINGLE_LINE_TYPES else _find_factor_semi(masked, i, n)
            clean_nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", nm).strip("_") or f"type_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "class", unique(clean_nm, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mw = _FAC_WORD_RX.match(ms)
        if mw:
            kw, nm1, nm2 = mw.group(1), mw.group(2), mw.group(3)
            st = _attach_leading_comments(lines, i, floor, ("!",))
            if kw in ("GENERIC:", "GENERIC#:", "C:", "DEFER:"):
                end_i = i
            else:
                end_i = _find_factor_semi(masked, i, n)
            raw_nm = f"{nm1}.{nm2}" if kw in ("M:", "M::", "METHOD:") and nm2 else nm1
            clean_nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw_nm).strip("_") or f"word_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "func", unique(clean_nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _FAC_CONST_RX.match(ms)
        if mc:
            kw, nm = mc.group(1), mc.group(2)
            st = _attach_leading_comments(lines, i, floor, ("!",))
            if kw in ("SYMBOLS:",):
                end_i = _find_factor_semi(masked, i, n)
            elif "{" in ms or "[" in ms:
                end_i = _find_factor_balanced(masked, i, n)
            else:
                end_i = i
            clean_nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", nm).strip("_") or f"const_L{i + 1}"
            kind = "block" if (end_i - st >= 30) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(clean_nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Top-level Factor script/test forms (`{ ... } [ ... ] unit-test`, top-level pipelines)
        if ms in ("<PRIVATE", "PRIVATE>"):
            i += 1
            continue
        st = _attach_leading_comments(lines, i, floor, ("!",))
        end_i = _find_factor_balanced(masked, i, n) if ("{" in ms or "[" in ms) else i
        # Continue across adjacent non-declaration script lines until a blank line or keyword declaration
        j = end_i + 1
        while j < n:
            jm = masked[j].strip()
            if not jm:
                break
            if jm in ("<PRIVATE", "PRIVATE>") or _FAC_IMP_RX.match(jm) or _FAC_TYPE_RX.match(jm) or _FAC_WORD_RX.match(jm) or _FAC_CONST_RX.match(jm):
                break
            end_i = _find_factor_balanced(masked, j, n) if ("{" in jm or "[" in jm) else j
            j = end_i + 1
        events.append(_mk(lines, path, st, end_i, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor
        continue

    return tuple(events)
