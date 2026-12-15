"""Skeleton extractors for Tier-12 universal OSS languages (stdlib only):
D (`.d`), Odin (`.odin`), WGSL (`.wgsl`), GLSL (`.glsl`, `.comp`, `.vert`, `.frag`),
Nix (`.nix`), and HCL/Terraform (`.tf`, `.hcl`).

Expands Prism v5.9 to 46 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_script_sci import _attach_leading_comments, _ev, _make_unique, _sig_from_line
from prism.lang_tier9 import _attach_c_doc, _mask_c_like_lines
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_d_skeleton",
    "extract_odin_skeleton",
    "extract_wgsl_skeleton",
    "extract_glsl_skeleton",
    "extract_nix_skeleton",
    "extract_hcl_skeleton",
]


def _mk(
    lines: Sequence[str],
    path: str,
    st0: int,
    en0: int,
    kind: str,
    sym: str,
    band: str | None,
    sig: str,
    *,
    container_end_line: int = 0,
) -> SkeletonEvent:
    return _ev(path, sym, kind, st0 + 1, en0 + 1, sig, lines, band, container_end_line=container_end_line)


def _find_matching_brace(masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int, int]:
    """Return `(open_line, close_line)` for the first `{ ... }` block starting at/after `start_idx`.

    If no `{` is found before `limit_idx`, returns `(-1, start_idx)`.
    """
    depth = 0
    open_idx = -1
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch == "{":
                if open_idx < 0:
                    open_idx = j
                depth += 1
            elif ch == "}" and open_idx >= 0:
                depth -= 1
                if depth == 0:
                    return open_idx, j
    return (open_idx, limit_idx - 1) if open_idx >= 0 else (-1, start_idx)


def _find_open_brace_or_semi(masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int, int, bool]:
    """Scan from `start_idx` for either `{ ... }` or `;` at depth 0.

    Returns `(open_line, end_line, has_brace)`.
    """
    depth = 0
    pdepth = 0
    open_idx = -1
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if open_idx < 0:
                if ch in "([":
                    pdepth += 1
                elif ch in ")]":
                    pdepth = max(0, pdepth - 1)
                elif ch == "{" and pdepth == 0:
                    open_idx = j
                    depth = 1
                elif ch == ";" and pdepth == 0:
                    return -1, j, False
            else:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return open_idx, j, True
    return (open_idx, limit_idx - 1, open_idx >= 0)


# =============================================================================
# 1. D (.d)
# =============================================================================

_D_IMP_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|package|static)\s+)*(?:module|import)\b"
)
_D_CONT_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|package|export|static|final|abstract|"
    r"synchronized|shared|immutable|const|mixin|scope|extern\s*\([^)]*\)|"
    r"@\w+(?:\([^)]*\))?)\s+)*"
    r"(class|struct|interface|union|template)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_D_WRAP_RX = re.compile(
    r"^\s*(?:extern\s*\([^)]*\)|version\s*\([^)]*\)|debug(?:\s*\([^)]*\))?|"
    r"static\s+if\s*\([^)]*\)|"
    r"(?:public|private|protected|package|export|nothrow|pure|const|immutable|"
    r"shared|static|final|abstract|override|@\w+(?:\([^)]*\))?)\s*(?=\{))"
)
_D_ENUM_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|package|static)\s+)*enum\s+([A-Za-z_][A-Za-z0-9_]*)?"
)
_D_UNITTEST_RX = re.compile(
    r"^\s*(?:(?:@\w+(?:\([^)]*\))?|nothrow|pure)\s+)*unittest\b"
)
_D_ALIAS_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|package|static|enum|immutable|const|shared|__gshared)\s+)*"
    r"(?:alias|pragma|static\s+assert|mixin)\b"
)
_D_CTOR_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|package|export|static|shared|const|immutable|"
    r"nothrow|pure|ref|inout|@\w+(?:\([^)]*\))?)\s+)*(~?this)\s*\("
)
_D_FN_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|package|export|static|final|abstract|override|"
    r"synchronized|shared|immutable|const|inout|auto|ref|pure|nothrow|scope|return|"
    r"extern\s*\([^)]*\)|@\w+(?:\([^)]*\))?)\s+)*"
    r"(?:[A-Za-z_][A-Za-z0-9_.!*\[\]()\s]*?\s+)?"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\)\s*)?\("
)
_D_CTRL_KW = frozenset({
    "if", "else", "for", "foreach", "foreach_reverse", "while", "do", "switch",
    "case", "default", "with", "try", "catch", "finally", "return", "throw",
    "assert", "mixin", "pragma", "version", "debug", "extern", "align",
    "deprecated", "invariant", "out", "in", "typeof", "sizeof", "is",
})


def _mask_d_lines(lines: Sequence[str]) -> list[str]:
    """Blank D `//`, `/* */`, nested `/+ +/` comments and `"..."`/`'...'`/`` `...` `` strings."""
    out: list[str] = []
    in_c_blk = False
    nest_depth = 0
    in_raw = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_c_blk:
                q = line.find("*/", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 2 - i))
                    i = q + 2
                    in_c_blk = False
                continue
            if nest_depth > 0:
                if line[i] == "/" and i + 1 < n and line[i + 1] == "+":
                    nest_depth += 1
                    buf.append("  ")
                    i += 2
                elif line[i] == "+" and i + 1 < n and line[i + 1] == "/":
                    nest_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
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
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_c_blk = True
                buf.append("  ")
                i += 2
                continue
            if ch == "/" and i + 1 < n and line[i + 1] == "+":
                nest_depth = 1
                buf.append("  ")
                i += 2
                continue
            if ch == "`":
                in_raw = True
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


_D_ATTR_LINE_RX = re.compile(
    r"^(?:(?:@[A-Za-z_][A-Za-z0-9_]*(?:\([^)]*\))?|"
    r"pure|nothrow|private|public|protected|package|export|static|final|abstract|"
    r"override|inout|ref|scope|const|immutable|shared|synchronized|deprecated(?:\([^)]*\))?|"
    r"extern\s*\([^)]*\)|align\s*\([^)]*\))\s*)+$"
)


def _attach_d_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading D `//`, `/* */`, `/+ +/` comments and standalone attribute/qualifier lines."""
    cur = idx
    in_c = False
    in_nest = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if in_c:
            cur -= 1
            if "/*" in prev:
                in_c = False
            continue
        if in_nest:
            cur -= 1
            if "/+" in prev:
                in_nest = False
            continue
        if not prev:
            break
        if prev.startswith("//"):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_c = True
            continue
        if prev.endswith("+/"):
            cur -= 1
            if "/+" not in prev:
                in_nest = True
            continue
        if _D_ATTR_LINE_RX.match(prev):
            cur -= 1
            continue
        break
    return cur


