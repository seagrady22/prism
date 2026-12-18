"""Skeleton extractors for Tier-21 universal OSS languages (stdlib only):
ANTLR4 Grammar (`.g4`), OpenSCAD (`.scad`), Justfile (`justfile` / `.just`),
MLIR (`.mlir`), and LLVM TableGen (`.td`).

Expands Prism v6.8 to 90 universal languages (100% Python stdlib, zero external deps).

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
    "extract_antlr_skeleton",
    "extract_scad_skeleton",
    "extract_justfile_skeleton",
    "extract_mlir_skeleton",
    "extract_tablegen_skeleton",
]


# =============================================================================
# 1. ANTLR4 Grammar (.g4)
# =============================================================================

_G4_HDR_RX = re.compile(r"^\s*(?:(?:lexer|parser)\s+)?(?:grammar|import|options|tokens|channels|mode)\b")
_G4_AT_RX = re.compile(r"^\s*@([A-Za-z_][A-Za-z0-9_:]*)")
_G4_RULE_RX = re.compile(r"^\s*(?:fragment\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\]\s*)?(?:returns\s*\[[^\]]*\]\s*)?(?:locals\s*\[[^\]]*\]\s*)?:")
_G4_RULE_HEAD_RX = re.compile(r"^\s*(?:fragment\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\]\s*)?(?:returns\s*\[[^\]]*\]\s*)?(?:locals\s*\[[^\]]*\]\s*)?$")


def _find_g4_semi(masked: Sequence[str], start_i: int, limit_i: int) -> int:
    depth = 0
    for j in range(start_i, limit_i):
        for ch in masked[j]:
            if ch in "{[(":
                depth += 1
            elif ch in "}])":
                depth = max(0, depth - 1)
            elif ch == ";" and depth == 0:
                return j
    return limit_i - 1


def _next_nonblank_starts_colon(masked: Sequence[str], start_i: int, n: int) -> bool:
    for j in range(start_i + 1, min(n, start_i + 6)):
        s = masked[j].strip()
        if not s:
            continue
        if s.startswith(":"):
            return True
        if s.startswith(("returns", "locals", "throws", "@init", "@after")):
            continue
        return False
    return False


def _mask_antlr_lines(lines: Sequence[str]) -> list[str]:
    """Mask ANTLR4 `//` & `/* */` comments, `[...]` lexer char classes (e.g. `[']`), and `'...'` literals."""
    out: list[str] = []
    in_blk = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_blk:
                if line.startswith("*/", i):
                    buf.append("  ")
                    i += 2
                    in_blk = False
                else:
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if line.startswith("//", i):
                buf.append(" " * (n - i))
                break
            if line.startswith("/*", i):
                buf.append("  ")
                i += 2
                in_blk = True
                continue
            if ch == "[":
                # Character class `[...]` (may contain bare `'` like `[']`)
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == "]":
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
            if ch in ("'", '"'):
                qch = ch
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == qch:
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def extract_antlr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ANTLR4 (`.g4`): grammar/import/options/tokens headers, `@header`/`@members` actions, lexer & parser rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_antlr_lines(lines)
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

        if _G4_HDR_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            kw = ms.split()[0]
            kind = "imports" if kw in ("grammar", "lexer", "parser", "import") else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(kw, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mat = _G4_AT_RX.match(ms)
        if mat:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "const", unique(mat.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mr = _G4_RULE_RX.match(ms)
        if not mr:
            mh = _G4_RULE_HEAD_RX.match(ms)
            if mh and _next_nonblank_starts_colon(masked, i, n):
                mr = mh
        if mr:
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = _find_g4_semi(masked, i, n)
            nm = mr.group(1)
            kind = "const" if nm[0].isupper() else "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. OpenSCAD (.scad)
# =============================================================================

_SCAD_IMP_RX = re.compile(r"^\s*(?:include|use)\s*<")
_SCAD_MOD_RX = re.compile(r"^\s*module\s+([A-Za-z_][A-Za-z0-9_]*)")
_SCAD_FN_RX = re.compile(r"^\s*function\s+([A-Za-z_][A-Za-z0-9_]*)")
_SCAD_VAR_RX = re.compile(r"^(\$?[A-Za-z_][A-Za-z0-9_]*)\s*=")


def _attach_scad_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//` / `/* */` doc comments (including BOSL2 sections separated by 1-2 blank lines)."""
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        k = st - 1
        blanks = 0
        while k >= floor and not lines[k].strip() and blanks < 3:
            k -= 1
            blanks += 1
        if k >= floor and (lines[k].lstrip().startswith("//") or lines[k].rstrip().endswith("*/")):
            new_st = _attach_c_doc_ml(lines, k + 1, floor)
            if new_st < st:
                st = new_st
                continue
        break
    return st


