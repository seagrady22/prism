"""Skeleton extractors for extended polyglot languages (stdlib only):
Lua (`.lua`), Elixir (`.ex`, `.exs`), Julia (`.jl`), and R (`.r`, `.R`).

Expands Prism v5.1 to 25 universal languages alongside `prism/skeleton.py` (9),
`prism/lang_jvm_clr.py` (6: Java, C#, Kotlin, Swift, Scala, Dart), and
`prism/lang_script_sci.py` (6: PHP, Ruby, Shell, Fortran, MATLAB, Perl).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings / module attributes attached to their declaration
  - Non-empty clipped `signature`
  - Container modules/classes/tables emit a header span (`start..line before first member`) with
    `container_end_line` on the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _attach_leading_comments
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    ev as _ev,
    make_unique as _make_unique,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_lua_skeleton",
    "extract_elixir_skeleton",
    "extract_julia_skeleton",
    "extract_r_skeleton",
    "extract_haskell_skeleton",
    "extract_ocaml_skeleton",
    "extract_erlang_skeleton",
    "extract_clojure_skeleton",
]


# =============================================================================
# 1. Lua (.lua)
# =============================================================================

_LUA_REQ_RX = re.compile(r"^\s*(?:local\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*)?require\s*(?:\(|['\"])")
_LUA_FUNC_RX = re.compile(r"^\s*(?:local\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)\s*\(")
_LUA_ASSIGN_FUNC_RX = re.compile(r"^\s*(?:local\s+)?([A-Za-z_][A-Za-z0-9_.:]*)\s*=\s*function\s*\(")
_LUA_TBL_RX = re.compile(r"^\s*(?:local\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*=\s*\{")
_LUA_CONST_RX = re.compile(r"^\s*(?:local\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*=")
_LUA_CDEF_RX = re.compile(r"^\s*(?:[A-Za-z_][A-Za-z0-9_]*\.)?cdef\s*(?:\(\s*)?\[(=*)\[")
_LUA_OPEN_RX = re.compile(r"(?<![.:])\b(?:function|if|do)\b")
_LUA_CLOSE_RX = re.compile(r"(?<![.:])\bend\b")


def _lua_long_bracket(line: str, pos: int) -> tuple[int, int] | None:
    """If `line[pos:]` begins a Lua long bracket `[=[`, return `(eq_count, end_idx)`."""
    if pos >= len(line) or line[pos] != "[":
        return None
    j = pos + 1
    while j < len(line) and line[j] == "=":
        j += 1
    if j < len(line) and line[j] == "[":
        return (j - pos - 1, j + 1)
    return None


def _mask_lua_lines(lines: Sequence[str]) -> list[str]:
    """Blank `--` / `--[=[...]=]` comments and quoted/long strings while keeping exact line count."""
    out: list[str] = []
    long_eq: int | None = None  # active long comment or long string `]=]` closing level
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if long_eq is not None:
                closer = "]" + "=" * long_eq + "]"
                q = line.find(closer, i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + len(closer) - i))
                    i = q + len(closer)
                    long_eq = None
                continue
            ch = line[i]
            if ch == "-" and i + 1 < n and line[i + 1] == "-":
                lb = _lua_long_bracket(line, i + 2)
                if lb is not None:
                    long_eq, end_open = lb
                    buf.append(" " * (end_open - i))
                    i = end_open
                    continue
                buf.append(" " * (n - i))
                break
            if ch == "[":
                lb = _lua_long_bracket(line, i)
                if lb is not None:
                    long_eq, end_open = lb
                    buf.append(" " * (end_open - i))
                    i = end_open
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


def _find_lua_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    for j in range(start_idx, limit_idx):
        s = masked[j]
        opens = len(_LUA_OPEN_RX.findall(s))
        closes = len(_LUA_CLOSE_RX.findall(s))
        depth += opens - closes
        if j >= start_idx and depth <= 0:
            return j
    return limit_idx - 1


def _find_brace_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    opened = False
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "{":
                opened = True
                depth += 1
            elif ch == "}" and opened:
                depth -= 1
                if depth == 0:
                    return j
        if opened and depth == 0:
            return j
    return start_idx


def _find_paren_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    opened = False
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "(":
                opened = True
                depth += 1
            elif ch == ")" and opened:
                depth = max(0, depth - 1)
        if opened and depth == 0:
            return j
    return start_idx


def _find_bracket_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    opened = False
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "[":
                opened = True
                depth += 1
            elif ch == "]" and opened:
                depth = max(0, depth - 1)
        if opened and depth == 0:
            return j
    return start_idx


def extract_lua_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Lua: require imports, functions (named & table-assigned), and module tables/constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_lua_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = masked[i].strip()
        if not s:
            i += 1
            continue

        if _LUA_REQ_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("--",))
            j = i
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                elif _LUA_REQ_RX.match(mj):
                    j += 1
                else:
                    break
            end_inc = j - 1
            while end_inc > st and not lines[end_inc].strip():
                end_inc -= 1
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_inc + 1
            i = end_inc + 1
            continue

        m_fn = _LUA_FUNC_RX.match(s) or _LUA_ASSIGN_FUNC_RX.match(s)
        if m_fn:
            fname = m_fn.group(1)
            first = _attach_leading_comments(lines, i, floor, ("--",))
            close_idx = _find_lua_end(masked, i, n)
            kind = "method" if (":" in fname or "." in fname) else "func"
            events.append(_ev(path, unique(fname, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_tbl = _LUA_TBL_RX.match(s)
        if m_tbl:
            tname = m_tbl.group(1)
            first = _attach_leading_comments(lines, i, floor, ("--",))
            close_idx = _find_brace_end(masked, i, n)
            # If the table defines nested `key = function(...)` methods, emit container + methods!
            inner_methods: list[tuple[int, int, str, str]] = []
            if close_idx > i + 1:
                m_floor = i + 1
                k = i + 1
                while k < close_idx:
                    sk = masked[k].strip()
                    m_sub = _LUA_ASSIGN_FUNC_RX.match(sk)
                    if m_sub:
                        m_first = _attach_leading_comments(lines, k, m_floor, ("--",))
                        m_end = min(close_idx - 1, _find_lua_end(masked, k, close_idx))
                        inner_methods.append((m_first, m_end, m_sub.group(1), _sig_from_line(lines[k])))
                        m_floor = m_end + 1
                        k = m_end + 1
                        continue
                    k += 1
            if inner_methods:
                hdr_end = max(first + 1, inner_methods[0][0])
                events.append(
                    _ev(
                        path,
                        unique(tname, first + 1),
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                )
                for ms, me, mname, msig in inner_methods:
                    events.append(_ev(path, unique(f"{tname}.{mname}", ms + 1), "method", ms + 1, me + 1, msig, lines, b))
            else:
                # Cap huge pure-data tables cleanly as `block` instead of `const` to avoid GIANT_CONST noise
                span_len = close_idx - first + 1
                kind = "block" if span_len > 180 else "const"
                events.append(_ev(path, unique(tname, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_cdef = _LUA_CDEF_RX.match(lines[i])
        if m_cdef:
            closer = "]" + m_cdef.group(1) + "]"
            first = _attach_leading_comments(lines, i, floor, ("--",))
            end_idx = i
            start_col = m_cdef.end()
            for j in range(i, n):
                search_from = start_col if j == i else 0
                if lines[j].find(closer, search_from) >= 0:
                    end_idx = j
                    break
                end_idx = j
            events.append(_ev(path, unique("ffi.cdef", first + 1), "block", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_c = _LUA_CONST_RX.match(s)
        if m_c and not s.startswith(("return ", "if ", "for ", "while ", "end")):
            cname = m_c.group(1)
            first = _attach_leading_comments(lines, i, floor, ("--",))
            end_idx = i
            if "(" in s and s.count("(") > s.count(")"):
                end_idx = _find_paren_end(masked, i, n)
            events.append(_ev(path, unique(cname, first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        i += 1

    if not events:
        sig_ln = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig_ln:
            events.append(_ev(path, unique("lua_doc", 1), "doc", 1, n, _sig_from_line(sig_ln), lines, b))
    return tuple(events)


# =============================================================================
# 2. Elixir (.ex, .exs)
# =============================================================================

_EX_USE_RX = re.compile(r"^\s*(?:use|import|alias|require)\s+[A-Za-z_:]")
_EX_MOD_RX = re.compile(r"^\s*(defmodule|defprotocol|defimpl)\s+([A-Za-z0-9_.,:\s]+?)(?:\s+for\s+([A-Za-z0-9_.,:\s]+?))?\s+do\b")
_EX_DEF_RX = re.compile(r"^\s*(def|defp|defn|defnp|defmacro|defmacrop|defguard|defguardp|defdelegate|deftransform|deftransformp)\s+([A-Za-z_][A-Za-z0-9_?!]*|[^\s(a-zA-Z0-9_]+)")
_EX_STRUCT_RX = re.compile(r"^\s*(defstruct|defexception)\b")
_EX_ATTR_RX = re.compile(r"^\s*@(?:doc|moduledoc|typedoc|spec|type|typep|opaque|callback|macrocallback|impl|behaviour|behavior|deprecated|compile|enforce_keys|derive|before_compile)\b")
_EX_DO_OPEN_RX = re.compile(r"(?<!:)\b(?:do|fn)\b(?!:)")
_EX_END_RX = re.compile(r"(?<!:)\bend\b(?!:)")
_EX_INLINE_DO_RX = re.compile(r"(?:,\s*|\A\s*)do:")


def _find_unescaped(line: str, needle: str, start: int = 0) -> int:
    """Return index of first unescaped occurrence of `needle` in `line[start:]`, or -1."""
    pos = start
    while True:
        q = line.find(needle, pos)
        if q < 0:
            return -1
        bs = 0
        k = q - 1
        while k >= 0 and line[k] == "\\":
            bs += 1
            k -= 1
        if bs % 2 == 0:
            return q
        pos = q + len(needle)


def _is_elixir_heredoc_close(line: str, delim: str) -> bool:
    """Elixir heredoc closers (`\"\"\"` or `'''`) must be preceded only by whitespace on their line."""
    return line.lstrip().startswith(delim)


def _mask_elixir_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` comments, `\"\"\"`/`'''` heredocs, sigils, and quoted strings preserving line count."""
    out: list[str] = []
    heredoc: str | None = None
    sigil_state: tuple[str, bool] | None = None
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if heredoc is not None:
                if i == 0:
                    ls = line.lstrip()
                    if ls.startswith(heredoc):
                        q = n - len(ls)
                        buf.append(" " * (q + 3))
                        i = q + 3
                        heredoc = None
                    else:
                        buf.append(" " * n)
                        i = n
                else:
                    q = _find_unescaped(line, heredoc, i)
                    if q < 0:
                        buf.append(" " * (n - i))
                        i = n
                    else:
                        buf.append(" " * (q + 3 - i))
                        i = q + 3
                        heredoc = None
                continue
            if sigil_state is not None:
                closer, raw_sigil = sigil_state
                while i < n:
                    if not raw_sigil and line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == closer:
                        buf.append(" ")
                        i += 1
                        sigil_state = None
                        break
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if line.startswith('"""', i) or line.startswith("'''", i):
                heredoc = line[i : i + 3]
                buf.append("   ")
                i += 3
                continue
            if ch == "~" and i + 2 < n and line[i + 1].isalpha():
                delim = line[i + 2]
                if line.startswith('"""', i + 2) or line.startswith("'''", i + 2):
                    heredoc = line[i + 2 : i + 5]
                    buf.append("     ")
                    i += 5
                    continue
                pairs = {"(": ")", "[": "]", "{": "}", "<": ">"}
                if delim in pairs or delim in ('"', "'", "/", "|"):
                    closer = pairs.get(delim, delim)
                    raw_sigil = line[i + 1].isupper()
                    buf.append("   ")
                    i += 3
                    closed = False
                    while i < n:
                        if not raw_sigil and line[i] == "\\" and i + 1 < n:
                            buf.append("  ")
                            i += 2
                            continue
                        if line[i] == closer:
                            buf.append(" ")
                            i += 1
                            closed = True
                            break
                        buf.append(" ")
                        i += 1
                    if not closed and delim in pairs:
                        sigil_state = (closer, raw_sigil)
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


_EX_MODDOC_RX = re.compile(r"^\s*@moduledoc\b")
_EX_TYPE_DECL_RX = re.compile(r"^\s*@(?:type|typep|opaque|callback|macrocallback)\s+([A-Za-z_][A-Za-z0-9_?!]*)")


