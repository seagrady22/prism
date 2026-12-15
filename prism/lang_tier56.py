"""Skeleton extractors for Tier-56 universal OSS languages (stdlib only):
Vimscript (`.vim`), Prisma Schema (`.prisma`), Apple Pkl (`.pkl`),
GNU Automake (`.am`), and Pixar OpenUSD ASCII (`.usda`).

Expands Prism v10.3 to 266 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _find_open_brace_or_semi, _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_vimscript_skeleton",
    "extract_prisma_skeleton",
    "extract_pkl_skeleton",
    "extract_automake_skeleton",
    "extract_usda_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        break
    return cur


def _attach_c_and_slash_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//`, `///`, and `/* ... */` comments above idx."""
    cur = idx
    k = idx - 1
    in_block = False
    while k >= floor:
        s = lines[k].strip()
        if not s:
            if not in_block:
                k -= 1
                continue
            cur = k
            k -= 1
            continue
        if in_block:
            cur = k
            if "/*" in s:
                in_block = False
            k -= 1
            continue
        if s.startswith("//") or s.startswith("@"):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_block = True
            k -= 1
            continue
        break
    return cur


def _mask_c_strings_comments(lines: Sequence[str]) -> list[str]:
    """Replace strings and `//` / `/* */` comments with spaces, preserving line count and braces outside them."""
    out: list[str] = []
    in_block = False
    for line in lines:
        res: list[str] = []
        i = 0
        m = len(line)
        in_str = ""
        while i < m:
            ch = line[i]
            nxt = line[i + 1] if i + 1 < m else ""
            if in_block:
                if ch == "*" and nxt == "/":
                    res.append("  ")
                    in_block = False
                    i += 2
                else:
                    res.append(" ")
                    i += 1
                continue
            if in_str:
                if ch == "\\" and i + 1 < m:
                    res.append("  ")
                    i += 2
                    continue
                if ch == in_str:
                    in_str = ""
                res.append(" ")
                i += 1
                continue
            if ch == "/" and nxt == "/":
                res.append(" " * (m - i))
                break
            if ch == "/" and nxt == "*":
                res.append("  ")
                in_block = True
                i += 2
                continue
            if ch in ('"', "'"):
                in_str = ch
                res.append(" ")
                i += 1
                continue
            res.append(ch)
            i += 1
        out.append("".join(res))
    return out


# =============================================================================
# 1. Vimscript (.vim)
# =============================================================================

