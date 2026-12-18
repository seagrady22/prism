"""Skeleton extractors for Tier-48 universal OSS languages (stdlib only):
ReasonML (`.re`), G-code CNC/3D-Printing (`.gcode`, `.ngc`),
GNU sed (`.sed`), GNU Texinfo (`.texi`), and GNU bc (`.bc`).

Expands Prism v9.5 to 226 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_reasonml_skeleton",
    "extract_gcode_skeleton",
    "extract_sed_skeleton",
    "extract_texinfo_skeleton",
    "extract_bc_skeleton",
]


def _attach_c_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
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
        if s.startswith("//") or s.startswith("[@"):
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
# 1. ReasonML (.re)
# =============================================================================

_RE_IMP_RX = re.compile(r"^\s*(?:open|include)\s+[A-Z][A-Za-z0-9_.]*")
_RE_MOD_RX = re.compile(r"^\s*module\s+(?:type\s+)?([A-Z][A-Za-z0-9_]*)")
_RE_TY_RX = re.compile(r"^\s*(?:type|exception)\s+([A-Za-z_][A-Za-z0-9_']*)")
_RE_LET_RX = re.compile(r"^\s*(?:let(?:\s+rec)?|external)\s+([a-z_][A-Za-z0-9_']*)")


def extract_reasonml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ReasonML (`.re`): `open`/`include`, `module` containers, `type`/`exception`, `let`/`external` bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []

    def _scan(lo: int, hi_excl: int, prefix: str) -> None:
        floor = lo
        i = lo
        while i < hi_excl:
            ml = masked[i].strip()
            if not ml or ml.startswith("[@"):
                i += 1
                continue

            if not prefix and _RE_IMP_RX.match(ml):
                st = _attach_c_doc_blank(lines, i, floor)
                en = i
                k = i + 1
                while k < hi_excl and (not masked[k].strip() or _RE_IMP_RX.match(masked[k].strip())):
                    if _RE_IMP_RX.match(masked[k].strip()):
                        en = k
                    k += 1
                events.append(_mk(lines, path, st, en, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = en + 1
                i = floor
                continue

            mm = _RE_MOD_RX.match(ml)
            if mm:
                mname = f"{prefix}.{mm.group(1)}" if prefix else mm.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                if has_b and close_l > open_l:
                    first_m = next(
                        (k for k in range(open_l + 1, close_l) if _RE_MOD_RX.match(masked[k].strip()) or _RE_TY_RX.match(masked[k].strip()) or _RE_LET_RX.match(masked[k].strip())),
                        None,
                    )
                    if first_m is not None:
                        hdr_end = max(open_l, _attach_c_doc_blank(lines, first_m, open_l + 1) - 1)
                        events.append(_mk(lines, path, st, hdr_end, "class", unique(mname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1))
                        _scan(hdr_end + 1, close_l, mname)
                        floor = close_l + 1
                        i = max(i + 1, floor)
                        continue
                events.append(_mk(lines, path, st, close_l, "class", unique(mname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

            mlt = _RE_LET_RX.match(ml)
            if mlt:
                lname = f"{prefix}.{mlt.group(1)}" if prefix else mlt.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                _, close_l, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                kind = "method" if prefix else "function"
                events.append(_mk(lines, path, st, close_l, kind, unique(lname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

            mt = _RE_TY_RX.match(ml)
            if mt:
                tname = f"{prefix}.{mt.group(1)}" if prefix else mt.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                _, close_l, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                events.append(_mk(lines, path, st, close_l, "type", unique(tname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

            i += 1

    _scan(0, n, "")
    if not events:
        events.append(_mk(lines, path, 0, n - 1, "module", unique("reason_unit", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 2. G-code CNC / 3D-Printing (.gcode, .ngc)
# =============================================================================

_GC_SUB_RX = re.compile(r"^\s*o<([^>]+)>\s*sub\b|^\s*(O\d+)\b", re.I)
_GC_ENDSUB_RX = re.compile(r"^\s*o<[^>]+>\s*endsub\b|^\s*M99\b", re.I)
_GC_LAYER_RX = re.compile(r"^\s*;\s*(?:LAYER:\s*\d+|TYPE:\s*\S+|MESH:\S+|BEGIN\b|END\b|FEATURE:\s*\S+)", re.I)


def extract_gcode_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """G-code / LinuxCNC (`.gcode`/`.ngc`): `o<name> sub ... endsub` / `O####` subroutines and slicer `;LAYER:`/`:TYPE:` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []

    # Check for CNC subroutines first
    subs = [(i, (m.group(1) or m.group(2))) for i, ln in enumerate(lines) if (m := _GC_SUB_RX.match(ln))]
    if subs:
        floor = 0
        for idx_s, (s_idx, sname) in enumerate(subs):
            st = s_idx
            k = s_idx - 1
            while k >= floor and (not lines[k].strip() or lines[k].strip().startswith((";", "("))):
                if lines[k].strip().startswith((";", "(")):
                    st = k
                k -= 1
            next_s = subs[idx_s + 1][0] if idx_s + 1 < len(subs) else n
            en = next_s - 1
            for j in range(s_idx + 1, next_s):
                if _GC_ENDSUB_RX.match(lines[j]):
                    en = j
                    break
            while en > s_idx and not lines[en].strip():
                en -= 1
            st = max(st, floor)
            events.append(_mk(lines, path, st, max(st, en), "function", unique(sname, s_idx + 1), b, _sig_from_line(lines[s_idx])))
            floor = max(st, en) + 1
    else:
        # Slicer / toolpath sections delimited by `;LAYER:` / `;TYPE:` markers
        markers = [i for i, ln in enumerate(lines) if _GC_LAYER_RX.match(ln)]
        if markers:
            if markers[0] > 0:
                events.append(_mk(lines, path, 0, markers[0] - 1, "imports", unique("header", 1), b, _sig_from_line(lines[0])))
            for idx_m, m_idx in enumerate(markers):
                next_m = markers[idx_m + 1] if idx_m + 1 < len(markers) else n
                en = next_m - 1
                while en > m_idx and not lines[en].strip():
                    en -= 1
                nm = re.sub(r"[^A-Za-z0-9_]+", "_", lines[m_idx].strip().lstrip(";").strip()).strip("_")[:48] or "section"
                events.append(_mk(lines, path, m_idx, max(m_idx, en), "block", unique(nm, m_idx + 1), b, _sig_from_line(lines[m_idx])))

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "block", unique("gcode_program", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 3. GNU sed (.sed)
# =============================================================================

_SED_LBL_RX = re.compile(r"^\s*:([A-Za-z0-9_.-]+)")


def extract_sed_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU sed (`.sed`): `:label` branch targets and top-level address/command blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []

    labels = [(i, m.group(1)) for i, ln in enumerate(lines) if (m := _SED_LBL_RX.match(ln))]
    if labels:
        def _attach_hash(idx: int, cur_floor: int) -> int:
            cur = idx
            k = idx - 1
            while k >= cur_floor:
                s = lines[k].strip()
                if not s:
                    k -= 1
                    continue
                if s.startswith("#"):
                    cur = k
                    k -= 1
                    continue
                break
            return cur

        first_st = _attach_hash(labels[0][0], 0)
        if first_st > 0:
            en = first_st - 1
            while en > 0 and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, 0, en, "function", unique("main", 1), b, _sig_from_line(lines[0])))
        floor = events[-1].end_line if events else 0
        for idx_l, (l_idx, lname) in enumerate(labels):
            st = max(floor, _attach_hash(l_idx, floor))
            next_l = labels[idx_l + 1][0] if idx_l + 1 < len(labels) else n
            en = (_attach_hash(next_l, l_idx + 1) - 1) if idx_l + 1 < len(labels) else n - 1
            while en > l_idx and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, max(st, en), "function", unique(lname, l_idx + 1), b, _sig_from_line(lines[l_idx])))
            floor = max(st, en) + 1
    else:
        events.append(_mk(lines, path, 0, n - 1, "function", unique("sed_script", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 4. GNU Texinfo (.texi)
# =============================================================================

_TEXI_NODE_RX = re.compile(r"^@(node|chapter|section|subsection|subsubsection|unnumbered|appendix|top|macro|deffn|defun)\s+(.+)$")


def extract_texinfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU Texinfo (`.texi`): `@node`/`@chapter`/`@section`/`@macro`/`@defun` structural divisions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []

    # Collect top-level structural markers (skipping `@section` immediately following `@node`)
    heads: list[tuple[int, str, str]] = []
    i = 0
    while i < n:
        m = _TEXI_NODE_RX.match(lines[i])
        if m:
            kw, rest = m.group(1), m.group(2).split(",", 1)[0].strip()
            if kw in ("macro", "deffn", "defun"):
                heads.append((i, "function", rest[:56]))
            else:
                # Collapse `@node Foo\n@chapter Foo` into one section starting at `@node`
                if kw != "node" and heads and heads[-1][0] == i - 1 and lines[i - 1].startswith("@node "):
                    i += 1
                    continue
                heads.append((i, "section", rest[:56]))
        i += 1

    if heads:
        if heads[0][0] > 0:
            en = heads[0][0] - 1
            while en > 0 and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, 0, en, "imports", unique("preamble", 1), b, _sig_from_line(lines[0])))
        for idx_h, (h_idx, kind, title) in enumerate(heads):
            next_h = heads[idx_h + 1][0] if idx_h + 1 < len(heads) else n
            en = next_h - 1
            while en > h_idx and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, h_idx, max(h_idx, en), kind, unique(title, h_idx + 1), b, _sig_from_line(lines[h_idx])))
    else:
        events.append(_mk(lines, path, 0, n - 1, "section", unique("texinfo_doc", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 5. GNU bc (.bc — Arbitrary-Precision Calculator Language)
# =============================================================================

_BC_DEF_RX = re.compile(r"^\s*define\s+(?:void\s+)?([a-z_][a-z0-9_]*)\s*\(")


def extract_bc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU bc (`.bc`): `define name(...) { ... }` arbitrary-precision math functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ml = masked[i].strip()
        if not ml or ml.startswith("#"):
            i += 1
            continue
        md = _BC_DEF_RX.match(ml)
        if md:
            st = _attach_c_doc_blank(lines, i, floor)
            # Also attach `#` comments right above
            while st > floor and lines[st - 1].strip().startswith("#"):
                st -= 1
            _, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            close_l = max(i, min(close_l, n - 1))
            events.append(_mk(lines, path, st, close_l, "function", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = close_l + 1
            i = max(i + 1, floor)
            continue
        i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "function", unique("bc_script", 1), b, _sig_from_line(lines[0])))
    elif floor < n:
        # Capture trailing top-level bc script body after `define ... { ... }` functions
        tail_st = -1
        tail_en = -1
        for k in range(floor, n):
            ml = masked[k].strip()
            if ml and not ml.startswith("#"):
                if tail_st < 0:
                    tail_st = k
                tail_en = k
        if tail_st >= 0:
            st = _attach_c_doc_blank(lines, tail_st, floor)
            while st > floor and lines[st - 1].strip().startswith("#"):
                st -= 1
            events.append(_mk(lines, path, st, tail_en, "function", unique("bc_main", tail_st + 1), b, _sig_from_line(lines[tail_st])))
    return tuple(events)