def _attach_elixir_leading(lines: Sequence[str], masked: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` comments and `@doc`/`@spec`/`@impl` (including multi-line `@spec` & `\"\"\"`/`~S\"\"\"` heredocs)."""
    base_indent = len(lines[idx]) - len(lines[idx].lstrip())
    cur = idx
    while cur > floor:
        prev_idx = cur - 1
        # Bridge a single blank line only if an Elixir attribute / doc heredoc sits immediately above it
        if not lines[prev_idx].strip():
            if prev_idx > floor and lines[prev_idx - 1].strip():
                cand = lines[prev_idx - 1].strip()
                if _EX_ATTR_RX.match(cand) or cand.endswith('"""') or cand.endswith("'''"):
                    prev_idx -= 1
                else:
                    break
            else:
                break
        prev = lines[prev_idx].strip()
        if prev.startswith("#") or _EX_ATTR_RX.match(prev):
            cur = prev_idx
            continue
        # Walk back over a `@doc """..."""` or `@doc ~S"""..."""` heredoc directly above
        if (prev.endswith('"""') and not prev.endswith('\\"""')) or (
            prev.endswith("'''") and not prev.endswith("\\'''")
        ):
            delim = prev[-3:]
            k = prev_idx
            first_u = _find_unescaped(prev, delim, 0)
            if first_u < 0 or _find_unescaped(prev, delim, first_u + 3) < 0:
                k -= 1
                while k >= floor and _find_unescaped(lines[k], delim, 0) < 0:
                    k -= 1
            if k >= floor and _EX_ATTR_RX.match(lines[k].strip()):
                cur = k
                continue
        # Walk back over continuation lines of a multi-line `@spec` / `@doc` attribute
        # (either deeper indent, or closing `)` / `]` / `}` / `::` / `|` at base_indent).
        prev_indent = len(lines[prev_idx]) - len(lines[prev_idx].lstrip())
        if prev_indent > base_indent or prev.startswith((")", "]", "}", "::", "|")):
            k = prev_idx - 1
            while k >= floor:
                ks = lines[k].strip()
                if not ks:
                    k -= 1
                    continue
                if _EX_ATTR_RX.match(ks):
                    cur = k
                    break
                k_ind = len(lines[k]) - len(lines[k].lstrip())
                if k_ind > base_indent or ks.startswith((")", "]", "}", "::", "|")):
                    k -= 1
                    continue
                break
            else:
                break
            if cur == k:
                continue
        break
    return cur


def _find_elixir_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    seen_open = False
    for j in range(start_idx, limit_idx):
        s = masked[j]
        opens = len(_EX_DO_OPEN_RX.findall(s))
        closes = len(_EX_END_RX.findall(s))
        if opens:
            seen_open = True
        depth += opens - closes
        if seen_open and depth <= 0:
            return j
    return limit_idx - 1


def _find_elixir_def_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Resolve `def foo(...) do ... end`, single-line/multi-line `def foo(...), do: ...`, or bodyless heads."""
    pd = 0
    seen_inline_do = False
    for j in range(start_idx, limit_idx):
        s = masked[j]
        if not seen_inline_do and pd == 0 and _EX_INLINE_DO_RX.search(s):
            seen_inline_do = True
        for ch in s:
            if ch in "([{":
                pd += 1
            elif ch in ")]}":
                pd = max(0, pd - 1)
        if not seen_inline_do and pd == 0 and _EX_DO_OPEN_RX.search(s):
            return _find_elixir_end(masked, start_idx, limit_idx)
        if seen_inline_do:
            # Inline `, do: expr` (possibly multi-line map/list or `defp foo,\n  do:\n    expr`)
            if pd == 0 and not s.rstrip().endswith((",", "\\", "|>", "+", "-", "and", "or", "when", "do:", "else:", "rescue:", "catch:", "after:")):
                return j
        elif pd == 0:
            st = s.rstrip()
            if st and not st.endswith((",", "\\", "when", "->")):
                # Check if next non-empty line starts with `when` or `do`
                nxt = j + 1
                while nxt < limit_idx and not masked[nxt].strip():
                    nxt += 1
                if nxt < limit_idx and re.match(r"^\s*(?:when\b|do\b|,\s*do:|do:)", masked[nxt]):
                    continue
                return j
    return start_idx


def extract_elixir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Elixir: defmodule/defprotocol/defimpl containers, def/defp/defmacro/defguard, use/import/alias."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_elixir_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            s = masked[i].strip()
            if not s:
                i += 1
                continue

            # Standalone `@moduledoc """..."""` / `@moduledoc ~S"""..."""` inside a module
            if _EX_MODDOC_RX.match(lines[i]) and ('"""' in lines[i] or "'''" in lines[i]):
                delim = '"""' if '"""' in lines[i] else "'''"
                open_pos = _find_unescaped(lines[i], delim, 0)
                end_doc = i
                if open_pos >= 0 and _find_unescaped(lines[i], delim, open_pos + 3) < 0:
                    end_doc = i + 1
                    while end_doc < end_lim and not _is_elixir_heredoc_close(lines[end_doc], delim):
                        end_doc += 1
                    if end_doc >= end_lim:
                        end_doc = end_lim - 1
                dname = f"{prefix}.__doc__" if prefix else "__doc__"
                events.append(_ev(path, unique(dname, i + 1), "doc", i + 1, end_doc + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_doc + 1
                i = end_doc + 1
                continue

            if _EX_USE_RX.match(s):
                st = _attach_elixir_leading(lines, masked, i, floor)
                base_ind = len(lines[i]) - len(lines[i].lstrip())
                j = i
                prev_cont = False
                b_depth = 0
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                    elif _EX_USE_RX.match(mj) and b_depth <= 0 and not prev_cont:
                        b_depth = (
                            mj.count("(") - mj.count(")")
                            + mj.count("[") - mj.count("]")
                            + mj.count("{") - mj.count("}")
                        )
                        prev_cont = mj.endswith(",")
                        j += 1
                    elif b_depth > 0 or prev_cont or (len(lines[j]) - len(lines[j].lstrip())) > base_ind:
                        b_depth += (
                            mj.count("(") - mj.count(")")
                            + mj.count("[") - mj.count("]")
                            + mj.count("{") - mj.count("}")
                        )
                        prev_cont = mj.endswith(",")
                        j += 1
                    else:
                        break
                end_inc = j - 1
                while end_inc > st and not lines[end_inc].strip():
                    end_inc -= 1
                ename = f"{prefix}.imports" if prefix else "imports"
                events.append(_ev(path, unique(ename, st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_inc + 1
                i = end_inc + 1
                continue

            m_mod = _EX_MOD_RX.match(s)
            if m_mod:
                raw_name = m_mod.group(2).strip()
                if m_mod.group(3):
                    raw_name = f"{raw_name}.{m_mod.group(3).strip()}"
                raw_name = re.sub(r"\s+", "", raw_name)
                full_name = f"{prefix}.{raw_name}" if prefix else raw_name
                first = _attach_elixir_leading(lines, masked, i, floor)
                close_idx = _find_elixir_end(masked, i, end_lim)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i + 1:
                    _walk(i + 1, close_idx, full_name)
                if len(events) > hdr_idx + 1:
                    first_child_line = events[hdr_idx + 1].start_line
                    hdr_end = max(first + 1, first_child_line - 1)
                    events[hdr_idx] = _ev(
                        path,
                        hdr_sym,
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_def = _EX_DEF_RX.match(s)
            if m_def:
                fname = m_def.group(2)
                full_name = f"{prefix}.{fname}" if prefix else fname
                kind = "method" if prefix else "func"
                first = _attach_elixir_leading(lines, masked, i, floor)
                close_idx = _find_elixir_def_end(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_type_decl = _EX_TYPE_DECL_RX.match(lines[i])
            if m_type_decl:
                tname = m_type_decl.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_elixir_leading(lines, masked, i, floor)
                base_ind = len(lines[i]) - len(lines[i].lstrip())
                end_idx = i
                j = i + 1
                while j < end_lim and lines[j].strip() and (len(lines[j]) - len(lines[j].lstrip())) > base_ind:
                    end_idx = j
                    j += 1
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_st = _EX_STRUCT_RX.match(s)
            if m_st:
                sname = m_st.group(1)
                full_name = f"{prefix}.{sname}" if prefix else sname
                first = _attach_elixir_leading(lines, masked, i, floor)
                end_idx = i
                if "[" in s and s.count("[") > s.count("]"):
                    depth_b = 0
                    for j in range(i, end_lim):
                        depth_b += masked[j].count("[") - masked[j].count("]")
                        end_idx = j
                        if depth_b <= 0:
                            break
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            # Protobuf / Ecto / TypedStruct / Phoenix LiveView declarative `field`/`oneof`/`attr`/`set` runs inside modules
            _ex_decl_run_rx = r"^(?:field|oneof|attr|set|belongs_to|has_many|has_one|many_to_many|embeds_one|embeds_many)\s+:"
            if prefix and re.match(_ex_decl_run_rx, s):
                first = _attach_elixir_leading(lines, masked, i, floor)
                base_ind = len(lines[i]) - len(lines[i].lstrip())
                j = i
                end_idx = i
                while j < end_lim and (j - first) < 160:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if re.match(_ex_decl_run_rx, mj) or (len(lines[j]) - len(lines[j].lstrip())) > base_ind:
                        end_idx = j
                        j += 1
                    else:
                        break
                events.append(_ev(path, unique(f"{prefix}.fields", first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            # Phoenix/Ecto/Absinthe/Ash/Spark/ExUnit DSL `do ... end` blocks inside modules (single-line or multi-line `slot :name,\n  ... do`)
            m_dsl = re.match(
                r"^\s*([a-z_][a-z0-9_?!]*)(?:\s+.*)?\bdo\s*$",
                s,
            )
            dsl_do_line = i
            if not m_dsl and prefix and re.match(r"^(?:slot|schema|embedded_schema|scope|pipeline|live_session|describe|attributes|actions|relationships|validations|changes|preparations|calculations|aggregates|policies|resource)\b", s):
                base_ind = len(lines[i]) - len(lines[i].lstrip())
                for k in range(i + 1, min(end_lim, i + 8)):
                    mk = masked[k].strip()
                    if not mk:
                        continue
                    if (len(lines[k]) - len(lines[k].lstrip())) <= base_ind:
                        break
                    if re.search(r"\bdo\s*$", mk):
                        m_dsl = re.match(r"^\s*([a-z_][a-z0-9_?!]*)\b", s)
                        dsl_do_line = k
                        break
            if m_dsl and m_dsl.group(1) not in {"end", "else", "rescue", "catch", "after", "fn"}:
                kw = m_dsl.group(1)
                m_arg = re.match(r"^\s*" + re.escape(kw) + r"\s+(:[A-Za-z_][A-Za-z0-9_]*|\"[^\"]+\"|[A-Za-z_][A-Za-z0-9_.]*)", lines[i])
                arg = re.sub(r"[^A-Za-z0-9_]+", "_", m_arg.group(1)).strip("_") if m_arg else ""
                dname = f"{kw}_{arg}" if arg else kw
                full_name = f"{prefix}.{dname}" if prefix else dname
                first = _attach_elixir_leading(lines, masked, i, floor)
                close_idx = _find_elixir_end(masked, dsl_do_line, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "method" if prefix else "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            # Compile-time module-body multi-line sigil or plain heredoc constants
            # (`@safe_modules ~w( ... )a`, `@mix_template """..."""`, `words = ~w(...)`)
            m_sigil = (
                re.match(
                    r"""^\s*(?:@([a-z_][A-Za-z0-9_?!]*)\s+|([a-z_][A-Za-z0-9_?!]*)\s*=\s*)(?:~([A-Za-z])(\"{3}|'{3}|[\(\[\{<])|(\"{3}|'{3}))""",
                    lines[i],
                )
                if prefix and not _EX_ATTR_RX.match(lines[i])
                else None
            )
            if m_sigil:
                aname = m_sigil.group(1) or m_sigil.group(2)
                sig_ch = m_sigil.group(3) or ""
                delim = m_sigil.group(4) or m_sigil.group(5)
                full_name = f"{prefix}.{aname}" if prefix else aname
                first = _attach_elixir_leading(lines, masked, i, floor)
                end_idx = i
                if delim in ('"""', "'''"):
                    if _find_unescaped(lines[i], delim, m_sigil.end()) < 0:
                        for j in range(i + 1, end_lim):
                            end_idx = j
                            if _is_elixir_heredoc_close(lines[j], delim):
                                break
                else:
                    closer = {"(": ")", "[": "]", "{": "}", "<": ">"}[delim]
                    raw_sig = sig_ch.isupper()
                    found_close = False
                    for j in range(i, end_lim):
                        ln_txt = lines[j]
                        k = m_sigil.end() if j == i else 0
                        end_idx = j
                        while k < len(ln_txt):
                            if not raw_sig and ln_txt[k] == "\\" and k + 1 < len(ln_txt):
                                k += 2
                                continue
                            if ln_txt[k] == closer:
                                found_close = True
                                break
                            k += 1
                        if found_close:
                            break
                kind = "block" if (end_idx - first >= 25) else "const"
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            # Compile-time module-body multi-line data assignments & macro calls (`country_attrs = [ ... ]`,
            # `@core_checks [ ... ]`, `matcher(:modules, [ ... ])` inside `defmodule`)
            m_assign = (
                re.match(r"^\s*([a-z_][A-Za-z0-9_?!]*)\s*=\s*(?:%?[A-Za-z0-9_.]*[\[\{\(])", s)
                or (
                    re.match(r"^\s*@([a-z_][A-Za-z0-9_?!]*)\s+(?:%?[A-Za-z0-9_.]*[\[\{\(])", s)
                    if not _EX_ATTR_RX.match(lines[i])
                    else None
                )
                or (
                    re.match(r"^\s*([a-z_][a-z0-9_?!]*)\s*\(", s)
                    if (s.count("(") > s.count(")") or s.count("[") > s.count("]") or s.count("{") > s.count("}"))
                    else None
                )
            ) if prefix else None
            if m_assign:
                aname = m_assign.group(1)
                full_name = f"{prefix}.{aname}" if prefix else aname
                first = _attach_elixir_leading(lines, masked, i, floor)
                d_br = d_cu = d_pa = 0
                end_idx = i
                for j in range(i, end_lim):
                    for ch in masked[j]:
                        if ch == "[": d_br += 1
                        elif ch == "]" and d_br > 0: d_br -= 1
                        elif ch == "{": d_cu += 1
                        elif ch == "}" and d_cu > 0: d_cu -= 1
                        elif ch == "(": d_pa += 1
                        elif ch == ")" and d_pa > 0: d_pa -= 1
                    end_idx = j
                    if d_br == 0 and d_cu == 0 and d_pa == 0:
                        break
                kind = "block" if (end_idx - first >= 25) else "const"
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    # Fallback for module-less Elixir config/script files (e.g. `.credo.exs`, `credo.ex`, `config.exs`)
    if not events:
        floor = 0
        i = 0
        while i < n:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue
            st = _attach_elixir_leading(lines, masked, i, floor)
            d_br = d_cu = d_pa = 0
            end_i = i
            started_delim = False
            for j in range(i, n):
                for ch in masked[j]:
                    if ch == "[": d_br += 1; started_delim = True
                    elif ch == "]" and d_br > 0: d_br -= 1
                    elif ch == "{": d_cu += 1; started_delim = True
                    elif ch == "}" and d_cu > 0: d_cu -= 1
                    elif ch == "(": d_pa += 1; started_delim = True
                    elif ch == ")" and d_pa > 0: d_pa -= 1
                end_i = j
                if d_br == 0 and d_cu == 0 and d_pa == 0:
                    if started_delim or not masked[j].rstrip().endswith(("=", ",", "|>", "+", "-", "and", "or")):
                        break
            m_as = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_?!]*)\s*=", lines[i])
            nm = m_as.group(1) if m_as else f"config_L{i + 1}"
            kind = "block" if (end_i - st >= 20) else "const"
            events.append(_ev(path, unique(nm, st + 1), kind, st + 1, end_i + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_i + 1
            i = floor
    return tuple(events)


# =============================================================================
# 3. Julia (.jl)
# =============================================================================

_JL_IMP_RX = re.compile(r"^\s*(?:using|import|export)\b|^\s*include\s*\(")
_JL_MOD_RX = re.compile(r"^\s*(?:bare)?module\s+([A-Za-z_][A-Za-z0-9_!]*)\b")
_JL_TYPE_RX = re.compile(r"^\s*(?:(?:mutable\s+)?struct|(?:abstract|primitive)\s+type)\s+([A-Za-z_][A-Za-z0-9_!]*)\b")
_JL_LEAD_MACRO_RX = re.compile(r"^(?:(?:[A-Za-z_][\w!]*\.)*@[A-Za-z_][\w!.]*(?:\([^)]*\))?\s+)+")
_JL_FUNC_RX = re.compile(
    r"^\s*(?:\w+\.)*function\s+"
    r"(?:([^\s(\[{,;:#\"'`=]+)\s*(?:\{[^}]*\})?\s*(?:\(|$|\s+end\b)"
    r"|(?:\(\s*[^:)]*::\s*([^\s(\[{,;:#\"'`=)]+)[^)]*\)\s*(?:\{[^}]*\})?\s*\()"
    r"|(?:\(\s*[^)]*\)\s*::\s*([^\s(\[{,;:#\"'`=]+)))"
)
_JL_MACRO_RX = re.compile(r"^\s*macro\s+([^\s(\[{,;:#\"'`=]+)\b")
_JL_KW_SKIP = frozenset({
    "if", "for", "while", "return", "elseif", "else", "catch", "finally", "try", "let",
    "begin", "quote", "do", "end", "using", "import", "export", "const", "struct",
    "module", "baremodule", "function", "macro", "abstract", "primitive", "mutable",
    "global", "local", "where",
})
_JL_SHORT_HEAD_RX = re.compile(r"^\s*(?:(?:[\w!]+\.)*)([^\s()\[\]{},;:#\"'`=.]+)\s*(?:\{[^}]*\})?\s*\(")
_JL_INFIX_FN_RX = re.compile(r"^\s*(?:@[A-Za-z_][\w!.]*\([^)]*\)|[\w!]+)\s+([^\s\w()\[\]{},;:#\"'`=.]+)\s+(?:@[A-Za-z_][\w!.]*\([^)]*\)|[\w!]+)\s*=(?![=>])")
_JL_CONST_RX = re.compile(r"^\s*const\s+([^\s()\[\]{},;:#\"'`=]+)(?:\s*,\s*[^\s()\[\]{},;:#\"'`=]+)*\s*=")
_JL_ATDOC_RX = re.compile(r"^\s*(?:Base\.)?@doc\s+(?:[A-Za-z_]*\"\"\")")


def _match_julia_short_fn(masked_line: str) -> str | None:
    """Match Julia short-form `[@macro] name(args...) [::Ret] [where T] = expr` or infix `a ⊑ b = expr`."""
    cleaned = _JL_LEAD_MACRO_RX.sub("", masked_line.lstrip())
    m_inf = _JL_INFIX_FN_RX.match(cleaned)
    if m_inf:
        return m_inf.group(1)
    m = _JL_SHORT_HEAD_RX.match(cleaned)
    if not m:
        return None
    fname = m.group(1)
    if fname in _JL_KW_SKIP or fname.startswith("@"):
        return None
    # Walk balanced parens starting from the `(` at m.end() - 1
    depth = 1
    pos = m.end()
    n = len(cleaned)
    while pos < n and depth > 0:
        ch = cleaned[pos]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        pos += 1
    if depth != 0:
        return None
    rest = cleaned[pos:].lstrip()
    # Must contain a single `=` (not `==`, not `=>`, not `===`) after optional `::RetType` / `where ...`
    if re.search(r"(?<![=!<>~+\-*/%&|^])=(?![=>])", rest):
        return fname
    return None
_JL_OPEN_RX = re.compile(
    r"(?<![.@:])\b(?:baremodule|module|struct|abstract\s+type|primitive\s+type|function|macro|if|for|while|try|let|begin|quote|do)\b"
)
_JL_CLOSE_RX = re.compile(r"(?<![.@:])\bend\b")


_JL_PAREN_BLOCK_KWS = frozenset(
    {"baremodule", "module", "struct", "function", "macro", "if", "for", "while", "try", "let", "begin", "quote", "do"}
)


def _mask_julia_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` / nested `#=...=#` comments, triple/double/backtick/char strings, `[...]` interiors, and parenthesized generator `for`/`if`."""
    out: list[str] = []
    block_depth = 0
    in_triple = False
    bracket_depth = 0
    # Unified context stack for tracking parenthesized generator comprehensions `(expr for x in xs [if cond])`
    # Elements: ["(", has_expr_token: bool, in_generator: bool] or ["block"]
    ctx_stack: list[list] = []

    def _mark_expr() -> None:
        if ctx_stack and ctx_stack[-1][0] == "(":
            ctx_stack[-1][1] = True

    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if block_depth > 0:
                if line.startswith("#=", i):
                    block_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("=#", i):
                    block_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            if in_triple:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                    continue
                if line.startswith('"""', i):
                    in_triple = False
                    buf.append("   ")
                    i += 3
                    if bracket_depth == 0:
                        _mark_expr()
                    continue
                buf.append(" ")
                i += 1
                continue
            ch = line[i]
            if line.startswith("#=", i):
                block_depth = 1
                buf.append("  ")
                i += 2
                continue
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if line.startswith('"""', i):
                in_triple = True
                buf.append("   ")
                i += 3
                continue
            if ch in ('"', "`"):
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
                if bracket_depth == 0:
                    _mark_expr()
                continue
            if ch == "'":
                prev_ch = line[i - 1] if i > 0 else " "
                if prev_ch.isalnum() or prev_ch in ")]}.'":
                    buf.append(" ")
                    i += 1
                    continue
                # Char literal `'x'` or `'\n'`
                j = i + 1
                if j < n and line[j] == "\\":
                    j += 2
                else:
                    j += 1
                if j < n and line[j] == "'":
                    buf.append(" " * (j + 1 - i))
                    i = j + 1
                    if bracket_depth == 0:
                        _mark_expr()
                else:
                    buf.append(" ")
                    i += 1
                continue
            if ch == "[":
                if bracket_depth == 0:
                    buf.append("[")
                else:
                    buf.append(" ")
                bracket_depth += 1
                i += 1
                continue
            if ch == "]":
                if bracket_depth == 1:
                    buf.append("]")
                    bracket_depth = 0
                    _mark_expr()
                else:
                    bracket_depth = max(0, bracket_depth - 1)
                    buf.append(" ")
                i += 1
                continue
            if bracket_depth > 0:
                buf.append(" ")
                i += 1
                continue
            if ch == "(":
                ctx_stack.append(["(", False, False])
                buf.append("(")
                i += 1
                continue
            if ch == ")":
                # Pop back to matching "(" (defensively unwinding any unclosed block frames)
                for k in range(len(ctx_stack) - 1, -1, -1):
                    if ctx_stack[k][0] == "(":
                        del ctx_stack[k:]
                        break
                _mark_expr()
                buf.append(")")
                i += 1
                continue
            if ch == ";":
                if ctx_stack and ctx_stack[-1][0] == "(":
                    ctx_stack[-1][1] = False
                    ctx_stack[-1][2] = False
                buf.append(";")
                i += 1
                continue
            if ch == ",":
                if ctx_stack and ctx_stack[-1][0] == "(":
                    ctx_stack[-1][1] = False
                buf.append(",")
                i += 1
                continue
            if ch.isalpha() or ch == "_":
                j = i + 1
                while j < n and (line[j].isalnum() or line[j] == "_"):
                    j += 1
                word = line[i:j]
                prev_ch = line[i - 1] if i > 0 else " "
                is_kw_pos = prev_ch not in ".@:"
                if is_kw_pos and ctx_stack:
                    top = ctx_stack[-1]
                    if word == "for" and top[0] == "(" and top[1]:
                        # Parenthesized generator comprehension `(expr for x in iter)`: no matching `end`
                        top[2] = True
                        buf.append(" " * len(word))
                        i = j
                        continue
                    if word == "if" and top[0] == "(" and top[2]:
                        # Generator filter clause `(... for x in iter if cond)`: no matching `end`
                        buf.append(" " * len(word))
                        i = j
                        continue
                    if word == "end" and top[0] == "block":
                        ctx_stack.pop()
                        _mark_expr()
                        buf.append(word)
                        i = j
                        continue
                    if word in _JL_PAREN_BLOCK_KWS:
                        ctx_stack.append(["block"])
                        buf.append(word)
                        i = j
                        continue
                _mark_expr()
                buf.append(word)
                i = j
                continue
            if ch.isdigit() or ch == "}":
                _mark_expr()
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_julia_leading(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` / `#=...=#` comments, `@inline`/`@noinline` macros, and `\"\"\"...\"\"\"` docstrings."""
    cur = idx
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if prev.endswith("=#"):
            k = cur - 1
            depth = lines[k].count("=#") - lines[k].count("#=")
            while depth > 0 and k > floor:
                k -= 1
                depth += lines[k].count("=#") - lines[k].count("#=")
            if depth <= 0 and k >= floor:
                cur = k
                continue
        if prev.startswith("#") or prev.startswith("@") or re.match(r"^(?:[A-Za-z_][\w!]*\.)+@", prev):
            cur -= 1
            continue
        if prev.endswith('"""'):
            k = cur - 1
            if prev.count('"""') == 1:
                k -= 1
                while k >= floor and '"""' not in lines[k]:
                    k -= 1
            if k >= floor:
                cur = k
                continue
        break
    return cur


def _find_julia_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    for j in range(start_idx, limit_idx):
        s = masked[j]
        opens = len(_JL_OPEN_RX.findall(s))
        closes = len(_JL_CLOSE_RX.findall(s))
        depth += opens - closes
        if j >= start_idx and depth <= 0:
            return j
    return limit_idx - 1


def extract_julia_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Julia: module containers, struct/abstract/primitive types, functions (long & short), macros, consts."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_julia_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # Pluto.jl reactive notebooks (`### A Pluto.jl notebook ###` + `# ╔═╡ <uuid>` cell markers)
    if lines[0].lstrip().startswith("### A Pluto.jl notebook ###"):
        cell_starts = [idx for idx, ln in enumerate(lines) if ln.lstrip().startswith("# ╔═╡ ")]
        if cell_starts:
            if cell_starts[0] > 0:
                end_h = cell_starts[0] - 1
                while end_h > 0 and not lines[end_h].strip():
                    end_h -= 1
                events.append(_ev(path, unique("pluto_header", 1), "imports", 1, end_h + 1, _sig_from_line(lines[0]), lines, b))
            for ci, cs in enumerate(cell_starts):
                ce = (cell_starts[ci + 1] - 1) if (ci + 1 < len(cell_starts)) else (n - 1)
                while ce > cs and not lines[ce].strip():
                    ce -= 1
                label = lines[cs].lstrip()[len("# ╔═╡ "):].strip()
                if label.lower().startswith("cell order"):
                    cname, ckind = "pluto_cell_order", "block"
                    sig = _sig_from_line(lines[cs])
                else:
                    first_code_i = next((k for k in range(cs + 1, ce + 1) if lines[k].strip()), cs)
                    fc = lines[first_code_i].strip()
                    sig = _sig_from_line(fc)
                    short_id = re.sub(r"[^A-Za-z0-9_]", "", label)[:8] or f"L{cs + 1}"
                    if fc.startswith(('md"', 'md"""')):
                        m_hd = re.search(r"#+\s*([A-Za-z0-9_][^\n\"#]{0,40})", fc)
                        slug = re.sub(r"[^A-Za-z0-9_]+", "_", m_hd.group(1)).strip("_") if m_hd else short_id
                        cname, ckind = f"md_{slug or short_id}", "doc"
                    elif _JL_FUNC_RX.match(fc):
                        mf = _JL_FUNC_RX.match(fc)
                        cname = mf.group(1) or mf.group(2) or mf.group(3) or f"cell_{short_id}"
                        ckind = "func"
                    elif _JL_TYPE_RX.match(fc):
                        cname, ckind = _JL_TYPE_RX.match(fc).group(1), "class"
                    elif _JL_IMP_RX.match(fc):
                        cname, ckind = f"imports_{short_id}", "imports"
                    else:
                        sn = _match_julia_short_fn(masked[first_code_i])
                        if sn:
                            cname, ckind = sn, "func"
                        else:
                            m_var = re.match(r"^([A-Za-z_\u0370-\u03ff][A-Za-z0-9_!\u0370-\u03ff]*)\s*=", fc)
                            cname = f"cell_{m_var.group(1)}" if m_var else f"cell_{short_id}"
                            ckind = "block"
                events.append(_ev(path, unique(cname, cs + 1), ckind, cs + 1, ce + 1, sig, lines, b))
            return tuple(events)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            raw_s = lines[i].lstrip()
            s = masked[i].strip()
            # Standalone Julia docstring attached to a bare symbol (`"""..."""\nSymbolName`)
            if not s and re.match(r'^(?:[A-Za-z_]*""")', raw_s):
                open_pos = lines[i].find('"""')
                rest_same = lines[i][open_pos + 3 :]
                if '"""' in rest_same:
                    end_doc = i
                else:
                    end_doc = i + 1
                    while end_doc < end_lim and '"""' not in lines[end_doc]:
                        end_doc += 1
                if end_doc < end_lim:
                    nxt = end_doc + 1
                    while nxt < end_lim and not lines[nxt].strip():
                        nxt += 1
                    if nxt < end_lim:
                        nxt_m = masked[nxt].strip()
                        nxt_unmac = _JL_LEAD_MACRO_RX.sub("", nxt_m)
                        is_decl = (
                            not nxt_m
                            or bool(_JL_MOD_RX.match(nxt_m))
                            or bool(_JL_TYPE_RX.match(nxt_unmac))
                            or bool(_JL_FUNC_RX.match(nxt_unmac))
                            or bool(_JL_MACRO_RX.match(nxt_m))
                            or bool(_JL_CONST_RX.match(nxt_m))
                            or bool(_JL_IMP_RX.match(nxt_unmac))
                            or bool(_match_julia_short_fn(nxt_m))
                            or bool(re.match(r"^[A-Za-z_][A-Za-z0-9_!]*\s*=(?![=>])", nxt_m))
                            or bool(re.match(r"^(?:end|else|elseif|catch|finally)\b", nxt_m))
                            or bool(_JL_OPEN_RX.search(nxt_m))
                        )
                        if not is_decl and re.match(r"^[A-Za-z_(:@]", nxt_m):
                            # Attach any multi-line signature target (e.g. `foo(\n  x\n)`)
                            tgt_end = _find_paren_end(masked, nxt, end_lim) if nxt_m.count("(") > nxt_m.count(")") else nxt
                            sym_tok = re.split(r"[\s,;(#]+", lines[nxt].strip(), maxsplit=1)[0].strip("()\"'") or f"L{nxt + 1}"
                            dname = f"doc:{sym_tok}"
                            full_name = f"{prefix}.{dname}" if prefix else dname
                            first = _attach_julia_leading(lines, i, floor)
                            events.append(_ev(path, unique(full_name, first + 1), "doc", first + 1, tgt_end + 1, _sig_from_line(f'"""...""" {lines[nxt].strip()}'), lines, b))
                            floor = tgt_end + 1
                            i = tgt_end + 1
                            continue
            if not s:
                i += 1
                continue

            s_unmac = _JL_LEAD_MACRO_RX.sub("", s)
            if _JL_IMP_RX.match(s_unmac):
                st = _attach_julia_leading(lines, i, floor)
                j = i
                last_imp = i
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                    elif _JL_IMP_RX.match(_JL_LEAD_MACRO_RX.sub("", mj)):
                        last_imp = j
                        j += 1
                        while j < end_lim:
                            prev_s = masked[j - 1].strip()
                            if prev_s in {"export", "using", "import"} or prev_s.endswith((",", ":")):
                                while j < end_lim and not masked[j].strip():
                                    j += 1
                                if j < end_lim:
                                    last_imp = j
                                    j += 1
                            else:
                                break
                    else:
                        break
                end_inc = last_imp
                ename = f"{prefix}.imports" if prefix else "imports"
                events.append(_ev(path, unique(ename, st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_inc + 1
                i = end_inc + 1
                continue

            m_mod = _JL_MOD_RX.match(s)
            if m_mod:
                mname = m_mod.group(1)
                full_name = f"{prefix}.{mname}" if prefix else mname
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_julia_end(masked, i, end_lim)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i + 1:
                    _walk(i + 1, close_idx, full_name)
                if len(events) > hdr_idx + 1:
                    first_child_line = events[hdr_idx + 1].start_line
                    hdr_end = max(first + 1, first_child_line - 1)
                    events[hdr_idx] = _ev(
                        path,
                        hdr_sym,
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_type = _JL_TYPE_RX.match(s_unmac)
            if m_type:
                tname = m_type.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_julia_end(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_fn = _JL_FUNC_RX.match(s_unmac)
            if m_fn:
                fname = m_fn.group(1) or m_fn.group(2) or m_fn.group(3) or "anonymous"
                full_name = f"{prefix}.{fname}" if prefix else fname
                kind = "method" if prefix else "func"
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_julia_end(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_mac = _JL_MACRO_RX.match(s)
            if m_mac:
                mname = f"@{m_mac.group(1)}"
                full_name = f"{prefix}.{mname}" if prefix else mname
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_julia_end(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            short_name = _match_julia_short_fn(s)
            if short_name:
                full_name = f"{prefix}.{short_name}" if prefix else short_name
                kind = "method" if prefix else "func"
                first = _attach_julia_leading(lines, i, floor)
                if _JL_OPEN_RX.search(s):
                    close_idx = _find_julia_end(masked, i, end_lim)
                elif s.count("(") > s.count(")"):
                    close_idx = _find_paren_end(masked, i, end_lim)
                elif s.count("[") > s.count("]"):
                    close_idx = _find_bracket_end(masked, i, end_lim)
                elif s.rstrip().endswith("=") and i + 1 < end_lim:
                    nxt = masked[i + 1].strip()
                    if _JL_OPEN_RX.search(nxt):
                        close_idx = _find_julia_end(masked, i + 1, end_lim)
                    elif nxt.count("(") > nxt.count(")"):
                        close_idx = _find_paren_end(masked, i + 1, end_lim)
                    elif nxt.count("[") > nxt.count("]"):
                        close_idx = _find_bracket_end(masked, i + 1, end_lim)
                    else:
                        close_idx = i + 1 if nxt else i
                else:
                    close_idx = i
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_c = _JL_CONST_RX.match(s)
            if m_c:
                cname = m_c.group(1)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_julia_leading(lines, i, floor)
                if _JL_OPEN_RX.search(s):
                    end_idx = _find_julia_end(masked, i, end_lim)
                elif s.count("(") > s.count(")"):
                    end_idx = _find_paren_end(masked, i, end_lim)
                elif s.count("[") > s.count("]"):
                    end_idx = _find_bracket_end(masked, i, end_lim)
                elif lines[i].count('"""') % 2 == 1:
                    end_idx = i + 1
                    while end_idx < end_lim and '"""' not in lines[end_idx]:
                        end_idx += 1
                    if end_idx >= end_lim:
                        end_idx = end_lim - 1
                else:
                    end_idx = i
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            # Standalone Julia `@doc """...""" sym` or preceding `@doc doc"""..."""\nfunction ...`
            if _JL_ATDOC_RX.match(lines[i]):
                first = _attach_julia_leading(lines, i, floor)
                open_pos = lines[i].find('"""')
                rest_same = lines[i][open_pos + 3 :]
                close_pos = rest_same.find('"""')
                if close_pos >= 0:
                    end_idx = i
                    tail = rest_same[close_pos + 3 :].strip()
                else:
                    end_idx = i + 1
                    tail = ""
                    while end_idx < end_lim:
                        cp = lines[end_idx].find('"""')
                        if cp >= 0:
                            tail = lines[end_idx][cp + 3 :].strip()
                            break
                        end_idx += 1
                    if end_idx >= end_lim:
                        end_idx = end_lim - 1
                if tail and not re.match(r"^(?:function|macro|struct|mutable|abstract|primitive|module|baremodule|const)\b", tail):
                    sym_tok = re.split(r"[\s,;(#]+", tail, maxsplit=1)[0].strip() or f"L{i + 1}"
                    dname = f"doc:{sym_tok}"
                    full_name = f"{prefix}.{dname}" if prefix else dname
                    events.append(_ev(path, unique(full_name, first + 1), "doc", first + 1, end_idx + 1, f"@doc {tail[:80]}", lines, b))
                    floor = end_idx + 1
                    i = end_idx + 1
                    continue
                if not tail:
                    # Leave `floor` intact so `_attach_julia_leading` on the following decl absorbs `@doc [doc]"""..."""`
                    i = end_idx + 1
                    continue

            # Top-level Julia metaprogramming / workload / macro blocks (`for ... end`, `@eval begin ... end`, `@setup_workload begin ... end`)
            if re.match(r"^\s*(?:(?:for|if|let|begin|while|quote)\b|(?:[A-Za-z_][\w!]*\.)*@[A-Za-z_][\w!.]*\b)", s) and _JL_OPEN_RX.search(s):
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_julia_end(masked, i, end_lim)
                kw_m = re.match(r"^\s*((?:[A-Za-z_][\w!]*\.)*@?[A-Za-z_][\w!]*)", s)
                bname = f"{kw_m.group(1)}_L{i + 1}" if kw_m else f"block_L{i + 1}"
                full_name = f"{prefix}.{bname}" if prefix else bname
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            # Top-level Julia multi-line parenthesized macro calls (`@docapode("Name", ..., begin ... end)`)
            m_pmac = re.match(r"^\s*((?:[A-Za-z_][\w!]*\.)*@[A-Za-z_][\w!]*)\s*\(", s)
            if m_pmac and s.count("(") > s.count(")"):
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_paren_end(masked, i, end_lim)
                bname = f"{m_pmac.group(1)}_L{i + 1}"
                full_name = f"{prefix}.{bname}" if prefix else bname
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            # Top-level Julia macro declarations (`@non_differentiable ...`, `@scalar_rule ...`, `@deprecate ...`, `@enum ...`)
            m_smac = re.match(r"^\s*((?:[A-Za-z_][\w!]*\.)*@[A-Za-z_][\w!]*)\b", s)
            if m_smac:
                mac_name = m_smac.group(1)
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_paren_end(masked, i, end_lim) if s.count("(") > s.count(")") else (
                    _find_bracket_end(masked, i, end_lim) if s.count("[") > s.count("]") else i
                )
                # Coalesce consecutive calls to the same macro (<= 80 lines per block)
                j = close_idx + 1
                while j < end_lim and (j - first) < 80:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    m_nxt = re.match(r"^\s*((?:[A-Za-z_][\w!]*\.)*@[A-Za-z_][\w!]*)\b", mj)
                    if (
                        m_nxt
                        and m_nxt.group(1) == mac_name
                        and not _JL_OPEN_RX.search(mj)
                        and not _JL_FUNC_RX.match(_JL_LEAD_MACRO_RX.sub("", mj))
                        and not _JL_TYPE_RX.match(_JL_LEAD_MACRO_RX.sub("", mj))
                        and not _JL_IMP_RX.match(_JL_LEAD_MACRO_RX.sub("", mj))
                    ):
                        nxt_end = _find_paren_end(masked, j, end_lim) if mj.count("(") > mj.count(")") else (
                            _find_bracket_end(masked, j, end_lim) if mj.count("[") > mj.count("]") else j
                        )
                        if (nxt_end - first) >= 80:
                            break
                        close_idx = nxt_end
                        j = nxt_end + 1
                        continue
                    break
                bname = f"{mac_name}_L{i + 1}"
                full_name = f"{prefix}.{bname}" if prefix else bname
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            # Top-level Julia value/problem assignments (`sa1sys = let ... end`, `prob = ODEProblem(...)`)
            m_as = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_!]*)(?:\s*,\s*[A-Za-z_][A-Za-z0-9_!]*)*\s*=(?![=>])", s)
            if m_as and m_as.group(1) not in _JL_KW_SKIP:
                first = _attach_julia_leading(lines, i, floor)
                if _JL_OPEN_RX.search(s):
                    end_idx = _find_julia_end(masked, i, end_lim)
                elif s.count("(") > s.count(")"):
                    end_idx = _find_paren_end(masked, i, end_lim)
                elif s.count("[") > s.count("]"):
                    end_idx = _find_bracket_end(masked, i, end_lim)
                elif '"""' in lines[i] and lines[i].count('"""') % 2 == 1:
                    end_idx = i + 1
                    while end_idx < end_lim and '"""' not in lines[end_idx]:
                        end_idx += 1
                    if end_idx >= end_lim:
                        end_idx = end_lim - 1
                else:
                    end_idx = i
                aname = m_as.group(1)
                full_name = f"{prefix}.{aname}" if prefix else aname
                kind = "block" if (end_idx - first >= 25) else "const"
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    # Fallback for module-less Julia data/table scripts (e.g. `mime_types = Dict(...)`)
    if not events:
        floor = 0
        i = 0
        while i < n:
            s = masked[i].strip()
            if not s:
                i += 1
                continue
            m_as = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_!]*)\s*=(?![=>])", s)
            if m_as:
                first = _attach_julia_leading(lines, i, floor)
                end_idx = (
                    _find_julia_end(masked, i, n)
                    if _JL_OPEN_RX.search(s)
                    else (
                        _find_paren_end(masked, i, n)
                        if s.count("(") > s.count(")")
                        else (_find_bracket_end(masked, i, n) if s.count("[") > s.count("]") else i)
                    )
                )
                kind = "block" if (end_idx - first >= 25) else "const"
                events.append(_ev(path, unique(m_as.group(1), first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = floor
                continue
            i += 1
    if not events and any(ln.strip() for ln in lines):
        cur, part = 0, 1
        while cur < n:
            while cur < n and not lines[cur].strip():
                cur += 1
            if cur >= n:
                break
            end_i = min(n, cur + 120)
            while end_i > cur + 1 and not lines[end_i - 1].strip():
                end_i -= 1
            events.append(_ev(path, unique(f"script_p{part}", cur + 1), "block", cur + 1, end_i, _sig_from_line(lines[cur]), lines, b))
            part += 1
            cur = end_i
    return tuple(events)


# =============================================================================
# 4. R (.r, .R)
# =============================================================================

_R_IMP_RX = re.compile(r"^\s*(?:library|require|source)\s*\(")
_R_FUNC_RX = re.compile(
    r"""^\s*(?:"([^"]+)"|'([^']+)'|`([^`]+)`|([A-Za-z_.][A-Za-z0-9_.$]*))\s*(?:<-|=)\s*function\s*\("""
)
_R_S4_RX = re.compile(r"^\s*(setMethod|setGeneric|setClass|setRefClass)\s*\(\s*['\"]([^'\"]+)['\"]")
_R_CONST_RX = re.compile(r"^\s*([A-Za-z_.][A-Za-z0-9_.]*)\s*(?:<-|=)\s*")


def _mask_r_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` comments, `'...'`/`\"...\"` strings, and R 4.0 raw strings `r\"(...)\"`."""
    out: list[str] = []
    in_q: str | None = None
    raw_close: str | None = None
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if raw_close is not None:
                q = line.find(raw_close, i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + len(raw_close) - i))
                    i = q + len(raw_close)
                    raw_close = None
                continue
            if in_q is not None:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                    continue
                if line[i] == in_q:
                    buf.append(" ")
                    i += 1
                    in_q = None
                    continue
                buf.append(" ")
                i += 1
                continue
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch in ("r", "R") and i + 2 < n and line[i + 1] in ('"', "'"):
                qch = line[i + 1]
                j = i + 2
                while j < n and line[j] == "-":
                    j += 1
                pairs = {"(": ")", "[": "]", "{": "}"}
                if j < n and line[j] in pairs:
                    dashes = "-" * (j - (i + 2))
                    raw_close = pairs[line[j]] + dashes + qch
                    buf.append(" " * (j + 1 - i))
                    i = j + 1
                    continue
            if ch in ('"', "'"):
                in_q = ch
                buf.append(" ")
                i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _find_r_func_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find closing `}` of an R `function(...) { ... }` body (or end of single-line expression)."""
    # First finish parameter list `(...)`
    pd = 0
    seen_param = False
    body_start = start_idx
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "(":
                seen_param = True
                pd += 1
            elif ch == ")" and seen_param:
                pd -= 1
                if pd == 0:
                    body_start = j
                    break
        if seen_param and pd == 0:
            break

    # Check if body opens with `{` on `body_start` or next non-empty line
    brace_line = body_start
    if "{" not in masked[body_start]:
        nxt = body_start + 1
        while nxt < limit_idx and not masked[nxt].strip():
            nxt += 1
        if nxt < limit_idx and masked[nxt].lstrip().startswith("{"):
            brace_line = nxt
        else:
            return body_start
    return _find_brace_end(masked, brace_line, limit_idx)


def extract_r_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """R: library/require/source imports, `name <- function(...)` definitions, S4 classes/methods, constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_r_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = masked[i].strip()
        if not s:
            i += 1
            continue

        if _R_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            j = i
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                elif _R_IMP_RX.match(mj):
                    j += 1
                else:
                    break
            end_inc = j - 1
            while end_inc > st and not lines[end_inc].strip():
                end_inc -= 1
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_inc + 1
            i = end_inc + 1
            continue

        # Match R function definitions on raw `lines[i]` so quoted S3 operator names like `"[.data.table" = function(...)` are recognized!
        m_fn = _R_FUNC_RX.match(lines[i]) if not lines[i].lstrip().startswith("#") else None
        if m_fn:
            fname = m_fn.group(1) or m_fn.group(2) or m_fn.group(3) or m_fn.group(4)
            first = _attach_leading_comments(lines, i, floor, ("#",))
            close_idx = _find_r_func_end(masked, i, n)
            events.append(_ev(path, unique(fname, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_s4 = _R_S4_RX.match(lines[i])
        if m_s4:
            kw, sname = m_s4.group(1), m_s4.group(2)
            kind = "class" if kw in ("setClass", "setRefClass") else "func"
            first = _attach_leading_comments(lines, i, floor, ("#",))
            close_idx = _find_paren_end(masked, i, n)
            events.append(_ev(path, unique(sname, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_c = _R_CONST_RX.match(s)
        if m_c and not s.startswith(("if", "for", "while", "else")):
            cname = m_c.group(1)
            first = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = i
            if "{" in s and s.count("{") > s.count("}"):
                end_idx = _find_brace_end(masked, i, n)
            elif "(" in s and s.count("(") > s.count(")"):
                end_idx = _find_paren_end(masked, i, n)
            span_len = end_idx - first + 1
            kind = "block" if span_len > 180 else "const"
            events.append(_ev(path, unique(cname, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        i += 1

    if not events:
        first_ne = next((k for k, ln in enumerate(lines) if ln.strip()), -1)
        if first_ne != -1:
            cur, part = 0, 1
            while cur < n:
                ce = min(n - 1, cur + 139)
                sig = next((lines[k].strip() for k in range(cur, ce + 1) if lines[k].strip()), lines[first_ne].strip())
                events.append(_ev(path, unique(f"r_doc_p{part}" if n > 180 else "r_doc", cur + 1), "doc", cur + 1, ce + 1, _sig_from_line(sig), lines, b))
                cur, part = ce + 1, part + 1

    return tuple(events)


# =============================================================================
# 5. Haskell (.hs)
# =============================================================================

_HS_SYM_CHARS = frozenset("!#$%&*+./<=>?@\\^|-~:")
_HS_MOD_RX = re.compile(r"^module\s+([A-Za-z0-9_.]+)")
_HS_IMP_RX = re.compile(r"^import\b")
_HS_TYPE_RX = re.compile(
    r"^(data|newtype|type|class|instance)\s+(?:(?:family|instance)\s+)?"
    r"(?:(?:\([^)]*\)|[A-Za-z0-9_.\s#]+)\s*=>\s*)?"
    r"([A-Za-z_][A-Za-z0-9_'.#]*|\([^)]+\))"
)
_HS_FOREIGN_RX = re.compile(r"^foreign\s+(?:import|export)\b.*?\b([a-z_][A-Za-z0-9_'#]*)\s*::")
_HS_SIG_RX = re.compile(r"^([a-z_][A-Za-z0-9_'#]*|\([^)\s]+\))\s*::")
_HS_EQ_RX = re.compile(r"^([a-z_][A-Za-z0-9_'#]*|\([^)\s]+\))(?:\s|=|\(|$)")
_HS_PAT_RX = re.compile(r"^pattern\s+([A-Z][A-Za-z0-9_'#]*)")
_HS_INFIX_RX = re.compile(r"^infix[lr]?\s+\d*\s*(.+)")
_HS_KW_SKIP = frozenset({
    "module", "import", "data", "newtype", "type", "class", "instance", "where",
    "deriving", "default", "foreign", "infix", "infixl", "infixr", "pattern",
})


_HS_QQ_OPEN_RX = re.compile(r"\[(?:[A-Za-z_][A-Za-z0-9_'.]*)?\|")


def _mask_haskell_lines(lines: Sequence[str]) -> list[str]:
    """Blank `--` / nested `{- ... -}` comments, QuasiQuotes (`[qq| ... |]`), and quoted strings (incl. Haskell §2.6 `\\...\\` string gaps)."""
    out: list[str] = []
    block_depth = 0
    in_str = False
    in_str_gap = False
    in_qq = False
    last_qq_close = max((idx for idx, ln in enumerate(lines) if "|]" in ln), default=-1)
    for line_idx, line in enumerate(lines):
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_qq:
                q = line.find("|]", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    # Keep closing `|]` indented in masked output so `_hs_block_end` includes col-0 `|]` lines
                    if q == 0 and not buf:
                        buf.append(" |]")
                    else:
                        buf.append(" " * (q - i) + "|]")
                    i = q + 2
                    in_qq = False
                continue
            if block_depth > 0:
                if line.startswith("{-", i):
                    block_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("-}", i):
                    block_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            if in_str:
                if in_str_gap:
                    if line[i] == "\\":
                        in_str_gap = False
                    elif not line[i].isspace():
                        # Malformed gap recovery: treat as normal string char
                        in_str_gap = False
                        continue
                    buf.append(" ")
                    i += 1
                    continue
                if line[i] == "\\":
                    # Trailing `\` followed only by whitespace to EOL opens a Haskell §2.6 string gap
                    if i + 1 == n or not line[i + 1 :].strip():
                        in_str_gap = True
                        buf.append(" " * (n - i))
                        break
                    buf.append("  ")
                    i += 2
                    continue
                if line[i] == '"':
                    in_str = False
                buf.append(" ")
                i += 1
                continue
            ch = line[i]
            if line.startswith("{-", i):
                block_depth = 1
                buf.append("  ")
                i += 2
                continue
            if ch == "-" and i + 1 < n and line[i + 1] == "-":
                # `--` starts a comment unless followed by more Haskell symbol chars (e.g. `-->`)
                k = i + 2
                while k < n and line[k] == "-":
                    k += 1
                if k == n or line[k] not in _HS_SYM_CHARS:
                    buf.append(" " * (n - i))
                    break
            if ch == '"':
                in_str = True
                buf.append(" ")
                i += 1
                continue
            if ch == "'":
                prev_ch = line[i - 1] if i > 0 else " "
                if prev_ch.isalnum() or prev_ch in "_'":
                    buf.append(ch)
                    i += 1
                    continue
                j = i + 1
                if j < n and line[j] == "\\":
                    j += 2
                    while j < n and line[j] != "'" and line[j].isalnum():
                        j += 1
                else:
                    j += 1
                if j < n and line[j] == "'":
                    buf.append(" " * (j + 1 - i))
                    i = j + 1
                    continue
            if ch == "[" and line_idx <= last_qq_close:
                m_qq = _HS_QQ_OPEN_RX.match(line, i)
                if m_qq:
                    in_qq = True
                    buf.append(" " * (m_qq.end() - i))
                    i = m_qq.end()
                    continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_haskell_leading(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `--` / `{- ... -}` Haddock comments and `{-# ... #-}` pragmas above a col-0 decl."""
    cur = idx
    in_block = False
    bridged_blank = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            # Haddock allows a blank line between a `-- |` / `{-|` doc block and its declaration.
            if not in_block and not bridged_blank and cur - 2 >= floor:
                above = lines[cur - 2].strip()
                if above.startswith("--") or above.endswith("-}"):
                    # Verify the block immediately above actually carries a Haddock doc marker (`-- |` or `{-|`)
                    scan = cur - 2
                    has_haddock = False
                    if above.startswith("--"):
                        while scan >= floor and lines[scan].strip().startswith("--"):
                            st_s = lines[scan].strip()
                            if st_s.startswith("-- |"):
                                has_haddock = True
                            scan -= 1
                    else:
                        while scan >= floor:
                            st_s = lines[scan].strip()
                            if st_s.startswith("{-|"):
                                has_haddock = True
                            if "{-" in st_s:
                                break
                            scan -= 1
                    if has_haddock:
                        bridged_blank = True
                        cur -= 1
                        continue
            break
        if in_block:
            cur -= 1
            if "{-" in prev:
                in_block = False
            continue
        if prev.endswith("-}"):
            cur -= 1
            if "{-" not in prev:
                in_block = True
            continue
        if prev.startswith("--"):
            cur -= 1
            continue
        break
    return cur


def _hs_block_end(lines: Sequence[str], masked: Sequence[str], start_idx: int, n: int) -> int:
    """Scan a col-0 Haskell declaration through all indented/CPP continuation lines."""
    end_idx = start_idx
    j = start_idx + 1
    while j < n:
        raw = lines[j]
        m = masked[j]
        if not raw.strip():
            j += 1
            continue
        if raw.startswith("#"):
            # CPP directive (`#ifdef`, `#else`, `#endif`): keep scanning only if indented body follows
            j += 1
            continue
        if raw[0].isspace() or (m.strip() and m[0].isspace()):
            end_idx = j
            j += 1
            continue
        if not m.strip():
            # Top-level comment or QuasiQuote interior line: peek ahead — if indented code or `|]` follows, it's inside the block
            k = j + 1
            while k < n and (not lines[k].strip() or not masked[k].strip()):
                k += 1
            if k < n and (lines[k][0].isspace() or (masked[k].strip() and masked[k][0].isspace())):
                j += 1
                continue
            break
        break
    return end_idx


def extract_haskell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Haskell: module header, imports, data/newtype/type/class/instance, and grouped top-level functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_haskell_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        raw = lines[i]
        m = masked[i]
        # Capture standalone GHC-style multi-line `{- Note [...] ... -}` / architecture doc blocks
        if raw.startswith("{-") and not raw.startswith("{-#") and not m.strip():
            depth_c = 0
            end_c = i
            for k in range(i, n):
                ln_k = lines[k]
                pos_k = 0
                while pos_k < len(ln_k):
                    if ln_k.startswith("{-", pos_k):
                        depth_c += 1
                        pos_k += 2
                    elif ln_k.startswith("-}", pos_k):
                        depth_c -= 1
                        pos_k += 2
                    else:
                        pos_k += 1
                end_c = k
                if depth_c <= 0:
                    break
            head_txt = " ".join(lines[i : min(n, i + 3)])
            is_note = "Note [" in head_txt
            followed_by_blank = (end_c + 1 >= n) or not lines[end_c + 1].strip() or lines[end_c + 1].startswith("{-")
            if (end_c - i + 1) >= 6 and (is_note or followed_by_blank):
                m_note = re.search(r"Note\s*\[([^\]]+)\]", head_txt)
                slug = re.sub(r"[^A-Za-z0-9_]+", "_", m_note.group(1)).strip("_")[:40] if m_note else "doc"
                sig_ln = lines[i]
                if sig_ln.strip() in ("{-", "{-*", "{-|", "{-^"):
                    for sk in range(i + 1, end_c + 1):
                        if lines[sk].strip() and lines[sk].strip() != "-}":
                            sig_ln = lines[sk]
                            break
                events.append(_ev(path, unique(f"note:{slug}" if m_note else "__doc__", i + 1), "doc", i + 1, end_c + 1, _sig_from_line(sig_ln), lines, b))
                floor = end_c + 1
                i = end_c + 1
                continue
        if not m.strip() or raw[0].isspace() or raw.startswith("#"):
            i += 1
            continue

        m_mod = _HS_MOD_RX.match(m)
        if m_mod:
            mname = m_mod.group(1)
            first = _attach_haskell_leading(lines, i, floor)
            end_idx = i
            if not re.search(r"\bwhere\b", m):
                for j in range(i + 1, n):
                    end_idx = j
                    if re.search(r"\bwhere\b", masked[j]):
                        break
                    if masked[j].strip() and not lines[j][0].isspace() and not lines[j].startswith((")", ",", "where")):
                        end_idx = j - 1
                        break
            events.append(_ev(path, unique(mname, first + 1), "class", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        if _HS_IMP_RX.match(m):
            st = _attach_haskell_leading(lines, i, floor)
            end_idx = _hs_block_end(lines, masked, i, n)
            j = end_idx + 1
            while j < n:
                if not lines[j].strip() or lines[j].startswith("#") or not masked[j].strip():
                    j += 1
                    continue
                if not lines[j][0].isspace() and _HS_IMP_RX.match(masked[j]):
                    end_idx = _hs_block_end(lines, masked, j, n)
                    j = end_idx + 1
                    continue
                break
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_ty = _HS_TYPE_RX.match(m)
        kw = tname = None
        sig_txt = _sig_from_line(lines[i])
        if m_ty:
            kw, tname = m_ty.group(1), m_ty.group(2).strip("()")
        else:
            m_kw = re.match(r"^(data|newtype|type|class|instance)(?:\s+(?:family|instance))?(?:\s|\(|$)", m)
            if m_kw:
                kw = m_kw.group(1)
                hdr_parts = [m.strip()]
                for j in range(i + 1, min(n, i + 24)):
                    lj = masked[j]
                    if not lj.strip():
                        continue
                    if not lj[0].isspace():
                        break
                    hdr_parts.append(lj.strip())
                    if re.search(r"\bwhere\b|(?<![=!<>])=(?![=>])", lj):
                        break
                hdr = " ".join(hdr_parts)
                head = re.split(r"\bwhere\b|(?<![=!<>])=(?![=>])", hdr, maxsplit=1)[0]
                if "=>" in head:
                    after_ctx = head.rsplit("=>", 1)[1].strip()
                else:
                    after_ctx = re.sub(r"^(?:data|newtype|type|class|instance)(?:\s+(?:family|instance))?\s*", "", head).strip()
                m_nm = re.match(r"([A-Za-z_][A-Za-z0-9_'.]*|\([^)]+\))", after_ctx)
                if m_nm:
                    tname = m_nm.group(1).strip("()")
                    sig_txt = " ".join(hdr.split())[:110]
        if kw and tname:
            if kw == "instance":
                tname = f"instance_{tname}"
            first = _attach_haskell_leading(lines, i, floor)
            end_idx = _hs_block_end(lines, masked, i, n)
            ev_b = band or ("TYPES" if kw in ("data", "newtype", "type", "class") else b)
            events.append(_ev(path, unique(tname, first + 1), "class", first + 1, end_idx + 1, sig_txt, lines, ev_b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        if re.match(r"^foreign\s+(?:import|export)\b", m):
            first = _attach_haskell_leading(lines, i, floor)
            end_idx = _hs_block_end(lines, masked, i, n)
            hdr_joined = " ".join(masked[k].strip() for k in range(i, min(end_idx + 1, i + 6)))
            m_for = _HS_FOREIGN_RX.match(hdr_joined)
            fname = m_for.group(1) if m_for else f"foreign_L{i + 1}"
            sig_src = lines[i]
            if end_idx > i and "::" not in lines[i]:
                sig_src = f"{lines[i].strip()} {lines[i + 1].strip()}"
            events.append(_ev(path, unique(fname, first + 1), "func", first + 1, end_idx + 1, _sig_from_line(sig_src), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_pat = _HS_PAT_RX.match(m)
        if m_pat:
            first = _attach_haskell_leading(lines, i, floor)
            end_idx = _hs_block_end(lines, masked, i, n)
            events.append(_ev(path, unique(m_pat.group(1), first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_sig = _HS_SIG_RX.match(m)
        m_eq = None if m_sig else _HS_EQ_RX.match(m)
        if m_sig or (m_eq and m_eq.group(1) not in _HS_KW_SKIP):
            fname = (m_sig.group(1) if m_sig else m_eq.group(1)).strip()  # type: ignore[union-attr]
            first = _attach_haskell_leading(lines, i, floor)
            end_idx = _hs_block_end(lines, masked, i, n)
            # Group immediately following clauses with the same top-level function name into one event
            j = end_idx + 1
            while j < n:
                k = j
                while k < n:
                    st_k = lines[k].strip()
                    if not st_k or lines[k].startswith("#"):
                        k += 1
                        continue
                    if st_k.startswith("{-#"):
                        while k < n and "-}" not in lines[k]:
                            k += 1
                        k += 1
                        continue
                    break
                if k >= n or lines[k][0].isspace() or not masked[k].strip():
                    break
                m_next = _HS_EQ_RX.match(masked[k])
                if m_next and m_next.group(1) == fname:
                    end_idx = _hs_block_end(lines, masked, k, n)
                    j = end_idx + 1
                    continue
                break
            events.append(_ev(path, unique(fname, first + 1), "func", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_inf = _HS_INFIX_RX.match(m)
        if m_inf:
            first = _attach_haskell_leading(lines, i, floor)
            events.append(_ev(path, unique("infix", first + 1), "const", first + 1, i + 1, _sig_from_line(lines[i]), lines, b))
            floor = i + 1
            i += 1
            continue

        if m.startswith(("$(" , "$$(")):
            # Template Haskell top-level splice: `$(singletonsOnly [d| ... |])`
            first = _attach_haskell_leading(lines, i, floor)
            pdepth = 0
            end_idx = i
            for k in range(i, n):
                mk = masked[k]
                for ch in mk:
                    if ch == "(":
                        pdepth += 1
                    elif ch == ")":
                        pdepth -= 1
                        if pdepth <= 0:
                            break
                end_idx = k
                if pdepth <= 0 and k >= i:
                    break
            m_sp = re.match(r"^\$\$?\(\s*([A-Za-z_][A-Za-z0-9_'.]*)", m)
            sp_name = f"splice_{m_sp.group(1)}" if m_sp else "splice"
            events.append(_ev(path, unique(sp_name, first + 1), "block", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        i += 1

    if not events:
        # Handle Lisp-syntax Haskell dialects (e.g., Finkel `.hs` files with `(defmodule ...)`) or doc-only `.hs` files
        if any(ln.lstrip().startswith(("(", ";;;")) for ln in lines[:40]):
            from prism.lang_tier9 import extract_lisp_skeleton
            lisp_evs = extract_lisp_skeleton(source, path, band=b)
            if lisp_evs:
                return lisp_evs
        first_nonempty = next((k for k, ln in enumerate(lines) if ln.strip()), -1)
        if first_nonempty != -1:
            cur, part = 0, 1
            while cur < n:
                ce = min(n - 1, cur + 139)
                sig = next((lines[k].strip() for k in range(cur, ce + 1) if lines[k].strip()), lines[first_nonempty].strip())
                events.append(_ev(path, unique(f"hs_doc_p{part}" if n > 180 else "hs_doc", cur + 1), "doc", cur + 1, ce + 1, _sig_from_line(sig), lines, b))
                cur, part = ce + 1, part + 1

    return tuple(events)


# =============================================================================
# 6. OCaml (.ml, .mli)
# =============================================================================

_ML_CHAR_RX = re.compile(r"'(?:\\(?:x[0-9a-fA-F]{2}|[0-9]{3}|.)|[^'\\\n])'")
_ML_QUOTED_OPEN_RX = re.compile(r"\{([a-z_]*)\|")
_ML_IMP_RX = re.compile(r"^\s*(?:open|include)!?\b")
_ML_ANON_STRUCT_RX = re.compile(r"^\s*(open|include)!?\s+(?:struct|sig)\b")
_ML_MOD_RX = re.compile(r"^\s*module(?:(?:\s*\[@[^\]]*\])+\s*|\s+)(?:type\s+)?(?:rec\s+)?([A-Za-z_][A-Za-z0-9_']*)")
_ML_TYPE_RX = re.compile(r"^\s*type(?:(?:\s*\[@[^\]]*\])+\s*|\s+)(?:nonrec\s+)?(?:'[a-z0-9_]+\s+|\([^)]*\)\s+)?([a-z_][A-Za-z0-9_']*)")
_ML_LET_RX = re.compile(r"^\s*let(?:(?:\s*\[@[^\]]*\])+\s*|\s+)(?:rec\s+)?(?:\(\s*([^)\s]*)\s*\)|([A-Za-z_][A-Za-z0-9_']*))")
_ML_PPX_LET_RX = re.compile(
    r'^\s*let%([A-Za-z_][A-Za-z0-9_.\']*)(?:\s+(?:rec\s+)?(?:\(\s*([^)\s]*)\s*\)|"([^"\n]{1,80})"|([A-Za-z_][A-Za-z0-9_\']*)))?'
)
_ML_AND_RX = re.compile(r"^\s*and(?:(?:\s*\[@[^\]]*\])+\s*|\s+)(?:rec\s+)?(?:\(\s*([^)\s]+)\s*\)|([A-Za-z_][A-Za-z0-9_']*))")
_ML_VAL_RX = re.compile(r"^\s*(?:val|external)(?:(?:\s*\[@[^\]]*\])+\s*|\s+)(?:\(\s*([^)\s]+)\s*\)|([a-z_][A-Za-z0-9_']*))")
_ML_EXC_RX = re.compile(r"^\s*exception\s+([A-Z][A-Za-z0-9_']*)")
_ML_CLS_RX = re.compile(r"^\s*class\s+(?:virtual\s+)?(?:type\s+)?(?:\[[^\]]+\]\s+)?([a-z_][A-Za-z0-9_']*)")
_ML_STRUCT_OPEN_RX = re.compile(r"\b(?:struct|sig|object|begin)\b")
_ML_STRUCT_CLOSE_RX = re.compile(r"\bend\b")
_ML_TOP_STARTER_RX = re.compile(
    r"^(?:open!?|include!?|module|type|let|and|val|external|exception|class)(?:%[A-Za-z_][A-Za-z0-9_'.]*\b|\[@[^\]]*\]|\b)|^;;"
)


def _mask_ocaml_lines(lines: Sequence[str]) -> list[str]:
    """Blank nested `(* ... *)` comments (including strings, char literals `'\"'`, and `{|...|}` inside comments), quoted strings, and char literals."""
    out: list[str] = []
    comment_depth = 0
    in_comment_str = False
    comment_quoted_end: str | None = None
    in_str = False
    quoted_end: str | None = None
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if quoted_end is not None:
                q = line.find(quoted_end, i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + len(quoted_end) - i))
                    i = q + len(quoted_end)
                    quoted_end = None
                continue
            if comment_depth > 0:
                if comment_quoted_end is not None:
                    q = line.find(comment_quoted_end, i)
                    if q < 0:
                        buf.append(" " * (n - i))
                        i = n
                    else:
                        buf.append(" " * (q + len(comment_quoted_end) - i))
                        i = q + len(comment_quoted_end)
                        comment_quoted_end = None
                    continue
                if in_comment_str:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  ")
                        i += 2
                        continue
                    if line[i] == '"':
                        in_comment_str = False
                    buf.append(" ")
                    i += 1
                    continue
                if line.startswith("(*", i):
                    comment_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("*)", i):
                    comment_depth -= 1
                    buf.append("  ")
                    i += 2
                elif line[i] == "'":
                    mc = _ML_CHAR_RX.match(line, i)
                    if mc:
                        buf.append(" " * (mc.end() - i))
                        i = mc.end()
                    else:
                        buf.append(" ")
                        i += 1
                elif line[i] == "{":
                    mq = _ML_QUOTED_OPEN_RX.match(line, i)
                    if mq:
                        comment_quoted_end = f"|{mq.group(1)}}}"
                        buf.append(" " * (mq.end() - i))
                        i = mq.end()
                    else:
                        buf.append(" ")
                        i += 1
                elif line[i] == '"':
                    in_comment_str = True
                    buf.append(" ")
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if in_str:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                    continue
                if line[i] == '"':
                    in_str = False
                buf.append(" ")
                i += 1
                continue
            ch = line[i]
            if line.startswith("(*", i):
                comment_depth = 1
                buf.append("  ")
                i += 2
                continue
            if ch == '"':
                in_str = True
                buf.append(" ")
                i += 1
                continue
            if ch == "{":
                mq = _ML_QUOTED_OPEN_RX.match(line, i)
                if mq:
                    quoted_end = f"|{mq.group(1)}}}"
                    buf.append(" " * (mq.end() - i))
                    i = mq.end()
                    continue
            if ch == "'":
                mc = _ML_CHAR_RX.match(line, i)
                if mc:
                    buf.append(" " * (mc.end() - i))
                    i = mc.end()
                    continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_ocaml_leading(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `(* ... *)` / `(** ... *)` doc comments and `[@@@...]` attributes."""
    cur = idx
    in_block = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if in_block:
            cur -= 1
            if "(*" in prev:
                in_block = False
            continue
        if prev.endswith("*)"):
            cur -= 1
            if "(*" not in prev:
                in_block = True
            continue
        if prev.startswith("[@@"):
            cur -= 1
            continue
        break
    return cur


def _find_ocaml_item_end(
    lines: Sequence[str],
    masked: Sequence[str],
    start_idx: int,
    end_lim: int,
    indent: int,
    *,
    is_container: bool = False,
) -> int:
    """Scan an OCaml declaration at `indent` until the next declaration at `<= indent` (respecting `struct`/`sig`/`object`/`begin`...`end`)."""
    depth = 0
    saw_struct = False
    last_code = start_idx
    for j in range(start_idx, end_lim):
        m = masked[j]
        ms = m.strip()
        if j > start_idx and depth == 0 and ms and not ms.startswith("#"):
            cur_ind = len(lines[j]) - len(lines[j].lstrip())
            if cur_ind < indent:
                return last_code
            if cur_ind == indent and ms == ";;":
                return j
            if cur_ind == indent and (_ML_TOP_STARTER_RX.match(ms) or ms == "end"):
                return last_code
        opens = len(_ML_STRUCT_OPEN_RX.findall(m))
        closes = len(_ML_STRUCT_CLOSE_RX.findall(m))
        if opens:
            saw_struct = True
        depth = max(0, depth + opens - closes)
        if ms:
            last_code = j
        if is_container and saw_struct and depth == 0 and ms.endswith("end"):
            nxt = j + 1
            while nxt < end_lim and not masked[nxt].strip():
                nxt += 1
            if nxt < end_lim and masked[nxt].strip().startswith(("=", ":", "(", ")", "->", "with ")):
                continue
            return j
    return last_code


def _attach_ocaml_trailing_doc(lines: Sequence[str], close_idx: int, end_lim: int) -> int:
    """Extend OCaml declaration span to include an immediately following odoc `(** ... *)` doc comment."""
    nxt = close_idx + 1
    if nxt < end_lim and lines[nxt].lstrip().startswith("(**"):
        depth = 0
        for k in range(nxt, end_lim):
            s = lines[k]
            depth += s.count("(*") - s.count("*)")
            if depth <= 0:
                return k
        return end_lim - 1
    return close_idx


def _ocaml_body_indent(
    lines: Sequence[str],
    masked: Sequence[str],
    start_i: int,
    end_i: int,
    parent_indent: int,
) -> int | None:
    """Detect the primary declaration indentation inside an OCaml `struct`/`sig` body.

    Separates strictly-indented (`ci > parent_indent`) declarations from flush-with-parent
    (`ci == parent_indent`, e.g. INRIA unindented functors) while ignoring col-0 `cppo`
    directives and local `let ... in` bindings. Picks the minimum strictly-indented
    declaration level (preventing deeper local `let`s inside functions from hijacking the
    module body indent), falling back to `parent_indent` only when flush declarations
    strictly outnumber the minimum strictly-indented level.
    """
    counts: dict[int, int] = {}
    depth = 0
    for k in range(start_i, end_i):
        m = masked[k]
        ms = m.strip()
        if ms and not ms.startswith("#"):
            ci = len(lines[k]) - len(lines[k].lstrip())
            if (
                depth == 0
                and ci >= parent_indent
                and _ML_TOP_STARTER_RX.match(ms)
                and not (ms.startswith("let") and (ms.endswith(" in") or ms.startswith("let open ")))
            ):
                counts[ci] = counts.get(ci, 0) + 1
        depth = max(0, depth + len(_ML_STRUCT_OPEN_RX.findall(m)) - len(_ML_STRUCT_CLOSE_RX.findall(m)))
    strict = [ci for ci in counts if ci > parent_indent]
    if strict:
        min_strict = min(strict)
        if counts.get(parent_indent, 0) > counts[min_strict]:
            return parent_indent
        return min_strict
    if parent_indent in counts:
        return parent_indent
    for k in range(start_i, end_i):
        ms = masked[k].strip()
        if ms and not ms.startswith("#"):
            ci = len(lines[k]) - len(lines[k].lstrip())
            if ci >= parent_indent:
                return ci
    return None


def extract_ocaml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OCaml (.ml/.mli): open/include imports, module/module type containers, type/let/and/val/external/exception."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_ocaml_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, indent: int) -> None:
        floor = start_i
        i = start_i
        prev_was_type = False
        while i < end_lim:
            m = masked[i]
            ms = m.strip()
            if not ms:
                i += 1
                continue
            cur_ind = len(lines[i]) - len(lines[i].lstrip())
            if cur_ind != indent:
                i += 1
                continue

            m_anon = _ML_ANON_STRUCT_RX.match(ms)
            if m_anon:
                kw = m_anon.group(1)
                full_name = f"{prefix}.{kw}_struct" if prefix else f"{kw}_struct"
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _find_ocaml_item_end(lines, masked, i, end_lim, indent, is_container=True)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i + 1:
                    inner_ind = _ocaml_body_indent(lines, masked, i + 1, close_idx, indent)
                    if inner_ind is not None:
                        _walk(i + 1, close_idx, prefix, inner_ind)
                if len(events) > hdr_idx + 1:
                    first_child_line = events[hdr_idx + 1].start_line
                    hdr_end = max(first + 1, first_child_line - 1)
                    events[hdr_idx] = _ev(
                        path,
                        hdr_sym,
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = False
                continue

            if _ML_IMP_RX.match(ms):
                st = _attach_ocaml_leading(lines, i, floor)
                end_idx = i
                pd = ms.count("(") - ms.count(")")
                bd = ms.count("[") - ms.count("]")
                j = i + 1
                if pd == 0 and bd == 0 and ms in ("include", "include!", "open", "open!"):
                    while j < end_lim and not masked[j].strip():
                        j += 1
                    if j < end_lim and (len(lines[j]) - len(lines[j].lstrip())) > indent and masked[j].strip().startswith(("[%", "(")):
                        mj_raw = masked[j]
                        pd += mj_raw.count("(") - mj_raw.count(")")
                        bd += mj_raw.count("[") - mj_raw.count("]")
                        end_idx = j
                        j += 1
                while j < end_lim and (pd > 0 or bd > 0):
                    mj_raw = masked[j]
                    pd += mj_raw.count("(") - mj_raw.count(")")
                    bd += mj_raw.count("[") - mj_raw.count("]")
                    end_idx = j
                    j += 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if (len(lines[j]) - len(lines[j].lstrip())) == indent and _ML_IMP_RX.match(mj) and not _ML_ANON_STRUCT_RX.match(mj):
                        end_idx = j
                        pd = mj.count("(") - mj.count(")")
                        bd = mj.count("[") - mj.count("]")
                        j += 1
                        if pd == 0 and bd == 0 and mj in ("include", "include!", "open", "open!"):
                            while j < end_lim and not masked[j].strip():
                                j += 1
                            if j < end_lim and (len(lines[j]) - len(lines[j].lstrip())) > indent and masked[j].strip().startswith(("[%", "(")):
                                mj_raw = masked[j]
                                pd += mj_raw.count("(") - mj_raw.count(")")
                                bd += mj_raw.count("[") - mj_raw.count("]")
                                end_idx = j
                                j += 1
                        while j < end_lim and (pd > 0 or bd > 0):
                            mj_raw = masked[j]
                            pd += mj_raw.count("(") - mj_raw.count(")")
                            bd += mj_raw.count("[") - mj_raw.count("]")
                            end_idx = j
                            j += 1
                        continue
                    break
                ename = f"{prefix}.imports" if prefix else "imports"
                events.append(_ev(path, unique(ename, st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                prev_was_type = False
                continue

            m_mod = _ML_MOD_RX.match(ms)
            if m_mod:
                mname = m_mod.group(1)
                full_name = f"{prefix}.{mname}" if prefix else mname
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _find_ocaml_item_end(lines, masked, i, end_lim, indent, is_container=True)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                # Recurse into multi-line `struct ... end` / `sig ... end` bodies.
                # Skip `sig ... end` inside functor params `(U: sig ... end)` AND prefer `= struct` over a preceding `: sig ... end` return signature.
                first_struct_line: int | None = None
                first_sig_line: int | None = None
                pdepth = 0
                bdepth = 0
                for k in range(i, close_idx + 1):
                    mk = masked[k]
                    for tok in re.finditer(r"[()]|\b(?:struct|sig|object|begin|end)\b", mk):
                        t = tok.group(0)
                        if t == "(":
                            pdepth += 1
                        elif t == ")":
                            pdepth = max(0, pdepth - 1)
                        elif t == "end":
                            bdepth = max(0, bdepth - 1)
                        elif t in ("object", "begin"):
                            bdepth += 1
                        elif t == "sig":
                            if pdepth == 0 and bdepth == 0 and first_sig_line is None:
                                first_sig_line = k
                            bdepth += 1
                        elif t == "struct":
                            if pdepth == 0 and bdepth == 0:
                                first_struct_line = k
                                break
                            bdepth += 1
                    if first_struct_line is not None:
                        break
                struct_line = first_struct_line if first_struct_line is not None else first_sig_line
                if close_idx > i + 2 and struct_line is not None:
                    inner_ind = _ocaml_body_indent(lines, masked, struct_line + 1, close_idx, indent)
                    if inner_ind is not None:
                        _walk(struct_line + 1, close_idx, full_name, inner_ind)
                if len(events) > hdr_idx + 1:
                    first_child_line = events[hdr_idx + 1].start_line
                    hdr_end = max(first + 1, first_child_line - 1)
                    events[hdr_idx] = _ev(
                        path,
                        hdr_sym,
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = False
                continue

            m_ty = _ML_TYPE_RX.match(ms)
            if m_ty:
                tname = m_ty.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _attach_ocaml_trailing_doc(lines, _find_ocaml_item_end(lines, masked, i, end_lim, indent), end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = True
                continue

            m_let = _ML_LET_RX.match(ms)
            if m_let:
                fname = (m_let.group(1) or m_let.group(2) or "_unit").strip()
                full_name = f"{prefix}.{fname}" if prefix else fname
                kind = "method" if prefix else "func"
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _attach_ocaml_trailing_doc(lines, _find_ocaml_item_end(lines, masked, i, end_lim, indent), end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = False
                continue

            if ms.startswith("let%"):
                m_ppx = _ML_PPX_LET_RX.match(lines[i])
                if m_ppx:
                    ext_nm = m_ppx.group(1).replace(".", "_")
                    paren_nm = (m_ppx.group(2) or "").strip()
                    desc = (m_ppx.group(3) or "").strip()
                    ident = (m_ppx.group(4) or "").strip()
                    if desc:
                        slug = re.sub(r"[^A-Za-z0-9_]+", "_", desc).strip("_")[:48]
                        fname = f"{ext_nm}_{slug}" if slug else ext_nm
                    elif ident and ident != "_":
                        fname = ident
                    elif paren_nm:
                        fname = paren_nm
                    else:
                        fname = ext_nm
                    full_name = f"{prefix}.{fname}" if prefix else fname
                    kind = "method" if prefix else "func"
                    first = _attach_ocaml_leading(lines, i, floor)
                    close_idx = _attach_ocaml_trailing_doc(lines, _find_ocaml_item_end(lines, masked, i, end_lim, indent), end_lim)
                    events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                    floor = close_idx + 1
                    i = close_idx + 1
                    prev_was_type = False
                    continue

            m_and = _ML_AND_RX.match(ms)
            if m_and:
                aname = m_and.group(1) or m_and.group(2)
                full_name = f"{prefix}.{aname}" if prefix else aname
                kind = "class" if prev_was_type else ("method" if prefix else "func")
                ev_b = (band or "TYPES") if prev_was_type else b
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _attach_ocaml_trailing_doc(lines, _find_ocaml_item_end(lines, masked, i, end_lim, indent), end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, ev_b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_val = _ML_VAL_RX.match(ms)
            if m_val:
                vname = m_val.group(1) or m_val.group(2)
                full_name = f"{prefix}.{vname}" if prefix else vname
                kind = "method" if prefix else "func"
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _attach_ocaml_trailing_doc(lines, _find_ocaml_item_end(lines, masked, i, end_lim, indent), end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = False
                continue

            m_exc = _ML_EXC_RX.match(ms)
            if m_exc:
                ename = m_exc.group(1)
                full_name = f"{prefix}.{ename}" if prefix else ename
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _attach_ocaml_trailing_doc(lines, _find_ocaml_item_end(lines, masked, i, end_lim, indent), end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = False
                continue

            m_cls = _ML_CLS_RX.match(ms)
            if m_cls:
                cname = m_cls.group(1)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_ocaml_leading(lines, i, floor)
                close_idx = _find_ocaml_item_end(lines, masked, i, end_lim, indent)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                prev_was_type = False
                continue

            i += 1

    _walk(0, n, "", 0)
    if not events:
        cur_s = next((k for k in range(n) if lines[k].strip()), n)
        part = 1
        while cur_s < n:
            ce = min(n - 1, cur_s + 139)
            while ce > cur_s and not lines[ce].strip():
                ce -= 1
            lbl = "ocaml_doc" if part == 1 else f"ocaml_doc_p{part}"
            events.append(_ev(path, unique(lbl, cur_s + 1), "doc", cur_s + 1, ce + 1, _sig_from_line(lines[cur_s]), lines, b))
            part += 1
            cur_s = ce + 1
            while cur_s < n and not lines[cur_s].strip():
                cur_s += 1
    return tuple(events)


# =============================================================================
# 7. Erlang (.erl, .hrl)
# =============================================================================

_ERL_DOT_END_RX = re.compile(r"(?<!\.)\.(?=\s|$)")
_ERL_ATTR_RX = re.compile(r"^\s*-\s*([a-z][A-Za-z0-9_]*)\b")
_ERL_NAME_ARG_RX = re.compile(r"^\s*-\s*[a-z][A-Za-z0-9_]*\s*\(\s*('[^']+'|[A-Za-z_][A-Za-z0-9_@]*)")
_ERL_TYPE_ARG_RX = re.compile(r"^\s*-\s*(?:type|opaque|callback|spec)\s+('[^']+'|[a-z][A-Za-z0-9_@]*)")
_ERL_FUNC_RX = re.compile(r"^('[^']+'|[a-z][A-Za-z0-9_@]*)\s*\(")
_ERL_IMP_ATTRS = frozenset({"module", "export", "export_type", "import", "include", "include_lib", "behaviour", "behavior", "compile", "vsn", "on_load", "file", "dialyzer"})
_ERL_DOC_ATTRS = frozenset({"spec", "doc", "moduledoc"})


def _mask_erlang_lines(lines: Sequence[str]) -> list[str]:
    """Blank `%` comments, `"..."` strings, `'...'` quoted atoms, and `$x` char literals while keeping line count."""
    out: list[str] = []
    in_dq = False
    in_sq = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_dq:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                    continue
                if line[i] == '"':
                    in_dq = False
                buf.append(" ")
                i += 1
                continue
            if in_sq:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                    continue
                if line[i] == "'":
                    in_sq = False
                buf.append(" ")
                i += 1
                continue
            ch = line[i]
            if ch == "%":
                buf.append(" " * (n - i))
                break
            if ch == "$" and i + 1 < n:
                if line[i + 1] == "\\" and i + 2 < n:
                    buf.append("   ")
                    i += 3
                else:
                    buf.append("  ")
                    i += 2
                continue
            if ch == '"':
                in_dq = True
                buf.append(" ")
                i += 1
                continue
            if ch == "'":
                in_sq = True
                buf.append(" ")
                i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _find_erlang_form_end(masked: Sequence[str], start_idx: int, n: int) -> int:
    """Scan until the Erlang form terminator `.` followed by whitespace or EOL."""
    for j in range(start_idx, n):
        if _ERL_DOT_END_RX.search(masked[j]):
            return j
    return n - 1


def extract_erlang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Erlang (.erl/.hrl): module/export/include headers, records, macros, types, and multi-clause functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_erlang_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    pending_start: int | None = None
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        m_attr = _ERL_ATTR_RX.match(ms)
        if m_attr:
            attr = m_attr.group(1)
            end_idx = _find_erlang_form_end(masked, i, n)
            if attr in _ERL_DOC_ATTRS:
                if pending_start is None:
                    pending_start = _attach_leading_comments(lines, i, floor, ("%",))
                i = end_idx + 1
                continue
            if attr in _ERL_IMP_ATTRS:
                st = pending_start if pending_start is not None else _attach_leading_comments(lines, i, floor, ("%",))
                pending_start = None
                cur_end = end_idx
                j = end_idx + 1
                while j < n:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    m2 = _ERL_ATTR_RX.match(mj)
                    if m2 and m2.group(1) in _ERL_IMP_ATTRS:
                        cur_end = _find_erlang_form_end(masked, j, n)
                        j = cur_end + 1
                        continue
                    break
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, cur_end + 1, _sig_from_line(lines[i]), lines, b))
                floor = cur_end + 1
                i = cur_end + 1
                continue
            if attr == "record":
                st = pending_start if pending_start is not None else _attach_leading_comments(lines, i, floor, ("%",))
                pending_start = None
                mn = _ERL_NAME_ARG_RX.match(lines[i])
                rname = mn.group(1).strip("'") if mn else f"record@L{i + 1}"
                events.append(_ev(path, unique(rname, st + 1), "class", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = end_idx + 1
                i = end_idx + 1
                continue
            if attr == "define":
                st = pending_start if pending_start is not None else _attach_leading_comments(lines, i, floor, ("%",))
                pending_start = None
                mn = _ERL_NAME_ARG_RX.match(lines[i])
                dname = mn.group(1).strip("'") if mn else f"define@L{i + 1}"
                kind = "block" if (end_idx - st + 1) > 180 else "const"
                events.append(_ev(path, unique(dname, st + 1), kind, st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue
            if attr in ("type", "opaque", "callback", "nominal"):
                st = pending_start if pending_start is not None else _attach_leading_comments(lines, i, floor, ("%",))
                pending_start = None
                mt = _ERL_TYPE_ARG_RX.match(lines[i])
                tname = mt.group(1).strip("'") if mt else f"{attr}@L{i + 1}"
                events.append(_ev(path, unique(tname, st + 1), "const", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = end_idx + 1
                i = end_idx + 1
                continue
            if attr in ("ifdef", "ifndef", "else", "endif", "if", "elif"):
                # Preprocessor guards wrap declarations; step past the directive line itself
                i = end_idx + 1
                continue
            # Other module attribute
            st = pending_start if pending_start is not None else _attach_leading_comments(lines, i, floor, ("%",))
            pending_start = None
            events.append(_ev(path, unique(attr, st + 1), "const", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        # Top-level function declaration at column 0 (all clauses end at `.`)
        m_fn = _ERL_FUNC_RX.match(lines[i])
        if m_fn:
            fname = m_fn.group(1).strip("'")
            st = pending_start if pending_start is not None else _attach_leading_comments(lines, i, floor, ("%",))
            pending_start = None
            end_idx = _find_erlang_form_end(masked, i, n)
            events.append(_ev(path, unique(fname, st + 1), "func", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 8. Clojure (.clj, .cljc, .cljs)
# =============================================================================

_CLJ_CHAR_RX = re.compile(r"\\(?:newline|space|tab|formfeed|backspace|return|u[0-9a-fA-F]{4}|o[0-7]{1,3}|.)")
_CLJ_META_RX = re.compile(r"^\s*(?:\^\S+\s+|\^\{[^}]*\}\s+)*")
_CLJ_HEAD_RX = re.compile(r"^\s*\(\s*([A-Za-z0-9_.*+!?/<>=:-]+)\s*(.*)$")
_CLJ_SYM_RX = re.compile(r"([A-Za-z0-9_.*+!?/<>=:-]+)")
_CLJ_FUNC_FORMS = frozenset({"defn", "defn-", "defmacro", "definline", "defmulti", "defmethod", "defmacro-"})
_CLJ_CLASS_FORMS = frozenset({"defprotocol", "defrecord", "deftype", "definterface", "extend-type", "extend-protocol", "reify"})
_CLJ_CONST_FORMS = frozenset({"def", "defonce", "defstruct", "declare"})


def _mask_clojure_lines(lines: Sequence[str]) -> list[str]:
    """Blank `;` comments, multi-line `"..."` / `#\"...\"` strings, and `\\x` character literals."""
    out: list[str] = []
    in_str = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_str:
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                    continue
                if line[i] == '"':
                    in_str = False
                buf.append(" ")
                i += 1
                continue
            ch = line[i]
            if ch == ";":
                buf.append(" " * (n - i))
                break
            if ch == "\\":
                mc = _CLJ_CHAR_RX.match(line, i)
                if mc:
                    buf.append(" " * (mc.end() - i))
                    i = mc.end()
                    continue
            if ch == '"':
                in_str = True
                buf.append(" ")
                i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _find_sexp_end(masked: Sequence[str], start_idx: int, n: int) -> int:
    """Find the closing line of a balanced top-level S-expression starting at `start_idx`."""
    depth = 0
    opened = False
    for j in range(start_idx, n):
        for ch in masked[j]:
            if ch == "(":
                opened = True
                depth += 1
            elif ch == ")" and opened:
                depth = max(0, depth - 1)
        if opened and depth == 0:
            return j
    return n - 1


def extract_clojure_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Clojure (.clj/.cljc/.cljs): ns imports, defn/defmacro/defmethod, defprotocol/defrecord/deftype, and def/defonce."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_clojure_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms:
            # Capture standalone Clerk/Clay literate Markdown `;; # ...` prose blocks
            if lines[i].startswith(";;"):
                j = i
                has_heading = lines[i].lstrip(";").lstrip().startswith("#")
                last_cmt = i
                while j < n:
                    s_j = lines[j].strip()
                    if s_j.startswith(";"):
                        last_cmt = j
                        if lines[j].lstrip(";").lstrip().startswith("#"):
                            has_heading = True
                        j += 1
                        continue
                    if not s_j:
                        # Look ahead: continue block only if another `;;` comment follows
                        k_la = j + 1
                        while k_la < n and not lines[k_la].strip():
                            k_la += 1
                        if k_la < n and lines[k_la].startswith(";;") and not (
                            lines[k_la].lstrip(";").lstrip().startswith("#") and last_cmt > i
                        ):
                            j = k_la
                            continue
                        break
                    break
                next_code = last_cmt + 1
                while next_code < n and not lines[next_code].strip():
                    next_code += 1
                # Emit as standalone doc block if heading-led, EOF-trailing, or >= 5 lines followed by blank line
                separated = (last_cmt + 1 >= n) or not lines[last_cmt + 1].strip()
                if (has_heading or (last_cmt - i + 1) >= 5) and separated:
                    sig_l = lines[i]
                    for sk in range(i, last_cmt + 1):
                        if lines[sk].strip().lstrip(";").strip():
                            sig_l = lines[sk]
                            break
                    events.append(_ev(path, unique("__doc__", i + 1), "doc", i + 1, last_cmt + 1, _sig_from_line(sig_l), lines, b))
                    floor = last_cmt + 1
                    i = last_cmt + 1
                    continue
            i += 1
            continue
        # Top-level column-0 EDN map/vector literals (e.g. Leiningen `profiles.clj`, `deps.edn`-style `.clj`)
        if lines[i].startswith("{") or lines[i].startswith("["):
            open_ch = lines[i][0]
            close_ch = "}" if open_ch == "{" else "]"
            first = _attach_leading_comments(lines, i, floor, (";",))
            depth = 0
            opened = False
            end_idx = n - 1
            for j in range(i, n):
                for ch in masked[j]:
                    if ch == open_ch:
                        opened = True
                        depth += 1
                    elif ch == close_ch and opened:
                        depth -= 1
                        if depth == 0:
                            end_idx = j
                            break
                if opened and depth == 0:
                    end_idx = j
                    break
            nm = "edn_map" if open_ch == "{" else "edn_vec"
            events.append(_ev(path, unique(nm, first + 1), "block", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        # Only parse top-level column-0 S-expressions (or reader conditional `#?(`)
        if not (lines[i].startswith("(") or lines[i].startswith("#?(")):
            i += 1
            continue

        first = _attach_leading_comments(lines, i, floor, (";",))
        while first > floor and lines[first - 1].lstrip().startswith("^"):
            first -= 1
            first = _attach_leading_comments(lines, first, floor, (";",))
        end_idx = _find_sexp_end(masked, i, n)
        raw_head = lines[i][2:] if lines[i].startswith("#?(") else lines[i]
        m_h = _CLJ_HEAD_RX.match(raw_head)
        form = m_h.group(1) if m_h else "form"
        rest = m_h.group(2) if m_h else ""
        # Strip namespace qualifier on form (e.g., `clojure.core/defn`)
        base_form = form.rsplit("/", 1)[-1]
        # Find target symbol after optional metadata (`^:private`, `^{...}`), checking next line if needed
        rest_clean = _CLJ_META_RX.sub("", rest)
        m_sym = _CLJ_SYM_RX.match(rest_clean)
        if not m_sym and i + 1 <= end_idx:
            next_clean = _CLJ_META_RX.sub("", lines[i + 1].strip())
            m_sym = _CLJ_SYM_RX.match(next_clean)
        sym = m_sym.group(1) if m_sym else f"{base_form}@L{i + 1}"

        span_len = end_idx - first + 1
        if base_form in ("ns", "in-ns", "require", "use", "import"):
            kind = "imports"
            name = "imports" if base_form == "ns" else sym
            ev_b = b
        elif base_form in _CLJ_FUNC_FORMS:
            kind = "method" if base_form == "defmethod" else "func"
            name = sym
            ev_b = b
        elif base_form in _CLJ_CLASS_FORMS:
            kind = "class"
            name = sym
            ev_b = band or "TYPES"
        elif base_form in _CLJ_CONST_FORMS:
            kind = "block" if span_len > 180 else "const"
            name = sym
            ev_b = b
        else:
            kind = "block"
            name = f"{base_form}:{sym}" if m_sym and sym != base_form else base_form
            ev_b = b

        events.append(_ev(path, unique(name, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, ev_b))
        floor = end_idx + 1
        i = end_idx + 1

    return tuple(events)
