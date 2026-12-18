"""Skeleton extractors for Tier-14 universal OSS languages (stdlib only):
GraphQL (`.graphql`, `.gql`), Typst (`.typ`), Vyper (`.vy`), Move (`.move`), and Cairo (`.cairo`).

Expands Prism v6.1 to 55 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings / attributes attached to their declaration
  - Non-empty clipped `signature`
  - Container declarations emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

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
    "extract_graphql_skeleton",
    "extract_typst_skeleton",
    "extract_vyper_skeleton",
    "extract_move_skeleton",
    "extract_cairo_skeleton",
]


def _attach_rust_like_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//`, `///`, `/* ... */` comments and `#[...]` attribute lines."""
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
        if prev.startswith("//"):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        if prev.startswith("#[") and "{" not in prev and ";" not in prev:
            cur -= 1
            continue
        break
    return cur


# =============================================================================
# 1. GraphQL (.graphql, .gql)
# =============================================================================

_GQL_DECL_RX = re.compile(
    r"^\s*(?:extend\s+)?(type|interface|input|enum|union|scalar|schema|directive|query|mutation|subscription|fragment)\b"
    r"(?:\s+@?([A-Za-z_][A-Za-z0-9_]*))?"
)


def _mask_graphql_lines(lines: Sequence[str]) -> list[str]:
    """Blank GraphQL `#` comments, `\"\"\"...\"\"\"` block descriptions, and `\"...\"` strings."""
    out: list[str] = []
    in_tq = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_tq:
                if line[i : i + 3] == '"""' and (i == 0 or line[i - 1] != "\\"):
                    buf.append("   ")
                    i += 3
                    in_tq = False
                else:
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if line[i : i + 3] == '"""':
                in_tq = True
                buf.append("   ")
                i += 3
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


def _attach_graphql_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` comments and `\"\"\"...\"\"\"` / `\"...\"` GraphQL description strings."""
    cur = idx
    in_tq = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_tq:
            cur -= 1
            if '"""' in prev:
                in_tq = False
            continue
        if not prev:
            break
        if prev.startswith("#"):
            cur -= 1
            continue
        if prev == '"""':
            cur -= 1
            in_tq = True
            continue
        if prev.endswith('"""'):
            cur -= 1
            if prev.count('"""') == 1:
                in_tq = True
            continue
        if prev.startswith('"') and prev.endswith('"') and len(prev) >= 2:
            cur -= 1
            continue
        break
    return cur