def extract_scad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OpenSCAD (`.scad`): include/use, `module` geometry blocks, `function` expressions, top-level constants."""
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

        if _SCAD_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _SCAD_IMP_RX.match(jm):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mm = _SCAD_MOD_RX.match(ms)
        if mm:
            st = _attach_scad_doc(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mm.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _SCAD_FN_RX.match(ms)
        if mf:
            st = _attach_scad_doc(lines, i, floor)
            end_i = _find_g4_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mv = _SCAD_VAR_RX.match(masked[i])
        if mv:
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = _find_g4_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "const", unique(mv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Justfile (justfile / .just)
# =============================================================================

_JUST_IMP_RX = re.compile(r"^(?:set|import|mod|alias|export)\b")
_JUST_VAR_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:=")
_JUST_REC_RX = re.compile(r"^@?([A-Za-z_][A-Za-z0-9_-]*)(?:\s+[^:]*)?:\s*(?!=)")


def _attach_just_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    while st > floor:
        prev = lines[st - 1].strip()
        if not prev:
            break
        if prev.startswith(("#", "[")):
            st -= 1
            continue
        break
    return st


def extract_justfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Justfile (`justfile`, `.just`): `set`/`import`/`mod`/`alias` directives, `:=` variables, recipes."""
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
        if not s or s.startswith(("#", "[")) or ln[0].isspace():
            i += 1
            continue

        if _JUST_IMP_RX.match(s):
            st = _attach_just_doc(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if not lines[j][0].isspace() and _JUST_IMP_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mv = _JUST_VAR_RX.match(s)
        if mv:
            st = _attach_just_doc(lines, i, floor)
            end_i = i
            # Track backslash continuations AND multi-line `{ ... }` conditional blocks (`foo := if ... { ... } else { ... }`)
            depth = lines[i].count("{") - lines[i].count("}")
            while end_i + 1 < n and (lines[end_i].rstrip().endswith("\\") or depth > 0):
                end_i += 1
                depth += lines[end_i].count("{") - lines[end_i].count("}")
            events.append(_mk(lines, path, st, end_i, "const", unique(mv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mr = _JUST_REC_RX.match(s)
        if mr:
            st = _attach_just_doc(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                if not lines[j].strip():
                    j += 1
                    continue
                if lines[j][0].isspace():
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "func", unique(mr.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. MLIR (.mlir)
# =============================================================================

_MLIR_ATTR_RX = re.compile(r"^\s*(#[A-Za-z0-9_.$]+|![A-Za-z0-9_.$]+)\s*=")
_MLIR_MOD_RX = re.compile(r"^\s*(?:(?:builtin\.)?module|firrtl\.circuit)\b(?:\s+(?:@([A-Za-z0-9_.$]+)|\"([^\"]+)\"))?")
_MLIR_FN_RX = re.compile(r"^\s*(?:[a-zA-Z0-9_.]+\.)?(?:func|llvm\.func|gpu\.func|spirv\.func|hw\.module|firrtl\.module|firrtl\.extmodule|firrtl\.intmodule|circt\.module)\b.*?@([A-Za-z0-9_.$]+)")
_MLIR_GLOBAL_RX = re.compile(r"^\s*(?:[a-zA-Z0-9_.]+\.)?(?:global|memref\.global)\b.*?@([A-Za-z0-9_.$]+)")


def _find_mlir_region_brace(masked: Sequence[str], start_i: int, end_lim: int) -> tuple[int, int]:
    """Find the MLIR body `{ ... }` region, skipping balanced inline attribute `{...}` dicts on header lines."""
    depth = 0
    open_idx = -1
    for j in range(start_i, end_lim):
        line_open = False
        for ch in masked[j]:
            if ch == "{":
                if depth == 0:
                    open_idx = j
                    line_open = True
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
                if depth == 0 and open_idx >= 0:
                    if not line_open:
                        return open_idx, j
                    # Balanced inline `{attr = ...}` on same line: keep scanning for body `{` on this line
                    open_idx = -1
                    line_open = False
        # If no `{` remained open on start_i..start_i+12 and we haven't opened a region yet, stop scanning
        if depth == 0 and j >= start_i + 12:
            return -1, start_i
    return (open_idx, end_lim - 1) if open_idx >= 0 else (-1, start_i)


def extract_mlir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """MLIR (`.mlir`): `#attr`/`!type` aliases, `module` containers, `func.func`/`gpu.func`/`hw.module` ops."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if _MLIR_ATTR_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _MLIR_ATTR_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}aliases", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mm = _MLIR_MOD_RX.match(lines[i])
            if mm and "{" in masked[i]:
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, close_idx = _find_mlir_region_brace(masked, i, end_lim)
                nm = mm.group(1) or mm.group(2) or f"module_L{i + 1}"
                sym = unique(f"{prefix}{nm}", i + 1)
                if open_idx >= 0 and close_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, close_idx, f"{sym}.")
                    if len(events) > before:
                        head_end = events[before].start_line - 2
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        head_end = max(open_idx, head_end)
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(
                                before,
                                _mk(lines, path, st, head_end, "class", sym, b, _sig_from_line(lines[i]), container_end_line=close_idx + 1),
                            )
                    else:
                        events.append(_mk(lines, path, st, close_idx, "class", sym, b, _sig_from_line(lines[i])))
                    floor = close_idx + 1
                    i = floor
                    continue

            mf = _MLIR_FN_RX.match(lines[i])
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_i = _find_mlir_region_brace(masked, i, end_lim)
                if open_idx < 0:
                    end_i = i
                events.append(_mk(lines, path, st, end_i, "func", unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mg = _MLIR_GLOBAL_RX.match(lines[i])
            if mg:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i = _find_matching_brace(masked, i, end_lim) if "{" in masked[i] else (-1, i)
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{mg.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. LLVM TableGen (.td)
# =============================================================================

_TD_IMP_RX = re.compile(r"^\s*include\s+\"")
_TD_DECL_RX = re.compile(r"^\s*(class|def|defm|multiclass|defset|defvar|let|foreach)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")


def extract_tablegen_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """LLVM TableGen (`.td`): `include`, `class`/`multiclass`/`def`/`defm`/`let` ISA & dialect definitions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not prefix and _TD_IMP_RX.match(lines[i]):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    if not masked[j].strip():
                        j += 1
                        continue
                    if _TD_IMP_RX.match(lines[j]):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _TD_DECL_RX.match(ms)
            if md:
                kw = md.group(1)
                nm = md.group(2) or f"{kw}_L{i + 1}"
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("let", "foreach") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.")
                    if len(events) > before:
                        head_end = events[before].start_line - 2
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        head_end = max(open_idx, head_end)
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(
                                before,
                                _mk(lines, path, st, head_end, "class", sym, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1),
                            )
                    else:
                        events.append(_mk(lines, path, st, end_idx, "class", sym, b, _sig_from_line(lines[i])))
                else:
                    kind = "class" if kw in ("class", "multiclass", "def", "defm") else "const"
                    events.append(_mk(lines, path, st, end_idx, kind, sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)
