"""Skeleton extractors for Tier-47 universal OSS languages (stdlib only):
VBScript (`.vbs`), AutoIt (`.au3`), Leo / Aleo ZK Language (`.leo`),
Huff EVM Assembly (`.huff`), and EBNF / ABNF Grammars (`.ebnf`, `.abnf`).

Expands Prism v9.4 to 221 universal languages (100% Python stdlib, zero external deps).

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
    "extract_vbscript_skeleton",
    "extract_autoit_skeleton",
    "extract_leo_skeleton",
    "extract_huff_skeleton",
    "extract_ebnf_skeleton",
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
        if s.startswith("//") or s.startswith("@"):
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
# 1. VBScript (.vbs)
# =============================================================================

_VBS_CLS_RX = re.compile(r"^\s*Class\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_VBS_END_CLS_RX = re.compile(r"^\s*End\s+Class\b", re.I)
_VBS_FN_RX = re.compile(
    r"^\s*(?:(?:Public|Private)\s+)?(?:Default\s+)?(Sub|Function|Property\s+(?:Get|Let|Set))\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)
_VBS_CONST_RX = re.compile(r"^\s*(?:(?:Public|Private)\s+)?(Const|Dim|Option)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_vbscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """VBScript (`.vbs`): `Option`/`Const`/`Dim`, `Class ... End Class` containers, `Sub`/`Function`/`Property`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []

    def _attach_vbs(idx: int, floor: int) -> int:
        cur = idx
        k = idx - 1
        while k >= floor:
            s = lines[k].strip()
            if not s:
                k -= 1
                continue
            if s.startswith("'") or re.match(r"^Rem\b", s, re.I):
                cur = k
                k -= 1
                continue
            break
        return cur

    def _scan(lo: int, hi: int, prefix: str) -> None:
        floor = lo
        i = lo
        while i < hi:
            s = lines[i].strip()
            if not s or s.startswith("'") or re.match(r"^Rem\b", s, re.I):
                i += 1
                continue

            mc = _VBS_CLS_RX.match(s)
            if mc:
                cname = f"{prefix}.{mc.group(1)}" if prefix else mc.group(1)
                st = _attach_vbs(i, floor)
                close_l = i
                for j in range(i + 1, hi):
                    if _VBS_END_CLS_RX.match(lines[j]):
                        close_l = j
                        break
                else:
                    close_l = hi - 1
                first_m = next((k for k in range(i + 1, close_l) if _VBS_FN_RX.match(lines[k])), None)
                if first_m is not None:
                    hdr_end = max(i, _attach_vbs(first_m, i + 1) - 1)
                    events.append(_mk(lines, path, st, hdr_end, "class", unique(cname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1))
                    _scan(hdr_end + 1, close_l, cname)
                else:
                    events.append(_mk(lines, path, st, close_l, "class", unique(cname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            mf = _VBS_FN_RX.match(s)
            if mf:
                kw = mf.group(1).split()[0]
                fname = f"{prefix}.{mf.group(2)}" if prefix else mf.group(2)
                st = _attach_vbs(i, floor)
                end_rx = re.compile(rf"^\s*End\s+{re.escape(kw)}\b", re.I)
                close_l = i
                if not re.search(rf"\bEnd\s+{re.escape(kw)}\b", s, re.I):
                    for j in range(i + 1, hi):
                        if end_rx.match(lines[j]):
                            close_l = j
                            break
                    else:
                        close_l = hi - 1
                events.append(_mk(lines, path, st, close_l, "method" if prefix else "function", unique(fname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            mk = _VBS_CONST_RX.match(s)
            if mk and not prefix:
                st = _attach_vbs(i, floor)
                en = i
                k = i + 1
                while k < hi and _VBS_CONST_RX.match(lines[k].strip()):
                    en = k
                    k += 1
                kind = "imports" if mk.group(1).lower() == "option" else "const"
                events.append(_mk(lines, path, st, en, kind, unique(mk.group(2), i + 1), b, _sig_from_line(lines[i])))
                floor = en + 1
                i = floor
                continue

            i += 1

    _scan(0, n, "")
    if not events:
        events.append(_mk(lines, path, 0, n - 1, "function", unique("main", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 2. AutoIt (.au3)
# =============================================================================

_AU3_INC_RX = re.compile(r"^\s*#(?:include|include-once|pragma|RequireAdmin|NoTrayIcon|AutoIt3Wrapper)", re.I)
_AU3_FN_RX = re.compile(r"^\s*(?:Volatile\s+)?Func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.I)
_AU3_ENDFN_RX = re.compile(r"^\s*EndFunc\b", re.I)
_AU3_GLB_RX = re.compile(r"^\s*(?:Global|Local|Dim)\s+(?:Const\s+|Enum\s+)?(\$[A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_autoit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AutoIt (`.au3`): `#include`/`#pragma`, `Global`/`Const`, and `Func ... EndFunc` definitions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def _attach_au3(idx: int, cur_floor: int) -> int:
        cur = idx
        k = idx - 1
        in_cs = False
        while k >= cur_floor:
            s = lines[k].strip()
            if in_cs:
                cur = k
                if re.match(r"^#(?:cs|comments-start)\b", s, re.I):
                    in_cs = False
                k -= 1
                continue
            if not s:
                k -= 1
                continue
            if s.startswith(";"):
                cur = k
                k -= 1
                continue
            if re.match(r"^#(?:ce|comments-end)\b", s, re.I):
                cur = k
                in_cs = True
                k -= 1
                continue
            break
        return cur

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith(";"):
            i += 1
            continue
        if re.match(r"^#(?:cs|comments-start)\b", s, re.I):
            while i < n and not re.match(r"^\s*#(?:ce|comments-end)\b", lines[i], re.I):
                i += 1
            i += 1
            continue

        if _AU3_INC_RX.match(s):
            st = _attach_au3(i, floor)
            en = i
            k = i + 1
            while k < n:
                ks = lines[k].strip()
                if not ks or ks.startswith(";"):
                    k += 1
                    continue
                if _AU3_INC_RX.match(ks):
                    en = k
                    k += 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("includes", i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = floor
            continue

        mf = _AU3_FN_RX.match(s)
        if mf:
            st = _attach_au3(i, floor)
            close_l = i
            for j in range(i + 1, n):
                if _AU3_ENDFN_RX.match(lines[j]):
                    close_l = j
                    break
            else:
                close_l = n - 1
            events.append(_mk(lines, path, st, close_l, "function", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = close_l + 1
            i = floor
            continue

        mg = _AU3_GLB_RX.match(s)
        if mg:
            st = _attach_au3(i, floor)
            en = i
            while en + 1 < n and lines[en].rstrip().endswith("_"):
                en += 1
            k = en + 1
            while k < n and _AU3_GLB_RX.match(lines[k].strip()):
                en = k
                while en + 1 < n and lines[en].rstrip().endswith("_"):
                    en += 1
                k = en + 1
            events.append(_mk(lines, path, st, en, "const", unique(mg.group(1).lstrip("$"), i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = floor
            continue

        i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "function", unique("script", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 3. Leo / Aleo Zero-Knowledge Programming Language (.leo)
# =============================================================================

_LEO_IMP_RX = re.compile(r"^\s*import\s+[A-Za-z0-9_.]+\s*;")
_LEO_PROG_RX = re.compile(r"^\s*program\s+([A-Za-z0-9_.]+)\s*\{?")
_LEO_TY_RX = re.compile(r"^\s*(record|struct|mapping|const)\s+([A-Za-z_][A-Za-z0-9_]*)")
_LEO_FN_RX = re.compile(r"^\s*(?:async\s+)?(transition|function|inline|finalize)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_leo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Leo / Aleo ZK (`.leo`): `import`, `program foo.aleo { ... }`, `record`/`struct`/`mapping`/`const`, `transition`/`function`/`inline`/`finalize`."""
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
            if not ml or ml.startswith("@"):
                i += 1
                continue
            if not prefix and _LEO_IMP_RX.match(ml):
                st = _attach_c_doc_blank(lines, i, floor)
                en = i
                k = i + 1
                while k < hi_excl and (not masked[k].strip() or _LEO_IMP_RX.match(masked[k].strip())):
                    if _LEO_IMP_RX.match(masked[k].strip()):
                        en = k
                    k += 1
                events.append(_mk(lines, path, st, en, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = en + 1
                i = floor
                continue

            mp = _LEO_PROG_RX.match(ml)
            if mp:
                pname = mp.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                if has_b and close_l > open_l:
                    first_m = next(
                        (k for k in range(open_l + 1, close_l) if _LEO_TY_RX.match(masked[k].strip()) or _LEO_FN_RX.match(masked[k].strip())),
                        None,
                    )
                    if first_m is not None:
                        hdr_end = max(open_l, _attach_c_doc_blank(lines, first_m, open_l + 1) - 1)
                        events.append(_mk(lines, path, st, hdr_end, "class", unique(pname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1))
                        _scan(hdr_end + 1, close_l, pname)
                        floor = close_l + 1
                        i = max(i + 1, floor)
                        continue
                events.append(_mk(lines, path, st, close_l, "class", unique(pname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

            mf = _LEO_FN_RX.match(ml)
            if mf:
                fname = f"{prefix}.{mf.group(2)}" if prefix else mf.group(2)
                st = _attach_c_doc_blank(lines, i, floor)
                _, close_l, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                events.append(_mk(lines, path, st, close_l, "method" if prefix else "function", unique(fname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

            mt = _LEO_TY_RX.match(ml)
            if mt:
                kw, nm = mt.group(1), mt.group(2)
                qname = f"{prefix}.{nm}" if prefix else nm
                st = _attach_c_doc_blank(lines, i, floor)
                _, close_l, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                kind = "type" if kw in ("record", "struct") else "const"
                events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

            i += 1

    _scan(0, n, "")
    if not events:
        events.append(_mk(lines, path, 0, n - 1, "module", unique("leo_unit", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 4. Huff EVM Low-Level Assembly (.huff)
# =============================================================================

_HUFF_INC_RX = re.compile(r"^\s*#include\b")
_HUFF_DEF_RX = re.compile(
    r"^\s*#define\s+(macro|fn|test|function|event|error|constant|jumptable(?:__packed)?|table)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_huff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Huff EVM Assembly (`.huff`): `#include`, `#define macro/fn/test/function/event/error/constant/table`."""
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
        if not ml:
            i += 1
            continue

        if _HUFF_INC_RX.match(lines[i]):
            st = _attach_c_doc_blank(lines, i, floor)
            en = i
            k = i + 1
            while k < n and (not lines[k].strip() or _HUFF_INC_RX.match(lines[k])):
                if _HUFF_INC_RX.match(lines[k]):
                    en = k
                k += 1
            events.append(_mk(lines, path, st, en, "imports", unique("includes", i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = floor
            continue

        md = _HUFF_DEF_RX.match(ml)
        if md:
            kw, nm = md.group(1), md.group(2)
            st = _attach_c_doc_blank(lines, i, floor)
            if kw in ("macro", "fn", "test", "jumptable", "jumptable__packed", "table"):
                _, close_l, _ = _find_open_brace_or_semi(masked, i, n)
                close_l = max(i, min(close_l, n - 1))
                kind = "function" if kw in ("macro", "fn", "test") else "const"
            else:
                close_l = i
                kind = "const" if kw == "constant" else "type"
            events.append(_mk(lines, path, st, close_l, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = close_l + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "module", unique("huff_unit", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 5. EBNF / ABNF Grammars (.ebnf, .abnf)
# =============================================================================

_EBNF_RULE_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*(?:::=|::=|=/|=)\s*")


def extract_ebnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """EBNF / ABNF Grammars (`.ebnf`/`.abnf`): column-0 production rules (`lhs ::= rhs` / `lhs = rhs`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []

    def _attach_gram_doc(idx: int, floor: int) -> int:
        cur = idx
        k = idx - 1
        in_blk = False
        while k >= floor:
            s = lines[k].strip()
            if in_blk:
                cur = k
                if "(*" in s or "/*" in s:
                    in_blk = False
                k -= 1
                continue
            if not s:
                k -= 1
                continue
            if s.startswith((";", "//", "#")):
                cur = k
                k -= 1
                continue
            if s.endswith(("*/", "*)")):
                cur = k
                if "/*" not in s and "(*" not in s:
                    in_blk = True
                k -= 1
                continue
            break
        return cur

    starts: list[tuple[int, str]] = []
    in_blk = False
    for i, ln in enumerate(lines):
        s = ln.strip()
        if in_blk:
            if "*/" in s or "*)" in s:
                in_blk = False
            continue
        if s.startswith(("/*", "(*")) and not (("*/" in s) or ("*)" in s)):
            in_blk = True
            continue
        if not s or s.startswith((";", "//", "#")) or ln[0].isspace():
            continue
        m = _EBNF_RULE_RX.match(ln)
        if m:
            starts.append((i, m.group(1)))

    floor = 0
    for idx_r, (r_idx, rname) in enumerate(starts):
        st = max(floor, _attach_gram_doc(r_idx, floor))
        next_r = starts[idx_r + 1][0] if idx_r + 1 < len(starts) else n
        if idx_r + 1 < len(starts):
            next_st = _attach_gram_doc(next_r, r_idx + 1)
            en = next_st - 1
        else:
            en = n - 1
        while en > r_idx and not lines[en].strip():
            en -= 1
        en = max(r_idx, en)
        events.append(_mk(lines, path, st, en, "type", unique(rname, r_idx + 1), b, _sig_from_line(lines[r_idx])))
        floor = en + 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "type", unique("grammar", 1), b, _sig_from_line(lines[0])))
    return tuple(events)
