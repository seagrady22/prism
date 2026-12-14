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

from prism.lang_script_sci import _attach_leading_comments, _ev, _make_unique, _sig_from_line
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "extract_lua_skeleton",
    "extract_elixir_skeleton",
    "extract_julia_skeleton",
    "extract_r_skeleton",
]


# =============================================================================
# 1. Lua (.lua)
# =============================================================================

_LUA_REQ_RX = re.compile(r"^\s*(?:local\s+[A-Za-z_][A-Za-z0-9_]*\s*=\s*)?require\s*(?:\(|['\"])")
_LUA_FUNC_RX = re.compile(r"^\s*(?:local\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)\s*\(")
_LUA_ASSIGN_FUNC_RX = re.compile(r"^\s*(?:local\s+)?([A-Za-z_][A-Za-z0-9_.:]*)\s*=\s*function\s*\(")
_LUA_TBL_RX = re.compile(r"^\s*(?:local\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*=\s*\{")
_LUA_CONST_RX = re.compile(r"^\s*(?:local\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*=")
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
                depth -= 1
                if depth == 0:
                    return j
        if opened and depth == 0:
            return j
    return start_idx


def extract_lua_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Lua: require imports, functions (named & table-assigned), and module tables/constants."""
    lines = source.splitlines()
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

    return tuple(events)


# =============================================================================
# 2. Elixir (.ex, .exs)
# =============================================================================

_EX_USE_RX = re.compile(r"^\s*(?:use|import|alias|require)\s+[A-Za-z_:]")
_EX_MOD_RX = re.compile(r"^\s*(defmodule|defprotocol|defimpl)\s+([A-Za-z0-9_.,:\s]+?)(?:\s+for\s+([A-Za-z0-9_.,:\s]+?))?\s+do\b")
_EX_DEF_RX = re.compile(r"^\s*(def|defp|defmacro|defmacrop|defguard|defguardp|defdelegate)\s+([A-Za-z_][A-Za-z0-9_?!]*|[^\s(a-zA-Z0-9_]+)")
_EX_STRUCT_RX = re.compile(r"^\s*(defstruct|defexception)\b")
_EX_ATTR_RX = re.compile(r"^\s*@(?:doc|moduledoc|typedoc|spec|type|typep|opaque|callback|macrocallback|impl|behaviour|behavior|deprecated|compile|enforce_keys|derive|before_compile)\b")
_EX_DO_OPEN_RX = re.compile(r"(?<!:)\b(?:do|fn)\b(?!:)")
_EX_END_RX = re.compile(r"(?<!:)\bend\b(?!:)")
_EX_INLINE_DO_RX = re.compile(r",\s*do:")


def _mask_elixir_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` comments, `\"\"\"`/`'''` heredocs, sigils, and quoted strings preserving line count."""
    out: list[str] = []
    heredoc: str | None = None
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if heredoc is not None:
                q = line.find(heredoc, i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 3 - i))
                    i = q + 3
                    heredoc = None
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
                    while i < n:
                        if not raw_sigil and line[i] == "\\" and i + 1 < n:
                            buf.append("  ")
                            i += 2
                            continue
                        if line[i] == closer:
                            buf.append(" ")
                            i += 1
                            break
                        buf.append(" ")
                        i += 1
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
        if prev.endswith('"""') or prev.endswith("'''"):
            delim = prev[-3:]
            k = prev_idx
            if prev.count(delim) == 1:
                k -= 1
                while k >= floor and delim not in lines[k]:
                    k -= 1
            if k >= floor and _EX_ATTR_RX.match(lines[k].strip()):
                cur = k
                continue
        # Walk back over continuation lines of a multi-line `@spec` / `@doc` attribute (deeper indentation)
        prev_indent = len(lines[prev_idx]) - len(lines[prev_idx].lstrip())
        if prev_indent > base_indent:
            k = prev_idx - 1
            while k >= floor and lines[k].strip() and (len(lines[k]) - len(lines[k].lstrip())) > base_indent:
                k -= 1
            if k >= floor and _EX_ATTR_RX.match(lines[k].strip()):
                cur = k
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
    """Resolve `def foo(...) do ... end`, single-line `def foo(...), do: ...`, or bodyless heads."""
    pd = 0
    for j in range(start_idx, limit_idx):
        s = masked[j]
        if _EX_DO_OPEN_RX.search(s):
            return _find_elixir_end(masked, start_idx, limit_idx)
        for ch in s:
            if ch in "([{":
                pd += 1
            elif ch in ")]}":
                pd = max(0, pd - 1)
        if _EX_INLINE_DO_RX.search(s):
            # Single-line `, do: expr` — stay while parens/brackets open or line ends with continuation
            if pd == 0 and not s.rstrip().endswith((",", "\\", "|>", "+", "-", "and", "or", "when")):
                return j
        elif pd == 0:
            st = s.rstrip()
            if st and not st.endswith((",", "\\", "when", "->")):
                # Check if next non-empty line starts with `when` or `do`
                nxt = j + 1
                while nxt < limit_idx and not masked[nxt].strip():
                    nxt += 1
                if nxt < limit_idx and re.match(r"^\s*(?:when\b|do\b|,\s*do:)", masked[nxt]):
                    continue
                return j
    return start_idx