_VIM_FUNC_RX = re.compile(
    r"^\s*(?:export\s+)?(?:fu(?:n(?:c(?:t(?:i(?:o(?:n)?)?)?)?)?)?!?\s+|def!?\s+)([A-Za-z0-9_#:.\[\]<>]+)"
)
_VIM_ENDFUNC_RX = re.compile(r"^\s*(?:endf(?:u(?:n(?:c(?:t(?:i(?:o(?:n)?)?)?)?)?)?)?|enddef)\b")
_VIM_CLASS_RX = re.compile(
    r"^\s*(?:export\s+)?(?:abstract\s+)?(class|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_VIM_ENDCLASS_RX = re.compile(r"^\s*(?:endclass|endinterface|endenum)\b")
_VIM_AUGROUP_RX = re.compile(r"^\s*aug(?:r(?:o(?:u(?:p)?)?)?)?!?\s+([A-Za-z0-9_.-]+)")
_VIM_COMMAND_RX = re.compile(r"^\s*com(?:m(?:a(?:n(?:d)?)?)?)?!?\s+(?:-[^\s]+\s+)*([A-Z][A-Za-z0-9_]*)")
_VIM_LET_RX = re.compile(
    r"^\s*(?:export\s+)?(?:let|const|var|final)\s+([A-Za-z0-9_#:]+)"
)
_VIM_HI_RX = re.compile(r"^\s*(?:hi(?:ghlight)?|syn(?:tax)?)\s+")


def _vim_is_comment(s: str) -> bool:
    return s.startswith('"') or s.startswith("#")


def _vim_attach_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if _vim_is_comment(s):
            cur = k
            k -= 1
            continue
        break
    return cur


def _vim_cont_end(lines: Sequence[str], idx: int, n: int) -> int:
    """Advance past Vim line continuations (`\\` at start of next line)."""
    en = idx
    while en + 1 < n and lines[en + 1].lstrip().startswith("\\"):
        en += 1
    return en


def extract_vimscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Vimscript / Vim9script (`.vim`): functions, `def`, `class`/`interface`/`enum`, `augroup`, `command`, config blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def flush_misc(start_i: int, end_i: int) -> None:
        nonlocal floor
        if start_i > end_i:
            return
        # Chunk into manageable <=120-line blocks so huge top-level setup scripts never trigger GIANT_CONST
        cur = start_i
        while cur <= end_i:
            # Skip leading blank/comment lines when locating signature
            first_code = -1
            for k in range(cur, end_i + 1):
                s = lines[k].strip()
                if s and not _vim_is_comment(s):
                    first_code = k
                    break
            if first_code == -1:
                break
            chunk_en = min(end_i, cur + 119)
            # Don't split mid line-continuation
            while chunk_en < end_i and lines[chunk_en + 1].lstrip().startswith("\\"):
                chunk_en += 1
            sig_line = lines[first_code].strip()
            m_let = _VIM_LET_RX.match(lines[first_code])
            m_cmd = _VIM_COMMAND_RX.match(lines[first_code])
            if m_cmd:
                kind = "func"
                sym = unique(f"cmd_{m_cmd.group(1)}", cur + 1)
            elif m_let:
                kind = "const"
                sym = unique(m_let.group(1).replace(":", "_"), cur + 1)
            elif _VIM_HI_RX.match(lines[first_code]):
                kind = "const"
                sym = unique("vim_syntax", cur + 1)
            else:
                kind = "const"
                sym = unique("vim_setup", cur + 1)
            events.append(_mk(lines, path, cur, chunk_en, kind, sym, b, _sig_from_line(sig_line)))
            floor = chunk_en + 1
            cur = chunk_en + 1

    misc_start = -1
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or _vim_is_comment(s):
            i += 1
            continue

        # 1. Vim9 class / interface / enum
        m_cls = _VIM_CLASS_RX.match(ln)
        if m_cls:
            st = _vim_attach_doc(lines, i, floor)
            if misc_start != -1 and misc_start < st:
                flush_misc(misc_start, st - 1)
                misc_start = -1
            end_i = i
            j = i + 1
            while j < n:
                if _VIM_ENDCLASS_RX.match(lines[j]):
                    end_i = j
                    break
                j += 1
            else:
                end_i = n - 1
            # Scan nested methods (`def`) inside class
            methods: list[tuple[int, int, str, str]] = []
            mfloor = i + 1
            mj = i + 1
            while mj < end_i:
                mf = _VIM_FUNC_RX.match(lines[mj])
                if mf:
                    mst = _vim_attach_doc(lines, mj, mfloor)
                    men = mj
                    mk = mj + 1
                    depth = 1
                    while mk < end_i:
                        if _VIM_FUNC_RX.match(lines[mk]):
                            depth += 1
                        elif _VIM_ENDFUNC_RX.match(lines[mk]):
                            depth -= 1
                            if depth == 0:
                                men = mk
                                break
                        mk += 1
                    methods.append((mst, men, mf.group(1), _sig_from_line(lines[mj])))
                    mfloor = men + 1
                    mj = men + 1
                    continue
                mj += 1
            cname = m_cls.group(2)
            if methods:
                hdr_en = max(i, methods[0][0] - 1)
                events.append(
                    _mk(
                        lines, path, st, hdr_en, "class", unique(cname, i + 1), b,
                        _sig_from_line(ln), container_end_line=end_i + 1,
                    )
                )
                for mst, men, mname, msig in methods:
                    events.append(
                        _mk(lines, path, mst, men, "method", unique(f"{cname}.{mname}", mst + 1), b, msig)
                    )
            else:
                events.append(_mk(lines, path, st, end_i, "class", unique(cname, i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = end_i + 1
            continue

        # 2. function[!] / def
        m_fn = _VIM_FUNC_RX.match(ln)
        if m_fn:
            st = _vim_attach_doc(lines, i, floor)
            if misc_start != -1 and misc_start < st:
                flush_misc(misc_start, st - 1)
                misc_start = -1
            depth = 1
            end_i = i
            j = i + 1
            while j < n:
                if _VIM_FUNC_RX.match(lines[j]):
                    depth += 1
                elif _VIM_ENDFUNC_RX.match(lines[j]):
                    depth -= 1
                    if depth == 0:
                        end_i = j
                        break
                j += 1
            else:
                end_i = n - 1
            fname = m_fn.group(1).replace(":", "_")
            events.append(_mk(lines, path, st, end_i, "func", unique(fname, i + 1), b, _sig_from_line(ln)))
            floor = end_i + 1
            i = end_i + 1
            continue

        # 3. augroup <name> ... augroup END
        m_aug = _VIM_AUGROUP_RX.match(ln)
        if m_aug and m_aug.group(1).upper() != "END":
            st = _vim_attach_doc(lines, i, floor)
            if misc_start != -1 and misc_start < st:
                flush_misc(misc_start, st - 1)
                misc_start = -1
            end_i = i
            j = i + 1
            while j < n:
                m2 = _VIM_AUGROUP_RX.match(lines[j])
                if m2 and m2.group(1).upper() == "END":
                    end_i = j
                    break
                j += 1
            else:
                end_i = min(n - 1, i + 80)
            events.append(
                _mk(lines, path, st, end_i, "func", unique(f"augroup_{m_aug.group(1)}", i + 1), b, _sig_from_line(ln))
            )
            floor = end_i + 1
            i = end_i + 1
            continue

        # 4. Top-level command!
        m_cmd = _VIM_COMMAND_RX.match(ln)
        if m_cmd:
            st = _vim_attach_doc(lines, i, floor)
            if misc_start != -1 and misc_start < st:
                flush_misc(misc_start, st - 1)
                misc_start = -1
            end_i = _vim_cont_end(lines, i, n)
            events.append(
                _mk(lines, path, st, end_i, "func", unique(f"cmd_{m_cmd.group(1)}", i + 1), b, _sig_from_line(ln))
            )
            floor = end_i + 1
            i = end_i + 1
            continue

        if misc_start == -1:
            misc_start = _vim_attach_doc(lines, i, floor)
        i = _vim_cont_end(lines, i, n) + 1

    if misc_start != -1 and misc_start < n:
        flush_misc(misc_start, n - 1)

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. Prisma Schema (.prisma)
# =============================================================================

_PRISMA_DECL_RX = re.compile(
    r"^\s*(datasource|generator|model|enum|type|view)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)


def extract_prisma_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Prisma Schema (`.prisma`): `datasource`, `generator`, `model`, `enum`, `type`, `view` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_strings_comments(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        m = _PRISMA_DECL_RX.match(masked[i])
        if not m:
            i += 1
            continue
        kw, name = m.group(1), m.group(2)
        st = _attach_c_and_slash_doc(lines, i, floor)
        _, en, has_brace = _find_open_brace_or_semi(masked, i, n)
        if not has_brace:
            en = i
        kind = "class" if kw in ("model", "type", "view", "enum") else "const"
        events.append(
            _mk(lines, path, st, en, kind, unique(f"{kw}_{name}", i + 1), b, _sig_from_line(lines[i]))
        )
        floor = en + 1
        i = en + 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 3. Apple Pkl (.pkl)
# =============================================================================

_PKL_HDR_RX = re.compile(r"^\s*(?:(?:open|abstract)\s+)?(module|amends|extends)\s+")
_PKL_IMP_RX = re.compile(r"^\s*import\*?\s+")
_PKL_CLASS_RX = re.compile(
    r"^\s*(?:(?:abstract|open|external|local)\s+)*class\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_PKL_TYPEALIAS_RX = re.compile(
    r"^\s*(?:(?:external|local)\s+)*typealias\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_PKL_FUNC_RX = re.compile(
    r"^\s*(?:(?:abstract|external|local|const)\s+)*function\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_PKL_PROP_RX = re.compile(
    r"^(?:(?:hidden|fixed|const|local|external|abstract)\s+)*([A-Za-z_][A-Za-z0-9_]*|`[^`]+`)\s*(?::[^={]*?)?(?:\{|=(?!=))"
)


def _mask_pkl(lines: Sequence[str]) -> list[str]:
    """Mask Pkl `//`, `/* */` comments, single-line strings, and `\"\"\"...\"\"\"` / `#\"\"\"...\"\"\"#` multiline strings."""
    out: list[str] = []
    in_block = False
    ml_hashes = -1  # >=0 when inside `#*""" ... """#*`
    for line in lines:
        res: list[str] = []
        i = 0
        m = len(line)
        in_str = ""
        while i < m:
            ch = line[i]
            nxt = line[i + 1] if i + 1 < m else ""
            if ml_hashes >= 0:
                close_tok = '"""' + ("#" * ml_hashes)
                if line[i : i + len(close_tok)] == close_tok:
                    res.append(" " * len(close_tok))
                    i += len(close_tok)
                    ml_hashes = -1
                else:
                    res.append(" ")
                    i += 1
                continue
            if in_block:
                if ch == "*" and nxt == "/":
                    res.append("  ")
                    in_block = False
                    i += 2
                else:
                    res.append(" ")
                    i += 1
                continue
            if in_str:
                if ch == "\\" and i + 1 < m:
                    res.append("  ")
                    i += 2
                    continue
                if ch == in_str:
                    in_str = ""
                res.append(" ")
                i += 1
                continue
            if ch == "/" and nxt == "/":
                res.append(" " * (m - i))
                break
            if ch == "/" and nxt == "*":
                res.append("  ")
                in_block = True
                i += 2
                continue
            # Check `#*"""` raw multiline string opener
            if ch == "#":
                h = 0
                while i + h < m and line[i + h] == "#":
                    h += 1
                if line[i + h : i + h + 3] == '"""':
                    res.append(" " * (h + 3))
                    i += h + 3
                    ml_hashes = h
                    continue
                if i + h < m and line[i + h] == '"':
                    # Single-line raw string `#* "..." #*`
                    close_tok = '"' + ("#" * h)
                    end_pos = line.find(close_tok, i + h + 1)
                    if end_pos != -1:
                        span = end_pos + len(close_tok) - i
                        res.append(" " * span)
                        i += span
                        continue
            if line[i : i + 3] == '"""':
                res.append("   ")
                i += 3
                ml_hashes = 0
                continue
            if ch == '"':
                in_str = ch
                res.append(" ")
                i += 1
                continue
            res.append(ch)
            i += 1
        out.append("".join(res))
    return out


def _pkl_block_end(lines: Sequence[str], masked: Sequence[str], start_idx: int, limit: int) -> int:
    """Find closing `}` or end of top-level Pkl property/expression (indented continuation or balanced `()[]{}`)."""
    depth_b = 0
    depth_p = 0
    depth_s = 0
    seen_opener = False
    for k in range(start_idx, limit):
        ln = masked[k]
        for ch in ln:
            if ch == "{":
                depth_b += 1
                seen_opener = True
            elif ch == "}":
                depth_b = max(0, depth_b - 1)
            elif ch == "(":
                depth_p += 1
                seen_opener = True
            elif ch == ")":
                depth_p = max(0, depth_p - 1)
            elif ch == "[":
                depth_s += 1
                seen_opener = True
            elif ch == "]":
                depth_s = max(0, depth_s - 1)
        if depth_b == 0 and depth_p == 0 and depth_s == 0:
            if seen_opener:
                return k
            # Check raw unmasked next line for indented continuation (e.g. multiline string/union `typealias`!)
            nxt = k + 1
            if nxt < limit:
                raw_n = lines[nxt]
                if raw_n.strip() and not raw_n.lstrip().startswith("//") and raw_n[0] in (" ", "\t") and not _PKL_PROP_RX.match(masked[nxt]):
                    continue
            return k
    return limit - 1


def extract_pkl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apple Pkl (`.pkl`): `module`/`amends`/`extends`, `import`, `class`, `typealias`, `function`, and top-level properties/objects."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_pkl(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ln = masked[i]
        s = ln.strip()
        if not s:
            i += 1
            continue

        # 1. module / amends / extends header
        if _PKL_HDR_RX.match(ln):
            st = _attach_c_and_slash_doc(lines, i, floor)
            events.append(_mk(lines, path, st, i, "imports", unique("pkl_header", i + 1), b, _sig_from_line(lines[i])))
            floor = i + 1
            i += 1
            continue

        # 2. Coalesced import block
        if _PKL_IMP_RX.match(ln):
            st = _attach_c_and_slash_doc(lines, i, floor)
            en = i
            j = i + 1
            while j < n:
                js = masked[j].strip()
                if not js:
                    j += 1
                    continue
                if _PKL_IMP_RX.match(masked[j]):
                    en = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        # 3. class
        m_cls = _PKL_CLASS_RX.match(ln)
        if m_cls:
            st = _attach_c_and_slash_doc(lines, i, floor)
            open_i, en, has_brace = _find_open_brace_or_semi(masked, i, n)
            if not has_brace:
                en = i
            cname = m_cls.group(1)
            # Extract nested methods (`function`) inside class
            methods: list[tuple[int, int, str, str]] = []
            if has_brace and en > open_i + 1:
                mfloor = open_i + 1
                mj = open_i + 1
                while mj < en:
                    mf = _PKL_FUNC_RX.match(masked[mj])
                    if mf:
                        mst = _attach_c_and_slash_doc(lines, mj, mfloor)
                        men = _pkl_block_end(lines, masked, mj, en)
                        methods.append((mst, men, mf.group(1), _sig_from_line(lines[mj])))
                        mfloor = men + 1
                        mj = men + 1
                        continue
                    mj += 1
            if methods:
                hdr_en = max(open_i, methods[0][0] - 1)
                events.append(
                    _mk(
                        lines, path, st, hdr_en, "class", unique(cname, i + 1), b,
                        _sig_from_line(lines[i]), container_end_line=en + 1,
                    )
                )
                for mst, men, mname, msig in methods:
                    events.append(_mk(lines, path, mst, men, "method", unique(f"{cname}.{mname}", mst + 1), b, msig))
            else:
                events.append(_mk(lines, path, st, en, "class", unique(cname, i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        # 4. typealias
        m_ta = _PKL_TYPEALIAS_RX.match(ln)
        if m_ta:
            st = _attach_c_and_slash_doc(lines, i, floor)
            en = _pkl_block_end(lines, masked, i, n)
            events.append(_mk(lines, path, st, en, "class", unique(m_ta.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        # 5. top-level function
        m_fn = _PKL_FUNC_RX.match(ln)
        if m_fn:
            st = _attach_c_and_slash_doc(lines, i, floor)
            en = _pkl_block_end(lines, masked, i, n)
            events.append(_mk(lines, path, st, en, "func", unique(m_fn.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        # 6. Top-level property / object block (`name { ... }` or `name = ...`)
        m_pr = _PKL_PROP_RX.match(ln)
        if m_pr:
            st = _attach_c_and_slash_doc(lines, i, floor)
            en = _pkl_block_end(lines, masked, i, n)
            pname = m_pr.group(1).strip("`")
            kind = "class" if "{" in ln else "const"
            events.append(_mk(lines, path, st, en, kind, unique(pname, i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        # Unmatched top-level expression (e.g. `when (...) { ... }`, `for (...) { ... }`, bare element)
        if not ln[0].isspace():
            st = _attach_c_and_slash_doc(lines, i, floor)
            en = _pkl_block_end(lines, masked, i, n)
            events.append(_mk(lines, path, st, en, "const", unique("pkl_expr", i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. GNU Automake (.am)
# =============================================================================

_AM_INC_RX = re.compile(r"^\s*-?include\s+")
_AM_IF_RX = re.compile(r"^if\s+([!A-Za-z0-9_]+)")
_AM_ENDIF_RX = re.compile(r"^endif\b")
_AM_ASSIGN_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_@.-]*)\s*(?:\+|:|\?)?=")
_AM_RULE_RX = re.compile(r"^([A-Za-z0-9_.$(){}@/+-][A-Za-z0-9_.$(){}@/+ -]*):(?!=)")


def _am_cont_end(lines: Sequence[str], idx: int, n: int) -> int:
    en = idx
    while en + 1 < n and lines[en].rstrip().endswith("\\"):
        en += 1
    return en


def extract_automake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU Automake (`.am`): `include`, `if ... endif` conditional blocks, macro assignments, and make rules."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue

        # 1. include directives (coalesced)
        if _AM_INC_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _am_cont_end(lines, i, n)
            j = en + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1
                    continue
                if _AM_INC_RX.match(lines[j]):
                    en = _am_cont_end(lines, j, n)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("am_includes", i + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        # 2. Automake `if COND ... endif` block (col-0)
        m_if = _AM_IF_RX.match(ln)
        if m_if:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            depth = 1
            end_i = i
            j = i + 1
            while j < n:
                if _AM_IF_RX.match(lines[j]):
                    depth += 1
                elif _AM_ENDIF_RX.match(lines[j]):
                    depth -= 1
                    if depth == 0:
                        end_i = j
                        break
                j += 1
            else:
                end_i = n - 1
            cond_name = m_if.group(1).lstrip("!")
            events.append(
                _mk(lines, path, st, end_i, "func", unique(f"if_{cond_name}", i + 1), b, _sig_from_line(ln))
            )
            floor = end_i + 1
            i = end_i + 1
            continue

        # 3. Variable / primary assignment (e.g. `bin_PROGRAMS = ...`, `AM_CFLAGS += ...`)
        m_as = _AM_ASSIGN_RX.match(ln)
        if m_as:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _am_cont_end(lines, i, n)
            vname = m_as.group(1).replace("@", "").replace(".", "_")
            events.append(_mk(lines, path, st, en, "const", unique(vname or "am_var", i + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        # 4. Make target rule (`target: deps` + tab-indented recipe)
        m_ru = _AM_RULE_RX.match(ln)
        if m_ru and not ln.startswith("\t"):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _am_cont_end(lines, i, n)
            j = en + 1
            while j < n:
                if lines[j].startswith("\t"):
                    en = _am_cont_end(lines, j, n)
                    j = en + 1
                    continue
                if not lines[j].strip():
                    # Look ahead for another tab recipe line
                    k = j + 1
                    while k < n and not lines[k].strip():
                        k += 1
                    if k < n and lines[k].startswith("\t"):
                        j = k
                        continue
                break
            tname = re.sub(r"[^A-Za-z0-9_]+", "_", m_ru.group(1).strip()).strip("_") or "target"
            events.append(_mk(lines, path, st, en, "func", unique(f"rule_{tname[:40]}", i + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        # Fallback top-level directive
        st = _attach_prefix_doc(lines, i, floor, ("#",))
        en = _am_cont_end(lines, i, n)
        events.append(_mk(lines, path, st, en, "const", unique("am_stmt", i + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 5. Pixar OpenUSD ASCII (.usda)
# =============================================================================

_USDA_PRIM_RX = re.compile(
    r'^\s*(def|over|class)\s+(?:([A-Za-z_][A-Za-z0-9_]*)\s+)?"([^"]+)"'
)
_USDA_VSET_RX = re.compile(r'^\s*variantSet\s+"([^"]+)"\s*=')


def _mask_usda(lines: Sequence[str]) -> list[str]:
    """Mask `#` line comments and double-quoted strings in `.usda`, preserving `()[]{}` structure."""
    out: list[str] = []
    in_triple = False
    for line in lines:
        res: list[str] = []
        i = 0
        m = len(line)
        in_str = False
        while i < m:
            ch = line[i]
            if in_triple:
                if line[i : i + 3] == '"""':
                    res.append("   ")
                    in_triple = False
                    i += 3
                else:
                    res.append(" ")
                    i += 1
                continue
            if in_str:
                if ch == "\\" and i + 1 < m:
                    res.append("  ")
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
                res.append(" ")
                i += 1
                continue
            if ch == "#":
                res.append(" " * (m - i))
                break
            if line[i : i + 3] == '"""':
                res.append("   ")
                in_triple = True
                i += 3
                continue
            if ch == '"':
                in_str = True
                res.append(" ")
                i += 1
                continue
            res.append(ch)
            i += 1
        out.append("".join(res))
    return out


def _find_balanced_delim(masked: Sequence[str], start_idx: int, limit: int, opener: str, closer: str) -> tuple[int, int, bool]:
    depth = 0
    open_i = -1
    for k in range(start_idx, limit):
        for ch in masked[k]:
            if ch == opener:
                if depth == 0:
                    open_i = k
                depth += 1
            elif ch == closer and depth > 0:
                depth -= 1
                if depth == 0:
                    return open_i, k, True
    return open_i, limit - 1, False


def extract_usda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Pixar OpenUSD ASCII (`.usda`): layer metadata header `( ... )` and `def`/`over`/`class` prim hierarchies."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_usda(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    # 1. Optional `#usda 1.0` + layer metadata `( ... )`
    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        if masked[i].lstrip().startswith("("):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            _, en, ok = _find_balanced_delim(masked, i, n, "(", ")")
            if not ok:
                en = i
            sig_src = lines[st].strip() if lines[st].strip().startswith("#usda") else lines[i].strip()
            events.append(_mk(lines, path, st, en, "const", unique("usda_layer", st + 1), b, _sig_from_line(sig_src)))
            floor = en + 1
            i = en + 1
        break

    # 2. Top-level prims (`def`, `over`, `class`) + direct child prims inside large prims
    while i < n:
        m = _USDA_PRIM_RX.match(lines[i])
        if not m:
            i += 1
            continue
        specifier, ptype, pname = m.group(1), m.group(2) or "", m.group(3)
        st = _attach_prefix_doc(lines, i, floor, ("#",))
        open_i, en, ok = _find_balanced_delim(masked, i, n, "{", "}")
        if not ok:
            en = i
        sym_base = f"{ptype}_{pname}" if ptype else f"{specifier}_{pname}"
        sym_base = re.sub(r"[^A-Za-z0-9_]+", "_", sym_base).strip("_") or "prim"

        # If prim is > 40 lines, split out direct child prims / variantSets so large USD scenes stay structured
        children: list[tuple[int, int, str, str, str]] = []
        if ok and (en - i) >= 40:
            cfloor = open_i + 1
            cj = open_i + 1
            while cj < en:
                cm = _USDA_PRIM_RX.match(lines[cj])
                vm = _USDA_VSET_RX.match(lines[cj]) if not cm else None
                if cm or vm:
                    cst = _attach_prefix_doc(lines, cj, cfloor, ("#",))
                    _, cen, cok = _find_balanced_delim(masked, cj, en, "{", "}")
                    if not cok:
                        cen = cj
                    if cm:
                        ckind = "class" if cm.group(1) == "class" else "method"
                        cname = cm.group(3)
                    else:
                        ckind = "method"
                        cname = f"variantSet_{vm.group(1)}"
                    children.append((cst, cen, ckind, cname, _sig_from_line(lines[cj])))
                    cfloor = cen + 1
                    cj = cen + 1
                    continue
                cj += 1

        if children:
            hdr_en = max(open_i, children[0][0] - 1)
            events.append(
                _mk(
                    lines, path, st, hdr_en, "class", unique(sym_base, i + 1), b,
                    _sig_from_line(lines[i]), container_end_line=en + 1,
                )
            )
            for cst, cen, ckind, cname, csig in children:
                events.append(
                    _mk(lines, path, cst, cen, ckind, unique(f"{sym_base}.{cname}", cst + 1), b, csig)
                )
        else:
            events.append(
                _mk(lines, path, st, en, "class", unique(sym_base, i + 1), b, _sig_from_line(lines[i]))
            )
        floor = en + 1
        i = en + 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
