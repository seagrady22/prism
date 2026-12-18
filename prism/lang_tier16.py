"""Skeleton extractors for Tier-16 universal OSS languages (stdlib only):
CSS/SCSS (`.css`, `.scss`), Elm (`.elm`), Vala (`.vala`), WebAssembly Text (`.wat`),
and Objective-C++ (`.mm`).

Expands Prism v6.3 to 65 universal languages (100% Python stdlib, zero external deps).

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
    "extract_css_skeleton",
    "extract_elm_skeleton",
    "extract_vala_skeleton",
    "extract_wat_skeleton",
    "extract_objcpp_skeleton",
]


# =============================================================================
# 1. CSS / SCSS (.css, .scss)
# =============================================================================

_CSS_IMP_RX = re.compile(r"^\s*@(?:import|use|forward|charset|namespace)\b", re.I)
_CSS_FN_RX = re.compile(r"^\s*@(mixin|function)\s+([A-Za-z_][A-Za-z0-9_-]*)", re.I)
_CSS_AT_CONT_RX = re.compile(r"^\s*@(media|supports|layer|container|scope|document)\b", re.I)
_CSS_KEYF_RX = re.compile(r"^\s*@(?:-[a-z]+-)?keyframes\s+([A-Za-z0-9_-]+)", re.I)
_CSS_VAR_RX = re.compile(r"^\s*(\$[A-Za-z_][A-Za-z0-9_-]*|--[A-Za-z0-9_-]+)\s*:")


def extract_css_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """CSS / SCSS (`.css`, `.scss`): @use/@import, @mixin/@function, @media/@layer containers, selectors, $vars."""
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
            if not ms or ms in ("{", "}", ";", "@end"):
                i += 1
                continue

            if not prefix and _CSS_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _CSS_IMP_RX.match(mj):
                        _, end_idx, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _CSS_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}{mf.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mk = _CSS_KEYF_RX.match(ms)
            if mk:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}keyframes.{mk.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            ma = _CSS_AT_CONT_RX.match(ms)
            if ma and depth < 2:
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                tag = f"{prefix}{ma.group(1).lower()}_L{i + 1}"
                if has_brace and open_idx >= 0 and end_idx - open_idx >= 16:
                    hdr_id = unique(tag, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, open_idx, "block", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{hdr_id}.", depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "block", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "block", unique(tag, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mv = _CSS_VAR_RX.match(ms)
            if mv:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mv.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Rule selector block or SCSS @if/@each/@for/@include
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
            sel = re.sub(r"[^A-Za-z0-9_.-]+", "_", ms.split("{", 1)[0].strip()).strip("_")[:36] or f"rule_L{i + 1}"
            kind = "class" if has_brace else "const"
            events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{sel}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. Elm (.elm)
# =============================================================================

_ELM_IMP_RX = re.compile(r"^(?:(?:port|effect)\s+)?(?:module|import)\b")
_ELM_TYPE_RX = re.compile(r"^type\s+(?:alias\s+)?([A-Z][A-Za-z0-9_]*)")
_ELM_PORT_RX = re.compile(r"^port\s+([a-z_][A-Za-z0-9_]*)\s*:")
_ELM_SIG_RX = re.compile(r"^([a-z_][A-Za-z0-9_]*)\s*:")
_ELM_DEF_RX = re.compile(r"^([a-z_][A-Za-z0-9_]*)\b[^:]*=")


def _mask_elm_lines(lines: Sequence[str]) -> list[str]:
    """Blank Elm `--` comments, nested `{- ... -}` comments, `\"\"\"...\"\"\"` and `\"...\"` strings."""
    out: list[str] = []
    blk_depth = 0
    in_tq = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if blk_depth > 0:
                if line[i] == "{" and i + 1 < n and line[i + 1] == "-":
                    blk_depth += 1
                    buf.append("  ")
                    i += 2
                elif line[i] == "-" and i + 1 < n and line[i + 1] == "}":
                    blk_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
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
            if ch == "-" and i + 1 < n and line[i + 1] == "-":
                buf.append(" " * (n - i))
                break
            if ch == "{" and i + 1 < n and line[i + 1] == "-":
                blk_depth = 1
                buf.append("  ")
                i += 2
                continue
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


def _attach_elm_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `--` and `{-| ... -}` / `{- ... -}` doc comments above an Elm declaration."""
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_blk:
            cur -= 1
            if "{-" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith("--"):
            cur -= 1
            continue
        if prev.endswith("-}"):
            cur -= 1
            if "{-" not in prev:
                in_blk = True
            continue
        break
    return cur


