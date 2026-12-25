"""Built-in non-Python skeleton extractors (stdlib only):
Markdown, TypeScript/JavaScript, Rust, SQL, C/C++/CUDA, Go, and Zig.

Extracted from ``prism.skeleton`` so the Crystal Core skeleton engine stays
compact while preserving 100% identical span contracts and explicit re-exports
from ``prism.skeleton``.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Iterator, Sequence

from prism.skeleton_types import (
    SkeletonEvent,
    _SIG_MAX,
    _clip,
    _make_event,
    infer_se_band,
    split_source_lines,
)

__all__ = [
    "extract_markdown_skeleton",
    "extract_ts_skeleton",
    "extract_rust_skeleton",
    "extract_sql_skeleton",
    "extract_cpp_skeleton",
    "extract_go_skeleton",
    "extract_zig_skeleton",
]

_HEADING_RX = re.compile(r"^#{1,3}\s+\S")
_FENCE_RX = re.compile(r"^\s{0,3}(```|~~~)")


def _fence_free(lines: Sequence[str]) -> Iterator[tuple[int, str]]:
    """(index, line) for lines outside fenced code blocks; fence lines themselves are skipped."""
    fence: str | None = None
    for i, ln in enumerate(lines):
        m = _FENCE_RX.match(ln)
        if m:
            fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
            continue
        if fence is None:
            yield i, ln


def extract_markdown_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """One entry per Markdown section (`#` to `###`, ignoring fenced code), plus any text before the first."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    sections = [(i + 1, ln.strip()) for i, ln in _fence_free(lines) if _HEADING_RX.match(ln)]
    first_heading = sections[0][0] if sections else len(lines) + 1
    if first_heading > 1 and any(ln.strip() for ln in lines[: first_heading - 1]):
        sections.insert(0, (1, ""))

    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    for idx, (start, hdr) in enumerate(sections):
        end = sections[idx + 1][0] - 1 if idx + 1 < len(sections) else len(lines)
        body = lines[start:end] if hdr else lines[start - 1 : end]
        prose = [ln.strip() for _, ln in _fence_free(body) if ln.strip() and not ln.strip().startswith(("#", "|"))]
        contour = _clip(prose[0]) if prose else ""
        slug = re.sub(r"[^a-z0-9]+", "-", hdr.lstrip("#").lower()).strip("-") if hdr else "preamble"
        slug = slug or f"s{idx + 1}"
        eid, n = f"{path}#{slug}", 2
        while eid in seen:
            eid, n = f"{path}#{slug}-{n}", n + 1
        seen.add(eid)
        sig = (f"{hdr} — {contour}" if contour else hdr) if hdr else (contour or "(text before the first heading)")
        events.append(_make_event(path, eid, "heading", start, end, sig, lines, band))
    return tuple(events)


