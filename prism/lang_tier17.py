"""Skeleton extractors for Tier-17 universal OSS languages (stdlib only):
Rego (`.rego`), CUE (`.cue`), FlatBuffers (`.fbs`), Thrift IDL (`.thrift`),
and PureScript (`.purs`).

Expands Prism v6.4 to 70 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier16 import _attach_elm_doc, _mask_elm_lines
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_rego_skeleton",
    "extract_cue_skeleton",
    "extract_fbs_skeleton",
    "extract_thrift_skeleton",
    "extract_purescript_skeleton",
]


# =============================================================================
# 1. Rego (.rego — Open Policy Agent)
# =============================================================================

_REGO_IMP_RX = re.compile(r"^\s*(?:package|import)\b")
_REGO_DEF_RX = re.compile(r"^\s*default\s+([A-Za-z_][A-Za-z0-9_.]*)")
_REGO_RULE_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(|\s*\[|\s+contains\b|\s+in\b|\s+if\b|\s*:=|\s*=|\s*\{)")


def _mask_rego_lines(lines: Sequence[str]) -> list[str]:
    """Blank Rego `#` comments, `"..."` strings, and `` `...` `` raw strings."""
    out: list[str] = []
    in_raw = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_raw:
                q = line.find("`", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 1 - i))
                    i = q + 1
                    in_raw = False
                continue
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch == "`":
                in_raw = True
                buf.append(" ")
                i += 1
                continue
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
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _find_rego_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    opened = False
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch in "{([":
                depth += 1
                opened = True
            elif ch in "})]":
                depth = max(0, depth - 1)
        if depth == 0:
            s = masked[j].strip()
            if not opened and (s.endswith(("if", "else", ":=", "=", ",")) or (j + 1 < limit_idx and masked[j + 1].lstrip().startswith("{"))):
                continue
            # Also absorb chained `else { ... }` blocks belonging to the same rule
            if j + 1 < limit_idx and re.match(r"^\s*else\b", masked[j + 1]):
                opened = False
                continue
            return j
    return limit_idx - 1


def extract_rego_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Rego (`.rego`): package/import, default values, policy rules & functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_rego_lines(lines)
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

        if _REGO_IMP_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = i
            j = i + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _REGO_IMP_RX.match(mj):
                    end_idx = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        md = _REGO_DEF_RX.match(ms)
        if md:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _find_rego_end(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"default.{md.group(1)}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mr = _REGO_RULE_RX.match(ms)
        if mr:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _find_rego_end(masked, i, n)
            has_body = any("{" in masked[k] for k in range(i, end_idx + 1)) or "(" in ms.split(":=", 1)[0]
            kind = "func" if has_body else "const"
            events.append(_mk(lines, path, st, end_idx, kind, unique(mr.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. CUE (.cue)
# =============================================================================

_CUE_IMP_RX = re.compile(r"^\s*(?:package|import)\b")
_CUE_FIELD_RX = re.compile(r"^\s*(#?_?[A-Za-z_][A-Za-z0-9_$-]*|\"[^\"]+\")\s*\??\s*:")


def _mask_cue_lines(lines: Sequence[str]) -> list[str]:
    """Blank CUE `//`, `/* */` comments and `\"\"\"...\"\"\"` / `\"...\"` / `'...'` strings."""
    out: list[str] = []
    in_blk = False
    in_tq = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_blk:
                q = line.find("*/", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 2 - i))
                    i = q + 2
                    in_blk = False
                continue
            if in_tq:
                if line[i : i + 3] == '"""':
                    buf.append("   ")
                    i += 3
                    in_tq = False
                else:
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_blk = True
                buf.append("  ")
                i += 2
                continue
            if line[i : i + 3] == '"""':
                in_tq = True
                buf.append("   ")
                i += 3
                continue
            if ch in ('"', "'"):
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


def _find_cue_field_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int, int]:
    """Return `(open_brace_line, end_line)` for a CUE field/definition."""
    depth = 0
    open_b = -1
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "{" and depth == 0 and open_b < 0:
                open_b = j
            if ch in "{([":
                depth += 1
            elif ch in "})]":
                depth = max(0, depth - 1)
        if depth == 0:
            s = masked[j].rstrip()
            if s.endswith(("|", "&", "+", ",", ":", "(")):
                continue
            if j + 1 < limit_idx and masked[j + 1].lstrip().startswith(("|", "&")):
                continue
            return open_b, j
    return open_b, limit_idx - 1