def extract_elm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Elm (`.elm`): module/import, type/type alias, port, and col-0 typed functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_elm_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # Identify col-0 anchors
    anchors: list[tuple[int, str, str]] = []  # (line_idx, kind, name)
    for i in range(n):
        raw = masked[i]
        if not raw or raw[0].isspace():
            continue
        s = raw.strip()
        if _ELM_IMP_RX.match(s):
            anchors.append((i, "imports", "imports"))
        elif _ELM_TYPE_RX.match(s):
            mt = _ELM_TYPE_RX.match(s)
            assert mt is not None
            anchors.append((i, "class", mt.group(1)))
        elif _ELM_PORT_RX.match(s):
            mp = _ELM_PORT_RX.match(s)
            assert mp is not None
            anchors.append((i, "func", mp.group(1)))
        elif _ELM_SIG_RX.match(s):
            ms = _ELM_SIG_RX.match(s)
            assert ms is not None
            anchors.append((i, "sig", ms.group(1)))
        elif _ELM_DEF_RX.match(s):
            md = _ELM_DEF_RX.match(s)
            assert md is not None
            anchors.append((i, "func", md.group(1)))

    # Merge adjacent `sig(name)` + `func(name)` pairs
    merged: list[tuple[int, str, str]] = []
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k == "sig" and idx_a + 1 < len(anchors) and anchors[idx_a + 1][1] == "func" and anchors[idx_a + 1][2] == nm:
            merged.append((li, "func", nm))
            idx_a += 2
            continue
        merged.append((li, "func" if k == "sig" else k, nm))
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


# =============================================================================
# 3. Vala (.vala)
# =============================================================================

_VALA_IMP_RX = re.compile(r"^\s*using\s+[A-Za-z_][A-Za-z0-9_.]*\s*;")
_VALA_CONT_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|abstract|sealed|static|extern|compact)\s+)*"
    r"(namespace|class|interface|struct|enum|errordomain)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)
_VALA_ATTR_RX = re.compile(r"^\s*\[[A-Za-z_][A-Za-z0-9_.]*(?:\([^)]*\))?\]\s*$")
_VALA_FN_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|static|virtual|override|abstract|async|"
    r"inline|extern|signal|new|unowned|weak|owned|yield|construct)\s+)*"
    r"(?:[A-Za-z_][A-Za-z0-9_.<>,?*\[\]\s]*?\s+)?"
    r"([~]?[A-Za-z_][A-Za-z0-9_.]*)\s*(?:<[^>]+>\s*)?\("
)
_VALA_CTRL_KW = frozenset({"if", "else", "for", "foreach", "while", "do", "switch", "case", "try", "catch", "finally", "lock", "return", "throw", "yield", "delete", "sizeof", "typeof"})


def _attach_vala_doc(lines: Sequence[str], idx: int, floor: int) -> int:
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
        if _VALA_ATTR_RX.match(prev):
            cur -= 1
            continue
        break
    return cur