def extract_d_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """D (`.d`): module/imports, class/struct/interface/union/template containers, functions, methods, unittest, enums/aliases."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_d_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or (ms.endswith(":") and not ms.startswith("case ")) or _D_ATTR_LINE_RX.match(ms):
                i += 1
                continue

            # Module & imports
            if not prefix and _D_IMP_RX.match(ms):
                st = _attach_d_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _D_IMP_RX.match(mj):
                        _, end_idx, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Container: class / struct / interface / union / template
            m = _D_CONT_RX.match(ms)
            if m:
                name = m.group(2)
                st = _attach_d_doc(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                qname = f"{prefix}{name}"
                if has_brace and open_idx >= 0 and end_idx > open_idx + 1 and depth < 4:
                    inner_start = open_idx + 1
                    sub_before = len(events)
                    hdr_idx = len(events)
                    events.append(
                        _mk(
                            lines, path, st, open_idx, "class", unique(qname, i + 1), b,
                            _sig_from_line(lines[i]), container_end_line=end_idx + 1,
                        )
                    )
                    _walk(inner_start, end_idx, f"{qname}.", depth + 1)
                    if len(events) == sub_before + 1:
                        # No nested items found: collapse header into full container span
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "class", events[hdr_idx].event_id.split("::", 1)[1], b, _sig_from_line(lines[i]))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Conditional / linkage / attribute block wrappers (`extern (C++) { ... }`, `version (Posix) { ... }`)
            if _D_WRAP_RX.match(ms) and depth < 4:
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                if has_brace and open_idx >= 0 and end_idx > open_idx + 1:
                    st = _attach_d_doc(lines, i, floor)
                    tag = re.sub(r"\s+", " ", ms.split("{", 1)[0]).strip()[:32] or "block"
                    hdr_id = unique(f"{prefix}{tag}_L{i + 1}", i + 1)
                    hdr_idx = len(events)
                    events.append(
                        _mk(
                            lines, path, st, open_idx, "block", hdr_id, b,
                            _sig_from_line(lines[i]), container_end_line=end_idx + 1,
                        )
                    )
                    before = len(events)
                    _walk(open_idx + 1, end_idx, prefix, depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "block", hdr_id, b, _sig_from_line(lines[i]))
                    floor = end_idx + 1
                    i = floor
                    continue

            # unittest block
            if _D_UNITTEST_RX.match(ms):
                st = _attach_d_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}unittest_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Enum
            me = _D_ENUM_RX.match(ms)
            if me and not re.match(r"^\s*enum\s+[A-Za-z_][A-Za-z0-9_]*\s*=", ms):
                ename = me.group(1) or f"enum_L{i + 1}"
                st = _attach_d_doc(lines, i, floor)
                _, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "class" if has_brace else "const"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{ename}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Alias / pragma / static assert / mixin
            if _D_ALIAS_RX.match(ms):
                st = _attach_d_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                nm = re.search(r"\balias\s+([A-Za-z_][A-Za-z0-9_]*)", ms)
                cname = nm.group(1) if nm else f"decl_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{cname}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Constructor / destructor
            mc = _D_CTOR_RX.match(ms)
            if mc:
                st = _attach_d_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mc.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # Function / method (must have `(` and not start with `=` before `(`)
            mf = _D_FN_RX.match(ms)
            if mf and mf.group(1) not in _D_CTRL_KW and "=" not in ms.split("(", 1)[0]:
                fname = mf.group(1)
                st = _attach_d_doc(lines, i, floor)
                open_idx, end_idx, has_brace = _find_open_brace_or_semi(masked, i, end_lim)
                # Guard against variable initializer calls like `int x = foo(1);` (already excluded by `=`)
                # Also skip pure call statements inside stray blocks if no return type & no brace
                kind = "method" if prefix else "func"
                if has_brace or "=>" in masked[i] or (open_idx < 0 and end_idx >= i):
                    events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{fname}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_idx + 1
                    i = floor
                    continue

            # Fallback top-level or member const/var declaration
            st = _attach_d_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
            id_m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|\[|\{)", ms)
            cname = id_m.group(1) if id_m and id_m.group(1) not in _D_CTRL_KW else f"decl_L{i + 1}"
            events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{cname}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. Odin (.odin)
# =============================================================================

_ODIN_ATTR_PREFIX = r"(?:@(?:[A-Za-z_][A-Za-z0-9_]*|\([^)]*\))\s+)*"
_ODIN_IMP_RX = re.compile(r"^\s*(?:package|import|foreign\s+import)\b")
_ODIN_PROC_RX = re.compile(
    r"^\s*" + _ODIN_ATTR_PREFIX + r"([A-Za-z_][A-Za-z0-9_]*)\s*::\s*(?:#[A-Za-z_]+\s+)*proc\b"
)
_ODIN_TYPE_RX = re.compile(
    r"^\s*" + _ODIN_ATTR_PREFIX + r"([A-Za-z_][A-Za-z0-9_]*)\s*::\s*(?:#[A-Za-z_]+\s+)*(?:distinct\s+)?(struct|union|enum|bit_set|bit_field)\b"
)
_ODIN_FOREIGN_RX = re.compile(r"^\s*(?:foreign\b|when\b)")
_ODIN_CONST_RX = re.compile(r"^\s*" + _ODIN_ATTR_PREFIX + r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:::|:=|:)")


def _mask_nested_c_lines(lines: Sequence[str], *, backtick_raw: bool = True) -> list[str]:
    """Blank `//`, nested `/* ... */` comments, and strings (`"..."`, `'...'`, optional `` `...` ``)."""
    out: list[str] = []
    blk_depth = 0
    in_raw = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if blk_depth > 0:
                if line[i] == "/" and i + 1 < n and line[i + 1] == "*":
                    blk_depth += 1
                    buf.append("  ")
                    i += 2
                elif line[i] == "*" and i + 1 < n and line[i + 1] == "/":
                    blk_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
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
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                blk_depth = 1
                buf.append("  ")
                i += 2
                continue
            if backtick_raw and ch == "`":
                in_raw = True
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


def _attach_at_and_c_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//`, `/* */` comments and `@(...)` / `@ident` attribute lines."""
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
        if prev.startswith("@") and "{" not in prev and ";" not in prev:
            cur -= 1
            continue
        break
    return cur