def extract_cue_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CUE (`.cue`): package/import, `#Definition` schemas, top-level & nested fields."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_cue_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ",", ")"):
                i += 1
                continue

            if not prefix and _CUE_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx = _find_cue_field_end(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _CUE_IMP_RX.match(mj):
                        _, end_idx = _find_cue_field_end(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _CUE_FIELD_RX.match(lines[i].strip())
            if mf and ":" in masked[i]:
                fname = mf.group(1).strip('"')
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx = _find_cue_field_end(masked, i, end_lim)
                qname = f"{prefix}{fname}"
                if open_idx >= 0 and end_idx - open_idx >= 20 and depth < 2:
                    hdr_id = unique(qname, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{qname}.", depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    kind = "class" if (fname.startswith("#") or open_idx >= 0) else "const"
                    events.append(_mk(lines, path, st, end_idx, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Constraints / comprehension (`for ...`, `if ...`, `@attr(...)`)
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_idx = _find_cue_field_end(masked, i, end_lim)
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}expr_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. FlatBuffers Schema (.fbs)
# =============================================================================

_FBS_IMP_RX = re.compile(r"^\s*(?:include|namespace|attribute|file_identifier|file_extension|root_type)\b")
_FBS_CONT_RX = re.compile(r"^\s*(table|struct|enum|union|rpc_service)\s+([A-Za-z_][A-Za-z0-9_.]*)")


def extract_fbs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """FlatBuffers (`.fbs`): include/namespace/root_type, table/struct/enum/union/rpc_service."""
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

        if _FBS_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            j = end_idx + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _FBS_IMP_RX.match(mj):
                    _, end_idx, _ = _find_open_brace_or_semi(masked, j, n)
                    j = end_idx + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mc = _FBS_CONT_RX.match(ms)
        if mc:
            st = _attach_c_doc_ml(lines, i, floor)
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "class", unique(mc.group(2), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. Thrift IDL (.thrift)
# =============================================================================

_TH_IMP_RX = re.compile(r"^\s*(?:include|cpp_include|namespace|package)\b")
_TH_SVC_RX = re.compile(r"^\s*(?:service|interaction)\s+([A-Za-z_][A-Za-z0-9_]*)")
_TH_TYPE_RX = re.compile(r"^\s*(struct|union|exception|enum|senum)\s+([A-Za-z_][A-Za-z0-9_]*)")
_TH_CONST_RX = re.compile(r"^\s*(?:typedef|const)\s+.*?\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|$)")
_TH_RPC_RX = re.compile(r"^\s*(?:oneway\s+)?[A-Za-z_][A-Za-z0-9_.<>?,\s]*?\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def _mask_thrift_lines(lines: Sequence[str]) -> list[str]:
    """Blank Thrift `//`, `#`, `/* */` comments and `"..."`/`'...'` strings."""
    out: list[str] = []
    in_blk = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_blk:
                q = line.find("*/", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 2 - i))
                    i = q + 2
                    in_blk = False
                continue
            ch = line[i]
            if ch == "#" or (ch == "/" and i + 1 < n and line[i + 1] == "/"):
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_blk = True
                buf.append("  ")
                i += 2
                continue
            if ch in ('"', "'"):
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


def _attach_thrift_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_blk:
            cur -= 1
            if "/*" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith(("//", "#", "@")):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return cur


def extract_thrift_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Thrift IDL (`.thrift`): include/namespace, service+RPC methods, struct/union/exception/enum, typedef/const."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_thrift_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}", ";") or ms.startswith("@"):
            i += 1
            continue

        if _TH_IMP_RX.match(ms):
            st = _attach_thrift_doc(lines, i, floor)
            end_idx = i
            j = i + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _TH_IMP_RX.match(mj):
                    end_idx = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        msv = _TH_SVC_RX.match(ms)
        if msv:
            sname = msv.group(1)
            st = _attach_thrift_doc(lines, i, floor)
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx >= 0 and end_idx > open_idx + 1:
                hdr_id = unique(sname, i + 1)
                hdr_idx = len(events)
                events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                before = len(events)
                mfloor = open_idx + 1
                k = open_idx + 1
                while k < end_idx:
                    mk = masked[k].strip()
                    if not mk or mk.startswith("@"):
                        k += 1
                        continue
                    mr = _TH_RPC_RX.match(mk)
                    if mr:
                        mst = _attach_thrift_doc(lines, k, mfloor)
                        pdepth = 0
                        mend = k
                        for t in range(k, end_idx):
                            for ch in masked[t]:
                                if ch in "({":
                                    pdepth += 1
                                elif ch in ")}":
                                    pdepth = max(0, pdepth - 1)
                            mend = t
                            if pdepth == 0 and (";" in masked[t] or "," in masked[t] or masked[t].rstrip().endswith(")")):
                                break
                        events.append(_mk(lines, path, mst, mend, "method", unique(f"{sname}.{mr.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                        mfloor = mend + 1
                        k = mfloor
                        continue
                    k += 1
                if len(events) == before:
                    events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
            else:
                events.append(_mk(lines, path, st, end_idx if open_idx >= 0 else i, "class", unique(sname, i + 1), b, _sig_from_line(lines[i])))
            floor = (end_idx if open_idx >= 0 else i) + 1
            i = floor
            continue

        mt = _TH_TYPE_RX.match(ms)
        if mt:
            st = _attach_thrift_doc(lines, i, floor)
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            if open_idx < 0:
                end_idx = i
            events.append(_mk(lines, path, st, end_idx, "class", unique(mt.group(2), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mco = _TH_CONST_RX.match(ms)
        if mco:
            st = _attach_thrift_doc(lines, i, floor)
            open_idx, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            if open_idx < 0 and ";" not in masked[i]:
                # Multi-line const `[...]` or `{...}` without `;`
                depth = 0
                end_idx = i
                for t in range(i, n):
                    for ch in masked[t]:
                        if ch in "{[(":
                            depth += 1
                        elif ch in "}])":
                            depth = max(0, depth - 1)
                    end_idx = t
                    if depth == 0:
                        break
            events.append(_mk(lines, path, st, end_idx, "const", unique(mco.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. PureScript (.purs)
# =============================================================================

_PURS_IMP_RX = re.compile(r"^(?:module|import)\b")
_PURS_TYPE_RX = re.compile(r"^(?:data|newtype|type|class|foreign\s+import\s+data)\s+(?:.*\s*=>\s*)?([A-Z][A-Za-z0-9_]*)")
_PURS_INST_RX = re.compile(r"^(?:derive\s+)?(?:newtype\s+)?instance\s+([A-Za-z_][A-Za-z0-9_]*)")
_PURS_FOREIGN_RX = re.compile(r"^foreign\s+import\s+([a-z_][A-Za-z0-9_']*)")
_PURS_SIG_RX = re.compile(r"^([a-z_][A-Za-z0-9_']*)\s*::")
_PURS_DEF_RX = re.compile(r"^([a-z_][A-Za-z0-9_']*)\b")


def extract_purescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PureScript (`.purs`): module/import, data/newtype/type/class/instance, foreign import, col-0 typed funcs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_elm_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    for i in range(n):
        raw = masked[i]
        if not raw or raw[0].isspace():
            continue
        s = raw.strip()
        if _PURS_IMP_RX.match(s):
            anchors.append((i, "imports", "imports"))
        elif _PURS_TYPE_RX.match(s):
            mt = _PURS_TYPE_RX.match(s)
            assert mt is not None
            anchors.append((i, "class", mt.group(1)))
        elif _PURS_INST_RX.match(s):
            mi = _PURS_INST_RX.match(s)
            assert mi is not None
            anchors.append((i, "class", mi.group(1)))
        elif _PURS_FOREIGN_RX.match(s):
            mf = _PURS_FOREIGN_RX.match(s)
            assert mf is not None
            anchors.append((i, "func", mf.group(1)))
        elif _PURS_SIG_RX.match(s):
            ms = _PURS_SIG_RX.match(s)
            assert ms is not None
            anchors.append((i, "sig", ms.group(1)))
        elif _PURS_DEF_RX.match(s) and not re.match(r"^(?:infix[lr]?|else|where)\b", s):
            md = _PURS_DEF_RX.match(s)
            assert md is not None
            anchors.append((i, "func", md.group(1)))

    # Merge `sig(name)` + consecutive pattern-match `func(name)` clauses into one event
    merged: list[tuple[int, str, str]] = []
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k == "sig":
            j = idx_a + 1
            while j < len(anchors) and anchors[j][1] == "func" and anchors[j][2] == nm:
                j += 1
            merged.append((li, "func", nm))
            idx_a = j
            continue
        if k == "func":
            j = idx_a + 1
            while j < len(anchors) and anchors[j][1] == "func" and anchors[j][2] == nm:
                j += 1
            merged.append((li, "func", nm))
            idx_a = j
            continue
        merged.append((li, k, nm))
        idx_a += 1

    floor = 0
    idx_m = 0
    while idx_m < len(merged):
        li, k, nm = merged[idx_m]
        if k == "imports":
            st = _attach_elm_doc(lines, li, floor)
            j = idx_m
            while j + 1 < len(merged) and merged[j + 1][1] == "imports":
                j += 1
            nxt = merged[j + 1][0] if j + 1 < len(merged) else n
            nxt_doc = _attach_elm_doc(lines, nxt, merged[j][0] + 1) if nxt < n else n
            end_i = max(merged[j][0], nxt_doc - 1)
            while end_i > merged[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_m = j + 1
            continue

        st = _attach_elm_doc(lines, li, floor)
        nxt = merged[idx_m + 1][0] if idx_m + 1 < len(merged) else n
        nxt_doc = _attach_elm_doc(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_m += 1

    return tuple(events)
