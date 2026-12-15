"""Skeleton extractors for Scripting & Scientific languages (stdlib only):
PHP, Ruby, Shell/Bash, Fortran, MATLAB/Octave, and Perl.

Completes Prism v5's 19-language universal coverage alongside `prism/skeleton.py`
(Python, Markdown, TS/JS/MJS/CJS, Rust, SQL, C/C++, Go, Zig) and
`prism/lang_jvm_clr.py` (Java, C#, Kotlin, Swift).

Every extractor preserves the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading doc comments / annotations attached to their declaration
  - Non-empty clipped `signature`
  - Container classes/modules emit a header span (`start..line before first member`) with
    `container_end_line` set to the container's closing line so nested members remain disjoint.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.skeleton_types import SkeletonEvent, _clip, _make_event, infer_se_band, split_source_lines

__all__ = [
    "extract_php_skeleton",
    "extract_ruby_skeleton",
    "extract_shell_skeleton",
    "extract_fortran_skeleton",
    "extract_matlab_skeleton",
    "extract_perl_skeleton",
]


def _make_unique():
    seen: dict[str, int] = {}

    def _u(name: str, line_no: int) -> str:
        c = seen.get(name, 0)
        seen[name] = c + 1
        return name if c == 0 else f"{name}@{line_no}"

    return _u


def _ev(
    path: str,
    sym: str,
    kind: str,
    start: int,
    end: int,
    sig: str,
    lines: Sequence[str],
    band: str | None,
    *,
    container_end_line: int = 0,
) -> SkeletonEvent:
    return _make_event(
        path,
        f"{path}::{sym}",
        kind,
        start,
        end,
        sig,
        lines,
        band,
        container_end_line=container_end_line,
    )


def _attach_leading_comments(
    lines: Sequence[str],
    idx: int,
    floor: int,
    comment_prefixes: tuple[str, ...],
    *,
    allow_block_end: bool = False,
    allow_attr_prefix: tuple[str, ...] = (),
) -> int:
    """Walk upward from `idx` (0-based) above `floor` (exclusive 1-based count -> min 0-based idx)
    to attach contiguous leading comments / attributes directly above a declaration."""
    cur = idx
    in_block = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if in_block:
            cur -= 1
            if "/*" in prev or "%{" in prev:
                in_block = False
            continue
        if allow_block_end and (prev.endswith("*/") or prev.endswith("%}")):
            cur -= 1
            if not ("/*" in prev or "%{" in prev):
                in_block = True
            continue
        if any(prev.startswith(p) for p in comment_prefixes):
            cur -= 1
            continue
        if allow_attr_prefix and any(prev.startswith(p) for p in allow_attr_prefix):
            cur -= 1
            continue
        break
    return cur


def _sig_from_line(line: str) -> str:
    return _clip(re.sub(r"\s+", " ", line.strip()))


# =============================================================================
# 1. PHP (.php)
# =============================================================================

_PHP_USE_RX = re.compile(r"^\s*(?:namespace\b|use\b|require(?:_once)?\b|include(?:_once)?\b)")
_PHP_TYPE_RX = re.compile(
    r"^\s*(?:(?:abstract|final|readonly)\s+)*(class|interface|trait|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_PHP_FUNC_RX = re.compile(
    r"^\s*(?:(?:public|protected|private|static|final|abstract)\s+)*function\s+&?\s*([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_PHP_CONST_RX = re.compile(
    r"^\s*(?:(?:public|protected|private|final)\s+)*const\s+([A-Za-z_][A-Za-z0-9_]*)\b"
    r"|^\s*define\s*\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]"
)
_PHP_PROP_RX = re.compile(
    r"^\s*(?:(?:public|protected|private|static|readonly|var)\s+)+"
    r"(?:[?\\A-Za-z_][\\A-Za-z0-9_|&?]*\s+)?"
    r"\$([A-Za-z_][A-Za-z0-9_]*)\b"
)
_PHP_HEREDOC_RX = re.compile(r"<<<\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*$")


def _mask_php_lines(lines: Sequence[str]) -> list[str]:
    """Blank comments, strings, and heredocs in PHP while preserving exact line count."""
    out: list[str] = []
    in_block = False
    heredoc_tag: str | None = None
    for line in lines:
        if heredoc_tag is not None:
            if line.strip().rstrip(";") == heredoc_tag:
                heredoc_tag = None
            out.append("")
            continue
        buf: list[str] = []
        i = 0
        n = len(line)
        in_sq = False
        in_dq = False
        while i < n:
            ch = line[i]
            nxt = line[i + 1] if i + 1 < n else ""
            if in_block:
                if ch == "*" and nxt == "/":
                    in_block = False
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            if in_sq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                elif ch == "'":
                    in_sq = False
                    buf.append("'")
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                elif ch == '"':
                    in_dq = False
                    buf.append('"')
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if ch == "/" and nxt == "*":
                in_block = True
                buf.append("  ")
                i += 2
                continue
            if ch == "/" and nxt == "/":
                break
            if ch == "#" and nxt != "[":
                break
            if ch == "'":
                in_sq = True
                buf.append("'")
                i += 1
                continue
            if ch == '"':
                in_dq = True
                buf.append('"')
                i += 1
                continue
            buf.append(ch)
            i += 1
        masked = "".join(buf)
        m_hd = _PHP_HEREDOC_RX.search(masked)
        if m_hd:
            heredoc_tag = m_hd.group(1)
        out.append(masked)
    return out


def _find_brace_block(masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int | None, int]:
    """Return `(open_brace_idx, end_idx_inclusive)` for a declaration starting at `start_idx`."""
    depth = 0
    open_idx: int | None = None
    for j in range(start_idx, limit_idx):
        s = masked[j]
        for ch in s:
            if ch == "{":
                if open_idx is None:
                    open_idx = j
                depth += 1
            elif ch == "}":
                if depth > 0:
                    depth -= 1
                    if depth == 0 and open_idx is not None:
                        return open_idx, j
            elif ch == ";" and open_idx is None and depth == 0:
                return None, j
    return open_idx, limit_idx - 1


def _find_php_stmt_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Return 0-based inclusive end line for a top-level PHP statement balanced across `{}`, `[]`, `()`."""
    d_brace = d_brack = d_paren = 0
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "{":
                d_brace += 1
            elif ch == "}" and d_brace > 0:
                d_brace -= 1
            elif ch == "[":
                d_brack += 1
            elif ch == "]" and d_brack > 0:
                d_brack -= 1
            elif ch == "(":
                d_paren += 1
            elif ch == ")" and d_paren > 0:
                d_paren -= 1
            elif ch == ";" and d_brace == 0 and d_brack == 0 and d_paren == 0:
                return j
    return limit_idx - 1


