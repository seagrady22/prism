"""Skeleton extractors for Tier-15 universal OSS languages (stdlib only):
AWK (`.awk`), Tcl (`.tcl`), Makefile (`.mk`, `Makefile`), Svelte/Vue SFC (`.svelte`, `.vue`),
and Object Pascal / Free Pascal (`.pas`, `.pp`).

Expands Prism v6.2 to 60 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Sequence

from prism.lang_script_sci import _attach_leading_comments
from prism.lang_tier12 import _find_matching_brace
from prism.skeleton_types import SkeletonEvent, get_core_extractor, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_awk_skeleton",
    "extract_tcl_skeleton",
    "extract_makefile_skeleton",
    "extract_sfc_skeleton",
    "extract_pascal_skeleton",
]


# =============================================================================
# 1. AWK (.awk)
# =============================================================================

_AWK_FN_RX = re.compile(r"^\s*(?:function|func)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_AWK_SPECIAL_RX = re.compile(r"^\s*(BEGIN|END|BEGINFILE|ENDFILE)\b")
_AWK_INC_RX = re.compile(r"^\s*@(?:include|load|namespace)\b")


def _mask_awk_lines(lines: Sequence[str]) -> list[str]:
    """Blank AWK `#` comments, `"..."` strings, and `/regex/` literals."""
    out: list[str] = []
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        prev_sig = ""
        while i < n:
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                prev_sig = '"'
                continue
            if ch == "/" and prev_sig in ("", "(", ",", "=", "~", "!", "&", "|", "?", ":", ";", "{"):
                buf.append(" ")
                i += 1
                in_cc = False
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == "[":
                        in_cc = True
                    elif line[i] == "]":
                        in_cc = False
                    elif line[i] == "/" and not in_cc:
                        buf.append(" ")
                        i += 1
                        break
                    buf.append(" ")
                    i += 1
                prev_sig = "/"
                continue
            if not ch.isspace():
                prev_sig = ch
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def extract_awk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AWK (`.awk`): @include/@load, function defs, BEGIN/END/BEGINFILE/ENDFILE, pattern-action rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_awk_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}"):
            i += 1
            continue

        if _AWK_INC_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = i
            j = i + 1
            while j < n and (not masked[j].strip() or _AWK_INC_RX.match(masked[j].strip())):
                if _AWK_INC_RX.match(masked[j].strip()):
                    end_idx = j
                j += 1
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mf = _AWK_FN_RX.match(ms)
        if mf:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_idx = i
            events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        msp = _AWK_SPECIAL_RX.match(ms)
        if msp:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_idx = i
            events.append(_mk(lines, path, st, end_idx, "func", unique(msp.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        # Pattern-action rule `{ ... }` (either `{` on this line or next non-empty line)
        has_brace = "{" in ms or (i + 1 < n and masked[i + 1].lstrip().startswith("{"))
        st = _attach_leading_comments(lines, i, floor, ("#",))
        if has_brace:
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_idx = i
            events.append(_mk(lines, path, st, end_idx, "block", unique(f"rule_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        else:
            end_idx = i
            while end_idx + 1 < n and lines[end_idx].rstrip().endswith("\\"):
                end_idx += 1
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"pattern_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_idx + 1
        i = floor

    return tuple(events)


# =============================================================================
# 2. Tcl (.tcl)
# =============================================================================

_TCL_IMP_RX = re.compile(r"^\s*(?:package\s+(?:require|provide)|source|namespace\s+import)\b")
_TCL_CONT_RX = re.compile(r"^\s*(?:namespace\s+eval|oo::class\s+create|oo::object\s+create)\s+([A-Za-z0-9_:.-]+)")
_TCL_PROC_RX = re.compile(r"^\s*(?:proc|method|self\s+method)\s+([A-Za-z0-9_:.-]+)")
_TCL_CTOR_RX = re.compile(r"^\s*(constructor|destructor)\b")
_TCL_VAR_RX = re.compile(r"^\s*(?:set|variable|array\s+set|global)\s+([A-Za-z0-9_:.-]+)")


def _mask_tcl_lines(lines: Sequence[str]) -> list[str]:
    """Blank Tcl `#` line comments, backslash escapes `\\{`/`\\}`/`\\\"`, and `"..."` strings."""
    out: list[str] = []
    in_dq = False
    for line in lines:
        if not in_dq and line.lstrip().startswith("#"):
            out.append(" " * len(line))
            continue
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "\\" and i + 1 < n:
                buf.append("  ")
                i += 2
                continue
            if in_dq:
                if ch == '"':
                    in_dq = False
                buf.append(" ")
                i += 1
                continue
            if ch == '"':
                in_dq = True
                buf.append(" ")
                i += 1
                continue
            if ch == ";" and i + 1 < n and line[i + 1 :].lstrip().startswith("#"):
                buf.append(";")
                buf.append(" " * (n - i - 1))
                break
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _find_tcl_cmd_end(lines: Sequence[str], masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int, int]:
    """Return `(last_open_brace_line, end_line)` for a Tcl command (tracking `{}`/`[]` and `\\` continuations)."""
    bdepth = 0
    sdepth = 0
    last_open = -1
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "{":
                if bdepth == 0:
                    last_open = j
                bdepth += 1
            elif ch == "}":
                bdepth = max(0, bdepth - 1)
            elif ch == "[":
                sdepth += 1
            elif ch == "]":
                sdepth = max(0, sdepth - 1)
        if bdepth == 0 and sdepth == 0 and not lines[j].rstrip().endswith("\\"):
            return last_open, j
    return last_open, limit_idx - 1


def extract_tcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Tcl (`.tcl`): package/source imports, namespace/oo::class containers, proc/method, set/variable."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_tcl_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";"):
                i += 1
                continue

            if not prefix and _TCL_IMP_RX.match(ms):
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_idx = _find_tcl_cmd_end(lines, masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _TCL_IMP_RX.match(mj):
                        _, end_idx = _find_tcl_cmd_end(lines, masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _TCL_CONT_RX.match(ms)
            if mc and depth < 3:
                name = mc.group(1).strip(":").replace("::", ".") or f"ns_L{i + 1}"
                st = _attach_leading_comments(lines, i, floor, ("#",))
                open_idx, end_idx = _find_tcl_cmd_end(lines, masked, i, end_lim)
                qname = f"{prefix}{name}"
                if open_idx >= 0 and end_idx > open_idx + 1:
                    hdr_id = unique(qname, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{qname}.", depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mp = _TCL_PROC_RX.match(ms) or _TCL_CTOR_RX.match(ms)
            if mp:
                pname = mp.group(1).strip(":").replace("::", ".")
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_idx = _find_tcl_cmd_end(lines, masked, i, end_lim)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{pname}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mv = _TCL_VAR_RX.match(ms)
            if mv:
                st = _attach_leading_comments(lines, i, floor, ("#",))
                _, end_idx = _find_tcl_cmd_end(lines, masked, i, end_lim)
                vname = mv.group(1).strip(":").replace("::", ".")
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{vname}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Other top-level command / if block
            st = _attach_leading_comments(lines, i, floor, ("#",))
            _, end_idx = _find_tcl_cmd_end(lines, masked, i, end_lim)
            events.append(_mk(lines, path, st, end_idx, "block", unique(f"{prefix}cmd_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Makefile (.mk, Makefile, GNUmakefile)
# =============================================================================

_MK_INC_RX = re.compile(r"^\s*[-s]?include\b")
_MK_DEFINE_RX = re.compile(r"^\s*(?:override\s+|export\s+)*define\s+([A-Za-z0-9_.$()-]+)")
_MK_ENDEF_RX = re.compile(r"^\s*endef\b")
_MK_COND_RX = re.compile(r"^\s*(?:ifeq|ifneq|ifdef|ifndef|else|endif)\b")
_MK_VAR_RX = re.compile(r"^\s*(?:override\s+|export\s+|private\s+)*([A-Za-z_][A-Za-z0-9_.$()-]*)\s*(?::=|::=|\?=|\+=|!=|=)")
_MK_TARGET_RX = re.compile(r"^([^\t#:=][^:=]*):(?!=)")


def extract_makefile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Makefile (`.mk`, `Makefile`): include, define..endef macros, variable assignments, target rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _cont_end(idx: int) -> int:
        j = idx
        while j + 1 < n and lines[j].rstrip().endswith("\\"):
            j += 1
        return j

    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("#") or raw.startswith("\t") or _MK_COND_RX.match(s):
            i += 1
            continue

        if _MK_INC_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _cont_end(i)
            j = end_idx + 1
            while j < n:
                rj = lines[j].strip()
                if not rj:
                    j += 1
                    continue
                if _MK_INC_RX.match(rj):
                    end_idx = _cont_end(j)
                    j = end_idx + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        md = _MK_DEFINE_RX.match(s)
        if md:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = i
            depth = 1
            for j in range(i + 1, n):
                sj = lines[j].strip()
                if _MK_DEFINE_RX.match(sj):
                    depth += 1
                elif _MK_ENDEF_RX.match(sj):
                    depth -= 1
                    if depth <= 0:
                        end_idx = j
                        break
            else:
                end_idx = n - 1
            events.append(_mk(lines, path, st, end_idx, "func", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mv = _MK_VAR_RX.match(s)
        if mv:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _cont_end(i)
            events.append(_mk(lines, path, st, end_idx, "const", unique(mv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mt = _MK_TARGET_RX.match(raw)
        if mt:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _cont_end(i)
            j = end_idx + 1
            while j < n:
                if lines[j].startswith("\t") or (lines[j].strip().startswith("#") and j + 1 < n and lines[j + 1].startswith("\t")):
                    end_idx = _cont_end(j)
                    j = end_idx + 1
                    continue
                if not lines[j].strip():
                    # Look ahead for more recipe lines
                    k = j + 1
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and lines[k].startswith("\t"):
                        j = k
                        continue
                break
            tname = re.sub(r"\s+", "_", mt.group(1).strip())[:40] or f"target_L{i + 1}"
            events.append(_mk(lines, path, st, end_idx, "func", unique(tname, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        # Top-level $(eval ...) / $(call ...)
        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_idx = _cont_end(i)
        events.append(_mk(lines, path, st, end_idx, "block", unique(f"expr_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
        floor = end_idx + 1
        i = floor

    return tuple(events)


# =============================================================================
# 4. Svelte / Vue Single-File Components (.svelte, .vue)
# =============================================================================

_SFC_OPEN_RX = re.compile(r"^\s*<(script|template|style)\b([^>]*)>", re.I)


def extract_sfc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Svelte / Vue SFC (`.svelte`, `.vue`): delegates `<script>` to TS/JS extractor + captures `<template>`/`<style>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # Identify top-level <script>, <template>, <style> sections
    sections: list[tuple[str, int, int]] = []  # (tag, open_idx, close_idx)
    i = 0
    while i < n:
        m = _SFC_OPEN_RX.match(lines[i])
        if m:
            tag = m.group(1).lower()
            close_pat = re.compile(rf"</{tag}\s*>", re.I)
            if close_pat.search(lines[i]):
                sections.append((tag, i, i))
                i += 1
                continue
            depth = 1
            open_pat = re.compile(rf"<{tag}\b", re.I)
            end_i = n - 1
            for j in range(i + 1, n):
                if tag == "template" and open_pat.search(lines[j]) and not close_pat.search(lines[j]):
                    depth += 1
                if close_pat.search(lines[j]):
                    depth -= 1
                    if depth <= 0:
                        end_i = j
                        break
            sections.append((tag, i, end_i))
            i = end_i + 1
            continue
        i += 1

    # Emit events in strict line order across sections and Svelte top-level markup gaps
    cursor = 0

    def _emit_markup(a: int, c: int) -> None:
        while a <= c and not lines[a].strip():
            a += 1
        while c >= a and not lines[c].strip():
            c -= 1
        if a <= c:
            events.append(_mk(lines, path, a, c, "heading", unique("markup", a + 1), b, _sig_from_line(lines[a])))

    seen_ids: set[str] = set()
    for tag, st_i, en_i in sections:
        if st_i > cursor:
            _emit_markup(cursor, st_i - 1)
        if tag == "script":
            if en_i > st_i + 1:
                inner_src = "\n".join(lines[st_i + 1 : en_i])
                ts_extractor = get_core_extractor("ts")
                ts_evs = ts_extractor(inner_src, path + ".ts", band=b) if ts_extractor is not None else ()
                if ts_evs:
                    # Emit `<script>` opening tag header, then shifted TS events
                    events.append(
                        _mk(lines, path, st_i, st_i, "block", unique("script", st_i + 1), b, _sig_from_line(lines[st_i]), container_end_line=en_i + 1)
                    )
                    offset = st_i + 1
                    for ev in ts_evs:
                        sym = ev.event_id.split("::", 1)[1] if "::" in ev.event_id else ev.event_id
                        eid = f"{path}::{sym}"
                        if eid in seen_ids:
                            eid = f"{eid}@L{ev.start_line + offset}"
                        seen_ids.add(eid)
                        ce = ev.container_end_line + offset if ev.container_end_line else 0
                        events.append(
                            replace(
                                ev,
                                event_id=eid,
                                path=path,
                                start_line=ev.start_line + offset,
                                end_line=ev.end_line + offset,
                                container_end_line=ce,
                            )
                        )
                    # Capture trailing uncovered `<script>` body (e.g. Vue `export default defineComponent({...})`)
                    tail_start = (ts_evs[-1].end_line + offset)  # 0-based index of line after last TS event
                    tail_end = en_i - 1
                    while tail_start <= tail_end and not lines[tail_start].strip():
                        tail_start += 1
                    while tail_end >= tail_start and not lines[tail_end].strip():
                        tail_end -= 1
                    if tail_start <= tail_end:
                        events.append(
                            _mk(lines, path, tail_start, tail_end, "block", unique("script_body", tail_start + 1), b, _sig_from_line(lines[tail_start]))
                        )
                else:
                    events.append(_mk(lines, path, st_i, en_i, "block", unique("script", st_i + 1), b, _sig_from_line(lines[st_i])))
            else:
                events.append(_mk(lines, path, st_i, en_i, "block", unique("script", st_i + 1), b, _sig_from_line(lines[st_i])))
        elif tag == "template":
            events.append(_mk(lines, path, st_i, en_i, "heading", unique("template", st_i + 1), b, _sig_from_line(lines[st_i])))
        else:
            events.append(_mk(lines, path, st_i, en_i, "const", unique("style", st_i + 1), b, _sig_from_line(lines[st_i])))
        cursor = en_i + 1

    if cursor < n:
        _emit_markup(cursor, n - 1)

    return tuple(events)


# =============================================================================
# 5. Object Pascal / Free Pascal (.pas, .pp)
# =============================================================================

_PAS_IMP_RX = re.compile(r"^\s*(?:unit|program|library|uses)\b", re.I)
_PAS_SEC_RX = re.compile(r"^\s*(interface|implementation|initialization|finalization)\b", re.I)
_PAS_ROUT_RX = re.compile(
    r"^\s*(?:(?:class|generic)\s+)*(procedure|function|constructor|destructor|operator)\s+([A-Za-z_][A-Za-z0-9_.+*/=<>-]*)",
    re.I,
)
_PAS_TYPE_DECL_RX = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:packed\s+|bitpacked\s+|generic\s+)?(class|record|object|interface|dispinterface|helper)\b",
    re.I,
)
_PAS_BLOCK_OPEN_RX = re.compile(r"\b(?:begin|case|try|record|class|object|interface|asm)\b", re.I)
_PAS_BLOCK_END_RX = re.compile(r"\bend\b", re.I)
_PAS_FORWARD_RX = re.compile(r";\s*(?:forward|external|abstract|overload|virtual|override|inline|cdecl|stdcall|register|static|reintroduce|deprecated|platform|experimental|public|export)\b", re.I)


def _mask_pascal_lines(lines: Sequence[str]) -> list[str]:
    """Blank Pascal `//`, `{ ... }`, `(* ... *)` comments and `'...'` strings."""
    out: list[str] = []
    in_brace = False
    in_paren = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_brace:
                q = line.find("}", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 1 - i))
                    i = q + 1
                    in_brace = False
                continue
            if in_paren:
                q = line.find("*)", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 2 - i))
                    i = q + 2
                    in_paren = False
                continue
            ch = line[i]
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                buf.append(" " * (n - i))
                break
            if ch == "{":
                in_brace = True
                buf.append(" ")
                i += 1
                continue
            if ch == "(" and i + 1 < n and line[i + 1] == "*":
                in_paren = True
                buf.append("  ")
                i += 2
                continue
            if ch == "'":
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "'" and i + 1 < n and line[i + 1] == "'":
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == "'":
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


def _attach_pas_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading Pascal `//`, `{ ... }`, `(* ... *)` comments."""
    cur = idx
    in_b = False
    in_p = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_b:
            cur -= 1
            if "{" in prev:
                in_b = False
            continue
        if in_p:
            cur -= 1
            if "(*" in prev:
                in_p = False
            continue
        if not prev:
            break
        if prev.startswith("//"):
            cur -= 1
            continue
        if prev.endswith("}") and not prev.startswith("{$"):
            cur -= 1
            if "{" not in prev:
                in_b = True
            continue
        if prev.endswith("*)"):
            cur -= 1
            if "(*" not in prev:
                in_p = True
            continue
        break
    return cur