def extract_graphql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GraphQL (`.graphql`, `.gql`): type/interface/input/enum/union/scalar/schema/directive/operations/fragments."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_graphql_lines(lines)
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
        md = _GQL_DECL_RX.match(ms)
        if md:
            kw, name = md.group(1), md.group(2) or f"{md.group(1)}_L{i + 1}"
            st = _attach_graphql_doc(lines, i, floor)
            if kw in ("scalar", "union", "directive"):
                # Scan continuations (`|`, `=`, `on`, parens)
                end_idx = i
                pdepth = 0
                for j in range(i, n):
                    for ch in masked[j]:
                        if ch in "([":
                            pdepth += 1
                        elif ch in ")]":
                            pdepth = max(0, pdepth - 1)
                    end_idx = j
                    if pdepth == 0:
                        if j + 1 < n and masked[j + 1].lstrip().startswith(("|", "&", "@")):
                            continue
                        if masked[j].rstrip().endswith(("=", "|", "&", "on")):
                            continue
                        break
                events.append(_mk(lines, path, st, end_idx, "const", unique(name, i + 1), b, _sig_from_line(lines[i])))
            else:
                open_idx, end_idx = _find_matching_brace(masked, i, n)
                if open_idx < 0:
                    end_idx = i
                kind = "func" if kw in ("query", "mutation", "subscription", "fragment") else "class"
                events.append(_mk(lines, path, st, end_idx, kind, unique(name, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue
        i += 1

    return tuple(events)


# =============================================================================
# 2. Typst (.typ)
# =============================================================================

_TYP_IMP_RX = re.compile(r"^\s*#?(?:import|include)\b")
_TYP_LET_FN_RX = re.compile(r"^\s*#?let\s+([A-Za-z_][A-Za-z0-9_-]*)\s*\(")
_TYP_LET_VAL_RX = re.compile(r"^\s*#?let\s+([A-Za-z_][A-Za-z0-9_-]*)\s*=")
_TYP_SET_SHOW_RX = re.compile(r"^\s*#?(set|show)\b")
_TYP_HEADING_RX = re.compile(r"^(={1,4})\s+(.+)")


def _find_typst_expr_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find balanced end of a Typst `#let` / `#show` / `#set` declaration (`{}`, `()`, `[]`)."""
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
            s = masked[j].rstrip()
            if s.endswith(("=", "=>", ",", "+", ":")):
                continue
            if not opened and j + 1 < limit_idx and masked[j + 1].lstrip().startswith(("{", "(", "[")):
                continue
            return j
    return limit_idx - 1


def extract_typst_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Typst (`.typ`): `#import`/`#include`, `#let fn(...)`, `#let val`, `#show`/`#set`, `=` headings."""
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

        if _TYP_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_idx = _find_typst_expr_end(masked, i, n)
            j = end_idx + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _TYP_IMP_RX.match(mj):
                    end_idx = _find_typst_expr_end(masked, j, n)
                    j = end_idx + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mfn = _TYP_LET_FN_RX.match(ms)
        if mfn:
            st = _attach_c_doc_ml(lines, i, floor)
            end_idx = _find_typst_expr_end(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "func", unique(mfn.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mval = _TYP_LET_VAL_RX.match(ms)
        if mval:
            st = _attach_c_doc_ml(lines, i, floor)
            end_idx = _find_typst_expr_end(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(mval.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mss = _TYP_SET_SHOW_RX.match(ms)
        if mss:
            st = _attach_c_doc_ml(lines, i, floor)
            end_idx = _find_typst_expr_end(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"{mss.group(1)}_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mh = _TYP_HEADING_RX.match(lines[i])
        if mh:
            st = _attach_c_doc_ml(lines, i, floor)
            end_idx = i
            j = i + 1
            while j < n:
                if _TYP_HEADING_RX.match(lines[j]) or _TYP_LET_FN_RX.match(masked[j].strip()) or _TYP_LET_VAL_RX.match(masked[j].strip()):
                    break
                end_idx = j
                j += 1
            while end_idx > i and not lines[end_idx].strip():
                end_idx -= 1
            slug = re.sub(r"[^A-Za-z0-9_]+", "_", mh.group(2).strip()).strip("_")[:32] or f"sec_L{i + 1}"
            events.append(_mk(lines, path, st, end_idx, "heading", unique(slug, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. Vyper (.vy)
# =============================================================================

_VY_IMP_RX = re.compile(r"^(?:import\b|from\s+\S+\s+import\b|implements:|uses:|initializes:|exports:|#\s*pragma\b)")
_VY_CONT_RX = re.compile(r"^(struct|enum|flag|event|interface)\s+([A-Za-z_][A-Za-z0-9_]*)\s*:")
_VY_DEF_RX = re.compile(r"^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_VY_DEC_RX = re.compile(r"^\s*@[A-Za-z_][A-Za-z0-9_.]*")
_VY_VAR_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:")


def _attach_vyper_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` comments and `@decorator` lines above a Vyper declaration."""
    cur = idx
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if prev.startswith("#") or _VY_DEC_RX.match(prev):
            cur -= 1
            continue
        break
    return cur


def _find_indent_block_end(lines: Sequence[str], start_idx: int, base_indent: int, limit_idx: int) -> int:
    """Find end of a Python/Vyper indentation-delimited block (tracking `\"\"\"` docstrings & parens)."""
    # First find the header line ending with `:` at paren depth 0
    pdepth = 0
    hdr_end = start_idx
    for j in range(start_idx, limit_idx):
        ln = lines[j].split("#", 1)[0]
        for ch in ln:
            if ch in "([{":
                pdepth += 1
            elif ch in ")]}":
                pdepth = max(0, pdepth - 1)
        hdr_end = j
        if pdepth == 0 and ln.rstrip().endswith(":"):
            break
    end_idx = hdr_end
    in_tq: str | None = None
    for j in range(hdr_end + 1, limit_idx):
        raw = lines[j]
        s = raw.strip()
        if in_tq is not None:
            end_idx = j
            if in_tq in raw:
                in_tq = None
            continue
        if not s:
            continue
        ind = len(raw) - len(raw.lstrip(" \t"))
        if ind <= base_indent:
            break
        end_idx = j
        for q in ('"""', "'''"):
            if raw.count(q) % 2 == 1:
                in_tq = q
                break
    return end_idx


def extract_vyper_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Vyper (`.vy`): pragma/imports/uses/exports, struct/enum/flag/event/interface, `@external/@internal def`, storage vars."""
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
        raw = lines[i]
        s = raw.strip()
        if not s or (s.startswith("#") and not s.startswith("# pragma")) or _VY_DEC_RX.match(s):
            i += 1
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        if indent > 0:
            i += 1
            continue

        if _VY_IMP_RX.match(s):
            st = _attach_vyper_doc(lines, i, floor)
            end_idx = i
            j = i + 1
            while j < n:
                rj = lines[j].strip()
                if not rj:
                    j += 1
                    continue
                if _VY_IMP_RX.match(rj) and (len(lines[j]) - len(lines[j].lstrip(" \t"))) == 0:
                    end_idx = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mc = _VY_CONT_RX.match(s)
        if mc:
            kw, name = mc.group(1), mc.group(2)
            st = _attach_vyper_doc(lines, i, floor)
            end_idx = _find_indent_block_end(lines, i, 0, n)
            if kw == "interface" and end_idx > i + 1:
                hdr_id = unique(name, i + 1)
                hdr_idx = len(events)
                events.append(_mk(lines, path, st, i, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                before = len(events)
                mfloor = i + 1
                k = i + 1
                while k <= end_idx:
                    md = _VY_DEF_RX.match(lines[k])
                    if md:
                        mst = _attach_vyper_doc(lines, k, mfloor)
                        mend = _find_indent_block_end(lines, k, len(lines[k]) - len(lines[k].lstrip(" \t")), end_idx + 1)
                        events.append(_mk(lines, path, mst, mend, "method", unique(f"{name}.{md.group(1)}", k + 1), b, _sig_from_line(lines[k])))
                        mfloor = mend + 1
                        k = mfloor
                        continue
                    k += 1
                if len(events) == before:
                    events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
            else:
                events.append(_mk(lines, path, st, end_idx, "class", unique(name, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mf = _VY_DEF_RX.match(raw)
        if mf:
            st = _attach_vyper_doc(lines, i, floor)
            end_idx = _find_indent_block_end(lines, i, 0, n)
            events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mv = _VY_VAR_RX.match(s)
        if mv:
            st = _attach_vyper_doc(lines, i, floor)
            # Multi-line type/constant value balanced by parens/brackets/braces
            depth = 0
            end_idx = i
            for j in range(i, n):
                for ch in lines[j].split("#", 1)[0]:
                    if ch in "([{":
                        depth += 1
                    elif ch in ")]}":
                        depth = max(0, depth - 1)
                end_idx = j
                if depth == 0:
                    break
            events.append(_mk(lines, path, st, end_idx, "const", unique(mv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. Move (.move)
# =============================================================================

_MOVE_MOD_RX = re.compile(r"^\s*module\s+([A-Za-z0-9_]+::[A-Za-z_][A-Za-z0-9_]*)\b")
_MOVE_IMP_RX = re.compile(r"^\s*(?:public\s+)?(?:use|friend)\b")
_MOVE_FN_RX = re.compile(
    r"^\s*(?:(?:public(?:\s*\([^)]*\))?|entry|native|inline|macro|package)\s+)*fun\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_MOVE_TYPE_RX = re.compile(
    r"^\s*(?:(?:public(?:\s*\([^)]*\))?|native)\s+)*(struct|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_MOVE_CONST_RX = re.compile(r"^\s*(?:public\s+)?const\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_MOVE_SPEC_RX = re.compile(r"^\s*spec\b(?:\s+(?:fun\s+|struct\s+|schema\s+)?([A-Za-z_][A-Za-z0-9_]*))?")


def extract_move_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Move (`.move`): module containers/headers, use/friend imports, fun, struct/enum, const, spec."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or (ms.startswith("#[") and "{" not in ms and ";" not in ms):
                i += 1
                continue

            mm = _MOVE_MOD_RX.match(ms)
            if mm and depth < 2:
                mname = mm.group(1).replace("::", ".")
                st = _attach_rust_like_doc(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                if has_brace and open_idx >= 0 and end_idx > open_idx + 1:
                    hdr_id = unique(mname, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{mname}.", depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                    floor = end_idx + 1
                    i = floor
                    continue
                else:
                    # Move 2024 top-level `module pkg::mod;`
                    events.append(_mk(lines, path, st, end_idx, "class", unique(mname, i + 1), b, _sig_from_line(lines[i])))
                    prefix = f"{mname}."
                    floor = end_idx + 1
                    i = floor
                    continue

            if _MOVE_IMP_RX.match(ms):
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _MOVE_IMP_RX.match(mj):
                        _, end_idx, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _MOVE_FN_RX.match(ms)
            if mf:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mt = _MOVE_TYPE_RX.match(ms)
            if mt:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{mt.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _MOVE_CONST_RX.match(ms)
            if mc:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mc.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            msp = _MOVE_SPEC_RX.match(ms)
            if msp:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                sname = f"spec_{msp.group(1)}" if msp.group(1) else f"spec_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}{sname}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. Cairo (.cairo)
# =============================================================================

_CAIRO_IMP_RX = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?use\b")
_CAIRO_CONT_RX = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(mod|trait|impl)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_CAIRO_TYPE_RX = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:extern\s+)?(struct|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_CAIRO_FN_RX = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:extern\s+|const\s+)*fn\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_CAIRO_CONST_RX = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:extern\s+)?(const|type)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)


def extract_cairo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Cairo (`.cairo`): use imports, mod/trait/impl containers, struct/enum, fn/extern fn, const/type."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_container: bool = False, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or (ms.startswith("#[") and "{" not in ms and ";" not in ms):
                i += 1
                continue

            if _CAIRO_IMP_RX.match(ms):
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _CAIRO_IMP_RX.match(mj):
                        _, end_idx, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _CAIRO_CONT_RX.match(ms)
            if mc:
                kw, name = mc.group(1), mc.group(2)
                st = _attach_rust_like_doc(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                qname = f"{prefix}{name}"
                if has_brace and open_idx >= 0 and end_idx > open_idx + 1 and depth < 4:
                    hdr_id = unique(qname, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{qname}.", in_container=(kw in ("trait", "impl")), depth=depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "const" if kw == "mod" else "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mt = _CAIRO_TYPE_RX.match(ms)
            if mt:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{mt.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _CAIRO_FN_RX.match(ms)
            if mf:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if in_container else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mco = _CAIRO_CONST_RX.match(ms)
            if mco:
                st = _attach_rust_like_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mco.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)