_PHP_RETURN_RX = re.compile(r"^return\s*(?:\[|array\s*\(|new\b)")
_PHP_TOP_VAR_RX = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_]*)\s*=")
_PHP_STATIC_CALL_RX = re.compile(r"^\\?([A-Za-z_][A-Za-z0-9_\\]*)::([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_PHP_OBJ_CALL_RX = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_]*)->([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_PHP_DEFINE_RX = re.compile(
    r"^(?:\\?define\s*\(|!?\s*\\?defined\s*\([^)]*\)\s*(?:or|\|\||and|&&)\s*\\?define\s*\()"
)
_PHP_DEFINE_NAME_RX = re.compile(r"(?<!defined)\bdefine\s*\(\s*['\"]([A-Za-z_][A-Za-z0-9_\\]*)['\"]")


def extract_php_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_php_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = masked[i].strip()
        if not s or s in ("<?php", "?>", "<?"):
            i += 1
            continue

        if _PHP_USE_RX.match(s):
            start = i
            j = i
            while j < n:
                mj = masked[j].strip()
                if not mj or _PHP_USE_RX.match(mj):
                    j += 1
                else:
                    break
            end_inc = j - 1
            while end_inc > start and not lines[end_inc].strip():
                end_inc -= 1
            events.append(_ev(path, unique("imports", start + 1), "imports", start + 1, end_inc + 1, _sig_from_line(lines[start]), lines, b))
            floor = end_inc + 1
            i = end_inc + 1
            continue

        m_type = _PHP_TYPE_RX.match(s)
        if m_type:
            kind_kw, name = m_type.group(1), m_type.group(2)
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True, allow_attr_prefix=("#[",))
            open_idx, close_idx = _find_brace_block(masked, i, n)
            members: list[tuple[int, int, str, str, str]] = []
            if open_idx is not None and close_idx > open_idx:
                m_floor = open_idx + 1
                k = open_idx + 1
                while k < close_idx:
                    ms = masked[k].strip()
                    if not ms:
                        k += 1
                        continue
                    mf = _PHP_FUNC_RX.match(ms)
                    if mf:
                        m_first = _attach_leading_comments(lines, k, m_floor, ("//", "#"), allow_block_end=True, allow_attr_prefix=("#[",))
                        _, m_end = _find_brace_block(masked, k, close_idx)
                        members.append((m_first, m_end, mf.group(1), "method", _sig_from_line(lines[k])))
                        m_floor = m_end + 1
                        k = m_end + 1
                        continue
                    mc = _PHP_CONST_RX.match(ms)
                    if mc:
                        cname = mc.group(1) or mc.group(2)
                        m_first = _attach_leading_comments(lines, k, m_floor, ("//", "#"), allow_block_end=True, allow_attr_prefix=("#[",))
                        _, m_end = _find_brace_block(masked, k, close_idx)
                        members.append((m_first, m_end, cname, "assign", _sig_from_line(lines[k])))
                        m_floor = m_end + 1
                        k = m_end + 1
                        continue
                    mp = _PHP_PROP_RX.match(ms)
                    if mp:
                        pname = mp.group(1)
                        m_first = _attach_leading_comments(lines, k, m_floor, ("//", "#"), allow_block_end=True, allow_attr_prefix=("#[",))
                        m_end = _find_php_stmt_end(masked, k, close_idx)
                        members.append((m_first, m_end, pname, "assign", _sig_from_line(lines[k])))
                        m_floor = m_end + 1
                        k = m_end + 1
                        continue
                    k += 1
            if members:
                hdr_end = max(first + 1, members[0][0])
                events.append(
                    _ev(
                        path,
                        unique(name, first + 1),
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                )
                for mf_start, mf_end, mname, mkind, msig in members:
                    events.append(
                        _ev(
                            path,
                            unique(f"{name}.{mname}", mf_start + 1),
                            mkind,
                            mf_start + 1,
                            mf_end + 1,
                            msig,
                            lines,
                            b,
                        )
                    )
            else:
                events.append(
                    _ev(
                        path,
                        unique(name, first + 1),
                        "class",
                        first + 1,
                        close_idx + 1,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                    )
                )
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_fn = _PHP_FUNC_RX.match(s)
        if m_fn:
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True, allow_attr_prefix=("#[",))
            _, close_idx = _find_brace_block(masked, i, n)
            events.append(_ev(path, unique(m_fn.group(1), first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_const = _PHP_CONST_RX.match(s)
        if m_const:
            cname = m_const.group(1) or m_const.group(2)
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True)
            _, close_idx = _find_brace_block(masked, i, n)
            events.append(_ev(path, unique(cname, first + 1), "assign", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        if _PHP_RETURN_RX.match(s):
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True)
            close_idx = _find_php_stmt_end(masked, i, n)
            events.append(_ev(path, unique("return_config", first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_tvar = _PHP_TOP_VAR_RX.match(s)
        if m_tvar and not lines[i][0].isspace():
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True)
            close_idx = _find_php_stmt_end(masked, i, n)
            events.append(_ev(path, unique(m_tvar.group(1), first + 1), "assign", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_scall = _PHP_STATIC_CALL_RX.match(s)
        if m_scall and not lines[i][0].isspace():
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True)
            close_idx = _find_php_stmt_end(masked, i, n)
            cls_leaf = m_scall.group(1).rsplit("\\", 1)[-1]
            events.append(_ev(path, unique(f"{cls_leaf}.{m_scall.group(2)}", first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_ocall = _PHP_OBJ_CALL_RX.match(s)
        if m_ocall and not lines[i][0].isspace():
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True)
            close_idx = _find_php_stmt_end(masked, i, n)
            events.append(_ev(path, unique(f"{m_ocall.group(1)}.{m_ocall.group(2)}", first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        if _PHP_DEFINE_RX.match(s):
            m_dn = _PHP_DEFINE_NAME_RX.search(" ".join(lines[i : min(n, i + 3)]))
            dname = (m_dn.group(1).rsplit("\\", 1)[-1]) if m_dn else f"define_L{i + 1}"
            first = _attach_leading_comments(lines, i, floor, ("//", "#"), allow_block_end=True)
            close_idx = _find_php_stmt_end(masked, i, n)
            events.append(_ev(path, unique(dname, first + 1), "assign", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        i += 1

    if not events:
        sig_ln = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig_ln:
            events.append(_ev(path, unique("php_template", 1), "block", 1, n, _sig_from_line(sig_ln), lines, b))
    return tuple(events)


# =============================================================================
# 2. Ruby (.rb, .rake, .gemspec)
# =============================================================================

_RB_REQ_RX = re.compile(r"^\s*(?:require|require_relative|autoload)\b")
_RB_CONTAINER_RX = re.compile(r"^\s*(class|module)\s+([A-Za-z_][A-Za-z0-9_:]*)\b")
_RB_VIS_PFX = r"(?:(?:public|private|protected|module_function)\s+)?"
_RB_DEF_RX = re.compile(r"^\s*" + _RB_VIS_PFX + r"def\s+((?:self\.)?[A-Za-z_][A-Za-z0-9_]*[?!=]?|\[[\]=]?|[+\-*/%&|^~<>!=]+)")
_RB_CONST_RX = re.compile(r"^\s*((?:[A-Z][A-Za-z0-9_]*::)*[A-Z][A-Z0-9_]{1,})\s*=(?!=)")
_RB_HEREDOC_RX = re.compile(r"<<[-~]?['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")
_RB_ENDLESS_DEF_RX = re.compile(
    r"^\s*" + _RB_VIS_PFX + r"def\s+[^\n=]+\)\s*=(?!=)|^\s*" + _RB_VIS_PFX + r"def\s+[A-Za-z_][A-Za-z0-9_?!]*\s+=(?!=)"
)


def _strip_rb_comments_and_strings(line: str) -> str:
    """Strip Ruby `#` comments and single/double-quoted literals on one line."""
    buf: list[str] = []
    i = 0
    n = len(line)
    in_sq = False
    in_dq = False
    while i < n:
        ch = line[i]
        if in_sq:
            if ch == "\\" and i + 1 < n:
                i += 2
            elif ch == "'":
                in_sq = False
                buf.append(" ")
                i += 1
            else:
                i += 1
            continue
        if in_dq:
            if ch == "\\" and i + 1 < n:
                i += 2
            elif ch == '"':
                in_dq = False
                buf.append(" ")
                i += 1
            else:
                i += 1
            continue
        if ch == "#":
            break
        if ch == "'":
            in_sq = True
            buf.append(" ")
            i += 1
            continue
        if ch == '"':
            in_dq = True
            buf.append(" ")
            i += 1
            continue
        buf.append(ch)
        i += 1
    return "".join(buf)


def _rb_depth_delta(cleaned: str) -> int:
    """Net `end`-block depth change for one comment/string-stripped Ruby line."""
    s = cleaned.strip()
    if not s:
        return 0
    opens = 0
    # Statement-leading openers (excludes postfix `x if y`, `return unless z`, etc.; supports Ruby 2.1+ `private def`)
    if re.match(r"^(?:class|module|(?:(?:public|private|protected|module_function)\s+)?def|begin|case|if|unless|while|until|for)\b", s):
        if not _RB_ENDLESS_DEF_RX.match(s):
            # Skip `class << self`? No, `class << self` DOES need `end`!
            opens += 1
    # Inline assignment-RHS openers (`x = if ...`, `x = case ...`, `x = begin`)
    opens += len(re.findall(r"(?:=|\breturn|\byield)\s+(?:if|unless|case|begin)\b", s))
    # Block `do` openers (`do`, `do |x|`)
    opens += len(re.findall(r"\bdo\b(?:\s*\|[^|]*\|)?\s*(?:;|$)", s))
    # Closers (`end` keyword as standalone token, not `.end` or `end:` symbol/kwarg)
    closes = len(re.findall(r"(?<![.@:$])\bend\b(?!\s*:)", s))
    return opens - closes


def _find_rb_end(cleaned_lines: Sequence[str], start_idx: int, limit_idx: int) -> int:
    if _RB_ENDLESS_DEF_RX.match(cleaned_lines[start_idx].strip()):
        return start_idx
    # One-liner like `def foo; 1; end` or `class Err < StandardError; end`
    depth = _rb_depth_delta(cleaned_lines[start_idx])
    if depth <= 0:
        return start_idx
    for j in range(start_idx + 1, limit_idx):
        depth += _rb_depth_delta(cleaned_lines[j])
        if depth <= 0:
            return j
    return limit_idx - 1


def extract_ruby_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    # Pre-clean lines (masking =begin..=end and heredocs)
    cleaned: list[str] = []
    in_pod = False
    heredoc: str | None = None
    for line in lines:
        if in_pod:
            if line.startswith("=end"):
                in_pod = False
            cleaned.append("")
            continue
        if line.startswith("=begin"):
            in_pod = True
            cleaned.append("")
            continue
        if heredoc is not None:
            if line.strip() == heredoc:
                heredoc = None
            cleaned.append("")
            continue
        c = _strip_rb_comments_and_strings(line)
        m_hd = _RB_HEREDOC_RX.search(c)
        if m_hd:
            heredoc = m_hd.group(1)
        cleaned.append(c)

    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            s = cleaned[i].strip()
            if not s:
                i += 1
                continue
            if not prefix and _RB_REQ_RX.match(s):
                st = i
                j = i
                while j < end_lim and (not cleaned[j].strip() or _RB_REQ_RX.match(cleaned[j].strip())):
                    j += 1
                end_inc = j - 1
                while end_inc > st and not lines[end_inc].strip():
                    end_inc -= 1
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[st]), lines, b))
                floor = end_inc + 1
                i = end_inc + 1
                continue

            m_cont = _RB_CONTAINER_RX.match(s)
            if m_cont:
                cname = m_cont.group(2)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_leading_comments(lines, i, floor, ("#",))
                close_idx = _find_rb_end(cleaned, i, end_lim)
                child_start = i + 1
                inner_events_before = len(events)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(
                    _ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b)
                )
                if close_idx > i:
                    _walk(child_start, close_idx, full_name)
                if len(events) > inner_events_before + 1:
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

            m_def = _RB_DEF_RX.match(s)
            if m_def:
                mname = m_def.group(1)
                full_name = f"{prefix}.{mname}" if prefix else mname
                kind = "method" if prefix else "func"
                first = _attach_leading_comments(lines, i, floor, ("#",))
                close_idx = _find_rb_end(cleaned, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_const = _RB_CONST_RX.match(s)
            if m_const:
                cname = m_const.group(1)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_leading_comments(lines, i, floor, ("#",))
                end_i = i
                depth = (
                    s.count("{") - s.count("}")
                    + s.count("[") - s.count("]")
                    + s.count("(") - s.count(")")
                )
                if depth > 0:
                    j = i + 1
                    while j < end_lim and depth > 0:
                        cs = cleaned[j]
                        depth += (
                            cs.count("{") - cs.count("}")
                            + cs.count("[") - cs.count("]")
                            + cs.count("(") - cs.count(")")
                        )
                        end_i = j
                        j += 1
                else:
                    m_chd = _RB_HEREDOC_RX.search(s)
                    if m_chd:
                        hd_tag = m_chd.group(1)
                        j = i + 1
                        while j < end_lim:
                            end_i = j
                            if lines[j].strip() == hd_tag:
                                break
                            j += 1
                if re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", cleaned[end_i]):
                    close_idx = _find_rb_end(cleaned, end_i, end_lim)
                    if re.search(r"\b(?:Class|Module|Struct|Data)\s*\.\s*(?:new|define)\b", s):
                        hdr_idx = len(events)
                        hdr_sym = unique(full_name, first + 1)
                        events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                        if close_idx > end_i + 1:
                            _walk(end_i + 1, close_idx, full_name)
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
                    end_i = close_idx
                events.append(_ev(path, unique(full_name, first + 1), "assign", first + 1, end_i + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_i + 1
                i = end_i + 1
                continue

            if re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", s):
                first = _attach_leading_comments(lines, i, floor, ("#",))
                close_idx = _find_rb_end(cleaned, i, end_lim)
                m_nm = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_.:]*)", s)
                nm = re.sub(r"[^A-Za-z0-9_.]+", "_", m_nm.group(1)).strip("_") if m_nm else f"block_L{i + 1}"
                full_name = f"{prefix}.{nm}" if prefix else nm
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    # Fallback for top-level Ruby DSL/config scripts (e.g. `Rails.application.configure do ... end`)
    if not events:
        floor = 0
        i = 0
        while i < n:
            s = cleaned[i].strip()
            if not s:
                i += 1
                continue
            first = _attach_leading_comments(lines, i, floor, ("#",))
            if re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", s):
                close_idx = _find_rb_end(cleaned, i, n)
                m_nm = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_.:]*)", s)
                nm = re.sub(r"[^A-Za-z0-9_.]+", "_", m_nm.group(1)).strip("_") if m_nm else f"block_L{i + 1}"
                events.append(_ev(path, unique(nm, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = floor
                continue
            end_i = i
            j = i + 1
            while j < n:
                js = cleaned[j].strip()
                if not js:
                    j += 1; continue
                if re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", js):
                    break
                end_i = j; j += 1
            events.append(_ev(path, unique(f"script_L{i + 1}", first + 1), "block", first + 1, end_i + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_i + 1
            i = floor
    if not events:
        first_ne = next((k for k, ln in enumerate(lines) if ln.strip()), -1)
        if first_ne != -1:
            cur, part = 0, 1
            while cur < n:
                ce = min(n - 1, cur + 139)
                sig = next((lines[k].strip() for k in range(cur, ce + 1) if lines[k].strip()), lines[first_ne].strip())
                events.append(_ev(path, unique(f"rb_doc_p{part}" if n > 180 else "rb_doc", cur + 1), "doc", cur + 1, ce + 1, _sig_from_line(sig), lines, b))
                cur, part = ce + 1, part + 1
    return tuple(events)


# =============================================================================
# 3. Shell / Bash / Zsh (.sh, .bash, .zsh)
# =============================================================================

_SH_SOURCE_RX = re.compile(r"^\s*(?:source|\.)\s+\S+")
_SH_FUNC_RX = re.compile(
    r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_:-]*)(?:\s*\(\s*\))?|([A-Za-z_][A-Za-z0-9_:-]*)\s*\(\s*\))\s*(\{)?\s*(?:#.*)?$"
)
_SH_CONST_RX = re.compile(r"^\s*(?:export|readonly|declare\s+-[a-zA-Z]+)\s+([A-Z_][A-Z0-9_]*)=")
_SH_HEREDOC_RX = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_-]*)['\"]?")


def _mask_shell_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    heredoc: str | None = None
    for line in lines:
        if heredoc is not None:
            if line.strip() == heredoc:
                heredoc = None
            out.append("")
            continue
        buf: list[str] = []
        i = 0
        n = len(line)
        in_sq = False
        in_dq = False
        while i < n:
            ch = line[i]
            if in_sq:
                if ch == "'":
                    in_sq = False
                buf.append(" ")
                i += 1
                continue
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                elif ch == '"':
                    in_dq = False
                    buf.append(" ")
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if ch == "\\" and i + 1 < n:
                buf.append("  ")
                i += 2
                continue
            if ch == "#" and (i == 0 or line[i - 1].isspace() or line[i - 1] in ";(&|"):
                break
            if ch == "'":
                in_sq = True
                buf.append(" ")
                i += 1
                continue
            if ch == '"':
                in_dq = True
                buf.append(" ")
                i += 1
                continue
            buf.append(ch)
            i += 1
        masked = "".join(buf)
        m_hd = _SH_HEREDOC_RX.search(masked)
        if m_hd:
            heredoc = m_hd.group(1)
        out.append(masked)
    return out


def extract_shell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_shell_lines(lines)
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

        if _SH_SOURCE_RX.match(s):
            st = i
            j = i
            while j < n and (not masked[j].strip() or _SH_SOURCE_RX.match(masked[j].strip())):
                j += 1
            end_inc = j - 1
            while end_inc > st and not lines[end_inc].strip():
                end_inc -= 1
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[st]), lines, b))
            floor = end_inc + 1
            i = end_inc + 1
            continue

        m_fn = _SH_FUNC_RX.match(lines[i])
        if m_fn:
            fname = m_fn.group(1) or m_fn.group(2)
            first = _attach_leading_comments(lines, i, floor, ("#",))
            # Find matching closing brace (ignore `${var}` parameter expansions!)
            depth = 0
            found_open = False
            close_idx = i
            for j in range(i, n):
                mj = masked[j]
                k = 0
                while k < len(mj):
                    if mj[k] == "$" and k + 1 < len(mj) and mj[k + 1] == "{":
                        # Skip `${...}` balanced braces
                        sub = 1
                        k += 2
                        while k < len(mj) and sub > 0:
                            if mj[k] == "{":
                                sub += 1
                            elif mj[k] == "}":
                                sub -= 1
                            k += 1
                        continue
                    if mj[k] == "{":
                        found_open = True
                        depth += 1
                    elif mj[k] == "}" and found_open:
                        depth -= 1
                        if depth == 0:
                            close_idx = j
                            break
                    k += 1
                if found_open and depth == 0:
                    break
                close_idx = j
            events.append(_ev(path, unique(fname, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_const = _SH_CONST_RX.match(s)
        if m_const:
            cname = m_const.group(1)
            first = _attach_leading_comments(lines, i, floor, ("#",))
            events.append(_ev(path, unique(cname, first + 1), "assign", first + 1, i + 1, _sig_from_line(lines[i]), lines, b))
            floor = i + 1
            i += 1
            continue

        i += 1

    # Capture imperative top-level shell scripts with no functions/assignments, or substantial trailing script bodies
    if not events or (n - floor) >= 4:
        cur = floor
        while cur < n:
            first_c = -1
            for k in range(cur, n):
                ks = lines[k].strip()
                if ks and not ks.startswith("#"):
                    first_c = k
                    break
            if first_c == -1:
                if not events:
                    first_any = next((k for k in range(cur, n) if lines[k].strip()), -1)
                    if first_any != -1:
                        events.append(_ev(path, unique("sh_doc", first_any + 1), "doc", cur + 1, n, _sig_from_line(lines[first_any]), lines, b))
                break
            st = _attach_leading_comments(lines, first_c, cur, ("#",))
            en = min(n - 1, st + 119)
            while en > first_c and not lines[en].strip():
                en -= 1
            events.append(_ev(path, unique("sh_main", st + 1), "func", st + 1, en + 1, _sig_from_line(lines[first_c]), lines, b))
            cur = en + 1

    return tuple(events)


# =============================================================================
# 4. Fortran (.f, .for, .f77, .f90, .f95, .f03, .f08)
# =============================================================================

_FTN_USE_RX = re.compile(r"^\s*USE\b", re.I)
_FTN_MOD_RX = re.compile(
    r"^\s*(?:(MODULE|PROGRAM)\s+(?!PROCEDURE\b)|(SUBMODULE)\s*\([^)]+\)\s*)([A-Za-z_][A-Za-z0-9_]*)\b",
    re.I,
)
_FTN_PROC_RX = re.compile(
    r"^\s*(?:(?:(?:PURE|IMPURE|ELEMENTAL|RECURSIVE|MODULE|NON_RECURSIVE)\s+)*"
    r"(?:(?:INTEGER|REAL|DOUBLE\s+(?:PRECISION|COMPLEX)|COMPLEX|LOGICAL|CHARACTER|TYPE|CLASS)\s*(?:\*\d+|\([^)]*\))?\s+)?"
    r"(SUBROUTINE|FUNCTION)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
    r"|MODULE\s+(PROCEDURE)\s+([A-Za-z_][A-Za-z0-9_]*)\s*$)",
    re.I,
)
_FTN_TYPE_RX = re.compile(r"^\s*TYPE\s*(?:,\s*[^:]+)?::\s*([A-Za-z_][A-Za-z0-9_]*)\b|^\s*TYPE\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", re.I)
_FTN_IFACE_RX = re.compile(r"^\s*(?:ABSTRACT\s+)?INTERFACE\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_FTN_END_RX = re.compile(
    r"^\s*(?:\d+\s+)?END(?:\s*(MODULE|PROGRAM|SUBMODULE|SUBROUTINE|FUNCTION|PROCEDURE|TYPE|INTERFACE)\b|\s*$)",
    re.I,
)


def _strip_fortran_comment(line: str, fixed_form: bool) -> str:
    if fixed_form and line and line[0] in ("c", "C", "*", "!"):
        # Guard against free-form keywords starting in column 1 (`CONTAINS`, `CALL`, `CHARACTER`, `COMPLEX`, `CLASS`)
        if line[0] == "!" or line[0] == "*" or (len(line) == 1 or not line[1].isalpha()):
            return ""
    # Strip `!` comments outside quotes
    in_sq = False
    in_dq = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        elif ch == "!" and not in_sq and not in_dq:
            return line[:idx]
    return line


def _find_fortran_end(cleaned: Sequence[str], start_idx: int, limit_idx: int, target_kw: str) -> int:
    target_u = target_kw.upper()
    depth = 1
    for j in range(start_idx + 1, limit_idx):
        s = cleaned[j].strip()
        if not s:
            continue
        # Nested procedure or type of same kind
        if target_u in ("SUBROUTINE", "FUNCTION", "PROCEDURE"):
            m_nested = _FTN_PROC_RX.match(s)
            if m_nested and (m_nested.group(1) or m_nested.group(3) or "").upper() == target_u:
                depth += 1
                continue
        if target_u == "TYPE" and _FTN_TYPE_RX.match(s):
            depth += 1
            continue
        if target_u == "INTERFACE" and _FTN_IFACE_RX.match(s):
            depth += 1
            continue
        m_end = _FTN_END_RX.match(s)
        if m_end:
            end_kw = (m_end.group(1) or "").upper()
            if end_kw == target_u or (not end_kw and depth == 1 and target_u in ("SUBROUTINE", "FUNCTION", "PROCEDURE", "PROGRAM", "MODULE", "SUBMODULE")):
                depth -= 1
                if depth == 0:
                    return j
    return limit_idx - 1


def extract_fortran_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    raw_suf = path.rsplit(".", 1)[-1] if "." in path else "f90"
    fixed_form = raw_suf in ("f", "for", "f77", "FOR", "F77")
    cleaned = [_strip_fortran_comment(ln, fixed_form) for ln in lines]
    comment_prefixes = ("!", "C ", "c ", "*") if fixed_form else ("!",)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            s = cleaned[i].strip()
            if not s:
                i += 1
                continue

            if _FTN_USE_RX.match(s):
                st = i
                j = i
                cont = False
                while j < end_lim:
                    cj = cleaned[j].strip()
                    if not cj:
                        j += 1
                    elif cont or _FTN_USE_RX.match(cj):
                        cont = cj.endswith("&")
                        j += 1
                    else:
                        break
                end_inc = j - 1
                while end_inc > st and not lines[end_inc].strip():
                    end_inc -= 1
                ename = f"{prefix}.imports" if prefix else "imports"
                events.append(_ev(path, unique(ename, st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[st]), lines, b))
                floor = end_inc + 1
                i = end_inc + 1
                continue

            m_mod = _FTN_MOD_RX.match(s)
            if m_mod and not prefix:
                kw, mname = (m_mod.group(1) or m_mod.group(2)), m_mod.group(3)
                first = _attach_leading_comments(lines, i, floor, comment_prefixes)
                close_idx = _find_fortran_end(cleaned, i, end_lim, kw)
                hdr_idx = len(events)
                hdr_sym = unique(mname, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i:
                    _walk(i + 1, close_idx, mname)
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
                    # Cover large uncovered module declaration blocks (pure-data `MODULE`,
                    # or data tables after `interface` before `contains`) and imperative `program` bodies.
                    if kw.lower() in ("program", "module"):
                        has_nonimp = any(events[ci].kind != "imports" for ci in range(hdr_idx + 1, len(events)))
                        thresh = 10 if (kw.lower() == "program" or not has_nonimp) else 40
                        gap_kind = "block" if kw.lower() == "program" else "const"
                        # Walk all gaps between consecutive children (and after the last child up to close_idx)
                        spans_to_check: list[tuple[int, int, int]] = []
                        for ci in range(hdr_idx, len(events)):
                            gs = events[ci].end_line  # 0-based line after events[ci]
                            ge = (events[ci + 1].start_line - 1) if (ci + 1 < len(events)) else (close_idx + 1)
                            spans_to_check.append((ci + 1, gs, ge))
                        part = 1
                        offset = 0
                        for ins_idx, gs, ge in spans_to_check:
                            if ge <= gs:
                                continue
                            exec_lines = sum(1 for k in range(gs, ge) if cleaned[k].strip())
                            if exec_lines < thresh:
                                continue
                            while ge > gs and not lines[ge - 1].strip():
                                ge -= 1
                            gap_evs: list[SkeletonEvent] = []
                            cur = gs
                            while cur < ge:
                                while cur < ge and not lines[cur].strip():
                                    cur += 1
                                if cur >= ge:
                                    break
                                ce = min(ge, cur + 140)
                                while ce > cur and not lines[ce - 1].strip():
                                    ce -= 1
                                sig_ln = next(
                                    (lines[k] for k in range(cur, ce) if cleaned[k].strip()),
                                    next((lines[k] for k in range(cur, ce) if lines[k].strip()), ""),
                                )
                                sig = _sig_from_line(sig_ln) or f"{mname} body p{part}"
                                gap_evs.append(
                                    _ev(path, unique(f"{mname}.body_p{part}", cur + 1), gap_kind, cur + 1, ce, sig, lines, b)
                                )
                                cur = ce
                                part += 1
                            if gap_evs:
                                events[ins_idx + offset : ins_idx + offset] = gap_evs
                                offset += len(gap_evs)
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_proc = _FTN_PROC_RX.match(s)
            if m_proc:
                kw = m_proc.group(1) or m_proc.group(3)
                pname = m_proc.group(2) or m_proc.group(4)
                full_name = f"{prefix}.{pname}" if prefix else pname
                kind = "method" if prefix else "func"
                first = _attach_leading_comments(lines, i, floor, comment_prefixes)
                close_idx = _find_fortran_end(cleaned, i, end_lim, kw)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_type = _FTN_TYPE_RX.match(s)
            if m_type:
                tname = m_type.group(1) or m_type.group(2)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_leading_comments(lines, i, floor, comment_prefixes)
                close_idx = _find_fortran_end(cleaned, i, end_lim, "TYPE")
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_if = _FTN_IFACE_RX.match(s)
            if m_if:
                iname = m_if.group(1)
                full_name = f"{prefix}.{iname}" if prefix else iname
                first = _attach_leading_comments(lines, i, floor, comment_prefixes)
                close_idx = _find_fortran_end(cleaned, i, end_lim, "INTERFACE")
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    if not events and any(ln.strip() for ln in lines):
        cur, part = 0, 1
        while cur < n:
            while cur < n and not lines[cur].strip():
                cur += 1
            if cur >= n:
                break
            ce = min(n, cur + 140)
            while ce > cur and not lines[ce - 1].strip():
                ce -= 1
            sig_ln = next((lines[k] for k in range(cur, ce) if cleaned[k].strip()), next((lines[k] for k in range(cur, ce) if lines[k].strip()), ""))
            sig = _sig_from_line(sig_ln) or f"fortran_main p{part}"
            events.append(_ev(path, unique(f"fortran_main_p{part}", cur + 1), "block", cur + 1, ce, sig, lines, b))
            cur = ce
            part += 1
    elif events and events[0].start_line > 1:
        lead_end = events[0].start_line - 1  # 0-based exclusive end
        while lead_end > 0 and not lines[lead_end - 1].strip():
            lead_end -= 1
        exec_lead = sum(1 for k in range(0, lead_end) if cleaned[k].strip())
        if exec_lead >= 10:
            lead_evs: list[SkeletonEvent] = []
            cur, part = 0, 1
            while cur < lead_end:
                while cur < lead_end and not lines[cur].strip():
                    cur += 1
                if cur >= lead_end:
                    break
                ce = min(lead_end, cur + 140)
                while ce > cur and not lines[ce - 1].strip():
                    ce -= 1
                sig_ln = next((lines[k] for k in range(cur, ce) if cleaned[k].strip()), next((lines[k] for k in range(cur, ce) if lines[k].strip()), ""))
                sig = _sig_from_line(sig_ln) or f"fortran_main p{part}"
                lead_evs.append(_ev(path, unique(f"fortran_main_p{part}", cur + 1), "block", cur + 1, ce, sig, lines, b))
                cur = ce
                part += 1
            events = lead_evs + events
    return tuple(events)


# =============================================================================
# 5. MATLAB / GNU Octave (.m)
# =============================================================================

_MAT_CLASS_RX = re.compile(r"^\s*classdef\b(?:\s*\([^)]*\))?\s*([A-Za-z_][A-Za-z0-9_]*)\b")
_MAT_FUNC_RX = re.compile(
    r"^\s*function\b\s*(?:(?:\[[^\]]*\]|[A-Za-z_][A-Za-z0-9_]*)\s*=\s*)?([A-Za-z_][A-Za-z0-9_.]*)"
)
_MAT_BLOCK_OPEN_RX = re.compile(
    r"\b(?:if|for|parfor|while|switch|try|spmd|function|classdef|properties|methods|events|enumeration)\b"
)
_MAT_END_TOKEN_RX = re.compile(r"\b(?:end|endif|endfor|endwhile|endswitch|end_try_catch|endfunction|endclassdef)\b")


def _mask_matlab_lines(lines: Sequence[str]) -> list[str]:
    """Strip `%` / `%{...%}` comments and `'...'`/`"..."` strings; blank `(...)`/`[...]`/`{...}`
    contents so array indexing `x(1:end)` NEVER masquerades as a block-closing `end`."""
    out: list[str] = []
    in_block = False
    for line in lines:
        st = line.strip()
        if in_block:
            if st.startswith("%}"):
                in_block = False
            out.append("")
            continue
        if st.startswith("%{"):
            in_block = True
            out.append("")
            continue
        buf: list[str] = []
        i = 0
        n = len(line)
        in_dq = False
        in_sq = False
        paren_depth = 0
        while i < n:
            ch = line[i]
            if in_dq:
                if ch == '"':
                    in_dq = False
                buf.append(" ")
                i += 1
                continue
            if in_sq:
                if ch == "'":
                    if i + 1 < n and line[i + 1] == "'":
                        buf.append("  ")
                        i += 2
                        continue
                    in_sq = False
                buf.append(" ")
                i += 1
                continue
            if ch == "%":
                break
            if ch == '"':
                in_dq = True
                buf.append(" ")
                i += 1
                continue
            if ch == "'":
                # Transpose operator after identifier/closing bracket/number vs string literal
                prev_ch = line[i - 1] if i > 0 else " "
                if prev_ch.isalnum() or prev_ch in ")]}.'":
                    buf.append(" ")
                    i += 1
                    continue
                in_sq = True
                buf.append(" ")
                i += 1
                continue
            if ch in "([{":
                paren_depth += 1
                buf.append(" ")
                i += 1
                continue
            if ch in ")]}":
                paren_depth = max(0, paren_depth - 1)
                buf.append(" ")
                i += 1
                continue
            buf.append(" " if paren_depth > 0 else ch)
            i += 1
        out.append("".join(buf))
    return out


def _find_matlab_end(masked: Sequence[str], start_idx: int, limit_idx: int, is_func: bool) -> int:
    depth = 1
    first_nested_fn: int | None = None
    for j in range(start_idx + 1, limit_idx):
        s = masked[j].strip()
        if not s:
            continue
        # Classic MATLAB files often omit `end` on top-level functions; next top-level `function` closes it.
        # However, if the outer function uses explicit `end`, a `function` at depth==1 is a nested function
        # with its own `end`, followed by more outer code and the outer function's matching `end`.
        if is_func and depth == 1 and first_nested_fn is None and _MAT_FUNC_RX.match(s):
            first_nested_fn = j
        opens = len(_MAT_BLOCK_OPEN_RX.findall(s))
        closes = len(_MAT_END_TOKEN_RX.findall(s))
        depth += opens - closes
        if depth <= 0:
            return j
    if first_nested_fn is not None:
        return first_nested_fn - 1
    return limit_idx - 1


def extract_matlab_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_matlab_lines(lines)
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

        m_cls = _MAT_CLASS_RX.match(lines[i])
        if m_cls:
            cname = m_cls.group(1)
            first = _attach_leading_comments(lines, i, floor, ("%",), allow_block_end=True)
            close_idx = _find_matlab_end(masked, i, n, is_func=False)
            members: list[tuple[int, int, str, str]] = []
            m_floor = i + 1
            k = i + 1
            while k < close_idx:
                mf = _MAT_FUNC_RX.match(lines[k])
                if mf and masked[k].strip():
                    m_first = _attach_leading_comments(lines, k, m_floor, ("%",), allow_block_end=True)
                    m_end = _find_matlab_end(masked, k, close_idx, is_func=True)
                    members.append((m_first, m_end, mf.group(1), _sig_from_line(lines[k])))
                    m_floor = m_end + 1
                    k = m_end + 1
                    continue
                k += 1
            if members:
                hdr_end = max(first + 1, members[0][0])
                events.append(
                    _ev(
                        path,
                        unique(cname, first + 1),
                        "class",
                        first + 1,
                        hdr_end,
                        _sig_from_line(lines[i]),
                        lines,
                        b,
                        container_end_line=close_idx + 1,
                    )
                )
                for mf_s, mf_e, mname, msig in members:
                    events.append(_ev(path, unique(f"{cname}.{mname}", mf_s + 1), "method", mf_s + 1, mf_e + 1, msig, lines, b))
            else:
                events.append(_ev(path, unique(cname, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_fn = _MAT_FUNC_RX.match(lines[i])
        if m_fn:
            fname = m_fn.group(1)
            first = _attach_leading_comments(lines, i, floor, ("%",), allow_block_end=True)
            close_idx = _find_matlab_end(masked, i, n, is_func=True)
            while close_idx > first and not lines[close_idx].strip():
                close_idx -= 1
            events.append(_ev(path, unique(fname, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 6. Perl (.pl, .pm, .t)
# =============================================================================

_PL_USE_RX = re.compile(r"^\s*(?:use|require)\s+[A-Za-z0-9_:]+")
_PL_PKG_RX = re.compile(r"^\s*package\s+([A-Za-z_][A-Za-z0-9_:]*)\b")
_PL_SUB_RX = re.compile(r"^\s*(?:my\s+|our\s+)?sub\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_PL_CONST_RX = re.compile(r"^\s*use\s+constant\s+([A-Za-z_][A-Za-z0-9_]*)\b|^\s*our\s+[\$@%]([A-Z_][A-Z0-9_]+)\s*=")
_PL_HAS_RX = re.compile(r"^\s*has\s+(?:([A-Za-z_][A-Za-z0-9_]*)|['\"]([^'\"]+)['\"]|\[[^\]]+\])\s*=>")
_PL_POD_START_RX = re.compile(r"^=(?:pod|head[1-4]|over|item|back|begin|for|encoding)\b")


def _mask_perl_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    in_pod = False
    for line in lines:
        if in_pod:
            if line.startswith("=cut"):
                in_pod = False
            out.append("")
            continue
        if re.match(r"^=(?:pod|head[1-4]|over|item|back|begin|for|encoding)\b", line):
            in_pod = True
            out.append("")
            continue
        if line.strip() in ("__END__", "__DATA__"):
            out.append("")
            out.extend([""] * (len(lines) - len(out)))
            break
        buf: list[str] = []
        i = 0
        n = len(line)
        in_sq = False
        in_dq = False
        while i < n:
            ch = line[i]
            if in_sq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                elif ch == "'":
                    in_sq = False
                    buf.append(" ")
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                elif ch == '"':
                    in_dq = False
                    buf.append(" ")
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if ch == "#" and (i == 0 or line[i - 1] != "$"):
                break
            if ch == "'":
                in_sq = True
                buf.append(" ")
                i += 1
                continue
            if ch == '"':
                in_dq = True
                buf.append(" ")
                i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def extract_perl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_perl_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    cur_pkg = ""
    i = 0

    while i < n:
        # Capture Perl POD documentation blocks (`=encoding`/`=head1`/`=pod` .. `=cut` or EOF)
        if _PL_POD_START_RX.match(lines[i]):
            pod_start = i
            j = i + 1
            while j < n and not lines[j].startswith("=cut"):
                j += 1
            pod_end = j if j < n else n - 1
            events.append(_ev(path, unique("__pod__", pod_start + 1), "doc", pod_start + 1, pod_end + 1, _sig_from_line(lines[pod_start]), lines, b))
            floor = pod_end + 1
            i = pod_end + 1
            continue

        s = masked[i].strip()
        if not s:
            i += 1
            continue

        m_pkg = _PL_PKG_RX.match(s)
        if m_pkg:
            cur_pkg = m_pkg.group(1)
            if cur_pkg == "main":
                cur_pkg = ""
            first = _attach_leading_comments(lines, i, floor, ("#",))
            events.append(_ev(path, unique(f"package:{m_pkg.group(1)}", first + 1), "class", first + 1, i + 1, _sig_from_line(lines[i]), lines, b))
            floor = i + 1
            i += 1
            continue

        if _PL_USE_RX.match(s) and not s.startswith("use constant"):
            st = i
            j = i
            while j < n:
                mj = masked[j].strip()
                if not mj or (_PL_USE_RX.match(mj) and not mj.startswith("use constant")):
                    j += 1
                else:
                    break
            end_inc = j - 1
            while end_inc > st and not lines[end_inc].strip():
                end_inc -= 1
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_inc + 1, _sig_from_line(lines[st]), lines, b))
            floor = end_inc + 1
            i = end_inc + 1
            continue

        m_sub = _PL_SUB_RX.match(s)
        if m_sub:
            sname = m_sub.group(1)
            full_name = f"{cur_pkg}.{sname}" if cur_pkg else sname
            kind = "method" if cur_pkg else "func"
            first = _attach_leading_comments(lines, i, floor, ("#",))
            _, close_idx = _find_brace_block(masked, i, n)
            events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_has = _PL_HAS_RX.match(lines[i]) if s else None
        if m_has:
            hname = m_has.group(1) or m_has.group(2) or f"attr_{i + 1}"
            full_name = f"{cur_pkg}.{hname}" if cur_pkg else hname
            first = _attach_leading_comments(lines, i, floor, ("#",))
            close_idx = i
            if "{" in s and s.count("{") > s.count("}"):
                _, close_idx = _find_brace_block(masked, i, n)
            else:
                j = i
                while j < n and ";" not in masked[j]:
                    j += 1
                close_idx = min(j, n - 1)
            events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_const = _PL_CONST_RX.match(s)
        if m_const:
            cname = m_const.group(1) or m_const.group(2)
            full_name = f"{cur_pkg}.{cname}" if cur_pkg else cname
            first = _attach_leading_comments(lines, i, floor, ("#",))
            _, close_idx = _find_brace_block(masked, i, n)
            events.append(_ev(path, unique(full_name, first + 1), "assign", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        i += 1

    if not events:
        cur = 0
        while cur < n:
            first_c = -1
            for k in range(cur, n):
                ks = lines[k].strip()
                if ks and not ks.startswith("#"):
                    first_c = k
                    break
            if first_c == -1:
                first_any = next((k for k in range(cur, n) if lines[k].strip()), -1)
                if first_any != -1:
                    events.append(_ev(path, unique("pl_doc", first_any + 1), "doc", cur + 1, n, _sig_from_line(lines[first_any]), lines, b))
                break
            st = _attach_leading_comments(lines, first_c, cur, ("#",))
            en = min(n - 1, st + 119)
            while en > first_c and not lines[en].strip():
                en -= 1
            events.append(_ev(path, unique("pl_main", st + 1), "const", st + 1, en + 1, _sig_from_line(lines[first_c]), lines, b))
            cur = en + 1

    return tuple(events)