def extract_vala_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Vala (`.vala`): using imports, namespace/class/interface/struct/enum containers, methods/signals/consts."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_type: bool = False, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or _VALA_ATTR_RX.match(ms) or ms.startswith("#"):
                i += 1
                continue

            if not prefix and _VALA_IMP_RX.match(ms):
                st = _attach_vala_doc(lines, i, floor)
                end_idx = i
                j = i + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _VALA_IMP_RX.match(mj):
                        end_idx = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _VALA_CONT_RX.match(ms)
            if mc:
                kw, name = mc.group(1), mc.group(2)
                st = _attach_vala_doc(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                qname = f"{prefix}{name}"
                if has_brace and kw not in ("enum", "errordomain") and open_idx >= 0 and end_idx > open_idx + 1 and depth < 4:
                    hdr_id = unique(qname, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{qname}.", in_type=(kw != "namespace"), depth=depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _VALA_FN_RX.match(ms)
            if mf and mf.group(1) not in _VALA_CTRL_KW and "=" not in ms.split("(", 1)[0]:
                st = _attach_vala_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if in_type else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Field / property / const
            st = _attach_vala_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
            nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|\[|\{)", ms)
            cname = nm.group(1) if nm and nm.group(1) not in _VALA_CTRL_KW else f"decl_L{i + 1}"
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{cname}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. WebAssembly Text Format (.wat)
# =============================================================================

_WAT_FORM_RX = re.compile(r"^\s*\(\s*(module|import|func|type|memory|table|global|export|data|elem|start|tag|assert_[a-z_]+)\b(?:\s+(\$[A-Za-z0-9_.$!-]+))?")


def _mask_wat_lines(lines: Sequence[str]) -> list[str]:
    """Blank WAT `;;` comments, nested `(; ... ;)` block comments, and `"..."` strings."""
    out: list[str] = []
    blk_depth = 0
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if blk_depth > 0:
                if line[i] == "(" and i + 1 < n and line[i + 1] == ";":
                    blk_depth += 1
                    buf.append("  ")
                    i += 2
                elif line[i] == ";" and i + 1 < n and line[i + 1] == ")":
                    blk_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if ch == ";" and i + 1 < n and line[i + 1] == ";":
                buf.append(" " * (n - i))
                break
            if ch == "(" and i + 1 < n and line[i + 1] == ";":
                blk_depth = 1
                buf.append("  ")
                i += 2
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


def _find_wat_sexp_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    opened = False
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "(":
                opened = True
                depth += 1
            elif ch == ")" and opened:
                depth -= 1
                if depth == 0:
                    return j
    return limit_idx - 1


def extract_wat_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WebAssembly Text Format (`.wat`): (module), (import), (func), (type), (memory)/(table)/(global)/(export)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_wat_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms == ")":
                i += 1
                continue
            mf = _WAT_FORM_RX.match(ms)
            if mf:
                kw, sym = mf.group(1), mf.group(2)
                st = i
                while st > floor and lines[st - 1].strip().startswith(";;"):
                    st -= 1
                end_idx = _find_wat_sexp_end(masked, i, end_lim)
                if kw == "module" and depth < 2 and end_idx > i + 1:
                    mname = (sym.lstrip("$") if sym else f"module_L{i + 1}")
                    hdr_id = unique(f"{prefix}{mname}", i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, i, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk(i + 1, end_idx + 1, f"{hdr_id}.", depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                    floor = end_idx + 1
                    i = floor
                    continue
                if kw == "import":
                    j = end_idx + 1
                    while j < end_lim:
                        mj = masked[j].strip()
                        if not mj:
                            j += 1
                            continue
                        if mj.startswith("(import"):
                            end_idx = _find_wat_sexp_end(masked, j, end_lim)
                            j = end_idx + 1
                            continue
                        break
                    events.append(_mk(lines, path, st, end_idx, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_idx + 1
                    i = floor
                    continue
                name = (sym.lstrip("$") if sym else f"{kw}_L{i + 1}")
                kind = "func" if kw in ("func", "start") else ("class" if kw in ("type", "memory", "table") else "const")
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{name}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue
            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. Objective-C++ (.mm)
# =============================================================================

_OBJC_IMP_RX = re.compile(r"^\s*(?:#\s*(?:import|include)|@import)\b")
_OBJC_CONT_RX = re.compile(r"^\s*@(interface|implementation|protocol)\s+([A-Za-z_][A-Za-z0-9_]*)")
_OBJC_END_RX = re.compile(r"^\s*@end\b")
_OBJC_METHOD_RX = re.compile(r"^\s*([+-])\s*\([^)]+\)\s*([A-Za-z_][A-Za-z0-9_]*)")
_OBJC_PROP_RX = re.compile(r"^\s*@(?:property|synthesize|dynamic)\b")
_OBJC_CPP_CONT_RX = re.compile(
    r"^\s*(?:template\s*<[^>]*>\s*)?"
    r"(?:namespace(?:\s+([A-Za-z_][A-Za-z0-9_:]*))?|(?:class|struct|enum)\s+([A-Za-z_][A-Za-z0-9_:]*))"
)
_OBJC_CPP_FN_RX = re.compile(
    r"^\s*(?:(?:static|inline|extern|virtual|constexpr|const|unsigned|signed|struct|class|typename|"
    r"__attribute__\s*\(\([^)]*\)\)|API_AVAILABLE\s*\([^)]*\))\s+)*"
    r"(?:[A-Za-z_][A-Za-z0-9_:*&<>\s]*?\s+)([~]?[A-Za-z_][A-Za-z0-9_:]*)\s*\("
)
_OBJC_CTRL_KW = frozenset({"if", "else", "for", "while", "do", "switch", "return", "catch", "sizeof", "alignof"})


def extract_objcpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Objective-C++ (`.mm`): #import/#include, @interface/@implementation/@protocol containers, ObjC methods, C++ funcs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _find_objc_end(start_i: int, end_lim: int) -> int:
        for j in range(start_i + 1, end_lim):
            if _OBJC_END_RX.match(masked[j].strip()):
                return j
        return end_lim - 1

    def _walk_objc(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or ms.startswith("#"):
                i += 1
                continue
            mm = _OBJC_METHOD_RX.match(ms)
            if mm:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method", unique(f"{prefix}{mm.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue
            if _OBJC_PROP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}prop_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue
            i += 1

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";", "@end"):
                i += 1
                continue

            if not prefix and _OBJC_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_idx = i
                j = i + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _OBJC_IMP_RX.match(mj):
                        end_idx = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Preprocessor `#define` / skip `#if/#endif`
            if ms.startswith("#"):
                if re.match(r"^#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)", ms):
                    st = _attach_c_doc_ml(lines, i, floor)
                    end_idx = i
                    while end_idx + 1 < end_lim and lines[end_idx].rstrip().endswith("\\"):
                        end_idx += 1
                    dn = re.match(r"^#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)", ms).group(1)
                    events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{dn}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_idx + 1
                    i = floor
                    continue
                i += 1
                continue

            mo = _OBJC_CONT_RX.match(ms)
            if mo:
                name = mo.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                end_idx = _find_objc_end(i, end_lim)
                qname = f"{prefix}{name}"
                if end_idx > i + 1:
                    hdr_id = unique(qname, i + 1)
                    hdr_idx = len(events)
                    events.append(_mk(lines, path, st, i, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    before = len(events)
                    _walk_objc(i + 1, end_idx, f"{qname}.")
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _OBJC_CPP_CONT_RX.match(ms)
            if mc and "{" in "".join(masked[i : min(end_lim, i + 4)]) and depth < 4:
                raw_nm = mc.group(1) or mc.group(2) or "anonymous_namespace"
                name = raw_nm.replace("::", ".")
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                qname = f"{prefix}{name}"
                if has_brace and open_idx >= 0 and end_idx > open_idx + 1 and not ms.lstrip().startswith("enum"):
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

            mf = _OBJC_CPP_FN_RX.match(ms)
            if mf and mf.group(1) not in _OBJC_CTRL_KW and "=" not in ms.split("(", 1)[0]:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                fname = mf.group(1).replace("::", ".")
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}{fname}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Fallback global/const
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
            nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|\[)", ms)
            cname = nm.group(1) if nm and nm.group(1) not in _OBJC_CTRL_KW else f"decl_L{i + 1}"
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{cname}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)