def extract_elixir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Elixir: defmodule/defprotocol/defimpl containers, def/defp/defmacro/defguard, use/import/alias."""
    lines = source.splitlines()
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
                end_doc = i
                if lines[i].count(delim) == 1:
                    end_doc = i + 1
                    while end_doc < end_lim and delim not in lines[end_doc]:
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
                j = i
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                    elif _EX_USE_RX.match(mj):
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

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Julia (.jl)
# =============================================================================

_JL_IMP_RX = re.compile(r"^\s*(?:using|import|export)\b|^\s*include\s*\(")
_JL_MOD_RX = re.compile(r"^\s*(?:bare)?module\s+([A-Za-z_][A-Za-z0-9_!]*)\b")
_JL_TYPE_RX = re.compile(r"^\s*(?:(?:mutable\s+)?struct|(?:abstract|primitive)\s+type)\s+([A-Za-z_][A-Za-z0-9_!]*)\b")
_JL_LEAD_MACRO_RX = re.compile(r"^(?:@[A-Za-z_][\w!.]*(?:\([^)]*\))?\s+)+")
_JL_FUNC_RX = re.compile(
    r"^\s*(?:[\w.]+\.)*function\s+"
    r"(?:([^\s(\[{,;:#\"'`=]+)\s*(?:\{[^}]*\})?\s*(?:\(|$|\s+end\b)|(?:\(\s*[^)]*\)\s*::\s*([^\s(\[{,;:#\"'`=]+)))"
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
_JL_CONST_RX = re.compile(r"^\s*const\s+([^\s()\[\]{},;:#\"'`=]+)\s*=")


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


def _mask_julia_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` / nested `#=...=#` comments, triple/double/backtick/char strings, and `[...]` contents."""
    out: list[str] = []
    block_depth = 0
    in_triple = False
    bracket_depth = 0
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
                else:
                    buf.append(" ")
                    i += 1
                continue
            if ch == "[":
                bracket_depth += 1
                buf.append(" ")
                i += 1
                continue
            if ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
                buf.append(" ")
                i += 1
                continue
            buf.append(" " if bracket_depth > 0 else ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_julia_leading(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` comments, `@inline`/`@noinline` macros, and `\"\"\"...\"\"\"` docstrings."""
    cur = idx
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if prev.startswith("#") or prev.startswith("@"):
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
    lines = source.splitlines()
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_julia_lines(lines)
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

            if _JL_IMP_RX.match(s):
                st = _attach_julia_leading(lines, i, floor)
                j = i
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                    elif _JL_IMP_RX.match(mj):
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

            m_type = _JL_TYPE_RX.match(s)
            if m_type:
                tname = m_type.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_julia_leading(lines, i, floor)
                close_idx = _find_julia_end(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            s_unmac = _JL_LEAD_MACRO_RX.sub("", s)
            m_fn = _JL_FUNC_RX.match(s_unmac)
            if m_fn:
                fname = m_fn.group(1) or m_fn.group(2) or "anonymous"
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
                end_idx = _find_julia_end(masked, i, end_lim) if _JL_OPEN_RX.search(s) else (
                    _find_paren_end(masked, i, end_lim) if s.count("(") > s.count(")") else i
                )
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            i += 1

    _walk(0, n, "")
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
    lines = source.splitlines()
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

    return tuple(events)