def extract_pascal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Object Pascal / Free Pascal (`.pas`, `.pp`): unit/uses, interface/implementation, class/record types, procedures/functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_pascal_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _find_semi(start_i: int) -> int:
        pdepth = 0
        for j in range(start_i, n):
            for ch in masked[j]:
                if ch == "(":
                    pdepth += 1
                elif ch == ")":
                    pdepth = max(0, pdepth - 1)
                elif ch == ";" and pdepth == 0:
                    return j
        return n - 1

    def _find_end_block(start_i: int, initial_depth: int = 0) -> int:
        depth = initial_depth
        opened = initial_depth > 0
        for j in range(start_i, n):
            mj = masked[j]
            for m in re.finditer(r"\b(?:begin|case|try|record|class|object|interface|dispinterface|asm|end)\b", mj, re.I):
                w = m.group(0).lower()
                if w == "end":
                    if opened:
                        depth -= 1
                        if depth <= 0:
                            return j
                else:
                    # Skip forward declarations like `TMyClass = class;` or `class function`
                    tail = mj[m.end() :].lstrip()
                    if w == "class" and (tail.startswith((";", "of ", "function", "procedure", "var", "const", "property", "operator", "constructor", "destructor"))):
                        continue
                    if w in ("interface", "object") and tail.startswith(";"):
                        continue
                    opened = True
                    depth += 1
        return n - 1

    in_impl = False
    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms or ms.lower() in ("end.", "end;"):
            i += 1
            continue

        msec = _PAS_SEC_RX.match(ms)
        if msec:
            kw = msec.group(1).lower()
            if kw == "implementation":
                in_impl = True
            elif kw == "interface":
                in_impl = False
            st = _attach_pas_doc(lines, i, floor)
            events.append(_mk(lines, path, st, i, "block", unique(f"section.{kw}", i + 1), b, _sig_from_line(lines[i])))
            floor = i + 1
            i = floor
            continue

        if _PAS_IMP_RX.match(ms):
            st = _attach_pas_doc(lines, i, floor)
            end_idx = _find_semi(i)
            j = end_idx + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _PAS_IMP_RX.match(mj):
                    end_idx = _find_semi(j)
                    j = end_idx + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mt = _PAS_TYPE_DECL_RX.match(ms)
        if mt and not re.search(r"=\s*(?:class|interface|object)\s*(?:\([^)]*\))?\s*;", ms, re.I) and " of " not in ms.lower():
            st = _attach_pas_doc(lines, i, floor)
            end_idx = _find_end_block(i, initial_depth=0)
            events.append(_mk(lines, path, st, end_idx, "class", unique(mt.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mr = _PAS_ROUT_RX.match(ms)
        if mr:
            rname = mr.group(2)
            st = _attach_pas_doc(lines, i, floor)
            hdr_end = _find_semi(i)
            # Check if header has directives like `forward;` / `external;` or we're in interface section
            hdr_txt = " ".join(masked[i : min(n, hdr_end + 2)])
            is_proto = (not in_impl) or bool(re.search(r"\b(?:forward|external)\b", hdr_txt, re.I))
            if is_proto:
                end_idx = hdr_end
                # Absorb trailing modifier lines like `inline; overload;`
                while end_idx + 1 < n and re.match(r"^\s*(?:overload|inline|virtual|override|abstract|cdecl|stdcall|register|reintroduce|forward|external|static|deprecated|public|export)\b", masked[end_idx + 1], re.I):
                    end_idx = _find_semi(end_idx + 1)
            else:
                # Scan to the routine's body `begin ... end;` (accounting for local nested procs/vars!)
                # Find first top-level `begin` or `asm` after header
                end_idx = _find_end_block(hdr_end + 1, initial_depth=0)
            kind = "method" if "." in rname else "func"
            events.append(_mk(lines, path, st, end_idx, kind, unique(rname, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        # Coalesce `const` / `var` / `type` (simple aliases) / `resourcestring` blocks until next major section/routine/class
        if re.match(r"^(?:const|var|threadvar|resourcestring|type)\b", ms, re.I):
            kw = ms.split()[0].lower()
            st = _attach_pas_doc(lines, i, floor)
            end_idx = i
            j = i + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _PAS_SEC_RX.match(mj) or _PAS_ROUT_RX.match(mj) or _PAS_TYPE_DECL_RX.match(mj) or re.match(r"^(?:const|var|threadvar|resourcestring|type|begin)\b", mj, re.I):
                    break
                end_idx = j
                j += 1
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"{kw}_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)