def _find_odin_decl_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find end line of an Odin declaration (brace/paren/bracket balanced or single statement)."""
    bdepth = 0
    pdepth = 0
    opened_brace = False
    for j in range(start_idx, limit_idx):
        mj = masked[j]
        for ch in mj:
            if ch == "{":
                bdepth += 1
                opened_brace = True
            elif ch == "}":
                bdepth = max(0, bdepth - 1)
            elif ch in "([":
                pdepth += 1
            elif ch in ")]":
                pdepth = max(0, pdepth - 1)
        if bdepth == 0 and pdepth == 0:
            s = mj.strip()
            if opened_brace:
                return j
            # Check if next non-empty line starts a brace block belonging to this header
            if s.endswith(("->", ",", "::", ":=", "=", "\\", "+")) or (
                "proc" in s and "{" not in s and "---" not in s and ";" not in s
            ):
                k = j + 1
                while k < limit_idx and not masked[k].strip():
                    k += 1
                if k < limit_idx and masked[k].lstrip().startswith("{"):
                    continue
                if s.endswith(("->", ",", "::", ":=", "=", "\\", "+")):
                    continue
            return j
    return limit_idx - 1


def extract_odin_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Odin (`.odin`): package/imports, procs, struct/union/enum/bit_set types, foreign/when blocks, constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_nested_c_lines(lines, backtick_raw=True)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}") or (ms.startswith("@") and "::" not in ms and ":=" not in ms and "{" not in ms):
                i += 1
                continue

            if not prefix and _ODIN_IMP_RX.match(ms):
                st = _attach_at_and_c_doc(lines, i, floor)
                end_idx = _find_odin_decl_end(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _ODIN_IMP_RX.match(mj):
                        end_idx = _find_odin_decl_end(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            # `foreign lib { ... }` or `when cond { ... }` container
            if _ODIN_FOREIGN_RX.match(ms) and depth < 3:
                open_idx, end_idx = _find_matching_brace(masked, i, end_lim)
                if open_idx >= 0 and end_idx > open_idx + 1:
                    st = _attach_at_and_c_doc(lines, i, floor)
                    tag = "foreign" if ms.startswith("foreign") else "when"
                    hdr_id = unique(f"{prefix}{tag}_L{i + 1}", i + 1)
                    hdr_idx = len(events)
                    events.append(
                        _mk(
                            lines, path, st, open_idx, "block", hdr_id, b,
                            _sig_from_line(lines[i]), container_end_line=end_idx + 1,
                        )
                    )
                    before = len(events)
                    _walk(open_idx + 1, end_idx, prefix, depth + 1)
                    if len(events) == before:
                        events[hdr_idx] = _mk(lines, path, st, end_idx, "block", hdr_id, b, _sig_from_line(lines[i]))
                    floor = end_idx + 1
                    i = floor
                    continue

            mp = _ODIN_PROC_RX.match(ms)
            if mp:
                st = _attach_at_and_c_doc(lines, i, floor)
                end_idx = _find_odin_decl_end(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}{mp.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mt = _ODIN_TYPE_RX.match(ms)
            if mt:
                st = _attach_at_and_c_doc(lines, i, floor)
                end_idx = _find_odin_decl_end(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{mt.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mc = _ODIN_CONST_RX.match(ms)
            if mc:
                st = _attach_at_and_c_doc(lines, i, floor)
                end_idx = _find_odin_decl_end(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mc.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. WGSL (.wgsl)
# =============================================================================

_WGSL_IMP_RX = re.compile(r"^\s*(?:enable|requires|diagnostic|#import|#define_import_path)\b")
_WGSL_PP_SKIP_RX = re.compile(r"^\s*#\s*(?:if|ifdef|ifndef|else|elif|endif|undef)\b")
_WGSL_STRUCT_RX = re.compile(r"^\s*struct\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_WGSL_FN_RX = re.compile(r"^\s*(?:@[A-Za-z_][A-Za-z0-9_]*(?:\([^)]*\))?\s+)*fn\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_WGSL_DECL_RX = re.compile(
    r"^\s*(?:@[A-Za-z_][A-Za-z0-9_]*(?:\([^)]*\))?\s+)*"
    r"(?:var(?:\s*<[^>]+>)?|const|override|alias|let)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)


def extract_wgsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WGSL (`.wgsl`): enable/imports, `@vertex/@fragment/@compute fn`, `struct`, `var`/`const`/`override`/`alias`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_nested_c_lines(lines, backtick_raw=False)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms or _WGSL_PP_SKIP_RX.match(ms):
            i += 1
            continue
        # Standalone attribute line `@compute`, `@group(0) @binding(1)` -> will attach to next decl
        if ms.startswith("@") and not _WGSL_FN_RX.match(ms) and not _WGSL_DECL_RX.match(ms) and "{" not in ms and ";" not in ms:
            i += 1
            continue

        if _WGSL_IMP_RX.match(ms):
            st = _attach_at_and_c_doc(lines, i, floor)
            end_idx = i if ms.startswith("#") else _find_open_brace_or_semi(masked, i, n)[1]
            j = end_idx + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _WGSL_IMP_RX.match(mj):
                    end_idx = j if mj.startswith("#") else _find_open_brace_or_semi(masked, j, n)[1]
                    j = end_idx + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        ms_struct = _WGSL_STRUCT_RX.match(ms)
        if ms_struct:
            st = _attach_at_and_c_doc(lines, i, floor)
            _, end_idx = _find_matching_brace(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "class", unique(ms_struct.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        ms_fn = _WGSL_FN_RX.match(ms)
        if ms_fn:
            st = _attach_at_and_c_doc(lines, i, floor)
            _, end_idx = _find_matching_brace(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "func", unique(ms_fn.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        ms_decl = _WGSL_DECL_RX.match(ms)
        if ms_decl:
            st = _attach_at_and_c_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(ms_decl.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. GLSL (.glsl, .comp, .vert, .frag)
# =============================================================================

_GLSL_IMP_RX = re.compile(r"^\s*#\s*(?:version|extension|include|pragma)\b")
_GLSL_DEFINE_RX = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_GLSL_PP_SKIP_RX = re.compile(r"^\s*#\s*(?:if|ifdef|ifndef|else|elif|endif|undef|line|error)\b")
_GLSL_STRUCT_RX = re.compile(r"^\s*struct\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_GLSL_LAYOUT_RX = re.compile(r"^\s*layout\s*\(")
_GLSL_GLOBAL_RX = re.compile(
    r"^\s*(?:const|uniform|in|out|inout|shared|buffer|attribute|varying|precision|coherent|"
    r"volatile|restrict|readonly|writeonly|flat|smooth|noperspective|highp|mediump|lowp)\b"
)
_GLSL_FN_RX = re.compile(
    r"^\s*(?:(?:highp|mediump|lowp|precise|invariant|flat|smooth|noperspective|centroid|sample|"
    r"coherent|volatile|restrict|readonly|writeonly)\s+)*"
    r"([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_GLSL_CTRL_KW = frozenset({"if", "else", "for", "while", "do", "switch", "return", "discard", "layout"})


def extract_glsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GLSL (`.glsl`, `.comp`, `.vert`, `.frag`): #version/#extension/#include, structs, layout blocks, functions, #define/uniforms."""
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
        if not ms or _GLSL_PP_SKIP_RX.match(ms):
            i += 1
            continue

        if _GLSL_IMP_RX.match(ms):
            st = _attach_c_doc(lines, i, floor)
            end_idx = i
            j = i + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _GLSL_IMP_RX.match(mj):
                    end_idx = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_idx, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        md = _GLSL_DEFINE_RX.match(ms)
        if md:
            st = _attach_c_doc(lines, i, floor)
            end_idx = i
            while end_idx + 1 < n and lines[end_idx].rstrip().endswith("\\"):
                end_idx += 1
            events.append(_mk(lines, path, st, end_idx, "const", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        m_st = _GLSL_STRUCT_RX.match(ms)
        if m_st:
            st = _attach_c_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "class", unique(m_st.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        if _GLSL_LAYOUT_RX.match(ms):
            st = _attach_c_doc(lines, i, floor)
            _, end_idx, has_brace = _find_open_brace_or_semi(masked, i, n)
            # Extract interface block or uniform/buffer name
            block_txt = " ".join(masked[i : min(end_idx + 1, i + 4)])
            nm = re.search(r"\b(?:buffer|uniform|in|out)\s+([A-Za-z_][A-Za-z0-9_]*)", block_txt)
            if not nm:
                nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*;", masked[end_idx])
            lname = nm.group(1) if nm else f"layout_L{i + 1}"
            kind = "class" if has_brace else "const"
            events.append(_mk(lines, path, st, end_idx, kind, unique(lname, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mf = _GLSL_FN_RX.match(ms)
        if mf and mf.group(1) not in _GLSL_CTRL_KW and mf.group(2) not in _GLSL_CTRL_KW and "=" not in ms.split("(", 1)[0]:
            st = _attach_c_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(2), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        if _GLSL_GLOBAL_RX.match(ms):
            st = _attach_c_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|\[)", ms)
            cname = nm.group(1) if nm else f"global_L{i + 1}"
            events.append(_mk(lines, path, st, end_idx, "const", unique(cname, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. Nix (.nix)
# =============================================================================

_NIX_INHERIT_RX = re.compile(r"^\s*inherit\b")
_NIX_BIND_RX = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_'\"-]*?(?:\.[A-Za-z_][A-Za-z0-9_'\"-]*?)*)\s*=(?!=)"
)
_NIX_LAMBDA_RHS_RX = re.compile(
    r"^\s*(?:[A-Za-z_][A-Za-z0-9_'-]*\s*:\s*|\{[^}]*\}\s*(?:@\s*[A-Za-z_][A-Za-z0-9_'-]*\s*)?:|"
    r"[A-Za-z_][A-Za-z0-9_'-]*\s*@\s*\{)"
)
_NIX_ATTRSET_RHS_RX = re.compile(r"^\s*(?:rec\s+)?\{")
_NIX_TOKEN_RX = re.compile(r"\blet\b|\bin\b|[{}()\[\];]")


def _mask_nix_lines(lines: Sequence[str]) -> list[str]:
    """Blank Nix `#` comments, `/* */` comments, `"..."` strings and `'' ... ''` indented strings.

    Handles `${ ... }` interpolation nesting inside strings so outer braces stay balanced.
    """
    out: list[str] = []
    in_blk = False
    # Stack entries: ("dq", 0) or ("ind", 0) or ("interp", brace_depth)
    stack: list[list[object]] = []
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
            top = stack[-1] if stack else None
            if top is not None and top[0] == "dq":
                if line[i] == "\\" and i + 1 < n:
                    buf.append("  ")
                    i += 2
                elif line[i] == "$" and i + 1 < n and line[i + 1] == "{":
                    stack.append(["interp", 1])
                    buf.append("  ")
                    i += 2
                elif line[i] == '"':
                    stack.pop()
                    buf.append(" ")
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
                continue
            if top is not None and top[0] == "ind":
                if line[i : i + 3] == "'''":
                    buf.append("   ")
                    i += 3
                elif line[i : i + 3] == "''$":
                    buf.append("   ")
                    i += 3
                elif line[i : i + 2] == "''" and i + 2 < n and line[i + 2] == "\\":
                    buf.append("   ")
                    i += 3
                elif line[i : i + 2] == "''":
                    stack.pop()
                    buf.append("  ")
                    i += 2
                elif line[i] == "$" and i + 1 < n and line[i + 1] == "{":
                    stack.append(["interp", 1])
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            # Normal Nix code (or inside `${ ... }` interpolation)
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_blk = True
                buf.append("  ")
                i += 2
                continue
            if ch == '"':
                stack.append(["dq", 0])
                buf.append(" ")
                i += 1
                continue
            if ch == "'" and i + 1 < n and line[i + 1] == "'":
                stack.append(["ind", 0])
                buf.append("  ")
                i += 2
                continue
            if top is not None and top[0] == "interp":
                if ch == "{":
                    top[1] = int(top[1]) + 1
                elif ch == "}":
                    top[1] = int(top[1]) - 1
                    if int(top[1]) == 0:
                        stack.pop()
                buf.append(" ")
                i += 1
                continue
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_nix_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#` and `/* ... */` comments above a Nix binding."""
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
        if prev.startswith("#"):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return cur


def _find_nix_stmt_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find the `;` terminating a Nix binding at depth 0 (accounting for `{}`/`()`/`[]` and `let ... in`)."""
    bdepth = 0
    let_depth = 0
    for j in range(start_idx, limit_idx):
        for m in _NIX_TOKEN_RX.finditer(masked[j]):
            tok = m.group(0)
            if tok in "{([":
                bdepth += 1
            elif tok in "})]":
                bdepth = max(0, bdepth - 1)
            elif tok == "let":
                let_depth += 1
            elif tok == "in":
                let_depth = max(0, let_depth - 1)
            elif tok == ";" and bdepth == 0 and let_depth == 0:
                return j
    return limit_idx - 1


def _find_nix_let_in(masked: Sequence[str], let_idx: int, limit_idx: int) -> int:
    """Find the line containing the matching `in` for a `let` at `let_idx`."""
    bdepth = 0
    let_depth = 0
    for j in range(let_idx, limit_idx):
        for m in _NIX_TOKEN_RX.finditer(masked[j]):
            tok = m.group(0)
            if tok in "{([":
                bdepth += 1
            elif tok in "})]":
                bdepth = max(0, bdepth - 1)
            elif tok == "let" and bdepth == 0:
                let_depth += 1
            elif tok == "in" and bdepth == 0:
                let_depth -= 1
                if let_depth == 0:
                    return j
    return limit_idx - 1


def extract_nix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Nix (`.nix`): module lambda header, `let ... in` bindings, top-level & nested attrset bindings, `inherit`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_nix_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_bindings(start_i: int, end_lim: int, prefix: str, depth: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", "};", "in", "rec {", ");"):
                i += 1
                continue

            # `inherit ...;`
            if _NIX_INHERIT_RX.match(ms):
                st = _attach_nix_doc(lines, i, floor)
                end_idx = _find_nix_stmt_end(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _NIX_INHERIT_RX.match(mj):
                        end_idx = _find_nix_stmt_end(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_idx, "imports", unique(f"{prefix}inherit", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mb = _NIX_BIND_RX.match(ms)
            if mb:
                name = mb.group(1)
                st = _attach_nix_doc(lines, i, floor)
                end_idx = _find_nix_stmt_end(masked, i, end_lim)
                rhs = ms[mb.end() :].strip()
                if not rhs and i + 1 <= end_idx:
                    rhs = masked[i + 1].strip()
                qname = f"{prefix}{name}"
                # Container attrset if large (> 24 lines) and starts with `{` or `rec {`
                if depth < 2 and end_idx - i >= 24 and _NIX_ATTRSET_RHS_RX.match(rhs):
                    open_idx, close_idx = _find_matching_brace(masked, i, end_idx + 1)
                    if open_idx >= 0 and close_idx > open_idx + 2:
                        hdr_id = unique(qname, i + 1)
                        hdr_idx = len(events)
                        events.append(
                            _mk(
                                lines, path, st, open_idx, "class", hdr_id, b,
                                _sig_from_line(lines[i]), container_end_line=end_idx + 1,
                            )
                        )
                        before = len(events)
                        _walk_bindings(open_idx + 1, close_idx, f"{qname}.", depth + 1)
                        if len(events) == before:
                            events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                        floor = end_idx + 1
                        i = floor
                        continue
                kind = "func" if _NIX_LAMBDA_RHS_RX.match(rhs) else ("class" if _NIX_ATTRSET_RHS_RX.match(rhs) else "const")
                events.append(_mk(lines, path, st, end_idx, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    # Walk top-level module wrapper: optional `{ args }:` lambda header, optional `let ... in`, then body `{ ... }`
    i = 0
    floor = 0
    while i < n and not masked[i].strip():
        i += 1
    if i >= n:
        return ()

    # Consume outer lambda parameter list(s) ending with `:` (e.g., `{ lib, pkgs, ... }:` or `lib:`)
    lam_start = i
    found_lam = False
    if masked[i].lstrip().startswith("{") or re.match(r"^\s*[A-Za-z_][A-Za-z0-9_'-]*\s*(?:@|:)", masked[i]):
        # Check if there's a `:` at depth 0 right after `{ ... }` or identifier
        bdepth = 0
        j = i
        scan_lim = min(n, i + 40)
        while j < scan_lim:
            mj = masked[j]
            for idx_c, ch in enumerate(mj):
                if ch in "{([":
                    bdepth += 1
                elif ch in "})]":
                    bdepth = max(0, bdepth - 1)
                elif ch == ":" and bdepth == 0:
                    # Emit module header event
                    st = _attach_nix_doc(lines, lam_start, floor)
                    events.append(_mk(lines, path, st, j, "func", unique("module_args", lam_start + 1), b, _sig_from_line(lines[lam_start])))
                    floor = j + 1
                    i = floor
                    found_lam = True
                    break
                elif ch == ";" and bdepth == 0:
                    j = scan_lim
                    break
            if found_lam:
                break
            j += 1

    # Consume any `with ...;` or `let ... in` blocks before main attrset
    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue
        if re.match(r"^with\b", ms):
            st = _attach_nix_doc(lines, i, floor)
            end_idx = _find_nix_stmt_end(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "imports", unique(f"with_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue
        if re.match(r"^let\b", ms):
            in_idx = _find_nix_let_in(masked, i, n)
            st = _attach_nix_doc(lines, i, floor)
            hdr_id = unique(f"let_L{i + 1}", i + 1)
            hdr_idx = len(events)
            events.append(_mk(lines, path, st, i, "block", hdr_id, b, _sig_from_line(lines[i]), container_end_line=in_idx + 1))
            before = len(events)
            _walk_bindings(i + 1, in_idx, "let.", depth=0)
            if len(events) == before:
                events[hdr_idx] = _mk(lines, path, st, in_idx, "block", hdr_id, b, _sig_from_line(lines[i]))
            floor = in_idx + 1
            # If the `in` line itself opens `{` (e.g. `in {` or `in rec {`), step into it from `in_idx`!
            in_tail = masked[in_idx].split("in", 1)[-1]
            if "{" in in_tail:
                open_idx, close_idx = _find_matching_brace(masked, in_idx, n)
                if open_idx >= 0 and close_idx > open_idx + 1:
                    _walk_bindings(open_idx + 1, close_idx, "", depth=0)
                    floor = close_idx + 1
                    i = floor
                    continue
            i = floor
            continue
        if _NIX_ATTRSET_RHS_RX.match(ms):
            open_idx, close_idx = _find_matching_brace(masked, i, n)
            if open_idx >= 0 and close_idx > open_idx + 1:
                st = _attach_nix_doc(lines, i, floor)
                hdr_id = unique(f"attrs_L{i + 1}", i + 1)
                hdr_idx = len(events)
                events.append(_mk(lines, path, st, open_idx, "class", hdr_id, b, _sig_from_line(lines[i]), container_end_line=close_idx + 1))
                before = len(events)
                _walk_bindings(open_idx + 1, close_idx, "", depth=0)
                if len(events) == before:
                    events[hdr_idx] = _mk(lines, path, st, close_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
                floor = close_idx + 1
                i = floor
                continue
        # Fallback expression (e.g. single function call returning a derivation/attrset)
        st = _attach_nix_doc(lines, i, floor)
        events.append(_mk(lines, path, st, n - 1, "func" if found_lam else "const", unique("body", i + 1), b, _sig_from_line(lines[i])))
        break

    return tuple(events)


# =============================================================================
# 6. HCL / Terraform (.tf, .hcl)
# =============================================================================

_HCL_BLOCK_RX = re.compile(
    r'^\s*([A-Za-z_][A-Za-z0-9_-]*)(?:\s+"([^"]+)")?(?:\s+"([^"]+)")?\s*\{'
)
_HCL_ASSIGN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*=(?!=)")
_HCL_HEREDOC_RX = re.compile(r"<<-?\s*([A-Za-z_][A-Za-z0-9_]*)\s*$")
_HCL_IMP_KINDS = frozenset({"terraform", "provider", "required_providers"})


def _mask_hcl_lines(lines: Sequence[str]) -> list[str]:
    """Blank HCL `#`, `//`, `/* */` comments, `"..."` strings, and `<<EOF`/`<<-EOF` heredocs."""
    out: list[str] = []
    in_blk = False
    heredoc_tag: str | None = None
    for line in lines:
        if heredoc_tag is not None:
            if line.strip() == heredoc_tag:
                heredoc_tag = None
            out.append(" " * len(line))
            continue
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
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_blk = True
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
            if ch == "<" and i + 1 < n and line[i + 1] == "<":
                hm = _HCL_HEREDOC_RX.match(line[i:])
                if hm:
                    heredoc_tag = hm.group(1)
                    buf.append(" " * (n - i))
                    break
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return out


def _attach_hcl_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `#`, `//`, and `/* ... */` comments above an HCL block/attribute."""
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
        if prev.startswith(("#", "//")):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return cur


def _find_hcl_expr_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find end line of an HCL `key = expr` attribute (balanced `{}`/`[]`/`()`)."""
    depth = 0
    for j in range(start_idx, limit_idx):
        for ch in masked[j]:
            if ch in "{[(":
                depth += 1
            elif ch in "}])":
                depth = max(0, depth - 1)
        if depth == 0:
            # Also handle trailing `?` or `:` ternary continuations
            s = masked[j].strip()
            if s.endswith(("?", ":", "&&", "||", "+", ",")):
                continue
            return j
    return limit_idx - 1


def extract_hcl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """HCL / Terraform (`.tf`, `.hcl`): resource/data/module/variable/output/locals/provider/terraform blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_hcl_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_locals(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}"):
                i += 1
                continue
            ma = _HCL_ASSIGN_RX.match(ms)
            if ma:
                st = _attach_hcl_doc(lines, i, floor)
                end_idx = _find_hcl_expr_end(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{ma.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue
            i += 1

    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}"):
            i += 1
            continue

        # Match block header against raw line (labels are quoted strings masked out in `masked`)
        raw_strip = lines[i].strip()
        mb = _HCL_BLOCK_RX.match(raw_strip)
        if mb and "{" in masked[i]:
            btype, lbl1, lbl2 = mb.group(1), mb.group(2), mb.group(3)
            st = _attach_hcl_doc(lines, i, floor)
            open_idx, end_idx = _find_matching_brace(masked, i, n)
            parts = [btype] + [p for p in (lbl1, lbl2) if p]
            name = ".".join(parts)
            kind = "imports" if btype in _HCL_IMP_KINDS else "class"
            if btype == "locals" and open_idx >= 0 and end_idx - open_idx >= 16:
                hdr_id = unique(name, i + 1)
                hdr_idx = len(events)
                events.append(
                    _mk(
                        lines, path, st, open_idx, "class", hdr_id, b,
                        _sig_from_line(lines[i]), container_end_line=end_idx + 1,
                    )
                )
                before = len(events)
                _walk_locals(open_idx + 1, end_idx, f"{hdr_id}.")
                if len(events) == before:
                    events[hdr_idx] = _mk(lines, path, st, end_idx, "class", hdr_id, b, _sig_from_line(lines[i]))
            else:
                events.append(_mk(lines, path, st, end_idx, kind, unique(name, i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        ma = _HCL_ASSIGN_RX.match(ms)
        if ma:
            st = _attach_hcl_doc(lines, i, floor)
            end_idx = _find_hcl_expr_end(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(ma.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)
