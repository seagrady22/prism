"""Skeleton extractors for Tier-26 universal OSS languages (stdlib only):
Alloy (`.als`), Promela / Spin (`.pml`), Fish Shell (`.fish`),
Squirrel (`.nut`), and OpenCL C (`.cl`).

Expands Prism v7.3 to 116 universal languages (100% Python stdlib, zero external deps).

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
    "extract_alloy_skeleton",
    "extract_promela_skeleton",
    "extract_fish_skeleton",
    "extract_squirrel_skeleton",
    "extract_opencl_skeleton",
]


# =============================================================================
# 1. Alloy (.als — MIT Relational Formal Modeling)
# =============================================================================

_ALS_IMP_RX = re.compile(r"^\s*(?:module|open)\b")
_ALS_SIG_RX = re.compile(r"^\s*(?:(?:abstract|one|lone|some|var|private)\s+)*(sig|enum)\s+([A-Za-z_][A-Za-z0-9_']*)")
_ALS_DECL_RX = re.compile(r"^\s*(?:private\s+)?(pred|fun|fact|assert|check|run)\b(?:\s+(?:[A-Za-z_][A-Za-z0-9_']*\.)?([A-Za-z_][A-Za-z0-9_']*))?")


def _mask_alloy_lines(lines: Sequence[str]) -> list[str]:
    """Mask `--`, `//`, and `/* ... */` comments in Alloy."""
    out: list[str] = []
    in_blk = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if in_blk:
                if line.startswith("*/", i):
                    buf.append("  "); i += 2; in_blk = False
                else:
                    buf.append(" "); i += 1
                continue
            if line.startswith(("//", "--"), i):
                buf.append(" " * (n - i)); break
            if line.startswith("/*", i):
                buf.append("  "); i += 2; in_blk = True; continue
            buf.append(line[i]); i += 1
        out.append("".join(buf))
    return out


def _attach_als_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        prev = lines[st - 1].strip()
        if prev.startswith("--"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, floor)
            continue
        break
    return st


def extract_alloy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Alloy (`.als`): `module`/`open`, `sig`/`enum`, `pred`/`fun`/`fact`/`assert`/`check`/`run`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_alloy_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0
    seen_decl = False

    while i < n:
        ms = masked[i].strip()
        if not ms:
            if not seen_decl and lines[i].lstrip().startswith("/*"):
                j = i
                while j < n and "*/" not in lines[j]:
                    j += 1
                end_i = min(j, n - 1)
                if end_i + 1 >= n or not lines[end_i + 1].strip():
                    events.append(_mk(lines, path, i, end_i, "doc", unique("__doc__", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue
                i = end_i + 1
                continue
            i += 1
            continue

        if _ALS_IMP_RX.match(ms):
            seen_decl = True
            st = _attach_als_doc(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _ALS_IMP_RX.match(jm):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        msig = _ALS_SIG_RX.match(ms)
        if msig:
            seen_decl = True
            st = _attach_als_doc(lines, i, floor)
            open_idx, end_i = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_i = i
            events.append(_mk(lines, path, st, end_i, "class", unique(msig.group(2), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _ALS_DECL_RX.match(ms)
        if md:
            seen_decl = True
            kw, nm = md.group(1), md.group(2) or f"{md.group(1)}_L{i + 1}"
            st = _attach_als_doc(lines, i, floor)
            if kw in ("check", "run") and "{" not in masked[i]:
                end_i = i
            else:
                open_idx, end_i = _find_matching_brace(masked, i, n)
                if open_idx < 0:
                    end_i = i
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. Promela / Spin (.pml — Concurrency Model Checking)
# =============================================================================

_PML_IMP_RX = re.compile(r"^\s*#\s*(?:include|define)\b")
_PML_DECL_RX = re.compile(
    r"^\s*(?:active(?:\s*\[[^\]]*\])?\s+)?(proctype|init|never|trace|notrace|inline|ltl|typedef)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?"
)
_PML_VAR_RX = re.compile(r"^\s*(?:mtype|chan|bit|bool|byte|short|int|unsigned)\b")


def extract_promela_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Promela (`.pml`): `#include`/`#define`, `mtype`/`chan`, `proctype`/`init`/`inline`/`ltl`/`typedef`."""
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
        if not ms:
            i += 1
            continue

        if _PML_IMP_RX.match(lines[i]):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            kw = "imports" if "include" in lines[i] else "const"
            m_nm = re.match(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)", lines[i])
            nm = m_nm.group(1) if m_nm else "imports"
            events.append(_mk(lines, path, st, end_i, kw, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _PML_DECL_RX.match(ms)
        if md:
            kw, nm = md.group(1), md.group(2) or md.group(1)
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            kind = "class" if kw == "typedef" else "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), band or ("TYPES" if kind == "class" else b), _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _PML_VAR_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "const", unique(f"decl_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Fish Shell (.fish)
# =============================================================================

_FISH_FN_RX = re.compile(r"^\s*function\s+([A-Za-z0-9_.:/-]+)")
_FISH_OPEN_RX = re.compile(r"^\s*(?:function|if|for|while|switch|begin)\b")
_FISH_END_RX = re.compile(r"^\s*end(?:\s|$|;)")
_FISH_SET_RX = re.compile(r"^\s*(?:set|alias|complete|source)\b")


def extract_fish_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Fish Shell (`.fish`): `function ... end`, `set`/`alias`/`complete`/`source` declarations."""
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
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1
            continue

        mf = _FISH_FN_RX.match(lines[i])
        if mf:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            depth = 0
            end_i = i
            for j in range(i, n):
                js = lines[j].split("#", 1)[0].strip()
                if not js:
                    continue
                if _FISH_OPEN_RX.match(js):
                    depth += 1
                elif _FISH_END_RX.match(js):
                    depth -= 1
                    if depth <= 0:
                        end_i = j
                        break
                end_i = j
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mf.group(1)).strip("_") or f"fn_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _FISH_SET_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1; continue
                if _FISH_SET_RX.match(js):
                    end_i = j; j += 1; continue
                break
            kw = "imports" if s.startswith("source") else "const"
            events.append(_mk(lines, path, st, end_i, kw, unique(s.split()[0], i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Top-level control blocks (`if|for|while|switch|begin ... end`)
        if _FISH_OPEN_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            depth = 0
            end_i = i
            for j in range(i, n):
                js = lines[j].split("#", 1)[0].strip()
                if not js:
                    continue
                if _FISH_OPEN_RX.match(js):
                    depth += 1
                elif _FISH_END_RX.match(js):
                    depth -= 1
                    if depth <= 0:
                        end_i = j
                        break
                end_i = j
            kw = s.split()[0]
            events.append(_mk(lines, path, st, end_i, "block", unique(f"{kw}_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Contiguous top-level Fish command / config lines (e.g. `tide` config files or init scripts)
        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = i
        j = i + 1
        while j < n:
            js = lines[j].strip()
            if not js or js.startswith("#"):
                j += 1; continue
            if _FISH_FN_RX.match(lines[j]) or _FISH_OPEN_RX.match(js) or _FISH_SET_RX.match(js):
                break
            end_i = j
            j += 1
        nm = re.sub(r"[^A-Za-z0-9_]+", "_", s.split()[0]).strip("_") or f"cmd_L{i + 1}"
        events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor
        continue

    return tuple(events)


# =============================================================================
# 4. Squirrel (.nut — Game Scripting Language)
# =============================================================================

_NUT_CLS_RX = re.compile(r"^\s*(?:local\s+)?(class|enum)\s+([A-Za-z_][A-Za-z0-9_.]*)")
_NUT_FN_RX = re.compile(r"^\s*(?:local\s+|static\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)")
_NUT_VAR_RX = re.compile(r"^\s*(?:const|local)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=")
_NUT_SLOT_FN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*<-\s*(?:function\b|@\s*\()")
_NUT_SLOT_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*<-")


def extract_squirrel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Squirrel (`.nut`): `class`/`enum` containers, `function` methods, `const`/`local` tables."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_cls: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            mc = _NUT_CLS_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw == "class" and end_idx > open_idx + 1:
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

            mf = _NUT_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method" if in_cls else "func", unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            msf = _NUT_SLOT_FN_RX.match(ms)
            if msf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method" if in_cls else "func", unique(f"{prefix}{msf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            msl = _NUT_SLOT_RX.match(ms)
            if msl and not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if not has_b:
                    j = end_idx + 1
                    while j < end_lim:
                        jm = masked[j].strip()
                        if not jm:
                            j += 1; continue
                        if _NUT_SLOT_RX.match(jm) and not _NUT_SLOT_FN_RX.match(jm):
                            _, j_end, j_has_b = _find_open_brace_or_semi(masked, j, end_lim)
                            if j_has_b:
                                break
                            end_idx = j_end
                            j = j_end + 1
                            continue
                        break
                events.append(_mk(lines, path, st, end_idx, "block" if not has_b and end_idx > i else "const", unique(f"{prefix}{msl.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mv = _NUT_VAR_RX.match(ms)
            if mv and not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mv.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. OpenCL C (.cl — GPU Compute Kernels)
# =============================================================================

_OCL_IMP_RX = re.compile(r"^\s*#\s*(?:include|pragma)\b")
_OCL_DEF_RX = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_OCL_TYPE_RX = re.compile(r"^\s*(?:typedef\s+)?(?:struct|union|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")
_OCL_FN_RX = re.compile(
    r"^\s*(?:(?:__kernel|kernel|static|inline|__inline|extern|[A-Z_][A-Z0-9_]*|__attribute__\s*\(\([^)]*\)\))\s+)*"
    r"(?:const\s+|unsigned\s+|signed\s+|struct\s+|__global\s+|global\s+|__local\s+|local\s+|__constant\s+|constant\s+|__private\s+)*"
    r"[A-Za-z_][A-Za-z0-9_*]*\s+\*?\s*([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_OCL_TBL_RX = re.compile(
    r"^\s*(?:(?:static|const|__constant|constant|__global|global|__local|local|extern|[A-Z_][A-Z0-9_]*)\s+)*"
    r"(?:[A-Za-z_][A-Za-z0-9_*]*\s+)*\*?\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])*\s*="
)
_OCL_MACRO_TBL_RX = re.compile(r"^\s*([A-Z_][A-Z0-9_]*)\s*\(([^)]*)\)\s*=")


def extract_opencl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OpenCL C (`.cl`): `#include`/`#pragma`/`#define`, `struct`/`typedef`, `__kernel`/`kernel` & device helper functions."""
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
        if not ms:
            i += 1
            continue

        if _OCL_IMP_RX.match(lines[i]):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                if not masked[j].strip():
                    j += 1; continue
                if _OCL_IMP_RX.match(lines[j]):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _OCL_DEF_RX.match(lines[i])
        if md:
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            events.append(_mk(lines, path, st, end_i, "const", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if lines[i].lstrip().startswith("#"):
            i += 1
            continue

        mt = _OCL_TYPE_RX.match(ms)
        if mt:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "class", unique(mt.group(1), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mmt = _OCL_MACRO_TBL_RX.match(ms)
        if mmt:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            args = [a.strip() for a in mmt.group(2).split(",") if a.strip()]
            nm = args[1] if len(args) >= 2 and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", args[1]) else mmt.group(1)
            events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _OCL_FN_RX.match(ms)
        if mf and mf.group(1) not in ("if", "for", "while", "switch", "return", "sizeof") and "=" not in ms.split("(", 1)[0]:
            open_idx, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
            if has_b:
                st = _attach_c_doc_ml(lines, i, floor)
                events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

        mtbl = _OCL_TBL_RX.match(ms)
        if mtbl and mtbl.group(1) not in ("if", "for", "while", "switch", "return"):
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
            kind = "block" if (end_i - st >= 30) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(mtbl.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)