def _find_brace_block_end(lines: Sequence[str], start_idx: int) -> int:
    """Find 1-based inclusive end line for a brace-delimited block starting at 0-based `start_idx`."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        code = lines[idx].split("//", 1)[0]
        for ch in code:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
        if not seen_open and code.rstrip().endswith(";"):
            return idx + 1
    return len(lines)


_TS_DECL_RX = re.compile(
    r"^(?:export\s+(?:default\s+|=\s*)?|(?:module\.)?exports\s*=\s*)?"
    r"(?:declare\s+)?"
    r"(?:(async)\s+)?"
    r"(?:abstract\s+)?"
    r"(function|class|namespace|interface|type|const\s+enum|enum|const|let|var)(?:\s*\*\s*|\s+)"
    r"([A-Za-z_$][A-Za-z0-9_$]*)"
)
_TS_IMPORT_RX = re.compile(r"^(?:import(?:\s+type\b|\s*[{*]|\s+[A-Za-z_$]|\s*[\"'])|goog\.(?:provide|require|module)\s*\()")
_TS_IMPORT_FROM_RX = re.compile(r"""(?:from\s*|import\s*|goog\.(?:provide|require|module)\s*\(\s*)["']([^"']+)["']""")
_TS_ANON_DEFAULT_RX = re.compile(r"^export\s+default\s*(?:[\{\[\(]|new\b|[A-Za-z_$])")
_TS_AMBIENT_RX = re.compile(r"^declare\s+(?:(global)|module\s+[\"']([^\"']+)[\"']|module\s+([A-Za-z_$][A-Za-z0-9_$.]*))\s*\{")
_TS_SUITE_RX = re.compile(
    r"^(describe|suite|context|test|it|beforeEach|afterEach|beforeAll|afterAll|"
    r"Given|When|Then|And|But|Before|After|BeforeAll|AfterAll|BeforeStep|AfterStep|defineStep)"
    r"(?:\.(?:only|skip|each|concurrent|todo|runIf|skipIf))*\s*\("
)
_TS_NS_ASSIGN_RX = re.compile(
    r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*(?:(async)\s+)?(?:(class|function)\b|(?:<[^>]*>\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*(?::[^=]+)?=>)"
)
_TS_NS_ASSIGN_HEAD_RX = re.compile(
    r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+)\s*=\s*(?:async\s*)?(?:\(|<|$)"
)
_TS_IIFE_OR_CALL_RX = re.compile(
    r"^(?:(?:(?:void|await)\s+|[!;~+-]\s*)?\(\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>)|angular\.module\s*\(|\$\s*\()"
)
_TS_CALL_BLOCK_RX = re.compile(
    r"^([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*)\s*(?:\(|$)"
)
_TS_REGEX_PRECEDERS = frozenset({
    "", "(", "[", "{", ",", ";", ":", "=", "!", "?", "&", "|", "^", "~",
    "+", "-", "*", "%", ">", "=>", "return", "case", "throw", "in", "of",
    "typeof", "void", "delete", "await", "yield", "else", "do",
})
_TS_RETURN_TYPE_BRACE_PRECEDERS = frozenset({":", "|", "&", "<", ",", "(", "[", "=>", "extends", "?"})
_TS_CONTINUATION_TAIL = frozenset({"=", "=>", "+", "-", "*", "/", "?", ":", "|", "&", ",", ".", "(", "{", "[", "<"})
_TS_CONTINUATION_LEAD = (".", "?", ":", "|", "&", "=>", ")", "}", "]", ">")


def _ts_clean_comment_line(text: str) -> str:
    """First meaningful prose line inside a TS/JS comment block."""
    for raw in split_source_lines(text):
        s = raw.strip()
        for pfx in ("/**", "/*", "*/", "//", "*"):
            if s.startswith(pfx):
                s = s[len(pfx) :].strip()
        if s.endswith("*/"):
            s = s[:-2].strip()
        if s and not set(s) <= {"-", "=", "*", "/", "_"}:
            return s
    return ""


def _ts_scan_tokens(lines: Sequence[str], start_idx: int) -> Iterator[tuple[int, str]]:
    """Linear-time, string/comment/template-literal-safe token stream for TS/TSX/JS/JSX.

    Yields ``(line_idx, tok)`` for structural delimiters, operators, and words.
    Template literals (including nested ``${...}`` interpolations), ``//`` and ``/* */``
    comments, quoted strings (ignoring English apostrophes in JSX prose), and single-line
    regex literals are skipped so inner braces never corrupt declaration spans.
    """
    in_block_comment = False
    in_template = False
    tpl_brace_stack: list[int] = []
    tpl_inner_depth = 0
    prev_tok = ""

    for li in range(start_idx, len(lines)):
        ln = lines[li]
        n = len(ln)
        pos = 0
        while pos < n:
            if in_block_comment:
                end_c = ln.find("*/", pos)
                if end_c == -1:
                    break
                in_block_comment = False
                pos = end_c + 2
                continue

            if in_template:
                ch = ln[pos]
                if ch == "\\" and pos + 1 < n:
                    pos += 2
                    continue
                if ch == "`":
                    in_template = False
                    if not tpl_brace_stack:
                        yield li, "`"
                    prev_tok = "`"
                    pos += 1
                    continue
                if ch == "$" and pos + 1 < n and ln[pos + 1] == "{":
                    tpl_brace_stack.append(tpl_inner_depth)
                    tpl_inner_depth += 1
                    in_template = False
                    prev_tok = "${"
                    pos += 2
                    continue
                pos += 1
                continue

            ch = ln[pos]
            if ch in " \t\r":
                pos += 1
                continue

            # Line comment //
            if ch == "/" and pos + 1 < n and ln[pos + 1] == "/":
                break

            # Block comment /* ... */
            if ch == "/" and pos + 1 < n and ln[pos + 1] == "*":
                end_c = ln.find("*/", pos + 2)
                if end_c == -1:
                    in_block_comment = True
                    break
                pos = end_c + 2
                continue

            # Template literal `...`
            if ch == "`":
                in_template = True
                if not tpl_brace_stack:
                    yield li, "`"
                pos += 1
                continue

            # Double-quoted string "..."
            if ch == '"':
                pos += 1
                while pos < n:
                    if ln[pos] == "\\" and pos + 1 < n:
                        pos += 2
                        continue
                    if ln[pos] == '"':
                        pos += 1
                        break
                    pos += 1
                if not tpl_brace_stack:
                    yield li, "STR"
                prev_tok = '"'
                continue

            # Single-quoted string '...' (skip English apostrophes in JSX prose like today's)
            if ch == "'" and not (pos > 0 and ln[pos - 1].isalnum()):
                pos += 1
                while pos < n:
                    if ln[pos] == "\\" and pos + 1 < n:
                        pos += 2
                        continue
                    if ln[pos] == "'":
                        pos += 1
                        break
                    pos += 1
                if not tpl_brace_stack:
                    yield li, "STR"
                prev_tok = "'"
                continue

            # Single-line regex literal /.../flags (never triggered after `<` so `</tag>` stays intact)
            if ch == "/" and prev_tok in _TS_REGEX_PRECEDERS:
                scan = pos + 1
                in_cc = False
                found_end = -1
                while scan < n:
                    rc = ln[scan]
                    if rc == "\\" and scan + 1 < n:
                        scan += 2
                        continue
                    if rc == "[" and not in_cc:
                        in_cc = True
                    elif rc == "]" and in_cc:
                        in_cc = False
                    elif rc == "/" and not in_cc:
                        found_end = scan
                        break
                    scan += 1
                if found_end != -1:
                    pos = found_end + 1
                    while pos < n and ln[pos].isalpha():
                        pos += 1
                    if not tpl_brace_stack:
                        yield li, "REGEX"
                    prev_tok = "/"
                    continue

            # Track braces inside active template ${...} interpolations privately
            if tpl_brace_stack:
                if ch == "{":
                    tpl_inner_depth += 1
                    prev_tok = "{"
                    pos += 1
                    continue
                if ch == "}":
                    tpl_inner_depth -= 1
                    if tpl_inner_depth == tpl_brace_stack[-1]:
                        tpl_brace_stack.pop()
                        in_template = True
                    prev_tok = "}"
                    pos += 1
                    continue

            # Arrow token `=>` (kept whole so `>` never closes generic `<`)
            if ch == "=" and pos + 1 < n and ln[pos + 1] == ">":
                yield li, "=>"
                prev_tok = "=>"
                pos += 2
                continue

            # Identifiers / keywords
            if ch.isalpha() or ch in ("_", "$"):
                end_id = pos + 1
                while end_id < n and (ln[end_id].isalnum() or ln[end_id] in ("_", "$")):
                    end_id += 1
                word = ln[pos:end_id]
                yield li, word
                prev_tok = word
                pos = end_id
                continue

            # Numeric literals (0, 1.5, 0xff, 1_000n) — yield so ASI sees a value after `|`/`=`/`+`
            if ch.isdigit():
                end_num = pos + 1
                while end_num < n and (ln[end_num].isalnum() or ln[end_num] in ("_", ".")):
                    end_num += 1
                if not tpl_brace_stack:
                    yield li, "NUM"
                prev_tok = "NUM"
                pos = end_num
                continue

            # Single-char structural punctuation
            if ch in "{}()[];:=<>,|&?.+-*%!^~":
                yield li, ch
                prev_tok = ch
            pos += 1


def _ts_decorator_end(lines: Sequence[str], start_idx: int) -> int:
    """Return 1-based inclusive end line of a top-level TS decorator (`@Dec` or `@Dec(...)`)."""
    depth = 0
    seen_open = False
    for li, tok in _ts_scan_tokens(lines, start_idx):
        if not seen_open and li > start_idx:
            return start_idx + 1
        if tok == "(":
            seen_open = True
            depth += 1
        elif tok == ")" and seen_open:
            depth -= 1
            if depth <= 0:
                return li + 1
    return start_idx + 1


def _ts_find_decl_end(lines: Sequence[str], start_idx: int, kw: str) -> int:
    """Find 1-based inclusive end line for a top-level TS/TSX/JS/JSX declaration."""
    tok_iter = _ts_scan_tokens(lines, start_idx)

    def _match_balanced(open_ch: str, close_ch: str, initial_line: int) -> int:
        depth = 1
        last_li = initial_line
        for li, tok in tok_iter:
            last_li = li
            if tok == open_ch:
                depth += 1
            elif tok == close_ch:
                depth -= 1
                if depth <= 0:
                    return li + 1
        return len(lines)

    if kw == "function":
        # 1. Advance to parameter list `(`, skipping optional generic `<...>` (and braces inside it)
        angle_depth = 0
        found_paren = False
        for li, tok in tok_iter:
            if tok == "<":
                angle_depth += 1
            elif tok == ">" and angle_depth > 0:
                angle_depth -= 1
            elif tok == "(" and angle_depth == 0:
                found_paren = True
                _match_balanced("(", ")", li)
                break
            elif tok == ";" and angle_depth == 0:
                return li + 1
        if not found_paren:
            return start_idx + 1

        # 2. Scan optional return type `: ...` until body `{` or ambient `;`
        in_return_type = False
        prev_sig = ")"
        paren_d = bracket_d = angle_d = 0
        for li, tok in tok_iter:
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
            elif tok == "<":
                angle_d += 1
            elif tok == ">" and angle_d > 0:
                angle_d -= 1
            elif paren_d == 0 and bracket_d == 0 and angle_d == 0:
                if tok == ";" and prev_sig != "":
                    return li + 1
                if tok == ":" and not in_return_type:
                    in_return_type = True
                elif tok == "{":
                    if in_return_type and prev_sig in _TS_RETURN_TYPE_BRACE_PRECEDERS:
                        # Inline object type inside return annotation (`: { a: number } {`)
                        _match_balanced("{", "}", li)
                        prev_sig = "}"
                        continue
                    return _match_balanced("{", "}", li)
            prev_sig = tok
        return len(lines)

    if kw in ("class", "namespace", "interface", "enum"):
        paren_d = bracket_d = angle_d = 0
        for li, tok in tok_iter:
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
            elif tok == "<":
                angle_d += 1
            elif tok == ">" and angle_d > 0:
                angle_d -= 1
            elif paren_d == 0 and bracket_d == 0 and angle_d == 0:
                if tok == ";":
                    return li + 1
                if tok == "{":
                    return _match_balanced("{", "}", li)
        return len(lines)

    # `type`, `const`, `let`: scan past top-level `=` (skipping typed annotations before `=`)
    # then track balanced delimiters to `;` or clean ASI line boundary.
    seen_eq = kw == "call"
    paren_d = brace_d = bracket_d = angle_d = 0
    in_tpl = False
    saw_value_tok = False
    awaiting_class_body = False
    last_li = start_idx
    last_tok = ""
    closed_top_block = False

    def _next_nonblank_starts_continuation(line_idx: int) -> bool:
        for k in range(line_idx + 1, len(lines)):
            s = lines[k].strip()
            if not s:
                continue
            return s.startswith(_TS_CONTINUATION_LEAD)
        return False

    for li, tok in tok_iter:
        # Check ASI boundary when advancing to a new line after a complete statement
        if (
            li > last_li
            and (
                (seen_eq and saw_value_tok)
                or (kw == "let" and not seen_eq and tok != "=")
            )
            and paren_d == 0
            and brace_d == 0
            and bracket_d == 0
            and angle_d == 0
            and not in_tpl
            and not awaiting_class_body
            and last_tok not in _TS_CONTINUATION_TAIL
            and (closed_top_block or not lines[li].startswith((" ", "\t")))
            and tok not in _TS_CONTINUATION_LEAD
        ):
            return last_li + 1

        closed_top_block = False
        if tok == "`":
            if seen_eq:
                saw_value_tok = True
            in_tpl = not in_tpl
            if not in_tpl and paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                closed_top_block = True
            last_li = li
            last_tok = tok
            continue
        if not seen_eq:
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
            elif tok == "{":
                brace_d += 1
            elif tok == "}" and brace_d > 0:
                brace_d -= 1
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
            elif tok == "<":
                angle_d += 1
            elif tok == ">" and angle_d > 0:
                angle_d -= 1
            elif paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                if tok == "=":
                    seen_eq = True
                elif tok == ";":
                    return li + 1
        else:
            if not saw_value_tok and tok == "class" and paren_d == 0 and brace_d == 0 and bracket_d == 0:
                awaiting_class_body = True
            elif awaiting_class_body and tok == "{" and paren_d == 0 and brace_d == 0 and bracket_d == 0:
                awaiting_class_body = False
            saw_value_tok = True
            if tok == "(":
                paren_d += 1
            elif tok == ")" and paren_d > 0:
                paren_d -= 1
                if paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                    closed_top_block = True
            elif tok == "{":
                brace_d += 1
            elif tok == "}" and brace_d > 0:
                brace_d -= 1
                if paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                    closed_top_block = True
            elif tok == "[":
                bracket_d += 1
            elif tok == "]" and bracket_d > 0:
                bracket_d -= 1
                if paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                    closed_top_block = True
            elif kw == "type" and tok == "<":
                angle_d += 1
            elif kw == "type" and tok == ">" and angle_d > 0:
                angle_d -= 1
            elif tok == ";" and paren_d == 0 and brace_d == 0 and bracket_d == 0 and angle_d == 0:
                return li + 1

        last_li = li
        last_tok = tok

    return last_li + 1


def _ts_import_end(lines: Sequence[str], start_idx: int) -> int:
    """Find 1-based inclusive end line for a top-level TS/JS import statement."""
    brace_d = 0
    for li in range(start_idx, len(lines)):
        ln = lines[li]
        code = ln.split("//", 1)[0]
        for ch in code:
            if ch == "{":
                brace_d += 1
            elif ch == "}":
                brace_d = max(0, brace_d - 1)
        stripped = code.rstrip()
        if brace_d == 0 and (stripped.endswith(";") or _TS_IMPORT_FROM_RX.search(stripped)):
            return li + 1
    return start_idx + 1


def _ts_extract_obj_methods(
    lines: Sequence[str],
    start_idx: int,
    end_line: int,
) -> list[tuple[int, int, str, str, str]]:
    """Unpack top-level TS/JS method-object literals (`export const api = { fn: (...) => ... }`).

    Returns ``[(start_1b, end_1b, prop_name, kind, sig_line), ...]`` ONLY when the
    declaration opens an object literal containing >= 3 depth-1 function/method
    properties; otherwise returns ``[]`` so pure data lookup tables stay untouched.
    """
    tok_iter = _ts_scan_tokens(lines, start_idx)
    seen_eq = False
    open_brace_li: int | None = None
    pre_depth = 0
    angle_depth = 0
    prev_tok = ""
    for li, tok in tok_iter:
        if li >= end_line:
            return []
        if not seen_eq:
            if tok in ("(", "[", "{"):
                pre_depth += 1
            elif tok in (")", "]", "}") and pre_depth > 0:
                pre_depth -= 1
            elif tok == "=" and pre_depth == 0:
                seen_eq = True
                prev_tok = "="
            elif tok == ";" and pre_depth == 0:
                return []
            continue
        if li > start_idx + 6:
            return []
        if tok == "<":
            angle_depth += 1
            prev_tok = tok
            continue
        if tok == ">" and angle_depth > 0:
            angle_depth -= 1
            prev_tok = tok
            continue
        if angle_depth > 0:
            prev_tok = tok
            continue
        if tok == "{":
            if prev_tok in ("=", "(", ","):
                open_brace_li = li
                break
            return []
        if tok in ("[", ";"):
            return []
        prev_tok = tok
    if open_brace_li is None:
        return []

    brace = 1
    paren = 0
    brack = 0
    cur_start: int | None = None
    cur_end: int = open_brace_li
    cur_toks: list[str] = []
    raw_props: list[tuple[int, int, list[str]]] = []

    def _flush() -> None:
        nonlocal cur_start, cur_end, cur_toks
        if cur_start is not None and cur_toks:
            raw_props.append((cur_start, cur_end, cur_toks))
        cur_start = None
        cur_toks = []

    for li, tok in tok_iter:
        if li >= end_line:
            break
        if brace == 1 and paren == 0 and brack == 0:
            if tok == "}":
                _flush()
                brace = 0
                break
            if tok == ",":
                cur_end = li
                _flush()
                continue
        if cur_start is None and tok not in ("}", ","):
            cur_start = li
        if cur_start is not None:
            cur_end = li
            if len(cur_toks) < 64:
                cur_toks.append(tok)
        if tok == "{":
            brace += 1
        elif tok == "}":
            brace -= 1
            if brace <= 0:
                _flush()
                break
        elif tok == "(":
            paren += 1
        elif tok == ")":
            paren = max(0, paren - 1)
        elif tok == "[":
            brack += 1
        elif tok == "]":
            brack = max(0, brack - 1)

    _skip_kw = frozenset({"if", "for", "while", "switch", "catch", "return", "throw", "new", "typeof", "void"})

    def _is_id(t: str) -> bool:
        return bool(t) and (t[0].isalpha() or t[0] in ("_", "$")) and t not in ("STR", "NUM", "REGEX")

    parsed: list[tuple[int, int, str, str, str]] = []
    method_cnt = 0
    for s_li, e_li, toks in raw_props:
        if not toks or s_li <= open_brace_li:
            continue
        prop_name = ""
        kind = "const"
        if len(toks) >= 3 and _is_id(toks[0]) and toks[1] == ":":
            prop_name = toks[0]
            rhs = toks[2:]
            is_async = bool(rhs and rhs[0] == "async")
            r = rhs[1:] if is_async else rhs
            if r and (
                r[0] == "function"
                or (r[0] in ("(", "<") and "=>" in r)
                or (len(r) >= 2 and _is_id(r[0]) and r[1] == "=>")
            ):
                kind = "async_func" if is_async else "func"
                method_cnt += 1
        else:
            idx0 = 0
            is_async = False
            if toks[0] == "async" and len(toks) >= 3:
                is_async = True
                idx0 = 1
            elif toks[0] in ("get", "set") and len(toks) >= 3 and _is_id(toks[1]):
                idx0 = 1
            if idx0 < len(toks) and _is_id(toks[idx0]) and toks[idx0] not in _skip_kw:
                rest = toks[idx0 + 1 :]
                if rest and rest[0] in ("(", "<") and "{" in rest:
                    prop_name = toks[idx0]
                    kind = "async_func" if is_async else "func"
                    method_cnt += 1
        if not prop_name:
            continue
        s1, e1 = s_li + 1, min(end_line, e_li + 1)
        if parsed and s1 <= parsed[-1][1]:
            # Same-line sibling property: extend previous span to preserve strict disjointness
            prev = parsed[-1]
            parsed[-1] = (prev[0], max(prev[1], e1), prev[2], prev[3], prev[4])
            continue
        parsed.append((s1, e1, prop_name, kind, lines[s_li].strip()))

    if method_cnt < 3 or not parsed:
        return []
    return parsed


def extract_ts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level imports, module doc, functions, components, classes, interfaces & types from TS/TSX/JS/JSX."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    floor = 0
    seen_code_decl = False
    pending_dec_start: int | None = None
    i = 0

    def _add(
        name: str,
        kind: str,
        start: int,
        end: int,
        sig: str,
        ev_band: str | None = None,
        *,
        container_end_line: int = 0,
    ) -> None:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(
            _make_event(
                path,
                eid,
                kind,
                start,
                end,
                sig,
                lines,
                ev_band,
                container_end_line=container_end_line,
            )
        )

    def _attached_comment_start(decl_idx: int, min_line: int) -> tuple[int, str]:
        """Include immediately preceding standalone `//` or `/* ... */` comment lines."""
        cur = decl_idx  # 0-based
        doc_lines: list[str] = []
        while cur > min_line:
            prev = lines[cur - 1].strip()
            if not prev:
                break
            if prev.startswith("//"):
                doc_lines.append(lines[cur - 1])
                cur -= 1
                continue
            if prev.endswith("*/"):
                k = cur - 1
                while k >= min_line and "/*" not in lines[k]:
                    k -= 1
                if k >= min_line and lines[k].lstrip().startswith("/*"):
                    doc_lines.extend(reversed(lines[k:cur]))
                    cur = k
                    continue
            break
        doc = _ts_clean_comment_line("\n".join(reversed(doc_lines))) if doc_lines else ""
        return cur + 1, doc

    while i < len(lines):
        raw_ln = lines[i]
        stripped = raw_ln.strip()
        if not stripped:
            i += 1
            continue

        # Contiguous top-level `import ...` or barrel `export { ... } from '...'` / `export * from '...'` block
        is_reexport = bool(not raw_ln[0].isspace() and re.match(r"^export\s+(?:type\s+)?(?:\*|\{)", raw_ln))
        if (not raw_ln[0].isspace() and _TS_IMPORT_RX.match(raw_ln)) or is_reexport:
            pending_dec_start = None
            imp_start = i + 1
            imp_end = imp_start
            mods: list[str] = []
            k = i
            while k < len(lines):
                if not lines[k].strip() or lines[k].lstrip().startswith("//"):
                    # Bridge blank/comment lines only if another import/re-export immediately follows
                    nxt = k + 1
                    while nxt < len(lines) and (not lines[nxt].strip() or lines[nxt].lstrip().startswith("//")):
                        nxt += 1
                    if nxt < len(lines) and not lines[nxt][0].isspace() and (
                        _TS_IMPORT_RX.match(lines[nxt])
                        or re.match(r"^export\s+(?:type\s+)?(?:\*|\{)", lines[nxt])
                    ):
                        k = nxt
                        continue
                    break
                if not lines[k][0].isspace() and (
                    _TS_IMPORT_RX.match(lines[k])
                    or re.match(r"^export\s+(?:type\s+)?(?:\*|\{)", lines[k])
                ):
                    one_end = _ts_import_end(lines, k)
                    chunk = "\n".join(lines[k:one_end])
                    for mm in _TS_IMPORT_FROM_RX.finditer(chunk):
                        mods.append(mm.group(1))
                    imp_end = one_end
                    k = one_end
                    continue
                break
            label = "exports" if is_reexport and not _TS_IMPORT_RX.match(raw_ln) else "imports"
            sig = _clip(f"{label}: " + ", ".join(dict.fromkeys(mods))) if mods else _clip(raw_ln)
            _add(label, "imports", imp_start, imp_end, sig, band)
            floor = max(floor, imp_end)
            i = max(i + 1, imp_end)
            continue

        # Top-of-file standalone module JSDoc `/** ... */` before first code declaration
        if not seen_code_decl and not raw_ln[0].isspace() and stripped.startswith("/*"):
            # Do not skip lines with inline leading `/* ... */` followed by code (e.g. `/*% export %*/ class Foo`)
            _c_close = stripped.find("*/", 2)
            if _c_close != -1 and stripped[_c_close + 2 :].strip():
                pass
            else:
                pending_dec_start = None
                end_k = i
                while end_k < len(lines) and "*/" not in lines[end_k]:
                    end_k += 1
                end_line = min(end_k + 1, len(lines))
                # Standalone module doc when followed by a blank line or EOF (otherwise attached to decl below)
                has_gap = end_line >= len(lines) or not lines[end_line].strip()
                if has_gap and f"{path}::__doc__" not in seen:
                    doc_text = "\n".join(lines[i:end_line])
                    summary = _ts_clean_comment_line(doc_text) or stripped
                    _add("__doc__", "doc", i + 1, end_line, _clip(summary), band)
                    floor = max(floor, end_line)
                    i = max(i + 1, end_line)
                    continue
                i = max(i + 1, end_line)
                continue

        if raw_ln[0].isspace():
            if not (stripped.startswith("export ") and _TS_DECL_RX.match(stripped)):
                i += 1
                continue
            decl_ln = stripped
        else:
            # Strip leading inline block comments (`/*% export %*/ class Foo`, `/*#__PURE__*/ const ...`)
            decl_ln = re.sub(r"^(?:/\*.*?\*/\s*)+", "", raw_ln) if raw_ln.startswith("/*") else raw_ln
            # Top-level TS/Angular/NestJS/AssemblyScript decorator (`@Component({...})`, `@lazy export const ...`)
            if re.match(r"^@[A-Za-z_$][\w$.]*", decl_ln):
                m_inline = re.match(r"^(?:@[A-Za-z_$][\w$.]*(?:\([^)]*\))?\s+)+(.+)$", decl_ln)
                if m_inline and (_TS_DECL_RX.match(m_inline.group(1)) or _TS_AMBIENT_RX.match(m_inline.group(1))):
                    decl_ln = m_inline.group(1)
                else:
                    if pending_dec_start is None:
                        pending_dec_start = i
                    i = max(i + 1, _ts_decorator_end(lines, i))
                    continue

        m = _TS_DECL_RX.match(decl_ln)
        if not m:
            pending_dec_start = None
            if _TS_ANON_DEFAULT_RX.match(decl_ln):
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "call")
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add("default", "block", start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            mamb = _TS_AMBIENT_RX.match(decl_ln)
            if mamb:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "namespace")
                amb_raw = mamb.group(1) or mamb.group(2) or mamb.group(3) or "ambient"
                amb_name = re.sub(r"[^A-Za-z0-9_]+", "_", amb_raw).strip("_") or "ambient"
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add(f"declare_{amb_name}", "class", start, end, _clip(sig), band or "TYPES")
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            ms = _TS_SUITE_RX.match(raw_ln)
            if ms:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "call")
                m_lbl = re.search(r"""["'`]([^"'`]{1,40})["'`]""", raw_ln)
                lbl = re.sub(r"[^A-Za-z0-9_]+", "_", m_lbl.group(1)).strip("_") if m_lbl else f"L{i + 1}"
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add(f"{ms.group(1)}_{lbl}", "block", start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            mns = _TS_NS_ASSIGN_RX.match(raw_ln)
            ns_sig_ln = stripped
            if not mns and _TS_NS_ASSIGN_HEAD_RX.match(raw_ln.split("//", 1)[0].rstrip()):
                # Multi-line namespace property function/arrow/class: `assert.arrayLength =\n  (a, b) => { ... };`
                parts = [raw_ln.split("//", 1)[0].strip()]
                for k in range(i + 1, min(len(lines), i + 6)):
                    nxt_c = lines[k].split("//", 1)[0].strip()
                    if not nxt_c or (not lines[k].startswith((" ", "\t")) and not nxt_c.startswith((")", ">", "=>"))):
                        break
                    parts.append(nxt_c)
                    joined = " ".join(parts)
                    mns = _TS_NS_ASSIGN_RX.match(joined)
                    if mns:
                        ns_sig_ln = joined
                        break
                    if ";" in nxt_c or "{" in nxt_c:
                        break
            if mns:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                n_kw = mns.group(3) or "const"
                end = _ts_find_decl_end(lines, i, n_kw)
                n_kind = "class" if mns.group(3) == "class" else ("async_func" if mns.group(2) else "func")
                sig = f"{ns_sig_ln}  // {doc}" if doc else ns_sig_ln
                _add(mns.group(1), n_kind, start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            miife = _TS_IIFE_OR_CALL_RX.match(raw_ln)
            if miife:
                seen_code_decl = True
                start, doc = _attached_comment_start(i, floor)
                end = _ts_find_decl_end(lines, i, "call")
                m_lbl = re.search(r"""["']([A-Za-z0-9_.-]{1,36})["']""", raw_ln)
                lbl = re.sub(r"[^A-Za-z0-9_]+", "_", m_lbl.group(1)).strip("_") if m_lbl else f"iife_L{i + 1}"
                sig = f"{stripped}  // {doc}" if doc else stripped
                _add(lbl, "block", start, end, _clip(sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
            mcall = _TS_CALL_BLOCK_RX.match(raw_ln)
            if mcall and mcall.group(1) not in ("if", "for", "while", "switch", "return", "throw", "catch", "else", "try", "do", "case", "new", "typeof", "void", "delete", "await", "yield"):
                is_fluent = ("(" in raw_ln) or (
                    i + 1 < len(lines) and lines[i + 1].lstrip().startswith(".")
                )
                if is_fluent:
                    end = _ts_find_decl_end(lines, i, "call")
                    if end - i >= 5:
                        seen_code_decl = True
                        start, doc = _attached_comment_start(i, floor)
                        call_hdr = " ".join(lines[k].strip() for k in range(i, min(end, i + 3)))
                        m_lbl = re.search(r"""["'`]([^"'`]{1,32})["'`]""", call_hdr)
                        sfx = re.sub(r"[^A-Za-z0-9_]+", "_", m_lbl.group(1)).strip("_") if m_lbl else f"L{i + 1}"
                        lbl = f"{mcall.group(1)}_{sfx}"[:56]
                        sig = f"{call_hdr}  // {doc}" if doc else call_hdr
                        _add(lbl, "block", start, end, _clip(sig), band)
                        floor = max(floor, end)
                        i = max(i + 1, end)
                        continue
            i += 1
            continue

        is_async, kw, name = m.group(1), m.group(2), m.group(3)
        if kw.endswith("enum"):
            kw = "enum"
        if kw in ("const", "let", "var"):
            is_interesting = (
                decl_ln.startswith("export ")
                or "=>" in decl_ln
                or "function" in decl_ln
                or bool(re.search(r"=\s*(?:abstract\s+)?class\b", decl_ln))
                or raw_ln.rstrip().endswith(("{", "[", "(", "`", "<", ":"))
                or (
                    raw_ln.rstrip().endswith("=")
                    and i + 1 < len(lines)
                    and lines[i + 1].lstrip().startswith(("`", "{", "[", "(", "function", "async", "class"))
                )
                or (
                    "=" in decl_ln
                    and i + 1 < len(lines)
                    and lines[i + 1].lstrip().startswith(".")
                )
                or (raw_ln.count("`") % 2 == 1)
                or name.isupper()
                or (name[0].isupper() and "=" in raw_ln)
            )
            if not is_interesting:
                pending_dec_start = None
                i += 1
                continue

        seen_code_decl = True
        if pending_dec_start is not None and pending_dec_start < floor:
            pending_dec_start = None
        anchor_idx = pending_dec_start if pending_dec_start is not None else i
        pending_dec_start = None
        start, doc = _attached_comment_start(anchor_idx, floor)
        end = _ts_find_decl_end(lines, i, kw)
        if kw in ("class", "namespace"):
            kind = "class"
        elif kw in ("interface", "type", "enum"):
            kind = "const"
        elif kw in ("const", "let", "var"):
            hdr_txt = " ".join(lines[k].split("//", 1)[0] for k in range(i, min(end, i + 30)))
            is_class_val = bool(re.search(r"=\s*(?:abstract\s+)?class\b", hdr_txt))
            is_fn_val = bool(
                re.search(r"=\s*(?:async\s+)?(?:function\b|\(|<[^>]*>\s*\(|[A-Za-z_$][A-Za-z0-9_$]*\s*=>)", hdr_txt)
                and ("=>" in hdr_txt or re.search(r"\bfunction\b", hdr_txt))
            )
            if is_class_val:
                kind = "class"
            elif is_fn_val:
                kind = "async_func" if re.search(r"=\s*async\b", hdr_txt) else "func"
            else:
                kind = "const"
        else:
            kind = "async_func" if is_async else "func"
        ev_band = band or ("TYPES" if kw in ("interface", "type", "enum") else None)
        sig_head = raw_ln.strip()
        if doc and len(sig_head) < 72:
            sig_head = f"{sig_head}  // {doc}"
        if kind == "const" and kw in ("const", "let", "var") and (end - start + 1) >= 80:
            obj_props = _ts_extract_obj_methods(lines, i, end)
            if obj_props and obj_props[0][0] > start:
                _add(name, "class", start, obj_props[0][0] - 1, _clip(sig_head), ev_band, container_end_line=end)
                for p_start, p_end, p_name, p_kind, p_sig in obj_props:
                    _add(f"{name}.{p_name}", p_kind, p_start, p_end, _clip(p_sig), band)
                floor = max(floor, end)
                i = max(i + 1, end)
                continue
        _add(name, kind, start, end, _clip(sig_head), ev_band)
        floor = max(floor, end)
        i = max(i + 1, end)
    if not events:
        first_nonblank = next((ln.strip() for ln in lines if ln.strip()), "")
        if first_nonblank:
            _add("__script__", "block", 1, len(lines), _clip(first_nonblank), band)
    return tuple(events)


_RUST_VIS = r"(?:pub(?:\s*\([^)]*\))?\s+)?"
_RUST_DECL_RX = re.compile(
    r"^" + _RUST_VIS
    + r"(?:(async|unsafe|auto)\s+)*"
    + r"(fn|struct|enum|trait|impl|const|static|mod|type)\s+"
    + r"([A-Za-z_][A-Za-z0-9_]*)"
)
_RUST_MACRO_RX = re.compile(r"^" + _RUST_VIS + r"(?:macro_rules!\s+|macro\s+)([A-Za-z_][A-Za-z0-9_]*)")
_RUST_MACRO_CALL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_:]*)\s*!\s*([\{\[\(])")
_RUST_EXTERN_RX = re.compile(r"^(?:unsafe\s+)?extern(?:\s+\"([^\"]*)\")?\s*\{")
_RUST_FN_RX = re.compile(
    r"^\s*" + _RUST_VIS + r"((?:(?:default|const|async|unsafe|extern(?:\s+\"[^\"]*\")?)\s+)*)fn\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_RUST_CONST_RX = re.compile(r"^" + _RUST_VIS + r"(const|static)\s+(?:mut\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*:")
_RUST_IMPL_RX = re.compile(r"^(?:unsafe\s+)?impl\b")
_RUST_RAW_STR_RX = re.compile(r'b?r(#*)"')
_RUST_CHAR_RX = re.compile(r"b?'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F_]+\}|.)|[^\\'])'")


def _rust_item_end(lines: Sequence[str], start_idx: int, *, need_semi: bool = False) -> int:
    """1-based inclusive end line of the Rust item starting at 0-based `start_idx`.

    The item ends at its `;` outside every bracket, or (unless `need_semi`, for `const` / `static`
    tables) at the `}` that closes its block. Strings, raw strings, char literals and comments are
    skipped, so a `{` or `;` inside them never moves the end.
    """
    depth = 0
    block_comment = 0
    in_str = False
    raw_hashes = -1
    for idx in range(start_idx, len(lines)):
        ln = lines[idx]
        n = len(ln)
        c = 0
        while c < n:
            ch = ln[c]
            if block_comment:
                if ln.startswith("*/", c):
                    block_comment -= 1
                    c += 2
                elif ln.startswith("/*", c):
                    block_comment += 1
                    c += 2
                else:
                    c += 1
                continue
            if raw_hashes >= 0:
                if ch == '"' and ln.startswith("#" * raw_hashes, c + 1):
                    c += 1 + raw_hashes
                    raw_hashes = -1
                else:
                    c += 1
                continue
            if in_str:
                if ch == "\\":
                    c += 2
                    continue
                if ch == '"':
                    in_str = False
                c += 1
                continue
            if ln.startswith("//", c):
                break
            if ln.startswith("/*", c):
                block_comment = 1
                c += 2
                continue
            prev_ident = c > 0 and (ln[c - 1].isalnum() or ln[c - 1] == "_")
            if ch in "rb" and not prev_ident:
                m_raw = _RUST_RAW_STR_RX.match(ln, c)
                if m_raw:
                    raw_hashes = len(m_raw.group(1))
                    c = m_raw.end()
                    continue
            if ch == '"':
                in_str = True
                c += 1
                continue
            if ch == "'" or (ch == "b" and not prev_ident and ln.startswith("'", c + 1)):
                m_chr = _RUST_CHAR_RX.match(ln, c)
                c = m_chr.end() if m_chr else c + 1  # else a lifetime `'a`
                continue
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if ch == "}" and depth <= 0 and not need_semi:
                    return idx + 1
            elif ch == ";" and depth <= 0:
                return idx + 1
            c += 1
    return len(lines)


def _rust_impl_header(lines: Sequence[str], start_idx: int) -> tuple[int, str, str]:
    """`(0-based line of the opening brace, one-line header, clean name)` of an `impl` block.

    The header may run over many lines (`impl<\\n  T: Trait,\\n> SomeTrait for Foo<T>\\nwhere ...\\n{`).
    """
    open_idx = start_idx
    parts: list[str] = []
    for idx in range(start_idx, min(len(lines), start_idx + 64)):
        code = lines[idx].split("//", 1)[0]
        open_idx = idx
        if "{" in code or code.rstrip().endswith(";"):
            parts.append(code.split("{", 1)[0])
            break
        parts.append(code)
    header = " ".join(" ".join(parts).split())
    rest = header.split("impl", 1)[1] if "impl" in header else header
    # Drop every balanced `<...>` group (the impl's own generics and the type arguments); `->` is not a bracket
    out: list[str] = []
    angle = 0
    for pos, ch in enumerate(rest):
        if ch == "<":
            angle += 1
        elif ch == ">" and angle > 0 and (pos == 0 or rest[pos - 1] != "-"):
            angle -= 1
        elif angle == 0:
            out.append(ch)
    name_src = re.split(r"\bwhere\b", "".join(out), maxsplit=1)[0]
    clean = re.sub(r"[^A-Za-z0-9_:]+", "_", name_src).strip("_")
    return open_idx, header, clean


def extract_rust_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract top-level Rust functions, structs, enums, traits, impls (with their methods) & constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def unique(eid: str, start: int) -> str:
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def attr_start_of(idx: int, lo: int) -> int:
        while idx > lo:
            prev = lines[idx - 1].strip()
            if prev.startswith(("#[", "///")):
                idx -= 1
                continue
            if prev.endswith("]"):
                # Multi-line Rust attribute `#[cfg(\n ... \n)]` / `#[derive(\n ... \n)]`
                k = idx - 1
                depth = 0
                found = -1
                while k >= lo:
                    for ch in reversed(lines[k]):
                        if ch == "]":
                            depth += 1
                        elif ch == "[":
                            depth -= 1
                    if depth <= 0:
                        if lines[k].lstrip().startswith("#["):
                            found = k
                        break
                    k -= 1
                if found >= lo:
                    idx = found
                    continue
            break
        return idx

    def sig_of(head: str, first: int, decl: int) -> str:
        sig = head.strip().rstrip("{").strip()
        docs = [lines[k].strip()[3:].strip() for k in range(first, decl) if lines[k].lstrip().startswith("///")]
        return _clip(f"{sig}  // {docs[0]}" if docs else sig)

    def scan(lo: int, hi: int, prefix: str, indent: int) -> None:
        floor = lo
        i = lo
        while i < hi:
            full_ln = lines[i]
            if not full_ln.strip() or len(full_ln) - len(full_ln.lstrip()) != indent:
                i += 1
                continue
            raw_ln = full_ln[indent:]
            if indent == 0 and not prefix and not events and (raw_ln.startswith("//!") or raw_ln.startswith("/*!")):
                if raw_ln.startswith("//!"):
                    j = i
                    summary = ""
                    while j < hi and lines[j].startswith("//!"):
                        if not summary:
                            cand = lines[j][3:].strip()
                            if cand:
                                summary = cand
                        j += 1
                    end_doc = j
                else:
                    j = i
                    while j < hi and "*/" not in lines[j]:
                        j += 1
                    end_doc = min(j + 1, hi)
                    summary = next((lines[k].strip().lstrip("/*! ").rstrip("*/").strip() for k in range(i, end_doc) if lines[k].strip().lstrip("/*! ").rstrip("*/").strip()), raw_ln.strip())
                eid = unique(f"{path}::__doc__", i + 1)
                events.append(_make_event(path, eid, "doc", i + 1, end_doc, _clip(summary or raw_ln.strip()), lines, band))
                floor = end_doc
                i = max(i + 1, end_doc)
                continue
            attr_start = attr_start_of(i, floor)
            start = attr_start + 1

            # Rust `use` / `pub use` / `pub(crate) use` import blocks (coalesced into one `imports` event)
            if re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", raw_ln):
                end = _rust_item_end(lines, i, need_semi=True)
                j = end
                while j < hi and (j - start) < 160:
                    if not lines[j].strip():
                        j += 1
                        continue
                    if len(lines[j]) - len(lines[j].lstrip()) == indent:
                        nxt = lines[j][indent:]
                        if nxt.startswith("#[") or re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", nxt):
                            if nxt.startswith("#["):
                                k = j
                                while k < hi and lines[k].lstrip().startswith("#["):
                                    b_d = 0
                                    while k < hi:
                                        for ch in lines[k]:
                                            if ch == "[":
                                                b_d += 1
                                            elif ch == "]" and b_d > 0:
                                                b_d -= 1
                                        k += 1
                                        if b_d == 0:
                                            break
                                if k < hi and len(lines[k]) - len(lines[k].lstrip()) == indent and re.match(r"^(?:pub(?:\([^)]*\))?\s+)?use\s+", lines[k][indent:]):
                                    end = _rust_item_end(lines, k, need_semi=True)
                                    j = end
                                    continue
                                break
                            end = _rust_item_end(lines, j, need_semi=True)
                            j = end
                            continue
                    break
                eid = unique(f"{path}::{prefix}imports", start)
                events.append(_make_event(path, eid, "imports", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # `pub const NAME: Type = ...;` / `pub static NAME: Type = &[ ...many lines... ];`
            m_const = _RUST_CONST_RX.match(raw_ln)
            if m_const:
                end = _rust_item_end(lines, i, need_semi=True)
                eid = unique(f"{path}::{prefix}{m_const.group(2)}", start)
                head = raw_ln.strip() + (" ..." if end > i + 1 else "")
                events.append(_make_event(path, eid, "const", start, end, sig_of(head, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # Free function, with any of `const` / `async` / `unsafe` / `extern "C"` before `fn`
            m_fn = _RUST_FN_RX.match(raw_ln)
            if m_fn:
                end = _rust_item_end(lines, i)
                eid = unique(f"{path}::{prefix}{m_fn.group(2)}", start)
                kind = "async_func" if "async" in m_fn.group(1).split() else "func"
                events.append(_make_event(path, eid, kind, start, end, sig_of(raw_ln, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # `macro_rules! name { ... }` / `pub macro name(...) { ... }`
            m_mac = _RUST_MACRO_RX.match(raw_ln)
            if m_mac:
                end = _rust_item_end(lines, i)
                eid = unique(f"{path}::{prefix}{m_mac.group(1)}", start)
                events.append(_make_event(path, eid, "func", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                floor = end
                i = max(i + 1, end)
                continue

            # `extern "C" { ... }` / `extern "SQL" { ... }` FFI / macro-annotated declaration blocks
            m_ext = _RUST_EXTERN_RX.match(raw_ln)
            if m_ext:
                end = _rust_item_end(lines, i)
                abi = re.sub(r"[^A-Za-z0-9_]+", "_", m_ext.group(1) or "C").strip("_") or "C"
                ext_eid = unique(f"{path}::{prefix}extern_{abi}", start)
                methods: list[tuple[int, int, int, re.Match[str]]] = []
                m_floor = i + 1
                k = i + 1
                while k < end - 1:
                    m_meth = _RUST_FN_RX.match(lines[k])
                    if not m_meth:
                        k += 1
                        continue
                    m_end = min(_rust_item_end(lines, k), end - 1)
                    m_first = attr_start_of(k, m_floor)
                    methods.append((m_first, k, m_end, m_meth))
                    m_floor = max(m_floor, m_end)
                    k = max(k + 1, m_end)
                if not methods:
                    events.append(_make_event(path, ext_eid, "class", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                else:
                    head_end = methods[0][0]
                    while head_end > i + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.append(
                        _make_event(path, ext_eid, "class", start, head_end, sig_of(raw_ln, attr_start, i), lines, band, container_end_line=end)
                    )
                    for m_first, m_decl, m_end, m_meth in methods:
                        m_eid = unique(f"{ext_eid}.{m_meth.group(2)}", m_first + 1)
                        events.append(
                            _make_event(path, m_eid, "method", m_first + 1, m_end, sig_of(lines[m_decl], m_first, m_decl), lines, band)
                        )
                floor = end
                i = max(i + 1, end)
                continue

            # `impl` block: single- or multi-line generic header, then its methods
            if _RUST_IMPL_RX.match(raw_ln):
                open_idx, header, clean_name = _rust_impl_header(lines, i)
                end = _rust_item_end(lines, i)
                impl_eid = unique(f"{path}::{prefix}{clean_name or f'impl@L{i + 1}'}", start)
                methods: list[tuple[int, int, int, str, str]] = []
                m_floor = open_idx + 1
                impl_item_indent = next(
                    (
                        len(lines[j]) - len(lines[j].lstrip())
                        for j in range(open_idx + 1, end - 1)
                        if lines[j].strip() and not lines[j].lstrip().startswith(("//", "/*", "*", "#["))
                    ),
                    indent + 4,
                )
                k = open_idx + 1
                while k < end - 1:
                    m_meth = _RUST_FN_RX.match(lines[k])
                    if m_meth:
                        m_end = min(_rust_item_end(lines, k), end - 1)
                        m_first = attr_start_of(k, m_floor)
                        methods.append((m_first, k, m_end, m_meth.group(2), "method"))
                        m_floor = max(m_floor, m_end)
                        k = max(k + 1, m_end)
                        continue
                    k_lstrip = lines[k].lstrip()
                    k_ind = len(lines[k]) - len(k_lstrip)
                    if k_ind == impl_item_indent:
                        m_mac = _RUST_MACRO_CALL_RX.match(k_lstrip)
                        if m_mac:
                            need_semi = m_mac.group(2) != "{"
                            m_end = min(_rust_item_end(lines, k, need_semi=need_semi), end - 1)
                            m_first = attr_start_of(k, m_floor)
                            methods.append((m_first, k, m_end, f"{m_mac.group(1)}!", "block"))
                            m_floor = max(m_floor, m_end)
                            k = max(k + 1, m_end)
                            continue
                        m_const = _RUST_CONST_RX.match(k_lstrip)
                        if m_const:
                            m_first = attr_start_of(k, m_floor)
                            m_end = min(_rust_item_end(lines, k, need_semi=True), end - 1)
                            c_name = m_const.group(2)
                            # Coalesce consecutive associated constants into bounded chunks (<=160L)
                            c_scan = m_end
                            while c_scan < end - 1:
                                p = c_scan
                                while p < end - 1:
                                    ps = lines[p].strip()
                                    if not ps or ps.startswith(("//", "/*", "*", "#[")):
                                        p += 1
                                        continue
                                    break
                                if p >= end - 1:
                                    break
                                p_ls = lines[p].lstrip()
                                if (len(lines[p]) - len(p_ls)) == impl_item_indent and _RUST_CONST_RX.match(p_ls):
                                    n_end = min(_rust_item_end(lines, p, need_semi=True), end - 1)
                                    if n_end - m_first <= 160:
                                        m_end = n_end
                                        c_scan = n_end
                                        continue
                                break
                            c_kind = "const" if (m_end - m_first <= 40) else "block"
                            methods.append((m_first, k, m_end, c_name, c_kind))
                            m_floor = max(m_floor, m_end)
                            k = max(k + 1, m_end)
                            continue
                    k += 1
                if not methods:
                    events.append(_make_event(path, impl_eid, "class", start, end, sig_of(header, attr_start, i), lines, band))
                else:
                    head_end = methods[0][0]
                    while head_end > open_idx + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.append(
                        _make_event(path, impl_eid, "class", start, head_end, sig_of(header, attr_start, i), lines, band, container_end_line=end)
                    )
                    for m_first, m_decl, m_end, m_name, m_kind in methods:
                        m_eid = unique(f"{impl_eid}.{m_name}", m_first + 1)
                        events.append(
                            _make_event(path, m_eid, m_kind, m_first + 1, m_end, sig_of(lines[m_decl], m_first, m_decl), lines, band)
                        )
                floor = end
                i = max(i + 1, end)
                continue

            m = _RUST_DECL_RX.match(raw_ln)
            if not m:
                m_call = _RUST_MACRO_CALL_RX.match(raw_ln)
                if m_call:
                    need_semi = m_call.group(2) != "{"
                    end = _rust_item_end(lines, i, need_semi=need_semi)
                    eid = unique(f"{path}::{prefix}{m_call.group(1)}!", start)
                    events.append(_make_event(path, eid, "block", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                    floor = end
                    i = max(i + 1, end)
                    continue
                i += 1
                continue
            kw, raw_name = m.group(2), m.group(3).strip()
            clean_name = re.sub(r"\s+", "_", raw_name.split("<", 1)[0].strip()) or f"{kw}@L{i + 1}"
            end = _rust_item_end(lines, i)
            floor = end
            eid = unique(f"{path}::{prefix}{clean_name}", start)
            if kw == "trait":
                open_idx = i
                for oi in range(i, min(end, i + 64)):
                    open_idx = oi
                    if "{" in lines[oi].split("//", 1)[0]:
                        break
                t_methods: list[tuple[int, int, int, re.Match[str]]] = []
                m_floor = open_idx + 1
                k = open_idx + 1
                while k < end - 1:
                    m_meth = _RUST_FN_RX.match(lines[k])
                    if not m_meth:
                        k += 1
                        continue
                    m_end = min(_rust_item_end(lines, k), end - 1)
                    m_first = attr_start_of(k, m_floor)
                    t_methods.append((m_first, k, m_end, m_meth))
                    m_floor = max(m_floor, m_end)
                    k = max(k + 1, m_end)
                if not t_methods:
                    events.append(_make_event(path, eid, "class", start, end, sig_of(raw_ln, attr_start, i), lines, band or "TYPES"))
                else:
                    head_end = t_methods[0][0]
                    while head_end > open_idx + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.append(
                        _make_event(path, eid, "class", start, head_end, sig_of(raw_ln, attr_start, i), lines, band or "TYPES", container_end_line=end)
                    )
                    for m_first, m_decl, m_end, m_meth in t_methods:
                        m_eid = unique(f"{eid}.{m_meth.group(2)}", m_first + 1)
                        events.append(
                            _make_event(path, m_eid, "method", m_first + 1, m_end, sig_of(lines[m_decl], m_first, m_decl), lines, band)
                        )
                i = max(i + 1, end)
                continue
            if kw == "mod" and not raw_ln.split("//", 1)[0].rstrip().endswith(";"):
                # Inline module (`#[cfg(test)] mod tests { ... }`): a container whose items are `tests.name`
                child_indent = next(
                    (len(lines[k]) - len(lines[k].lstrip()) for k in range(i + 1, end - 1) if lines[k].strip()), 0
                )
                pos = len(events)
                if child_indent > indent:
                    scan(i + 1, end - 1, eid[len(path) + 2:] + ".", child_indent)
                if len(events) > pos:
                    head_end = events[pos].start_line - 1
                    while head_end > i + 1 and not lines[head_end - 1].strip():
                        head_end -= 1
                    events.insert(
                        pos,
                        _make_event(path, eid, "class", start, head_end, sig_of(raw_ln, attr_start, i), lines, band, container_end_line=end),
                    )
                else:
                    events.append(_make_event(path, eid, "class", start, end, sig_of(raw_ln, attr_start, i), lines, band))
                i = max(i + 1, end)
                continue
            kind = "class" if kw in ("struct", "enum", "trait") else "const"
            ev_band = band or ("TYPES" if kw in ("struct", "enum", "trait") else None)
            events.append(_make_event(path, eid, kind, start, end, sig_of(raw_ln, attr_start, i), lines, ev_band))
            i = max(i + 1, end)
    scan(0, len(lines), "", 0)
    # Rust `include!("file.rs")` fragment: indented top-level methods/items without an enclosing `impl { ... }`
    cov_lines = sum(ev.end_line - ev.start_line + 1 for ev in events)
    if len(lines) >= 20 and cov_lines < len(lines) * 0.35:
        covered: set[int] = set()
        for ev in events:
            covered.update(range(ev.start_line - 1, ev.end_line))
        g_start = 0
        while g_start < len(lines):
            if g_start in covered:
                g_start += 1
                continue
            g_end = g_start
            while g_end < len(lines) and g_end not in covered:
                g_end += 1
            if g_end - g_start >= 10:
                indents = [
                    len(lines[k]) - len(lines[k].lstrip())
                    for k in range(g_start, g_end)
                    if lines[k].strip() and (len(lines[k]) - len(lines[k].lstrip())) > 0 and _RUST_FN_RX.match(lines[k])
                ]
                if indents:
                    scan(g_start, g_end, "", min(indents))
            g_start = g_end
        events.sort(key=lambda ev: ev.start_line)
    if not events:
        first_code = next(
            (idx for idx, ln in enumerate(lines) if ln.strip() and not ln.lstrip().startswith(("//", "/*", "*"))),
            None,
        )
        if first_code is not None:
            end_line = len(lines)
            while end_line > first_code + 1 and not lines[end_line - 1].strip():
                end_line -= 1
            events.append(
                _make_event(path, f"{path}::__include_expr__", "block", 1, end_line, _clip(lines[first_code].strip()), lines, band)
            )
        else:
            first_any = next((idx for idx, ln in enumerate(lines) if ln.strip()), None)
            if first_any is not None:
                end_line = len(lines)
                while end_line > first_any + 1 and not lines[end_line - 1].strip():
                    end_line -= 1
                events.append(
                    _make_event(path, f"{path}::__module_doc__", "doc", 1, end_line, _clip(lines[first_any].strip()), lines, band)
                )
    return tuple(events)


_SQL_DECL_RX = re.compile(
    r"^\s*(CREATE\s+(?:OR\s+REPLACE\s+)?(?:UNIQUE\s+)?(?:TEMP(?:ORARY)?\s+)?"
    r"(?:TABLE|VIEW|MATERIALIZED\s+VIEW|INDEX|FUNCTION|PROCEDURE|AGGREGATE|TRIGGER|TYPE|DOMAIN|"
    r"OPERATOR\s+(?:CLASS|FAMILY)|OPERATOR|CAST|ACCESS\s+METHOD|EXTENSION|SCHEMA|POLICY|RULE|SEQUENCE)"
    r"|ALTER\s+(?:TABLE|VIEW|FUNCTION|AGGREGATE|TYPE|SCHEMA|INDEX|OPERATOR(?:\s+(?:CLASS|FAMILY))?)"
    r"|COMMENT\s+ON\s+(?:FUNCTION|TYPE|OPERATOR(?:\s+(?:CLASS|FAMILY))?|TABLE|VIEW|INDEX|EXTENSION|COLUMN|SCHEMA|AGGREGATE|CAST|ACCESS\s+METHOD))\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.\"`@]+(?:\s*\([^)]*\))?|\([^)]+\)|[~!@#%^&|`?+\-*/<>=]+)",
    re.IGNORECASE,
)
_SQL_DOLLAR_TAG_RX = re.compile(r"\$[A-Za-z_0-9]*\$")


def extract_sql_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract SQL DDL statements (CREATE TABLE/VIEW/INDEX/FUNCTION/AGGREGATE/TYPE, ALTER ...) with exact line spans."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    floor = 0
    i = 0
    while i < len(lines):
        m = _SQL_DECL_RX.match(lines[i])
        if not m:
            i += 1
            continue
        stmt_kind, obj_name = m.group(1).upper(), m.group(2).strip('"`')
        # Attach contiguous leading `--` comment lines directly above the DDL statement
        first = i
        while first > floor and lines[first - 1].lstrip().startswith("--"):
            first -= 1
        start = first + 1
        end = i + 1
        dollar_tag: str | None = None
        in_single_quote = False
        in_block_comment = False
        for k in range(i, len(lines)):
            end = k + 1
            ln = lines[k]
            pos = 0
            n_ln = len(ln)
            done_stmt = False
            while pos < n_ln:
                if dollar_tag is not None:
                    q = ln.find(dollar_tag, pos)
                    if q < 0:
                        break
                    pos = q + len(dollar_tag)
                    dollar_tag = None
                    continue
                if in_block_comment:
                    q = ln.find("*/", pos)
                    if q < 0:
                        break
                    pos = q + 2
                    in_block_comment = False
                    continue
                if in_single_quote:
                    ch = ln[pos]
                    if ch == "'":
                        if pos + 1 < n_ln and ln[pos + 1] == "'":
                            pos += 2
                            continue
                        in_single_quote = False
                    pos += 1
                    continue
                ch = ln[pos]
                if ch == "'":
                    in_single_quote = True
                    pos += 1
                    continue
                if ch == "-" and pos + 1 < n_ln and ln[pos + 1] == "-":
                    break  # SQL line comment outside quotes/dollar-quotes
                if ch == "/" and pos + 1 < n_ln and ln[pos + 1] == "*":
                    in_block_comment = True
                    pos += 2
                    continue
                if ch == "$":
                    md = _SQL_DOLLAR_TAG_RX.match(ln, pos)
                    if md is not None:
                        dollar_tag = md.group(0)
                        pos = md.end()
                        continue
                if ch == ";":
                    done_stmt = True
                    break
                pos += 1
            if done_stmt:
                break
        eid = f"{path}::{obj_name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        sig = _clip(f"{stmt_kind} {obj_name}")
        events.append(_make_event(path, eid, "const", start, end, sig, lines, band or "TYPES"))
        floor = end
        i = max(i + 1, end)
    return tuple(events)


_CPP_NUM_RX = re.compile(
    r"0[xXbB][0-9A-Fa-f']+[A-Za-z0-9_]*"
    r"|(?:\d[\d']*(?:\.[\d']*)?|\.\d[\d']*)(?:[eE][+-]?[\d']+)?[A-Za-z0-9_]*"
)
_CPP_IDENT_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CPP_MULTI_PUNCT = (
    "...", "::", "->*", "->", "<=>", "<=", ">=", "==", "!=",
    "&&", "||", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "++", "--",
)
# ALL-CAPS function-like macro names (`G_DEFINE_TYPE_WITH_CODE`, `GDCLASS`, `UCLASS`, `CL_API_SUFFIX__VERSION_1_0`)
_CPP_CAPS_MACRO_RX = re.compile(r"[A-Z_][A-Z0-9_]{2,}\Z")
_CPP_SUFFIXES = frozenset({".h", ".hpp", ".cpp", ".cc", ".c", ".cxx", ".hxx", ".hh", ".inl", ".c++", ".cu", ".cuh"})
_CPP_ATTR_KW = frozenset({"alignas", "__attribute__", "__declspec", "__launch_bounds__", "decltype", "noexcept", "sizeof", "alignof"})
_CPP_QUAL_KW = frozenset({"const", "volatile", "noexcept", "override", "final", "mutable", "throw"})
# `__`-prefixed identifiers that are types / keywords / expressions, never a Linux/GCC/Sparse attribute macro
_CPP_DUNDER_NON_ATTR = frozenset({
    "__attribute__", "__declspec", "__asm__", "__asm", "__typeof__", "__typeof", "__extension__",
    "__int8", "__int16", "__int32", "__int64", "__int128", "__inline", "__inline__", "__restrict",
    "__restrict__", "__const", "__const__", "__volatile__", "__signed__", "__alignof__",
    "__builtin_va_list", "__func__", "__FUNCTION__",
})
# A struct/union at least this many lines long keeps its function-pointer fields as member events
# (a C vtable such as Csound's `struct CSOUND_`), instead of one event for hundreds of lines.
# systemd / GNU / Microsoft SAL single-underscore attribute macros: `_printf_(7, 8)`, `_pure_`, `_Success_(...)`, `_IRQL_requires_max_(...)`
_CPP_UNDER_ATTR_RX = re.compile(r"_[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*_\Z")
_CPP_FNPTR_SPLIT_MIN_LINES = 60
_CPP_NON_FUNC_NAMES = frozenset({
    "if", "else", "for", "while", "switch", "catch", "return", "sizeof",
    "alignof", "alignas", "decltype", "noexcept", "static_assert", "_Static_assert",
    "requires", "__attribute__", "__declspec", "delete", "new",
})
_CPP_PREPROC_DIR_RX = re.compile(r"^#\s*([A-Za-z_][A-Za-z0-9_]*)")
_CPP_INCLUDE_HDR_RX = re.compile(r'^#\s*include\s*[<"]([^>"]+)[>"]')
_CPP_DEFINE_RX = re.compile(r"^#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)(.*)")
_CPP_IFNDEF_RX = re.compile(r"^#\s*ifndef\s+([A-Za-z_][A-Za-z0-9_]*)\b")


@dataclass(frozen=True)
class _CppTok:
    kind: str  # COMMENT | PREPROC | STRING | IDENT | NUMBER | PUNCT
    text: str
    start_line: int
    end_line: int


def _cpp_tokenize(source: str) -> tuple[list[_CppTok], list[_CppTok]]:
    """Linear-time, ReDoS-safe C/C++ lexer splitting `(code_tokens, comment_tokens)`.

    Handles `//` and `/* */` comments, `#...` directives with `\\` line continuations,
    normal/prefixed string & char literals with escapes, C++11 raw strings `R"d(...)d"`,
    and C++14 numeric digit separators (`1'000`) while keeping `<` and `>` separate so
    nested template brackets (`Foo<Bar<int>>`) balance cleanly.
    """
    code_toks: list[_CppTok] = []
    comments: list[_CppTok] = []
    n = len(source)
    pos = 0
    line = 1
    at_line_start = True

    while pos < n:
        ch = source[pos]

        # Whitespace
        if ch in " \t\r\v\f\n":
            if ch == "\n":
                line += 1
                at_line_start = True
            pos += 1
            continue

        # Line comment //
        if ch == "/" and pos + 1 < n and source[pos + 1] == "/":
            start_pos = pos
            start_line = line
            pos += 2
            while pos < n:
                if source[pos] == "\n":
                    # Escaped newline continuation inside // comment
                    if pos > start_pos and (source[pos - 1] == "\\" or (pos >= 2 and source[pos - 1] == "\r" and source[pos - 2] == "\\")):
                        line += 1
                        pos += 1
                        continue
                    break
                pos += 1
            comments.append(_CppTok("COMMENT", source[start_pos:pos], start_line, line))
            continue

        # Block comment /* ... */
        if ch == "/" and pos + 1 < n and source[pos + 1] == "*":
            start_pos = pos
            start_line = line
            end_pos = source.find("*/", pos + 2)
            end_pos = n if end_pos == -1 else end_pos + 2
            seg = source[start_pos:end_pos]
            line += seg.count("\n")
            comments.append(_CppTok("COMMENT", seg, start_line, line))
            pos = end_pos
            continue

        # Preprocessor directive at start of line
        if ch == "#" and at_line_start:
            start_pos = pos
            start_line = line
            pos += 1
            while pos < n:
                c2 = source[pos]
                if c2 == "/" and pos + 1 < n and source[pos + 1] == "*":
                    end_c = source.find("*/", pos + 2)
                    end_c = n if end_c == -1 else end_c + 2
                    line += source[pos:end_c].count("\n")
                    pos = end_c
                    continue
                if c2 == "\n":
                    if source[pos - 1] == "\\" or (pos >= 2 and source[pos - 1] == "\r" and source[pos - 2] == "\\"):
                        line += 1
                        pos += 1
                        continue
                    break
                pos += 1
            code_toks.append(_CppTok("PREPROC", source[start_pos:pos], start_line, line))
            at_line_start = False
            continue

        # Check string / raw-string prefixes (u8, u, U, L, R)
        str_prefix_len = 0
        is_raw = False
        if ch == "R" and pos + 1 < n and source[pos + 1] == '"':
            str_prefix_len, is_raw = 1, True
        elif ch in ("u", "U", "L"):
            if ch == "u" and pos + 1 < n and source[pos + 1] == "8":
                if pos + 2 < n and source[pos + 2] in ('"', "'"):
                    str_prefix_len = 2
                elif pos + 3 < n and source[pos + 2] == "R" and source[pos + 3] == '"':
                    str_prefix_len, is_raw = 3, True
            elif pos + 1 < n and source[pos + 1] in ('"', "'"):
                str_prefix_len = 1
            elif pos + 2 < n and source[pos + 1] == "R" and source[pos + 2] == '"':
                str_prefix_len, is_raw = 2, True

        # C++11 raw string literal R"delim(...)delim"
        if is_raw:
            start_pos = pos
            start_line = line
            q_pos = pos + str_prefix_len  # points at '"'
            open_paren = source.find("(", q_pos + 1, min(n, q_pos + 18))
            if open_paren != -1 and not any(c in " \t\r\n()\\" for c in source[q_pos + 1 : open_paren]):
                delim = source[q_pos + 1 : open_paren]
                closing = f'){delim}"'
                close_pos = source.find(closing, open_paren + 1)
                end_pos = n if close_pos == -1 else close_pos + len(closing)
                seg = source[start_pos:end_pos]
                line += seg.count("\n")
                code_toks.append(_CppTok("STRING", seg, start_line, line))
                pos = end_pos
                at_line_start = False
                continue

        # Normal string or char literal
        if str_prefix_len > 0 or ch in ('"', "'"):
            start_pos = pos
            start_line = line
            q_pos = pos + str_prefix_len
            quote = source[q_pos]
            pos = q_pos + 1
            while pos < n:
                c2 = source[pos]
                if c2 == "\\" and pos + 1 < n:
                    if source[pos + 1] == "\n":
                        line += 1
                    elif source[pos + 1] == "\r" and pos + 2 < n and source[pos + 2] == "\n":
                        line += 1
                        pos += 1
                    pos += 2
                    continue
                if c2 == quote:
                    pos += 1
                    break
                if c2 == "\n":
                    break
                pos += 1
            code_toks.append(_CppTok("STRING", source[start_pos:pos], start_line, line))
            at_line_start = False
            continue

        # Numeric literal (matched before single quote so 1'000 stays one NUMBER; ASCII digits only so Unicode superscripts like '²' never crash)
        if ("0" <= ch <= "9") or (ch == "." and pos + 1 < n and "0" <= source[pos + 1] <= "9"):
            m = _CPP_NUM_RX.match(source, pos)
            if m is not None:
                code_toks.append(_CppTok("NUMBER", m.group(0), line, line))
                pos = m.end()
                at_line_start = False
                continue

        # Identifier (ASCII or Unicode letter — never crash on non-ASCII letters like 'é' or CJK)
        if ch.isalpha() or ch == "_":
            m = _CPP_IDENT_RX.match(source, pos)
            if m is not None:
                code_toks.append(_CppTok("IDENT", m.group(0), line, line))
                pos = m.end()
            else:
                j = pos + 1
                while j < n and (source[j].isalnum() or source[j] == "_"):
                    j += 1
                code_toks.append(_CppTok("IDENT", source[pos:j], line, line))
                pos = j
            at_line_start = False
            continue

        # Punctuation / operators
        matched_op = ch
        for op in _CPP_MULTI_PUNCT:
            if source.startswith(op, pos):
                matched_op = op
                break
        code_toks.append(_CppTok("PUNCT", matched_op, line, line))
        pos += len(matched_op)
        at_line_start = False

    return code_toks, comments


def _cpp_clean_comment_line(text: str) -> str:
    """First meaningful prose line inside a C/C++ comment block."""
    for raw in split_source_lines(text):
        s = raw.strip()
        for pfx in ("///", "//!", "//", "/**", "/*", "*/", "*"):
            if s.startswith(pfx):
                s = s[len(pfx) :].strip()
        if s.endswith("*/"):
            s = s[:-2].strip()
        if s and not set(s) <= {"-", "=", "*", "/", "_"}:
            return s
    return ""


_CPP_IF_ZERO_RX = re.compile(r"^#\s*if\s+\(?\s*0\s*\)?\s*(?://.*|/\*.*\*/)?$")


def _cpp_preproc_kind(tok: _CppTok) -> str:
    m = _CPP_PREPROC_DIR_RX.match(tok.text)
    return m.group(1) if m else ""


def _cpp_is_if_zero(tok: _CppTok) -> bool:
    return tok.kind == "PREPROC" and bool(_CPP_IF_ZERO_RX.match(tok.text.splitlines()[0].strip()))


def _cpp_match_balanced(toks: Sequence[_CppTok], idx: int, open_ch: str, close_ch: str, limit: int) -> int:
    """Return index of matching `close_ch` for `toks[idx].text == open_ch` (skipping `#if 0` & outer #else/#elif branches)."""
    depth = 0
    pp_nested = 0
    k = idx
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            pk = _cpp_preproc_kind(t)
            if pk == "if" and _cpp_is_if_zero(t):
                # Disabled `#if 0 ...` branch may contain unbalanced braces (e.g. `} else {`); skip to `#else`/`#elif`/`#endif`
                skip_d = 1
                k += 1
                while k < limit and skip_d > 0:
                    if toks[k].kind == "PREPROC":
                        spk = _cpp_preproc_kind(toks[k])
                        if spk in ("if", "ifdef", "ifndef"):
                            skip_d += 1
                        elif spk == "endif":
                            skip_d -= 1
                        elif spk in ("else", "elif") and skip_d == 1:
                            pp_nested += 1
                            k += 1
                            break
                    k += 1
                continue
            if pk in ("if", "ifdef", "ifndef"):
                pp_nested += 1
            elif pk == "endif":
                if pp_nested > 0:
                    pp_nested -= 1
            elif pk in ("else", "elif") and pp_nested == 0 and depth > 0:
                # An `#if` started BEFORE `open_ch`; skip its alternative `#else`/`#elif` branch to `#endif`
                skip_d = 1
                k += 1
                while k < limit and skip_d > 0:
                    if toks[k].kind == "PREPROC":
                        spk = _cpp_preproc_kind(toks[k])
                        if spk in ("if", "ifdef", "ifndef"):
                            skip_d += 1
                        elif spk == "endif":
                            skip_d -= 1
                    k += 1
                continue
            k += 1
            continue
        if t.text == open_ch:
            depth += 1
        elif t.text == close_ch:
            depth -= 1
            if depth <= 0:
                return k
        k += 1
    return limit - 1


def _cpp_skip_angles(toks: Sequence[_CppTok], idx: int, limit: int, *, allow_braces: bool = False) -> int:
    """Given `toks[idx].text == '<'`, return index of matching `'>'` (respecting `(...)` / `[...]`)."""
    depth = 0
    k = idx
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            k += 1
            continue
        if t.text == "(":
            k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
            continue
        if t.text == "[":
            k = _cpp_match_balanced(toks, k, "[", "]", limit) + 1
            continue
        if allow_braces and t.text == "{" and depth > 0:
            # C++20 structural non-type template default initializer: `template<..., CameraAxes axes = {}>`
            close_b = _cpp_match_balanced(toks, k, "{", "}", limit)
            if close_b < limit and not any(toks[j].text == ";" for j in range(k + 1, close_b)):
                k = close_b + 1
                continue
        if t.text == "<":
            depth += 1
        elif t.text == ">":
            depth -= 1
            if depth <= 0:
                return k
        elif t.text in (";", "{", "}") and depth > 0:
            # Comparison `<`, not a template argument list
            return idx
        k += 1
    return limit - 1


def _cpp_skip_attributes(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Skip C++11 `[[...]]`, `alignas(...)`, `__attribute__((...))`, `__declspec(...)`."""
    k = idx
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            break
        if t.text == "[" and k + 1 < limit and toks[k + 1].text == "[":
            end_b = _cpp_match_balanced(toks, k, "[", "]", limit)
            k = end_b + 1
            continue
        if t.kind == "IDENT" and t.text in ("alignas", "__attribute__", "__declspec", "__launch_bounds__") and k + 1 < limit and toks[k + 1].text == "(":
            end_p = _cpp_match_balanced(toks, k + 1, "(", ")", limit)
            k = end_p + 1
            continue
        break
    return k


def _cpp_is_attr_macro(text: str) -> bool:
    """A Linux `__attr` or systemd `_attr_` attribute macro name (not a `__`-prefixed type / keyword)."""
    if text.startswith("__"):
        return text not in _CPP_DUNDER_NON_ATTR
    return bool(_CPP_UNDER_ATTR_RX.match(text))


def _cpp_leading_dunder_attr_end(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Index after `__attr(...)` at `idx` when it is an attribute before a return type, else -1.

    `__printf(2, 3) int log(...)` / `__realloc_size(2) void *grow(...)` are attributes: a type name
    follows the `)`. `void __fn(int a) __acquires(x) {` is a function named `__fn`: only attribute
    macros and qualifiers follow up to its `{` / `;`.
    """
    tok = toks[idx]
    if tok.kind != "IDENT" or not _cpp_is_attr_macro(tok.text):
        return -1
    if not (idx + 1 < limit and toks[idx + 1].text == "("):
        return -1
    close = _cpp_match_balanced(toks, idx + 1, "(", ")", limit)
    j = close + 1
    while j < limit:
        t = toks[j]
        if t.kind == "PREPROC" or (t.kind == "IDENT" and t.text in _CPP_QUAL_KW):
            j += 1
            continue
        if t.kind == "IDENT" and _cpp_is_attr_macro(t.text):
            j += 1
            if j < limit and toks[j].text == "(":
                j = _cpp_match_balanced(toks, j, "(", ")", limit) + 1
            continue
        return close + 1 if t.kind == "IDENT" else -1
    return -1


def _cpp_skip_requires_clause(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Skip a C++20 `requires <constraint>` clause starting at `toks[idx].text == 'requires'`."""
    k = idx + 1
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            k += 1
            continue
        if t.kind == "IDENT" and t.text == "requires":
            # Nested C++20 requires-expression: `requires requires(T a) { a + a; }` or `requires requires { ... }`
            k += 1
            if k < limit and toks[k].text == "(":
                k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
            if k < limit and toks[k].text == "{":
                k = _cpp_match_balanced(toks, k, "{", "}", limit) + 1
        elif t.text == "(":
            # Parenthesized constraint `requires(A && B)` — never consume a following function body `{ ... }`
            k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
        elif t.text == "!":
            k += 1
            continue
        elif t.kind == "IDENT":
            # Qualified concept/trait name like `std::integral<T>` or `scalar_predicate<T>::is_bool`
            k += 1
            while k < limit:
                if toks[k].text == "::" and k + 1 < limit and toks[k + 1].kind == "IDENT":
                    k += 2
                elif toks[k].text == "<":
                    k = _cpp_skip_angles(toks, k, limit) + 1
                else:
                    break
        else:
            break
        if k < limit and toks[k].text in ("&&", "||"):
            k += 1
            continue
        break
    return k


def _cpp_match_preproc_if_end(toks: Sequence[_CppTok], idx: int, limit: int) -> int:
    """Return index of matching `#endif` for a `#if`/`#ifdef`/`#ifndef` at `idx`."""
    depth = 0
    for k in range(idx, limit):
        if toks[k].kind != "PREPROC":
            continue
        d = _cpp_preproc_kind(toks[k])
        if d in ("if", "ifdef", "ifndef"):
            depth += 1
        elif d == "endif":
            depth -= 1
            if depth <= 0:
                return k
    return limit - 1


def _cpp_is_include_only_if(toks: Sequence[_CppTok], idx: int, endif_idx: int) -> bool:
    """True when `#if ... #endif` contains only `#include` and nested conditional directives."""
    has_include = False
    for k in range(idx + 1, endif_idx):
        if toks[k].kind != "PREPROC":
            return False
        d = _cpp_preproc_kind(toks[k])
        if d == "include":
            has_include = True
        elif d not in ("if", "ifdef", "ifndef", "elif", "else", "endif"):
            return False
    return has_include


def _cpp_sig_text(lines: Sequence[str], start_line: int, end_line: int, doc: str = "") -> str:
    """Collapse a C/C++ declaration header into a concise one-line signature."""
    raw = " ".join(ln.strip() for ln in lines[start_line - 1 : end_line] if ln.strip())
    raw = raw.replace("( ", "(")
    # Strip trailing opening brace body if declaration and body share a line (keep empty `{}` init)
    brace_pos = raw.find("{")
    if brace_pos > 0 and raw[brace_pos : brace_pos + 2] != "{}" and not raw[:brace_pos].rstrip().endswith("="):
        raw = raw[:brace_pos].rstrip()
    raw = raw.rstrip(";").strip()
    if doc and len(raw) < 72:
        raw = f"{raw}  // {doc}"
    return _clip(raw)


def _cpp_skip_operator_name(toks: Sequence[_CppTok], op_idx: int, limit: int) -> tuple[str, int]:
    """Starting at `toks[op_idx].text == 'operator'`, return `(clean_op_name, next_idx)`."""
    k = op_idx + 1
    if k >= limit:
        return "operator", k
    # Call / subscript operators: operator() / operator[]
    if toks[k].text == "(" and k + 1 < limit and toks[k + 1].text == ")":
        return "operator()", k + 2
    if toks[k].text == "[" and k + 1 < limit and toks[k + 1].text == "]":
        return "operator[]", k + 2
    # new / delete / new[] / delete[]
    if toks[k].kind == "IDENT" and toks[k].text in ("new", "delete"):
        op_txt = toks[k].text
        k += 1
        if k + 1 < limit and toks[k].text == "[" and toks[k + 1].text == "]":
            op_txt += "[]"
            k += 2
        return f"operator_{op_txt}", k
    # Punctuation operators (including <<, >>, <=>, ->*, etc.)
    if toks[k].kind == "PUNCT":
        parts = [toks[k].text]
        k += 1
        if parts[0] in ("<", ">") and k < limit and toks[k].text == parts[0]:
            parts.append(toks[k].text)
            k += 1
            if k < limit and toks[k].text == "=":
                parts.append("=")
                k += 1
        return "operator" + "".join(parts), k
    # Conversion operator: `operator bool() const`, `operator std::string_view() const`
    conv_parts: list[str] = []
    while k < limit and toks[k].text not in ("(", ";", "{"):
        if toks[k].kind == "IDENT":
            conv_parts.append(toks[k].text)
        elif toks[k].text == "<":
            k = _cpp_skip_angles(toks, k, limit)
        k += 1
    suffix = "_".join(conv_parts[-2:]) if conv_parts else "conv"
    return f"operator_{suffix}", k


def _cpp_try_tag_decl(
    toks: Sequence[_CppTok],
    cur: int,
    limit: int,
) -> tuple[str, str, int, int, int] | None:
    """Check if `toks[cur]` starts a `struct`/`class`/`union`/`enum` definition or forward decl.

    Returns `(kw, name, open_brace_idx, close_brace_idx, semi_idx)` where `open_brace_idx == -1`
    for forward declarations, or `None` if this is a variable/function using an elaborated type.
    """
    kw = toks[cur].text
    if kw not in ("struct", "class", "union", "enum"):
        return None
    k = cur + 1
    if kw == "enum" and k < limit and toks[k].text in ("class", "struct"):
        kw = f"enum {toks[k].text}"
        k += 1
    k = _cpp_skip_attributes(toks, k, limit)

    # Collect tag name tokens before `:`, `{`, `;` (handles `API_EXPORT Widget final`, `Box<T*>`)
    name_parts: list[str] = []
    while k < limit:
        t = toks[k]
        if t.kind == "PREPROC":
            k += 1
            continue
        if t.text in ("{", ";", ":"):
            break
        if t.text in ("(", "=", "*", "&", "["):
            # Variable or function with elaborated return type (e.g. `struct Foo* make_foo()`)
            return None
        if t.text == "<":
            k = _cpp_skip_angles(toks, k, limit) + 1
            continue
        if t.kind == "IDENT":
            if _CPP_CAPS_MACRO_RX.match(t.text) and k + 1 < limit and toks[k + 1].text == "(":
                # Skip ALL-CAPS attribute/deprecation macro (`struct CCCL_DEPRECATED_BECAUSE("...") Foo`)
                k = _cpp_match_balanced(toks, k + 1, "(", ")", limit) + 1
                continue
            if t.text != "final":
                name_parts.append(t.text)
            k += 1
            continue
        if t.text == "::":
            if name_parts:
                name_parts.append(".")
            k += 1
            continue
        return None

    # Handle `API_EXPORT Widget` export macro before class/struct name
    if len(name_parts) >= 2 and "." not in name_parts:
        clean_name = name_parts[-1]
    else:
        clean_name = "".join(name_parts).strip(".")

    # Skip base-class list or enum underlying type `: ...` up to `{` or `;`
    if k < limit and toks[k].text == ":":
        k += 1
        while k < limit:
            t = toks[k]
            if t.kind == "PREPROC":
                k += 1
                continue
            if t.text in ("{", ";"):
                break
            if t.text == "<":
                k = _cpp_skip_angles(toks, k, limit) + 1
                continue
            if t.text == "(":
                k = _cpp_match_balanced(toks, k, "(", ")", limit) + 1
                continue
            k += 1

    if k >= limit:
        return None
    if toks[k].text == ";":
        return (kw, clean_name, -1, -1, k)
    if toks[k].text != "{":
        return None

    open_b = k
    close_b = _cpp_match_balanced(toks, open_b, "{", "}", limit)
    # Scan past closing `}` to trailing `;` (covers `typedef struct { ... } Alias;` or `struct S {} v;`)
    semi = close_b + 1
    while semi < limit and toks[semi].text != ";":
        if toks[semi].text == "{":
            semi = _cpp_match_balanced(toks, semi, "{", "}", limit)
        elif toks[semi].text == "(":
            semi = _cpp_match_balanced(toks, semi, "(", ")", limit)
        semi += 1
    if semi >= limit:
        semi = close_b
    return (kw, clean_name, open_b, close_b, semi)


def extract_cpp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract C/C++ declarations with exact 1-based line spans using Python stdlib only.

    Extracts header doc/comment preamble, `#include` blocks, `namespace` / `extern "C"` blocks,
    `struct` / `class` / `union` / `enum` / `enum class` / `typedef struct` declarations,
    `static_assert` / `constexpr` / `#define` / `using` constants, and free/member function
    definitions & declarations (including templates, `inline`, `noexcept`, multi-line signatures,
    and string/comment-safe brace matching).
    """
    lines = split_source_lines(source)
    if not lines:
        return ()

    code_toks, comments = _cpp_tokenize("\n".join(lines))
    code_lines: set[int] = set()
    for t in code_toks:
        for ln in range(t.start_line, t.end_line + 1):
            code_lines.add(ln)

    # Map standalone comment spans (no code tokens on their lines) by end_line
    standalone_comments: list[_CppTok] = [
        c for c in comments if all(ln not in code_lines for ln in range(c.start_line, c.end_line + 1))
    ]
    comment_by_end: dict[int, _CppTok] = {c.end_line: c for c in standalone_comments}

    default_band = band or infer_se_band(path)
    type_band = band or ("TYPES" if default_band == "MODEL" else default_band)
    events: list[SkeletonEvent] = []
    seen: set[str] = set()
    fnptr_ids: set[str] = set()  # function-pointer field events of the tag body being parsed

    def settle_fnptr_fields(before_len: int, keep: bool) -> bool:
        """Keep (big vtable struct) or drop (small struct) the function-pointer fields since `before_len`."""
        mine = {m.event_id for m in events[before_len:] if m.event_id in fnptr_ids}
        fnptr_ids.difference_update(mine)
        if mine and not keep:
            events[before_len:] = [m for m in events[before_len:] if m.event_id not in mine]
            seen.difference_update(mine)
            return False
        return bool(mine)

    def add_ev(
        name: str,
        kind: str,
        start: int,
        end: int,
        sig: str,
        *,
        ev_band: str | None = None,
        container_end_line: int = 0,
    ) -> str:
        # Guard against same-line semicolon-separated declarations (`OP(a); OP(b);`) violating strict disjointness
        if events and start <= events[-1].end_line:
            if end <= events[-1].end_line:
                return events[-1].event_id
            start = events[-1].end_line + 1
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        events.append(
            _make_event(
                path,
                eid,
                kind,
                start,
                end,
                sig,
                lines,
                ev_band or default_band,
                container_end_line=container_end_line,
            )
        )
        return eid

    def attached_doc(decl_line: int, floor: int) -> tuple[int, str]:
        s = decl_line
        doc_chunks: list[_CppTok] = []
        while s - 1 > floor:
            c = comment_by_end.get(s - 1)
            if c is None or c.start_line <= floor:
                break
            doc_chunks.append(c)
            s = c.start_line
        doc = ""
        for c in reversed(doc_chunks):
            cleaned = _cpp_clean_comment_line(c.text)
            if cleaned:
                doc = cleaned
                break
        return s, doc

    # --- Top-of-file header doc/comment preamble ---
    start_idx = 0
    top_floor = 0
    guard_name = ""
    first_non_preamble = 0
    while first_non_preamble < len(code_toks):
        t = code_toks[first_non_preamble]
        if t.kind != "PREPROC":
            break
        d = _cpp_preproc_kind(t)
        if d == "pragma":
            first_non_preamble += 1
            continue
        if d == "ifndef" and not guard_name and first_non_preamble + 1 < len(code_toks):
            m_if = _CPP_IFNDEF_RX.match(t.text)
            nxt = code_toks[first_non_preamble + 1]
            if m_if and nxt.kind == "PREPROC" and _cpp_preproc_kind(nxt) == "define":
                m_def = _CPP_DEFINE_RX.match(split_source_lines(nxt.text)[0])
                if m_def and m_def.group(1) == m_if.group(1) and not m_def.group(2).strip():
                    guard_name = m_if.group(1)
                    first_non_preamble += 2
                    continue
        break

    boundary_line = code_toks[first_non_preamble].start_line if first_non_preamble < len(code_toks) else len(lines) + 1
    pre_comments = [c for c in standalone_comments if c.end_line < boundary_line]
    if pre_comments:
        last_pre_line = max(
            [c.end_line for c in pre_comments]
            + [code_toks[k].end_line for k in range(first_non_preamble)]
        )
        next_is_preproc = first_non_preamble < len(code_toks) and code_toks[first_non_preamble].kind == "PREPROC"
        has_gap = boundary_line - last_pre_line > 1
        has_top_preproc = first_non_preamble > 0
        if has_top_preproc or next_is_preproc or has_gap or first_non_preamble >= len(code_toks):
            first_pre_line = min(
                [c.start_line for c in pre_comments]
                + [code_toks[k].start_line for k in range(first_non_preamble)]
            )
            doc_summary = next((_cpp_clean_comment_line(c.text) for c in pre_comments if _cpp_clean_comment_line(c.text)), "")
            add_ev("__doc__", "doc", first_pre_line, last_pre_line, _clip(doc_summary or lines[first_pre_line - 1].strip()))
            top_floor = last_pre_line
            start_idx = first_non_preamble
    elif first_non_preamble > 0:
        # Advance past empty header guards / standalone `#pragma once` so `#define GUARD` is not emitted as const
        start_idx = first_non_preamble
        top_floor = code_toks[first_non_preamble - 1].end_line

    def parse_scope(lo: int, hi: int, *, prefix: str, in_class: bool, floor: int) -> int:
        idx = lo
        while idx < hi:
            t = code_toks[idx]

            # Stray semicolons
            if t.text == ";":
                idx += 1
                continue

            # Class access specifiers: public: / protected: / private:
            if in_class and t.kind == "IDENT" and t.text in ("public", "protected", "private") and idx + 1 < hi and code_toks[idx + 1].text == ":":
                idx += 2
                continue

            # Preprocessor directives
            if t.kind == "PREPROC":
                d = _cpp_preproc_kind(t)
                # Group `#include` lines and include-only `#if ... #endif` wrappers
                is_inc_block = d == "include" or (
                    d in ("if", "ifdef", "ifndef")
                    and _cpp_is_include_only_if(code_toks, idx, _cpp_match_preproc_if_end(code_toks, idx, hi))
                )
                if is_inc_block:
                    inc_start_line = t.start_line
                    inc_end_line = t.end_line
                    headers: list[str] = []
                    k = idx
                    while k < hi and code_toks[k].kind == "PREPROC":
                        dk = _cpp_preproc_kind(code_toks[k])
                        if dk == "include":
                            m_h = _CPP_INCLUDE_HDR_RX.match(code_toks[k].text)
                            if m_h:
                                headers.append(m_h.group(1))
                            inc_end_line = code_toks[k].end_line
                            k += 1
                            continue
                        if dk in ("if", "ifdef", "ifndef"):
                            end_if = _cpp_match_preproc_if_end(code_toks, k, hi)
                            if _cpp_is_include_only_if(code_toks, k, end_if):
                                for j in range(k + 1, end_if):
                                    m_h = _CPP_INCLUDE_HDR_RX.match(code_toks[j].text)
                                    if m_h:
                                        headers.append(m_h.group(1))
                                inc_end_line = code_toks[end_if].end_line
                                k = end_if + 1
                                continue
                        break
                    sig = _clip("imports: " + ", ".join(dict.fromkeys(headers))) if headers else _clip(t.text)
                    add_ev(f"{prefix}imports", "imports", inc_start_line, inc_end_line, sig)
                    floor = max(floor, inc_end_line)
                    idx = k
                    continue

                if d == "define":
                    first_ln = split_source_lines(t.text)[0]
                    m_def = _CPP_DEFINE_RX.match(first_ln)
                    if m_def:
                        macro_name = m_def.group(1)
                        macro_body = m_def.group(2).strip()
                        if macro_name == guard_name and not macro_body:
                            idx += 1
                            continue
                        s_line, doc = attached_doc(t.start_line, floor)
                        sig = _clip(first_ln.strip() + (" ..." if t.end_line > t.start_line else "") + (f"  // {doc}" if doc and len(first_ln) < 70 else ""))
                        add_ev(f"{prefix}{macro_name}", "const", s_line, t.end_line, sig)
                        floor = max(floor, t.end_line)
                    idx += 1
                    continue

                # Other preprocessor directives (#if, #ifdef, #else, #endif, #pragma, #undef, etc.)
                idx += 1
                continue

            # extern "C" { ... } block
            if (
                not in_class
                and t.kind == "IDENT"
                and t.text == "extern"
                and idx + 2 < hi
                and code_toks[idx + 1].kind == "STRING"
                and code_toks[idx + 2].text == "{"
            ):
                lang_lit = code_toks[idx + 1].text
                open_b = idx + 2
                close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                close_line = code_toks[close_b].end_line
                open_line = code_toks[open_b].start_line
                s_line, doc = attached_doc(t.start_line, floor)
                lang_slug = re.sub(r"[^a-z0-9]+", "_", lang_lit.lower()).strip("_") or "c"
                sig = _clip(f"extern {lang_lit} {{" + (f"  // {doc}" if doc else ""))
                if open_line >= close_line:
                    add_ev(f"{prefix}extern_{lang_slug}", "block", s_line, close_line, sig, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue
                before_len = len(events)
                hdr_idx = len(events)
                add_ev(f"{prefix}extern_{lang_slug}", "block", s_line, open_line, sig, container_end_line=close_line)
                hdr_added = len(events) > before_len
                parse_scope(open_b + 1, close_b, prefix=prefix, in_class=False, floor=open_line)
                if hdr_added and len(events) == before_len + 1:
                    # Empty extern block -> cover full span (preserving any start_line clamp)
                    ev = events[hdr_idx]
                    events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                floor = max(floor, close_line)
                idx = close_b + 1
                continue

            # Bare namespace/guard/warning marker on its own line (`CUB_NAMESPACE_BEGIN`, `DISABLE_WARNING_PUSH`, `ddspp_warning_..._begin`)
            if (
                not in_class
                and t.kind == "IDENT"
                and t.text not in ("inline", "export")
                and (idx + 1 >= hi or code_toks[idx + 1].start_line > t.end_line)
            ):
                is_caps_macro = bool(_CPP_CAPS_MACRO_RX.match(t.text))
                is_lower_guard = (not is_caps_macro) and (
                    t.text.lower().endswith(("_begin", "_end", "_open", "_close", "_namespace", "_push", "_pop"))
                    or "_" in t.text
                )
                if is_caps_macro or is_lower_guard:
                    nxt = idx + 1
                    while nxt < hi and (
                        code_toks[nxt].kind == "PREPROC"
                        or (
                            code_toks[nxt].kind == "IDENT"
                            and (
                                _CPP_CAPS_MACRO_RX.match(code_toks[nxt].text)
                                or code_toks[nxt].text.lower().endswith(("_begin", "_end", "_push", "_pop", "_namespace"))
                            )
                            and (nxt + 1 >= hi or code_toks[nxt + 1].start_line > code_toks[nxt].end_line)
                        )
                    ):
                        nxt += 1
                    nxt_is_decl_kw = (
                        nxt < hi
                        and code_toks[nxt].kind == "IDENT"
                        and code_toks[nxt].text in ("namespace", "template", "class", "struct", "union", "enum", "using", "typedef", "extern")
                    )
                    nxt_is_ns_or_ext = (
                        nxt < hi
                        and code_toks[nxt].kind == "IDENT"
                        and code_toks[nxt].text in ("namespace", "extern")
                    )
                    if is_caps_macro:
                        is_ns_marker = t.text.endswith(("_BEGIN", "_END", "_OPEN", "_CLOSE", "_NAMESPACE", "_NS", "_PUSH", "_POP")) or nxt >= hi or nxt_is_decl_kw
                    else:
                        is_ns_marker = nxt_is_ns_or_ext or nxt >= hi or (
                            t.text.lower().endswith(("_begin", "_end", "_open", "_close", "_namespace", "_push", "_pop")) and nxt_is_decl_kw
                        )
                    if is_ns_marker:
                        add_ev(f"{prefix}{t.text}", "const", t.start_line, t.end_line, _cpp_sig_text(lines, t.start_line, t.end_line))
                        floor = max(floor, t.end_line)
                        idx += 1
                        continue

            # C++20 `export { ... }` module export block
            if (
                not in_class
                and t.kind == "IDENT"
                and t.text == "export"
                and idx + 1 < hi
                and code_toks[idx + 1].text == "{"
            ):
                open_b = idx + 1
                close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                open_line = code_toks[open_b].start_line
                close_line = code_toks[close_b].end_line
                s_line, doc = attached_doc(t.start_line, floor)
                sig = _clip("export {" + (f"  // {doc}" if doc else ""))
                if open_line >= close_line:
                    add_ev(f"{prefix}export@L{s_line}", "block", s_line, close_line, sig, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue
                before_len = len(events)
                hdr_idx = len(events)
                add_ev(f"{prefix}export@L{s_line}", "block", s_line, open_line, sig, container_end_line=close_line)
                hdr_added = len(events) > before_len
                parse_scope(open_b + 1, close_b, prefix=prefix, in_class=False, floor=open_line)
                if hdr_added and len(events) == before_len + 1:
                    ev = events[hdr_idx]
                    events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                floor = max(floor, close_line)
                idx = close_b + 1
                continue

            # [export] [inline] namespace [a::b] { ... } or namespace alias = ...;
            ns_tok_idx = idx
            if not in_class and t.kind == "IDENT" and t.text == "export" and idx + 1 < hi:
                ns_tok_idx = idx + 1
            nt = code_toks[ns_tok_idx] if ns_tok_idx < hi else t
            if not in_class and (
                (nt.kind == "IDENT" and nt.text == "namespace")
                or (nt.kind == "IDENT" and nt.text == "inline" and ns_tok_idx + 1 < hi and code_toks[ns_tok_idx + 1].text == "namespace")
            ):
                k = ns_tok_idx + (2 if nt.text == "inline" else 1)
                ns_parts: list[str] = []
                while k < hi:
                    tk = code_toks[k]
                    if tk.text == "[" and k + 1 < hi and code_toks[k + 1].text == "[":
                        k = _cpp_match_balanced(code_toks, k, "[", "]", hi) + 1
                        continue
                    if tk.kind == "IDENT" and k + 1 < hi and code_toks[k + 1].text == "(":
                        k = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi) + 1
                        continue
                    if tk.kind == "IDENT":
                        ns_parts.append(tk.text)
                        k += 1
                        continue
                    if tk.text == "::":
                        k += 1
                        continue
                    break
                if k < hi and code_toks[k].text == "=":
                    semi = k + 1
                    while semi < hi and code_toks[semi].text != ";":
                        semi += 1
                    end_l = code_toks[min(semi, hi - 1)].end_line
                    s_line, doc = attached_doc(t.start_line, floor)
                    alias = ns_parts[0] if ns_parts else f"namespace@L{s_line}"
                    add_ev(f"{prefix}{alias}", "const", s_line, end_l, _cpp_sig_text(lines, t.start_line, end_l, doc))
                    floor = max(floor, end_l)
                    idx = semi + 1
                    continue
                if k < hi and code_toks[k].text == "{":
                    open_b = k
                    close_b = _cpp_match_balanced(code_toks, open_b, "{", "}", hi)
                    open_line = code_toks[open_b].start_line
                    close_line = code_toks[close_b].end_line
                    s_line, doc = attached_doc(t.start_line, floor)
                    ns_label = "::".join(ns_parts)
                    ns_name = ".".join(ns_parts) if ns_parts else "anonymous_namespace"
                    child_prefix = f"{prefix}{ns_name}." if ns_parts else prefix
                    sig = _clip((f"namespace {ns_label} {{" if ns_label else "namespace {") + (f"  // {doc}" if doc else ""))
                    if open_line >= close_line:
                        add_ev(f"{prefix}{ns_name}", "block", s_line, close_line, sig, container_end_line=close_line)
                        floor = max(floor, close_line)
                        idx = close_b + 1
                        continue
                    before_len = len(events)
                    hdr_idx = len(events)
                    add_ev(f"{prefix}{ns_name}", "block", s_line, open_line, sig, container_end_line=close_line)
                    hdr_added = len(events) > before_len
                    parse_scope(open_b + 1, close_b, prefix=child_prefix, in_class=False, floor=open_line)
                    if hdr_added and len(events) == before_len + 1:
                        ev = events[hdr_idx]
                        events[hdr_idx] = _make_event(path, ev.event_id, "block", ev.start_line, close_line, sig, lines, default_band, container_end_line=close_line)
                    floor = max(floor, close_line)
                    idx = close_b + 1
                    continue

            # static_assert(...) / _Static_assert(...)
            if t.kind == "IDENT" and t.text in ("static_assert", "_Static_assert"):
                k = idx + 1
                if k < hi and code_toks[k].text == "(":
                    k = _cpp_match_balanced(code_toks, k, "(", ")", hi) + 1
                while k < hi and code_toks[k].text != ";":
                    k += 1
                end_l = code_toks[min(k, hi - 1)].end_line
                s_line, doc = attached_doc(t.start_line, floor)
                add_ev(f"{prefix}static_assert@L{s_line}", "const", s_line, end_l, _cpp_sig_text(lines, t.start_line, end_l, doc))
                floor = max(floor, end_l)
                idx = k + 1
                continue

            # Track optional C++20 `export` and `template <...> [requires ...]` prefix
            decl_start = idx
            cur = idx
            if (
                not in_class
                and cur + 1 < hi
                and code_toks[cur].kind == "IDENT"
                and code_toks[cur].text == "export"
                and not (code_toks[cur + 1].kind == "IDENT" and code_toks[cur + 1].text in ("module", "import"))
            ):
                cur += 1
            has_template = False
            while cur < hi and code_toks[cur].kind == "IDENT" and code_toks[cur].text == "template":
                if cur + 1 < hi and code_toks[cur + 1].text == "<":
                    has_template = True
                    cur = _cpp_skip_angles(code_toks, cur + 1, hi, allow_braces=True) + 1
                    if cur < hi and code_toks[cur].kind == "IDENT" and code_toks[cur].text == "requires":
                        cur = _cpp_skip_requires_clause(code_toks, cur, hi)
                else:
                    break
            cur = _cpp_skip_attributes(code_toks, cur, hi)
            # Skip ALL-CAPS constraint/export macros right after `template <...>` (e.g., `DEAL_II_CXX20_REQUIRES((...))`)
            while (
                has_template
                and cur + 1 < hi
                and code_toks[cur].kind == "IDENT"
                and _CPP_CAPS_MACRO_RX.match(code_toks[cur].text)
                and code_toks[cur + 1].text == "("
            ):
                after_m = _cpp_match_balanced(code_toks, cur + 1, "(", ")", hi) + 1
                if after_m < hi and code_toks[after_m].text not in (";", "{", "}"):
                    cur = _cpp_skip_attributes(code_toks, after_m, hi)
                else:
                    break
            if cur >= hi:
                break

            ct = code_toks[cur]

            # `using` alias or using-declaration group
            if ct.kind == "IDENT" and ct.text == "using":
                # Check if `using Alias = Type;` vs `using foo::bar;` / `using namespace x;`
                scan = cur + 1
                has_eq = False
                while scan < hi and code_toks[scan].text != ";":
                    if code_toks[scan].text == "=":
                        has_eq = True
                    elif code_toks[scan].text == "<":
                        scan = _cpp_skip_angles(code_toks, scan, hi)
                    elif code_toks[scan].text == "(":
                        scan = _cpp_match_balanced(code_toks, scan, "(", ")", hi)
                    scan += 1
                end_l = code_toks[min(scan, hi - 1)].end_line
                s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                if has_eq and cur + 1 < hi and code_toks[cur + 1].kind == "IDENT":
                    alias = code_toks[cur + 1].text
                    add_ev(f"{prefix}{alias}", "const", s_line, end_l, _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc), ev_band=type_band)
                    floor = max(floor, end_l)
                    idx = scan + 1
                    continue
                if not in_class and not has_template:
                    # Group consecutive non-alias `using ...;` lines
                    grp_end = scan
                    nxt = scan + 1
                    while nxt < hi and code_toks[nxt].kind == "IDENT" and code_toks[nxt].text == "using":
                        s2 = nxt + 1
                        eq2 = False
                        while s2 < hi and code_toks[s2].text != ";":
                            if code_toks[s2].text == "=":
                                eq2 = True
                            s2 += 1
                        if eq2:
                            break
                        grp_end = s2
                        nxt = s2 + 1
                    end_l = code_toks[min(grp_end, hi - 1)].end_line
                    add_ev(f"{prefix}using", "const", s_line, end_l, _cpp_sig_text(lines, code_toks[decl_start].start_line, code_toks[decl_start].start_line, doc))
                    floor = max(floor, end_l)
                    idx = grp_end + 1
                    continue
                idx = scan + 1
                continue

            # `typedef` (including `typedef struct { ... } Alias;` and `typedef enum { ... } Alias;`)
            if ct.kind == "IDENT" and ct.text == "typedef":
                k = _cpp_skip_attributes(code_toks, cur + 1, hi)
                if k < hi and code_toks[k].kind == "IDENT" and code_toks[k].text in ("struct", "class", "union", "enum"):
                    tag_info = _cpp_try_tag_decl(code_toks, k, hi)
                    if tag_info is not None:
                        kw, tag_name, open_b, close_b, semi = tag_info
                        alias = ""
                        if close_b != -1:
                            for j in range(semi - 1, close_b, -1):
                                if code_toks[j].kind == "IDENT":
                                    alias = code_toks[j].text
                                    break
                        name = alias or tag_name or f"{kw}@L{code_toks[decl_start].start_line}"
                        end_l = code_toks[semi].end_line
                        s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                        hdr_end_l = code_toks[open_b].start_line if open_b != -1 else end_l
                        sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, hdr_end_l, doc)
                        td_eid = f"{path}::{prefix}{name}"
                        if (
                            open_b != -1
                            and not kw.startswith("enum")
                            and end_l - s_line + 1 >= _CPP_FNPTR_SPLIT_MIN_LINES
                            and td_eid not in seen
                        ):
                            # Big `typedef struct { ret (*fn)(...); ... } Vtable;`: header + one event per function pointer
                            before_len = len(events)
                            parse_scope(open_b + 1, close_b, prefix=f"{prefix}{name}.", in_class=True, floor=hdr_end_l)
                            if settle_fnptr_fields(before_len, True) and td_eid not in seen:
                                head_end = events[before_len].start_line - 1
                                while head_end > s_line and not lines[head_end - 1].strip():
                                    head_end -= 1
                                cls_start = s_line
                                if before_len > 0 and cls_start <= events[before_len - 1].end_line:
                                    cls_start = events[before_len - 1].end_line + 1
                                if cls_start <= max(s_line, head_end) and cls_start < events[before_len].start_line:
                                    seen.add(td_eid)
                                    events.insert(
                                        before_len,
                                        _make_event(path, td_eid, "class", cls_start, max(cls_start, head_end), sig, lines, type_band, container_end_line=end_l),
                                    )
                                last_m_end = max(m.end_line for m in events[before_len:])
                                tail_toks = [
                                    tok for tok in code_toks[open_b + 1 : close_b]
                                    if tok.start_line > last_m_end and tok.kind != "PREPROC"
                                ]
                                if tail_toks:
                                    tail_start = tail_toks[0].start_line
                                    tail_sig = _cpp_sig_text(lines, tail_start, tail_start)
                                    if end_l > tail_start and not tail_sig.endswith("..."):
                                        tail_sig = _clip(tail_sig + " ...")
                                    add_ev(f"{prefix}{name}._fields", "const", tail_start, end_l, tail_sig, ev_band=default_band)
                                floor = max(floor, end_l)
                                idx = semi + 1
                                continue
                            for m in events[before_len:]:
                                seen.discard(m.event_id)
                            del events[before_len:]
                        add_ev(f"{prefix}{name}", "class" if open_b != -1 else "const", s_line, end_l, sig, ev_band=type_band, container_end_line=end_l)
                        floor = max(floor, end_l)
                        idx = semi + 1
                        continue
                # Plain typedef `typedef uint64_t my_int;` or `typedef void (*Fn)(int);`
                semi = cur + 1
                while semi < hi and code_toks[semi].text != ";":
                    if code_toks[semi].text == "(":
                        semi = _cpp_match_balanced(code_toks, semi, "(", ")", hi)
                    elif code_toks[semi].text == "{":
                        semi = _cpp_match_balanced(code_toks, semi, "{", "}", hi)
                    semi += 1
                end_l = code_toks[min(semi, hi - 1)].end_line
                td_name = ""
                for j in range(min(semi, hi) - 1, cur, -1):
                    if code_toks[j].kind == "IDENT":
                        td_name = code_toks[j].text
                        break
                s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                add_ev(
                    f"{prefix}{td_name or f'typedef@L{s_line}'}",
                    "const",
                    s_line,
                    end_l,
                    _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc),
                    ev_band=type_band,
                )
                floor = max(floor, end_l)
                idx = semi + 1
                continue

            # C++/CLI managed type prefixes: `[public|private|internal] [ref|value|interface] (class|struct|enum)`
            tag_cur = cur
            if ct.kind == "IDENT" and ct.text in ("public", "private", "internal", "ref", "value", "interface"):
                _scan = cur
                if _scan < hi and code_toks[_scan].kind == "IDENT" and code_toks[_scan].text in ("public", "private", "internal"):
                    _scan += 1
                if _scan < hi and code_toks[_scan].kind == "IDENT" and code_toks[_scan].text in ("ref", "value", "interface"):
                    _scan += 1
                if _scan > cur and _scan < hi and code_toks[_scan].kind == "IDENT" and code_toks[_scan].text in ("class", "struct", "enum"):
                    tag_cur = _scan

            # `struct` / `class` / `union` / `enum` / `enum class` definition or forward decl
            if code_toks[tag_cur].kind == "IDENT" and code_toks[tag_cur].text in ("struct", "class", "union", "enum"):
                tag_info = _cpp_try_tag_decl(code_toks, tag_cur, hi)
                if tag_info is not None:
                    kw, tag_name, open_b, close_b, semi = tag_info
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    end_l = code_toks[semi].end_line
                    name = tag_name or f"{kw.replace(' ', '_')}@L{s_line}"

                    # Forward declaration (`struct Foo;`)
                    if open_b == -1:
                        if not in_class:
                            add_ev(
                                f"{prefix}{name}",
                                "const",
                                s_line,
                                end_l,
                                _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc),
                                ev_band=type_band,
                            )
                            floor = max(floor, end_l)
                        idx = semi + 1
                        continue

                    hdr_end_l = code_toks[open_b].start_line
                    sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, hdr_end_l, doc)

                    # Enums or single-line structs/classes -> single atomic event
                    if kw.startswith("enum") or code_toks[open_b].start_line >= code_toks[close_b].end_line:
                        add_ev(f"{prefix}{name}", "class", s_line, end_l, sig, ev_band=type_band, container_end_line=end_l)
                        floor = max(floor, end_l)
                        idx = semi + 1
                        continue

                    # Multi-line struct/class/union: inspect members
                    before_len = len(events)
                    # Temporarily collect member events by parsing body
                    child_prefix = f"{prefix}{name}."
                    parse_scope(open_b + 1, close_b, prefix=child_prefix, in_class=True, floor=hdr_end_l)
                    settle_fnptr_fields(before_len, end_l - s_line + 1 >= _CPP_FNPTR_SPLIT_MIN_LINES)
                    member_evs = events[before_len:]
                    has_rich_members = any(m.kind in ("method", "class") for m in member_evs)

                    if not has_rich_members or member_evs[0].start_line <= s_line:
                        # Pure POD data struct (no methods/nested classes) or single-line inline-member header
                        # (`class Foo{public: int f(){`) -> one whole disjoint TYPES/class event
                        del events[before_len:]
                        # Clean seen set of any member IDs we dropped (e.g. inner static_assert)
                        for m in member_evs:
                            seen.discard(m.event_id)
                        add_ev(f"{prefix}{name}", "class", s_line, end_l, sig, ev_band=type_band, container_end_line=end_l)
                        floor = max(floor, end_l)
                        idx = semi + 1
                        continue

                    # Class/struct with methods -> insert header event before members, plus optional trailing `_fields`
                    first_m = member_evs[0]
                    head_end = first_m.start_line - 1
                    while head_end > s_line and not lines[head_end - 1].strip():
                        head_end -= 1
                    head_end = max(s_line, head_end)
                    cls_start = s_line
                    if before_len > 0 and cls_start <= events[before_len - 1].end_line:
                        cls_start = events[before_len - 1].end_line + 1
                    cls_eid = f"{path}::{prefix}{name}"
                    if cls_eid in seen:
                        cls_eid = f"{cls_eid}@L{s_line}"
                        # Update member prefixes if class was deduplicated
                        old_pfx = f"{path}::{prefix}{name}."
                        new_pfx = f"{cls_eid}."
                        for mi in range(before_len, len(events)):
                            me = events[mi]
                            if me.event_id.startswith(old_pfx):
                                seen.discard(me.event_id)
                                new_id = new_pfx + me.event_id[len(old_pfx) :]
                                seen.add(new_id)
                                events[mi] = replace(me, event_id=new_id)
                    if cls_start <= head_end and cls_start < first_m.start_line:
                        seen.add(cls_eid)
                        cls_ev = _make_event(
                            path,
                            cls_eid,
                            "class",
                            cls_start,
                            head_end,
                            sig,
                            lines,
                            default_band,
                            container_end_line=end_l,
                        )
                        events.insert(before_len, cls_ev)

                    # Emit trailing data fields block if tokens exist after the last member before closing `}`
                    last_m_end = max(m.end_line for m in events[before_len:])
                    tail_toks = [
                        tok for tok in code_toks[open_b + 1 : close_b]
                        if tok.start_line > last_m_end and tok.kind != "PREPROC"
                    ]
                    if tail_toks:
                        tail_start = tail_toks[0].start_line
                        tail_sig = _cpp_sig_text(lines, tail_start, tail_start)
                        if end_l > tail_start and not tail_sig.endswith("..."):
                            tail_sig = _clip(tail_sig + " ...")
                        tail_sym = cls_eid.split("::", 1)[1] + "._fields"
                        add_ev(tail_sym, "const", tail_start, end_l, tail_sig, ev_band=default_band)

                    floor = max(floor, end_l)
                    idx = semi + 1
                    continue

            # --- General declaration: free/member function OR constant/variable/field ---
            # Skip `friend ...;` inside class
            if in_class and ct.kind == "IDENT" and ct.text == "friend":
                k = cur + 1
                while k < hi and code_toks[k].text not in (";", "{"):
                    if code_toks[k].text == "(":
                        k = _cpp_match_balanced(code_toks, k, "(", ")", hi)
                    k += 1
                if k < hi and code_toks[k].text == "{":
                    k = _cpp_match_balanced(code_toks, k, "{", "}", hi)
                idx = k + 1
                continue

            # Scan forward to distinguish function vs variable/constant
            k = cur
            paren_idx = -1
            paren_close = -1
            eq_before_paren = False
            op_name: str | None = None
            wrapped_name = ""
            seen_brace_init = False
            while k < hi:
                tk = code_toks[k]
                if tk.kind == "PREPROC":
                    k += 1
                    continue
                if tk.text == "[" and k + 1 < hi and code_toks[k + 1].text == "[":
                    k = _cpp_match_balanced(code_toks, k, "[", "]", hi) + 1
                    continue
                if tk.kind == "IDENT" and tk.text in _CPP_ATTR_KW and k + 1 < hi and code_toks[k + 1].text == "(":
                    k = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi) + 1
                    continue
                if tk.kind == "IDENT" and tk.text.startswith("_"):
                    # Leading systemd `_printf_(7, 8)` / Linux attribute-with-parens (`__printf(2, 3) int fn(...)`): not the parameter list
                    attr_end = _cpp_leading_dunder_attr_end(code_toks, k, hi)
                    if attr_end != -1:
                        k = attr_end
                        continue
                if tk.kind == "IDENT" and (_CPP_CAPS_MACRO_RX.match(tk.text) or tk.text[0].isupper()) and k + 1 < hi and code_toks[k + 1].text == "(":
                    # Inline attribute/return-type/pack macro on same line (`METHODDEF(int) fn(...)`, `ElfW(Phdr) *fill(...)`, `BROTLI_MODEL("small") uint32_t x`)
                    # Never swallow constructors (`Foo::Foo() = default`, `~Foo()`), or macro-wrapped fn names (`MICROPY_WRAP(fn)(args)`)!
                    prev_t = code_toks[k - 1].text if k > cur else ""
                    end_p = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi)
                    if (
                        prev_t not in ("::", "~")
                        and end_p + 1 < hi
                        and code_toks[end_p + 1].start_line == code_toks[end_p].end_line
                        and code_toks[end_p + 1].text not in ("{", ";", ":", "->", "(", "=")
                    ):
                        if _CPP_CAPS_MACRO_RX.match(tk.text):
                            k = end_p + 1
                            continue
                        # Mixed-case return-type wrapper (`ElfW(Word) elf_hash(...)`, `ElfW(Phdr) *fill_phdr(...)`):
                        # must be followed on same line by optional `*`/`&` + non-keyword/non-CAPS ident + `(` before any `:`/`=`/`{`
                        j = end_p + 1
                        while j < hi and code_toks[j].start_line == code_toks[end_p].end_line and code_toks[j].text in ("*", "&", "const", "volatile"):
                            j += 1
                        if (
                            j + 1 < hi
                            and code_toks[j].start_line == code_toks[end_p].end_line
                            and code_toks[j].kind == "IDENT"
                            and code_toks[j].text not in _CPP_QUAL_KW
                            and code_toks[j].text != "requires"
                            and code_toks[j].text not in _CPP_NON_FUNC_NAMES
                            and not _CPP_CAPS_MACRO_RX.match(code_toks[j].text)
                            and code_toks[j + 1].text == "("
                        ):
                            k = end_p + 1
                            continue
                if tk.kind == "IDENT" and k > cur and k + 1 < hi and code_toks[k + 1].text == "(":
                    # Lowercase attribute macro between return type and fn name, even across a newline:
                    # `static void printflike(3, 4)\n format_log1(...) {` (tmux), `static void v_matchproto_(f)\n fn(...) {` (varnish)
                    prev_t = code_toks[k - 1].text
                    if prev_t not in ("::", "~") and not _CPP_CAPS_MACRO_RX.match(tk.text):
                        end_p = _cpp_match_balanced(code_toks, k + 1, "(", ")", hi)
                        j = end_p + 1
                        while j < hi and (code_toks[j].kind == "PREPROC" or code_toks[j].text in ("*", "&", "const", "volatile")):
                            j += 1
                        if (
                            j + 1 < hi
                            and code_toks[j].kind == "IDENT"
                            and code_toks[j].text not in _CPP_QUAL_KW
                            and code_toks[j].text not in _CPP_ATTR_KW
                            and code_toks[j].text != "requires"
                            and code_toks[j].text not in _CPP_NON_FUNC_NAMES
                            and not _cpp_is_attr_macro(code_toks[j].text)
                            and not _CPP_CAPS_MACRO_RX.match(code_toks[j].text)
                            and code_toks[j + 1].text == "("
                        ):
                            k = end_p + 1
                            continue
                if tk.kind == "IDENT" and tk.text == "operator":
                    op_name, k = _cpp_skip_operator_name(code_toks, k, hi)
                    continue
                if tk.kind == "IDENT" and tk.text in ("enum", "struct", "union") and k + 1 < hi and code_toks[k + 1].text == "{":
                    # Inline anonymous return/variable type: `static enum { A, B } fn(int x) { ... }`
                    end_tag = _cpp_match_balanced(code_toks, k + 1, "{", "}", hi)
                    if end_tag + 1 < hi and code_toks[end_tag + 1].text != ";":
                        k = end_tag + 1
                        continue
                if tk.text == "<":
                    end_ang = _cpp_skip_angles(code_toks, k, hi)
                    k = end_ang + 1
                    continue
                if tk.text == "[":
                    k = _cpp_match_balanced(code_toks, k, "[", "]", hi) + 1
                    continue
                if tk.text == "=":
                    eq_before_paren = True
                    break
                if tk.text == ";":
                    break
                if tk.text == "{":
                    seen_brace_init = True
                    break
                if tk.text == "(":
                    paren_idx = k
                    paren_close = _cpp_match_balanced(code_toks, k, "(", ")", hi)
                    # Macro-wrapped / parenthesized function name: `POname(clFoo)(cl_kernel k) {`
                    # or multi-arg `int WDECL(__vf, printf_unlocked_l)(FILE *fp, ...) {`
                    nxt = paren_close + 1
                    while nxt < hi and code_toks[nxt].kind == "PREPROC":
                        nxt += 1
                    inner_idents = [
                        code_toks[m].text
                        for m in range(paren_idx + 1, paren_close)
                        if code_toks[m].kind == "IDENT"
                    ]
                    if (
                        inner_idents
                        and len(inner_idents) <= 4
                        and all(
                            code_toks[m].kind == "IDENT" or code_toks[m].text == ","
                            for m in range(paren_idx + 1, paren_close)
                        )
                        and paren_idx - 1 >= cur
                        and code_toks[paren_idx - 1].kind == "IDENT"
                        and nxt < hi
                        and code_toks[nxt].text == "("
                    ):
                        wrapped_name = inner_idents[-1]
                        paren_idx = nxt
                        paren_close = _cpp_match_balanced(code_toks, nxt, "(", ")", hi)
                    break
                k += 1

            # Function-pointer declarator `ret (*name)(params)` / `ret (CONV *name[N])(params)`
            fnptr_name = ""
            if (
                paren_idx != -1
                and not eq_before_paren
                and not wrapped_name
                and paren_close + 1 < hi
                and code_toks[paren_close + 1].text == "("
            ):
                j = paren_idx + 1
                while j < paren_close and (code_toks[j].kind == "IDENT" or code_toks[j].text == "::"):
                    j += 1
                if j < paren_close and code_toks[j].text in ("*", "^"):
                    while j < paren_close and code_toks[j].text in ("*", "^", "const", "volatile"):
                        j += 1
                    if j < paren_close and code_toks[j].kind == "IDENT":
                        fnptr_name = code_toks[j].text

            is_func = False
            func_end_idx = k
            func_sig_end_line = code_toks[min(k, hi - 1)].end_line

            if paren_idx != -1 and not eq_before_paren:
                # Inspect what follows the parameter list `)`
                after = paren_close + 1
                saw_func_qual = False
                saw_func_try = False
                while after < hi:
                    at = code_toks[after]
                    if at.kind == "PREPROC":
                        # `#ifdef A \n void fn(int a) \n #else \n void fn(int a, int b) \n #endif \n {`:
                        # skip alternative `#else`/`#elif` header branch straight to its matching `#endif`
                        if _cpp_preproc_kind(at) in ("else", "elif"):
                            pdepth = 1
                            after += 1
                            while after < hi and pdepth > 0:
                                if code_toks[after].kind == "PREPROC":
                                    pk = _cpp_preproc_kind(code_toks[after])
                                    if pk in ("if", "ifdef", "ifndef"):
                                        pdepth += 1
                                    elif pk == "endif":
                                        pdepth -= 1
                                after += 1
                            continue
                        after += 1
                        continue
                    if at.text == "[" and after + 1 < hi and code_toks[after + 1].text == "[":
                        after = _cpp_match_balanced(code_toks, after, "[", "]", hi) + 1
                        continue
                    if at.kind == "IDENT" and at.text in _CPP_QUAL_KW:
                        saw_func_qual = True
                        after += 1
                        if at.text in ("noexcept", "throw") and after < hi and code_toks[after].text == "(":
                            after = _cpp_match_balanced(code_toks, after, "(", ")", hi) + 1
                        continue
                    if at.kind == "IDENT" and at.text in _CPP_ATTR_KW and after + 1 < hi and code_toks[after + 1].text == "(":
                        # Trailing `__attribute__((noreturn))` / `__declspec(...)` after the parameter list
                        after = _cpp_match_balanced(code_toks, after + 1, "(", ")", hi) + 1
                        continue
                    if at.kind == "IDENT" and ((at.text.startswith("__") and len(at.text) > 2) or _CPP_UNDER_ATTR_RX.match(at.text)):
                        # Trailing Linux / GCC / Sparse attribute macro, with or without arguments:
                        # `__acquires(ctx->lock)`, `__releases(...)`, `__must_hold(...)`, `__cold`, `__latent_entropy`
                        after += 1
                        if after < hi and code_toks[after].text == "(":
                            after = _cpp_match_balanced(code_toks, after, "(", ")", hi) + 1
                        continue
                    if (
                        at.kind == "IDENT"
                        and _CPP_CAPS_MACRO_RX.match(at.text)
                        and after + 1 < hi
                        and code_toks[after + 1].text == "("
                        and not (not in_class and paren_idx - 1 == cur and _CPP_CAPS_MACRO_RX.match(code_toks[cur].text))
                    ):
                        # Trailing ALL-CAPS attribute macro with arguments after parameter list:
                        # `static void ICCComputeMD5(...) JPEGLI_NO_SANITIZE("unsigned-integer-overflow") {`
                        # `void Lock() ABSL_EXCLUSIVE_LOCKS_REQUIRED(mu_) const {`
                        after = _cpp_match_balanced(code_toks, after + 1, "(", ")", hi) + 1
                        continue
                    if (
                        at.kind == "IDENT"
                        and (_CPP_CAPS_MACRO_RX.match(at.text) or ("_" in at.text and at.text not in ("if", "for", "while", "switch", "return")))
                        and after + 1 < hi
                        and (
                            code_toks[after + 1].text in ("{", ";", ":", "try")
                            or code_toks[after + 1].text in _CPP_QUAL_KW
                            or (
                                # two stacked macros: `fn(...) CV_NOEXCEPT CV_OVERRIDE {` or `mi_attr_noexcept mi_attr_cold {`
                                (_CPP_CAPS_MACRO_RX.match(code_toks[after + 1].text) or "_" in code_toks[after + 1].text)
                                and after + 2 < hi
                                and code_toks[after + 2].text in ("{", ";", ":", "try", "(")
                            )
                        )
                    ):
                        # Bare suffix qualifier macro: `fn(...) CL_API_SUFFIX__VERSION_1_0 {` / `fn(...) mi_attr_noexcept {`
                        after += 1
                        continue
                    if at.text in ("&", "&&"):
                        saw_func_qual = True
                        after += 1
                        continue
                    if at.kind == "IDENT" and at.text == "requires":
                        saw_func_qual = True
                        after = _cpp_skip_requires_clause(code_toks, after, hi)
                        continue
                    if at.text == "->":
                        # Trailing return type
                        saw_func_qual = True
                        after += 1
                        while after < hi and code_toks[after].text not in ("{", ";", "="):
                            if code_toks[after].text == "<":
                                after = _cpp_skip_angles(code_toks, after, hi)
                            elif code_toks[after].text == "(":
                                after = _cpp_match_balanced(code_toks, after, "(", ")", hi)
                            elif code_toks[after].kind == "IDENT" and code_toks[after].text in ("override", "final", "requires"):
                                break
                            after += 1
                        continue
                    if at.kind == "IDENT" and at.text == "try":
                        # C++ function-try-block: `void fn() try { ... } catch (...) { ... }` or `Ctor() try : m(x) { ... } catch (...) { ... }`
                        saw_func_qual = True
                        saw_func_try = True
                        after += 1
                        continue
                    if at.text == ":":
                        # Constructor member initializer list: `: a_(x), b_{y} { ... }`
                        saw_func_qual = True
                        after += 1
                        while after < hi:
                            if code_toks[after].kind == "PREPROC":
                                after += 1
                                continue
                            # Member/base identifier with optional :: and <...>
                            init_start = after
                            while after < hi and (code_toks[after].kind == "IDENT" or code_toks[after].text in ("::", "<")):
                                if code_toks[after].text == "<":
                                    after = _cpp_skip_angles(code_toks, after, hi) + 1
                                else:
                                    after += 1
                            if after == init_start:
                                break
                            if after < hi and code_toks[after].text == "(":
                                after = _cpp_match_balanced(code_toks, after, "(", ")", hi) + 1
                            elif after < hi and code_toks[after].text == "{":
                                after = _cpp_match_balanced(code_toks, after, "{", "}", hi) + 1
                            if after < hi and code_toks[after].text == "...":
                                after += 1
                            while after < hi and code_toks[after].kind == "PREPROC":
                                # Skip `#else`/`#elif` alternative initializer branch straight to matching `#endif`
                                if _cpp_preproc_kind(code_toks[after]) in ("else", "elif"):
                                    pdepth = 1
                                    after += 1
                                    while after < hi and pdepth > 0:
                                        if code_toks[after].kind == "PREPROC":
                                            pk = _cpp_preproc_kind(code_toks[after])
                                            if pk in ("if", "ifdef", "ifndef"):
                                                pdepth += 1
                                            elif pk == "endif":
                                                pdepth -= 1
                                        after += 1
                                    continue
                                after += 1
                            if after < hi and code_toks[after].text == ",":
                                after += 1
                                continue
                            break
                        continue
                    break

                # Classic K&R C function definitions: `int foo(a, b)\n int a;\n double b;\n { ... }`
                if (
                    not in_class
                    and after < hi
                    and code_toks[after].kind == "IDENT"
                    and paren_close > paren_idx + 1
                    and all(
                        t.kind == "IDENT" or t.text == ","
                        for t in code_toks[paren_idx + 1 : paren_close]
                    )
                ):
                    kr = after
                    saw_semi = False
                    while kr < hi and code_toks[kr].text not in ("{", "=", "("):
                        if code_toks[kr].text == ";":
                            saw_semi = True
                        kr += 1
                    if saw_semi and kr < hi and code_toks[kr].text == "{":
                        after = kr

                if after < hi and code_toks[after].text == "{":
                    # Function / method definition!
                    is_func = True
                    func_sig_end_line = code_toks[after].start_line
                    func_end_idx = _cpp_match_balanced(code_toks, after, "{", "}", hi)
                    if saw_func_try:
                        # Consume trailing `catch (...) { ... }` handler blocks of a C++ function-try-block
                        cj = func_end_idx + 1
                        while cj < hi:
                            while cj < hi and code_toks[cj].kind == "PREPROC":
                                cj += 1
                            if cj < hi and code_toks[cj].kind == "IDENT" and code_toks[cj].text == "catch":
                                ck = cj + 1
                                while ck < hi and code_toks[ck].kind == "PREPROC":
                                    ck += 1
                                if ck < hi and code_toks[ck].text == "(":
                                    ck = _cpp_match_balanced(code_toks, ck, "(", ")", hi) + 1
                                while ck < hi and code_toks[ck].kind == "PREPROC":
                                    ck += 1
                                if ck < hi and code_toks[ck].text == "{":
                                    func_end_idx = _cpp_match_balanced(code_toks, ck, "{", "}", hi)
                                    cj = func_end_idx + 1
                                    continue
                            break
                elif after < hi and code_toks[after].text == "=":
                    # `= default;`, `= delete;`, `= 0;`
                    if after + 1 < hi and code_toks[after + 1].text in ("default", "delete", "0"):
                        is_func = True
                        semi = after + 2
                        while semi < hi and code_toks[semi].text != ";":
                            semi += 1
                        func_end_idx = min(semi, hi - 1)
                        func_sig_end_line = code_toks[func_end_idx].end_line
                elif after < hi and code_toks[after].text == ";":
                    # Prototype vs variable constructor-init: literals inside `(...)` mean variable init
                    first_arg = code_toks[paren_idx + 1] if paren_idx + 1 < paren_close else None
                    looks_like_var_init = (
                        not saw_func_qual
                        and first_arg is not None
                        and first_arg.kind in ("STRING", "NUMBER")
                    )
                    if not looks_like_var_init:
                        is_func = True
                        func_end_idx = after
                        func_sig_end_line = code_toks[after].end_line

            if not is_func and paren_idx != -1 and not eq_before_paren and paren_idx - 1 >= cur:
                # Semicolon-free declaration macro (`G_DEFINE_TYPE_WITH_CODE (...)`, `GDCLASS(A, B)`, `UCLASS(...)`,
                # `Q_DECLARE_METATYPE(T)`): close it at its own `)` instead of scanning to the next far-away `;`
                # (which swallowed every following definition into one giant `const`).
                macro_tok = code_toks[paren_idx - 1]
                nxt = paren_close + 1
                while nxt < hi and code_toks[nxt].kind == "PREPROC":
                    nxt += 1
                nxt_text = code_toks[nxt].text if nxt < hi else ""
                is_bare_macro_call = (
                    not in_class
                    and paren_idx - 1 == cur
                    and (nxt >= hi or code_toks[nxt].start_line > code_toks[paren_close].end_line)
                )
                if (
                    macro_tok.kind == "IDENT"
                    and not wrapped_name
                    and (_CPP_CAPS_MACRO_RX.match(macro_tok.text) or is_bare_macro_call)
                    and any(ch.isalpha() for ch in macro_tok.text)
                    and paren_close < hi
                    and code_toks[paren_close].text == ")"
                    and nxt_text not in (";", "{", "=", "->", ":", "&", "&&", ",", "[", "(", ".")
                    and (nxt_text not in _CPP_QUAL_KW or is_bare_macro_call)
                    and nxt_text != "requires"
                ):
                    end_l = code_toks[paren_close].end_line
                    if not in_class:
                        s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                        sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, end_l, doc)
                        add_ev(f"{prefix}{macro_tok.text}", "const", s_line, end_l, sig)
                    floor = max(floor, end_l)
                    idx = paren_close + 1
                    continue

            if is_func:
                # Determine function / method name right before `paren_idx`
                def _back_qual(start_q: int) -> list[str]:
                    parts: list[str] = []
                    qq = start_q
                    while qq >= cur and code_toks[qq].text == "::":
                        qq -= 1
                        if qq >= cur and code_toks[qq].text == ">":
                            depth = 1
                            qq -= 1
                            while qq >= cur and depth > 0:
                                if code_toks[qq].text == ">":
                                    depth += 1
                                elif code_toks[qq].text == "<":
                                    depth -= 1
                                qq -= 1
                        if qq >= cur and code_toks[qq].kind == "IDENT":
                            parts.append(code_toks[qq].text)
                            qq -= 1
                        else:
                            break
                    parts.reverse()
                    return parts

                fn_name = ""
                if op_name:
                    op_pos = paren_idx - 1
                    while op_pos >= cur and code_toks[op_pos].text != "operator":
                        op_pos -= 1
                    fn_name = ".".join([*_back_qual(op_pos - 1), op_name])
                else:
                    q = paren_idx - 1
                    # Skip template specialization args `<...>` right before `(`
                    if q >= cur and code_toks[q].text == ">":
                        depth = 1
                        q -= 1
                        while q >= cur and depth > 0:
                            if code_toks[q].text == ">":
                                depth += 1
                            elif code_toks[q].text == "<":
                                depth -= 1
                            q -= 1
                    if wrapped_name and q >= cur and code_toks[q].text == ")":
                        fn_name = wrapped_name
                    elif q >= cur and code_toks[q].kind == "IDENT":
                        base = code_toks[q].text
                        q -= 1
                        if q >= cur and code_toks[q].text == "~":
                            base = "~" + base
                            q -= 1
                        fn_name = ".".join([*_back_qual(q), base])

                short_fn = fn_name.rsplit(".", 1)[-1].lstrip("~")
                if fn_name and short_fn not in _CPP_NON_FUNC_NAMES:
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    end_l = code_toks[func_end_idx].end_line
                    sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, func_sig_end_line, doc)
                    kind = "method" if in_class else "func"
                    add_ev(f"{prefix}{fn_name}", kind, s_line, end_l, sig)
                    floor = max(floor, end_l)
                elif not in_class and not prefix and short_fn in ("switch", "if", "for", "while"):
                    # Top-level `#include`-fragment control block (e.g. emulator `switch(opcode)` dispatch in `cpucore.h`)
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    end_l = code_toks[func_end_idx].end_line
                    if end_l - s_line >= 15:
                        sig = _cpp_sig_text(lines, code_toks[decl_start].start_line, func_sig_end_line, doc)
                        add_ev(f"{short_fn}_L{s_line}", "block", s_line, end_l, sig)
                        floor = max(floor, end_l)
                idx = func_end_idx + 1
                continue

            # Variable / constant / class field: scan to `;`
            scan = k
            while scan < hi and code_toks[scan].text != ";":
                if code_toks[scan].text == "{":
                    scan = _cpp_match_balanced(code_toks, scan, "{", "}", hi)
                elif code_toks[scan].text == "(":
                    scan = _cpp_match_balanced(code_toks, scan, "(", ")", hi)
                elif code_toks[scan].text == "[":
                    scan = _cpp_match_balanced(code_toks, scan, "[", "]", hi)
                scan += 1
            end_idx = min(scan, hi - 1)
            end_l = code_toks[end_idx].end_line

            if fnptr_name and in_class:
                # Function-pointer field: a member event (kept only for big vtable structs, see the tag branches)
                decl_l = code_toks[decl_start].start_line
                s_line, doc = attached_doc(decl_l, floor)
                fnptr_ids.add(add_ev(f"{prefix}{fnptr_name}", "method", s_line, end_l, _cpp_sig_text(lines, decl_l, end_l, doc)))
                floor = max(floor, end_l)
                idx = scan + 1
                continue

            # Emit constants/globals at file or namespace scope (and static constexpr inside classes)
            decl_slice = code_toks[cur : min(k + 1, hi)]
            is_static_const = any(tk.text in ("constexpr", "consteval", "constinit") for tk in decl_slice) and any(
                tk.text == "static" for tk in decl_slice
            )
            if not in_class or is_static_const:
                # Variable name is the last IDENT before `=`, `[`, `{`, `(`, or `;`
                var_name = fnptr_name
                j = k - 1
                while j >= cur and not var_name:
                    tj = code_toks[j]
                    if tj.text == "]":
                        # Skip array bounds `[N]`
                        depth = 1
                        j -= 1
                        while j >= cur and depth > 0:
                            if code_toks[j].text == "]":
                                depth += 1
                            elif code_toks[j].text == "[":
                                depth -= 1
                            j -= 1
                        continue
                    if tj.kind == "IDENT" and tj.text not in ("const", "volatile", "noexcept"):
                        var_name = tj.text
                        break
                    j -= 1
                if var_name:
                    s_line, doc = attached_doc(code_toks[decl_start].start_line, floor)
                    sig_end = code_toks[decl_start].start_line
                    sig = _clip(
                        lines[sig_end - 1].strip()
                        + (" ..." if end_l > sig_end else "")
                        + (f"  // {doc}" if doc and len(lines[sig_end - 1].strip()) < 70 else "")
                    )
                    add_ev(f"{prefix}{var_name}", "const", s_line, end_l, sig)
                    floor = max(floor, end_l)

            idx = scan + 1

        return floor

    parse_scope(start_idx, len(code_toks), prefix="", in_class=False, floor=top_floor)

    if not events and any(ln.strip() for ln in lines):
        add_ev("__file__", "file", 1, len(lines), _clip(next(ln.strip() for ln in lines if ln.strip())))
    return tuple(events)


# --- Go / Zig: shared comment+string masking ---------------------------------------------------
_GO_MASK_RX = re.compile(r"//|/\*|\"|'|`")
_ZIG_MASK_RX = re.compile(r"//|\\\\|\"|'")
_MASK_DQ_END_RX = re.compile(r'(?:\\.|[^"\\\n])*"?')
_MASK_SQ_END_RX = re.compile(r"(?:\\.|[^'\\\n])*'?")
_MASK_NON_NL_RX = re.compile(r"[^\n]")
_BRACKET_RX = re.compile(r"[()\[\]{};]")
_GO_CONT_TAILS = (",", "=", "+", "-", "*", "/", "|", "&", ".", "<", ">")
_GO_FUNC_RX = re.compile(r"^func\s*(?:\(([^)]*)\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*[\[(]")
_GO_RECV_RX = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*$")
_GO_SPEC_NAME_RX = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)")
_GO_TYPE_CLASS_RX = re.compile(r"\s*(?:\[.*\]\s*)?(?:=\s*)?(?:struct|interface)\b")
_GO_IMPORT_PATH_RX = re.compile(r'["`]([^"`\n]+)["`]')
_ZIG_FN_RX = re.compile(
    r"^\s*(?:pub\s+)?(?:(?:export|extern|inline|noinline)\s+)*fn\s+([A-Za-z_][A-Za-z0-9_]*|@(?=\s|$))"
)
_ZIG_DECL_RX = re.compile(
    r"^(?:pub\s+)?(?:(?:export|extern|threadlocal|comptime)\s+)*(const|var)\s+([A-Za-z_][A-Za-z0-9_]*|@(?=\s))"
)
_ZIG_QUOTED_NAME_RX = re.compile(r'@"((?:\\.|[^"\\])*)"')
_ZIG_CONTAINER_RX = re.compile(r"=\s*(?:[A-Za-z_][A-Za-z0-9_.]*\s*\(\s*)?(?:(?:packed|extern)\s+)?(?:struct|enum|union|opaque)\b")
_ZIG_TEST_RX = re.compile(r"^test\b")
_ZIG_TEST_NAME_RX = re.compile(r'^test\s+(?:"((?:[^"\\]|\\.)*)"|([A-Za-z_][A-Za-z0-9_.]*))')


def _mask_code(lines: Sequence[str], token_rx: re.Pattern[str]) -> list[str]:
    """`lines` with every comment and string/char literal blanked to spaces (same line count and columns).

    `token_rx` picks the language: `//` line comments and `"..."` / `'...'` literals always; `/* */`
    block comments and backtick raw strings for Go; `\\\\` multiline string lines for Zig. Brackets,
    `;` and keywords that survive in the result are real code.
    """
    source = "\n".join(lines)
    n = len(source)
    out: list[str] = []
    pos = 0
    while pos < n:
        m = token_rx.search(source, pos)
        if not m:
            out.append(source[pos:])
            break
        s = m.start()
        out.append(source[pos:s])
        tok = m.group()
        if tok in ("//", "\\\\"):
            e = source.find("\n", s)
            e = n if e < 0 else e
        elif tok == "/*":
            e = source.find("*/", s + 2)
            e = n if e < 0 else e + 2
        elif tok == "`":
            e = source.find("`", s + 1)
            e = n if e < 0 else e + 1
            if e - s >= 2 and source[e - 1] == "`":
                out.append("`" + _MASK_NON_NL_RX.sub(" ", source[s + 1 : e - 1]) + "`")
            else:
                out.append("`" + _MASK_NON_NL_RX.sub(" ", source[s + 1 : e]))
            pos = e
            continue
        elif tok == '"':
            e = _MASK_DQ_END_RX.match(source, s + 1).end()  # type: ignore[union-attr]
        else:
            e = _MASK_SQ_END_RX.match(source, s + 1).end()  # type: ignore[union-attr]
        out.append(_MASK_NON_NL_RX.sub(" ", source[s:e]))
        pos = e
    return "".join(out).split("\n")


def _bracket_delta(masked_line: str) -> int:
    return (
        masked_line.count("(") + masked_line.count("[") + masked_line.count("{")
        - masked_line.count(")") - masked_line.count("]") - masked_line.count("}")
    )


def _slash_doc_start(lines: Sequence[str], idx: int, lo: int) -> int:
    """0-based first line of the run of `//` comment lines directly above line `idx` (not above `lo`)."""
    while idx > lo and lines[idx - 1].lstrip().startswith("//"):
        idx -= 1
    return idx


def _slash_sig(lines: Sequence[str], first: int, decl: int, head: str | None = None) -> str:
    sig = (lines[decl] if head is None else head).strip().rstrip("{").strip()
    doc = next((d for d in (lines[k].strip().lstrip("/!").strip() for k in range(first, decl)) if d), "")
    return _clip(f"{sig}  // {doc}" if doc else sig)


def _go_item_end(mlines: Sequence[str], start_idx: int) -> int:
    """1-based inclusive end line of the Go declaration at 0-based `start_idx` of the masked lines.

    A Go declaration ends at the first line end outside every bracket that is not a continuation
    (a trailing operator or comma).
    """
    depth = 0
    in_raw = False
    for idx in range(start_idx, len(mlines)):
        ml = mlines[idx]
        depth += _bracket_delta(ml)
        if ml.count("`") % 2 == 1:
            in_raw = not in_raw
        if depth <= 0 and not in_raw and not ml.rstrip().endswith(_GO_CONT_TAILS):
            return idx + 1
    return len(mlines)


def extract_go_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Go package/imports, functions, receiver methods, types (single and grouped), consts and vars."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    mlines = _mask_code(lines, _GO_MASK_RX)
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def unique(name: str, start: int) -> str:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def add_type(name: str, rest: str, first: int, decl: int, end: int) -> None:
        is_class = bool(_GO_TYPE_CLASS_RX.match(rest))
        ev_band = band or ("TYPES" if is_class else None)
        events.append(
            _make_event(path, unique(name, first + 1), "class" if is_class else "const", first + 1, end,
                        _slash_sig(lines, first, decl), lines, ev_band)
        )

    def group_specs(decl: int, end: int) -> list[tuple[int, str, str]]:
        """`(0-based line, name, rest of line)` of each spec directly inside a `( ... )` group."""
        specs: list[tuple[int, str, str]] = []
        depth = _bracket_delta(mlines[decl])
        for j in range(decl + 1, end - 1):
            ml = mlines[j]
            if depth == 1:
                m_spec = _GO_SPEC_NAME_RX.match(ml)
                if m_spec:
                    specs.append((j, m_spec.group(1), ml[m_spec.end():]))
            depth += _bracket_delta(ml)
        return specs

    package_idx = -1
    package_line = 0
    package_name = ""
    import_spans: list[tuple[int, int]] = []
    floor = 0
    i = 0
    while i < len(lines):
        ml = mlines[i]
        if not ml or ml[0].isspace():
            i += 1
            continue
        parts = ml.split(None, 1)
        kw = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        if kw.startswith(("func(", "func[")) or kw == "func":
            kw, rest = "func", ml[4:]
        elif kw.endswith("(") and kw[:-1] in ("import", "type", "const", "var"):
            kw, rest = kw[:-1], "(" + rest
        first = _slash_doc_start(lines, i, floor)

        if kw == "package" and package_idx < 0:
            package_idx, package_line, package_name = first, i + 1, (rest.split() or [""])[0]
            floor = i + 1
            i += 1
            continue
        if kw == "import":
            end = _go_item_end(mlines, i)
            import_spans.append((first if package_idx < 0 and not import_spans else i, end))
            floor = end
            i = end
            continue
        if kw == "func":
            m_fn = _GO_FUNC_RX.match(ml)
            if not m_fn:
                i += 1
                continue
            end = _go_item_end(mlines, i)
            name = m_fn.group(2)
            kind = "func"
            if m_fn.group(1) is not None:
                m_recv = _GO_RECV_RX.search(m_fn.group(1))
                if m_recv:
                    name = f"{m_recv.group(1)}.{name}"
                kind = "method"
            events.append(
                _make_event(path, unique(name, first + 1), kind, first + 1, end, _slash_sig(lines, first, i), lines, band)
            )
            floor = end
            i = end
            continue
        if kw in ("type", "const", "var"):
            end = _go_item_end(mlines, i)
            grouped = rest.lstrip().startswith("(")
            specs = group_specs(i, end) if grouped else []
            if kw == "type" and specs:
                inner_floor = i + 1
                for j, name, spec_rest in specs:
                    s_first = _slash_doc_start(lines, j, inner_floor)
                    s_end = min(_go_item_end(mlines, j), end - 1)
                    add_type(name, spec_rest, s_first, j, s_end)
                    inner_floor = s_end
            elif kw == "type" and not grouped:
                m_name = _GO_SPEC_NAME_RX.match(rest)
                if m_name:
                    add_type(m_name.group(1), rest[m_name.end():], first, i, end)
            else:
                if grouped:
                    names = [name for _, name, _ in specs]
                    head = f"{kw} ( {', '.join(names[:6])}{f', +{len(names) - 6}' if len(names) > 6 else ''} )"
                else:
                    m_name = _GO_SPEC_NAME_RX.match(rest)
                    names = [m_name.group(1)] if m_name else []
                    head = lines[i].strip() + (" ..." if end > i + 1 else "")
                name = names[0] if names else f"{kw}@L{i + 1}"
                events.append(
                    _make_event(path, unique(name, first + 1), "const", first + 1, end,
                                _slash_sig(lines, first, i, head), lines, band)
                )
            floor = end
            i = end
            continue
        i += 1

    if package_idx >= 0 or import_spans:
        start = package_idx if package_idx >= 0 else import_spans[0][0]
        end = import_spans[-1][1] if import_spans else package_line
        if events and end >= events[0].start_line:  # an import after the first declaration: keep spans disjoint
            before = [e for _, e in import_spans if e < events[0].start_line]
            end = before[-1] if before else package_line
        pkgs: list[str] = []
        for s_idx, e_line in import_spans:
            for k in range(s_idx, e_line):
                pkgs.extend(_GO_IMPORT_PATH_RX.findall(lines[k].split("//", 1)[0]))
        sig = f"package {package_name}" if package_name else "import"
        if pkgs:
            shown = ", ".join(pkgs[:8]) + (f", +{len(pkgs) - 8}" if len(pkgs) > 8 else "")
            sig = f"{sig}; import {shown}" if package_name else f"import {shown}"
        events.insert(0, _make_event(path, f"{path}::imports", "imports", start + 1, max(end, start + 1), _clip(sig), lines, band))
    if not events:
        ne = [idx for idx, ln in enumerate(lines) if ln.strip()]
        if ne:
            events.append(
                _make_event(
                    path,
                    f"{path}::__comments__",
                    "doc",
                    ne[0] + 1,
                    ne[-1] + 1,
                    _clip(lines[ne[0]].strip()),
                    lines,
                    band,
                )
            )
    return tuple(events)


def _zig_item_end(mlines: Sequence[str], start_idx: int, *, block_ends: bool) -> int:
    """1-based inclusive end line of the Zig declaration at 0-based `start_idx` of the masked lines.

    It ends at its `;` outside every bracket, or (with `block_ends`, for `fn` / `test`) at the `}`
    closing its body; an `error{...}` set in a return type is not the body.
    """
    depth = 0
    top_is_error_set = False
    for idx in range(start_idx, len(mlines)):
        ml = mlines[idx]
        for m in _BRACKET_RX.finditer(ml):
            ch = m.group()
            if ch in "([{":
                if depth == 0:
                    top_is_error_set = ch == "{" and bool(
                        re.search(r"\b(?:error|struct|enum|union)(?:\([^)]*\))?\s*$", ml[: m.start()])
                    )
                depth += 1
            elif ch == ";":
                if depth <= 0:
                    return idx + 1
            else:
                depth -= 1
                if depth <= 0 and ch == "}" and block_ends and not top_is_error_set:
                    return idx + 1
    return len(mlines)


def extract_zig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Extract Zig functions, `test` blocks, container types (with their methods), constants and variables."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    mlines = _mask_code(lines, _ZIG_MASK_RX)
    events: list[SkeletonEvent] = []
    seen: set[str] = set()

    def unique(name: str, start: int) -> str:
        eid = f"{path}::{name}"
        if eid in seen:
            eid = f"{eid}@L{start}"
        seen.add(eid)
        return eid

    def zig_name(raw_name: str, line_idx: int, fallback: str) -> str:
        if raw_name != "@":
            return raw_name
        mq = _ZIG_QUOTED_NAME_RX.search(lines[line_idx])
        if mq:
            cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", mq.group(1)).strip("_")
            if cleaned:
                return cleaned
        return fallback

    floor = 0
    i = 0
    while i < len(lines):
        ml = mlines[i]
        if not ml or ml[0].isspace():
            i += 1
            continue
        first = _slash_doc_start(lines, i, floor)
        start = first + 1

        m_fn = _ZIG_FN_RX.match(ml)
        if m_fn:
            end = _zig_item_end(mlines, i, block_ends=True)
            fn_name = zig_name(m_fn.group(1), i, f"fn_L{i + 1}")
            events.append(
                _make_event(path, unique(fn_name, start), "func", start, end, _slash_sig(lines, first, i), lines, band)
            )
            floor = end
            i = end
            continue

        if _ZIG_TEST_RX.match(ml):
            end = _zig_item_end(mlines, i, block_ends=True)
            m_name = _ZIG_TEST_NAME_RX.match(lines[i])
            label = (m_name.group(1) or m_name.group(2) or "") if m_name else ""
            slug = re.sub(r"[^A-Za-z0-9]+", "_", label).strip("_").lower() or "anon"
            eid = f"{path}::test_{slug}@L{i + 1}"
            seen.add(eid)
            events.append(_make_event(path, eid, "func", start, end, _slash_sig(lines, first, i), lines, band))
            floor = end
            i = end
            continue

        if re.match(r"^comptime\s*\{", ml):
            end = _zig_item_end(mlines, i, block_ends=True)
            eid = unique(f"comptime@L{i + 1}", start)
            events.append(_make_event(path, eid, "block", start, end, _slash_sig(lines, first, i), lines, band))
            floor = end
            i = end
            continue

        m_decl = _ZIG_DECL_RX.match(ml)
        if not m_decl:
            i += 1
            continue
        end = _zig_item_end(mlines, i, block_ends=False)
        name = zig_name(m_decl.group(2), i, f"decl_L{i + 1}")
        if not _ZIG_CONTAINER_RX.search(ml, m_decl.end()):
            head = lines[i].strip() + (" ..." if end > i + 1 else "")
            events.append(
                _make_event(path, unique(name, start), "const", start, end, _slash_sig(lines, first, i, head), lines, band)
            )
            floor = end
            i = end
            continue

        # Container (`struct` / `enum` / `union` / `opaque`): direct `fn` members + nested containers
        def _emit_zig_container(c_first: int, c_decl: int, c_end: int, c_name: str, max_depth: int = 4) -> None:
            c_start = c_first + 1
            class_eid = unique(c_name, c_start)
            class_name = class_eid[len(path) + 2:]
            children: list[tuple[str, int, int, int, str]] = []
            base_depth = _bracket_delta(mlines[c_decl])
            depth = base_depth
            prev_end = c_decl + 1
            j = c_decl + 1
            while j < c_end - 1:
                if base_depth > 0 and depth == base_depth:
                    m_meth = _ZIG_FN_RX.match(mlines[j])
                    if m_meth:
                        m_end = min(_zig_item_end(mlines, j, block_ends=True), c_end - 1)
                        m_first = _slash_doc_start(lines, j, prev_end)
                        children.append(("method", m_first, j, m_end, zig_name(m_meth.group(1), j, f"fn_L{j + 1}")))
                        prev_end = m_end
                        j = max(j + 1, m_end)
                        continue
                    if max_depth > 0:
                        ml_sub = mlines[j].lstrip()
                        m_sub = _ZIG_DECL_RX.match(ml_sub)
                        if m_sub and _ZIG_CONTAINER_RX.search(ml_sub, m_sub.end()):
                            m_end = min(_zig_item_end(mlines, j, block_ends=False), c_end - 1)
                            m_first = _slash_doc_start(lines, j, prev_end)
                            children.append(("container", m_first, j, m_end, zig_name(m_sub.group(2), j, f"type_L{j + 1}")))
                            prev_end = m_end
                            j = max(j + 1, m_end)
                            continue
                depth += _bracket_delta(mlines[j])
                j += 1
            ev_band = band or "TYPES"
            if not children:
                events.append(_make_event(path, class_eid, "class", c_start, c_end, _slash_sig(lines, c_first, c_decl), lines, ev_band))
                return
            head_end = children[0][1]
            while head_end > c_decl + 1 and not lines[head_end - 1].strip():
                head_end -= 1
            events.append(
                _make_event(path, class_eid, "class", c_start, head_end, _slash_sig(lines, c_first, c_decl), lines, ev_band,
                            container_end_line=c_end)
            )
            for c_kind, m_first, m_decl_idx, m_end, m_name_s in children:
                if c_kind == "method":
                    events.append(
                        _make_event(path, unique(f"{class_name}.{m_name_s}", m_first + 1), "method", m_first + 1, m_end,
                                    _slash_sig(lines, m_first, m_decl_idx), lines, band)
                    )
                else:
                    _emit_zig_container(m_first, m_decl_idx, m_end, f"{class_name}.{m_name_s}", max_depth - 1)

        _emit_zig_container(first, i, end, name)
        floor = end
        i = end
    if not events and any(ln.strip() for ln in lines):
        cur, part = 0, 1
        n_lines = len(lines)
        while cur < n_lines:
            ce = min(n_lines, cur + 140)
            sig = next((lines[k].strip() for k in range(cur, ce) if lines[k].strip()), "zig_doc")
            events.append(_make_event(path, unique(f"zig_doc_p{part}", cur + 1), "doc", cur + 1, ce, sig[:_SIG_MAX], lines, band))
            cur = ce
            part += 1
    return tuple(events)
