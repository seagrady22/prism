"""Skeleton extractors for Tier-44 universal OSS languages (stdlib only):
GNU M4 / Autoconf (`.m4`, `.ac`), PEG/Peggy (`.peg`, `.pegjs`, `.peggy`),
Apache Avro IDL (`.avdl`), IETF CDDL (`.cddl`), and Inno Setup (`.iss`).

Expands Prism v9.1 to 206 universal languages (100% Python stdlib, zero external deps).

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
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_m4_skeleton",
    "extract_peg_skeleton",
    "extract_avdl_skeleton",
    "extract_cddl_skeleton",
    "extract_inno_skeleton",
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
# 1. GNU M4 / Autoconf (.m4, .ac)
# =============================================================================

_M4_IMP_RX = re.compile(r"^\s*(?:m4_include|m4_sinclude|include|sinclude|AC_PREREQ|AC_INIT|AC_CONFIG_MACRO_DIRS?)\s*\(")
_M4_DEF_RX = re.compile(
    r"^\s*(?:AC_DEFUN(?:_ONCE)?|AU_DEFUN|AU_ALIAS|m4_define|define|AM_DEFUN)\s*\(\s*[\[`'\"]?([A-Za-z_][A-Za-z0-9_]*)"
)
_M4_CALL_RX = re.compile(r"^\s*([A-Z][A-Z0-9_]{2,}|m4_[a-z0-9_]+)\s*\(")
_M4_CMT_RX = re.compile(r"^\s*(?:dnl\b|#)")


def extract_m4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU M4 / Autoconf (`.m4`/`.ac`): `m4_include`/`AC_INIT`, `AC_DEFUN`/`m4_define`/`define`, macro invocations."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_m4(idx: int, cur_floor: int) -> int:
        st = idx
        k = idx - 1
        while k >= cur_floor and _M4_CMT_RX.match(lines[k].strip()):
            st = k
            k -= 1
        return st

    def _paren_end(start_i: int) -> int:
        pdepth = 0
        bdepth = 0
        opened = False
        for k in range(start_i, n):
            s = lines[k]
            if _M4_CMT_RX.match(s.strip()):
                continue
            for ch in s:
                if ch == "[":
                    bdepth += 1
                elif ch == "]" and bdepth > 0:
                    bdepth -= 1
                elif ch == "(" and bdepth == 0:
                    pdepth += 1
                    opened = True
                elif ch == ")" and bdepth == 0 and pdepth > 0:
                    pdepth -= 1
            if opened and pdepth == 0 and bdepth == 0:
                return k
        return n - 1

    while i < n:
        s = lines[i].strip()
        if not s or _M4_CMT_RX.match(s):
            i += 1
            continue

        if _M4_IMP_RX.match(s):
            st = _attach_m4(i, floor)
            end_i = _paren_end(i) if "(" in s else i
            j = end_i + 1
            while j < n:
                js = lines[j].strip()
                if not js or _M4_CMT_RX.match(js):
                    j += 1
                    continue
                if _M4_IMP_RX.match(js):
                    end_i = _paren_end(j) if "(" in js else j
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _M4_DEF_RX.match(s)
        if md:
            st = _attach_m4(i, floor)
            end_i = _paren_end(i)
            events.append(_mk(lines, path, st, end_i, "func", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _M4_CALL_RX.match(s)
        if mc:
            st = _attach_m4(i, floor)
            end_i = _paren_end(i)
            events.append(_mk(lines, path, st, end_i, "func", unique(mc.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_m4(i, floor)
        end_i = i
        j = i + 1
        while j < n and (j - st) < 50:
            js = lines[j].strip()
            if not js or _M4_CMT_RX.match(js):
                j += 1
                continue
            if _M4_IMP_RX.match(js) or _M4_DEF_RX.match(js) or _M4_CALL_RX.match(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique("m4_block", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 2. PEG / Peggy (.peg, .pegjs, .peggy — Parsing Expression Grammars)
# =============================================================================

_PEG_RULE_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*(?:\"[^\"]*\"\s*)?(?:=|<-)")
_PEG_HEAD_ONLY_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)(?:\s+\"[^\"]*\")?\s*$")
_PEG_NEXT_EQ_RX = re.compile(r"^\s*(?:=|<-)")


def extract_peg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PEG/Peggy (`.peg`/`.pegjs`/`.peggy`): `{{ ... }}` / `{ ... }` initializer blocks and column-0 grammar rules."""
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

    def _rule_name(idx: int) -> str | None:
        m1 = _PEG_RULE_RX.match(lines[idx])
        if m1:
            return m1.group(1)
        m2 = _PEG_HEAD_ONLY_RX.match(masked[idx].rstrip())
        if m2 and idx + 1 < n and _PEG_NEXT_EQ_RX.match(masked[idx + 1]):
            return m2.group(1)
        return None

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        # Top-level initializer `{ ... }` or `{{ ... }}`
        if ms.startswith("{"):
            st = _attach_c_doc_blank(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            nm = "global_init" if ms.startswith("{{") else "per_parse_init"
            events.append(_mk(lines, path, st, end_i, "imports", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        rname = _rule_name(i)
        if rname:
            st = _attach_c_doc_blank(lines, i, floor)
            depth = 0
            end_i = i
            for j in range(i, n):
                if j > i and depth == 0 and (_rule_name(j) is not None or lines[j].startswith("{")):
                    break
                for ch in masked[j]:
                    if ch == "{":
                        depth += 1
                    elif ch == "}" and depth > 0:
                        depth -= 1
                if masked[j].strip():
                    end_i = j
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", rname).strip("_") or "rule"
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Apache Avro IDL (.avdl — RPC & Schema IDL)
# =============================================================================

_AVDL_IMP_RX = re.compile(r"^\s*(?:import\s+(?:idl|protocol|schema)|namespace|schema)\b")
_AVDL_CONT_RX = re.compile(r"^\s*(?:@\S+(?:\([^)]*\))?\s+)*(protocol|record|error|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")
_AVDL_FN_RX = re.compile(r"^\s*(?:@\S+(?:\([^)]*\))?\s+)*(?:void|[A-Za-z_][A-Za-z0-9_<>,.\[\]? ]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_AVDL_FIX_RX = re.compile(r"^\s*fixed\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_avdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apache Avro IDL (`.avdl`): `protocol` container, `import`, `record`/`error`/`enum`/`fixed`, RPC methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_avdl(idx: int, floor: int) -> int:
        cur = _attach_c_doc_blank(lines, idx, floor)
        k = cur - 1
        while k >= floor and lines[k].strip().startswith("@"):
            cur = _attach_c_doc_blank(lines, k, floor)
            k = cur - 1
        return cur

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or lines[i].strip().startswith("@"):
                i += 1
                continue

            if _AVDL_IMP_RX.match(ms):
                st = _attach_avdl(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _AVDL_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _AVDL_CONT_RX.match(ms)
            if mc:
                kw, cname = mc.group(1), mc.group(2)
                qname = f"{prefix}{cname}"
                st = _attach_avdl(i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b and kw == "protocol" and close_l > open_l + 1:
                    events.append(
                        _mk(lines, path, st, open_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                    )
                    _walk(open_l + 1, close_l, f"{qname}.")
                else:
                    kind = "type" if kw == "enum" else "class"
                    events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            mfx = _AVDL_FIX_RX.match(ms)
            if mfx:
                st = _attach_avdl(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_i, "type", unique(f"{prefix}{mfx.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _AVDL_FN_RX.match(ms)
            if mf:
                st = _attach_avdl(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_i, "method" if prefix else "func", unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. IETF CDDL (.cddl — RFC 8610 CBOR / COSE / WebAuthn Data Definition Language)
# =============================================================================

_CDDL_RULE_RX = re.compile(r"^([A-Za-z@$][A-Za-z0-9_.@-]*)\s*(?:<[^>]+>)?\s*(?:/=|//=|=)")


def extract_cddl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """IETF CDDL (`.cddl`): column-0 type/group rules `name = ...`, `name /= ...`, `name //= ...`."""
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
        if not s or s.startswith(";"):
            i += 1
            continue

        mr = _CDDL_RULE_RX.match(lines[i])
        if mr:
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            j = i + 1
            while j < n:
                if _CDDL_RULE_RX.match(lines[j]):
                    break
                if lines[j].strip() and not lines[j].strip().startswith(";"):
                    end_i = j
                j += 1
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", mr.group(1)).strip("_") or "rule"
            events.append(_mk(lines, path, st, end_i, "type", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. Inno Setup (.iss — Windows Installer Scripts + Embedded Pascal `[Code]`)
# =============================================================================

_ISS_SEC_RX = re.compile(r"^\s*\[([A-Za-z0-9_]+)\]")
_ISS_PP_RX = re.compile(r"^\s*#(?:define|include|ifdef|ifndef|if|undef|pragma)\b", re.I)
_ISS_PAS_RX = re.compile(r"^\s*(?:function|procedure)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_inno_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Inno Setup (`.iss`): `#define`/`#include`, `[Setup]`/`[Files]`/`[Registry]` sections, `[Code]` Pascal functions."""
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
        if not s or s.startswith((";", "//")):
            i += 1
            continue

        if _ISS_PP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, (";", "//"))
            end_i = i
            j = i + 1
            while j < n and (j - st) < 60:
                js = lines[j].strip()
                if not js or js.startswith((";", "//")):
                    j += 1
                    continue
                if _ISS_PP_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("preproc", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        ms = _ISS_SEC_RX.match(s)
        if ms:
            sec = ms.group(1)
            st = _attach_leading_comments(lines, i, floor, (";", "//"))
            sec_end = i
            j = i + 1
            while j < n and not _ISS_SEC_RX.match(lines[j].strip()):
                if lines[j].strip():
                    sec_end = j
                j += 1
            if sec.lower() == "code" and sec_end > i:
                # Emit `[Code]` container header + nested Pascal functions/procedures
                events.append(_mk(lines, path, st, i, "class", unique(sec, i + 1), b, _sig_from_line(lines[i]), container_end_line=sec_end + 1))
                k = i + 1
                cfloor = i + 1
                while k <= sec_end:
                    ks = lines[k].strip()
                    mp = _ISS_PAS_RX.match(ks)
                    if mp:
                        pst = _attach_leading_comments(lines, k, cfloor, ("//", ";", "{"))
                        pend = k
                        m = k + 1
                        while m <= sec_end:
                            ms_l = lines[m].strip()
                            if _ISS_PAS_RX.match(ms_l):
                                break
                            if ms_l:
                                pend = m
                            m += 1
                        events.append(_mk(lines, path, pst, pend, "method", unique(f"Code.{mp.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                        cfloor = pend + 1
                        k = cfloor
                        continue
                    k += 1
            else:
                events.append(_mk(lines, path, st, sec_end, "class", unique(sec, i + 1), b, _sig_from_line(lines[i])))
            floor = sec_end + 1
            i = floor
            continue

        i += 1

    return tuple(events)
