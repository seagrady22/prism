"""Skeleton extractors for Tier-9 universal OSS languages (stdlib only):
Solidity (`.sol`), SystemVerilog/Verilog (`.sv`, `.svh`, `.v`), and Nim (`.nim`, `.nims`).

Expands Prism v5.6 to 33 universal languages alongside `prism/skeleton.py` (9),
`prism/lang_jvm_clr.py` (6), `prism/lang_script_sci.py` (6),
`prism/lang_polyglot_ext.py` (8), and `prism/lang_whitepaper.py` (1).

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
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    ev as _ev,
    make_unique as _make_unique,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_solidity_skeleton",
    "extract_systemverilog_skeleton",
    "extract_nim_skeleton",
    "extract_lisp_skeleton",
    "extract_groovy_skeleton",
    "extract_fsharp_skeleton",
]


def _mask_c_like_lines(lines: Sequence[str]) -> list[str]:
    """Blank `//`, `/* ... */` comments and `'...'`/`\"...\"` strings while preserving exact line count."""
    out: list[str] = []
    in_block = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_block:
                q = line.find("*/", i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 2 - i))
                    i = q + 2
                    in_block = False
                continue
            ch = line[i]
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                buf.append(" " * (n - i))
                break
            if ch == "/" and i + 1 < n and line[i + 1] == "*":
                in_block = True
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


def _attach_c_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach contiguous leading `///`, `//`, or `/* ... */` comment lines above `idx`."""
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if in_blk:
            cur -= 1
            if "/*" in prev:
                in_blk = False
            continue
        if prev.startswith("//"):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return cur


def _find_brace_or_semi(masked: Sequence[str], start_idx: int, limit_idx: int) -> tuple[int, bool]:
    """Scan from `start_idx` for a brace-delimited `{ ... }` block or `;`-terminated statement.

    Returns `(end_idx, has_brace)`.
    """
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
                    return (j, True)
            elif ch == ";" and not opened:
                return (j, False)
    return (limit_idx - 1, opened)


# =============================================================================
# 1. Solidity (.sol)
# =============================================================================

_SOL_IMP_RX = re.compile(r"^\s*(?:pragma|import)\b")
_SOL_CONTAINER_RX = re.compile(r"^\s*(?:abstract\s+)?(contract|interface|library)\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_SOL_FUNC_RX = re.compile(
    r"^\s*(function\s+([A-Za-z_][A-Za-z0-9_]*)|modifier\s+([A-Za-z_][A-Za-z0-9_]*)|constructor\b|fallback\b|receive\b)"
)
_SOL_STRUCT_RX = re.compile(r"^\s*(struct|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_SOL_DECL_RX = re.compile(r"^\s*(event|error|type|using)\s+([A-Za-z_][A-Za-z0-9_.*]*)")
_SOL_STATE_RX = re.compile(
    r"^\s*(?:mapping\s*\(|[A-Za-z_][A-Za-z0-9_.\[\]]*\s+(?:public|private|internal|constant|immutable|override|transient)\b)"
)
_SOL_STATE_NAME_RX = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;)")


def extract_solidity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Solidity (.sol): pragma/import headers, contract/interface/library containers, functions, modifiers, structs, events, errors."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";"):
                i += 1
                continue

            if not prefix and _SOL_IMP_RX.match(ms):
                st = _attach_c_doc(lines, i, floor)
                end_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _SOL_IMP_RX.match(mj):
                        end_idx, _ = _find_brace_or_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_ctr = _SOL_CONTAINER_RX.match(ms)
            if m_ctr:
                cname = m_ctr.group(2)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_c_doc(lines, i, floor)
                close_idx, has_brace = _find_brace_or_semi(masked, i, end_lim)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if has_brace and close_idx > i + 1:
                    # Find the line with the opening `{`
                    open_l = i
                    while open_l < close_idx and "{" not in masked[open_l]:
                        open_l += 1
                    if open_l + 1 < close_idx:
                        _walk(open_l + 1, close_idx, full_name)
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

            m_fn = _SOL_FUNC_RX.match(ms)
            if m_fn:
                head = m_fn.group(1)
                fname = m_fn.group(2) or m_fn.group(3) or head.split()[0]
                full_name = f"{prefix}.{fname}" if prefix else fname
                kind = "method" if prefix else "func"
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_st = _SOL_STRUCT_RX.match(ms)
            if m_st:
                sname = m_st.group(2)
                full_name = f"{prefix}.{sname}" if prefix else sname
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_d = _SOL_DECL_RX.match(ms)
            if m_d:
                dname = m_d.group(2)
                full_name = f"{prefix}.{dname}" if prefix else dname
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            if prefix and _SOL_STATE_RX.match(ms):
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                # Extract variable name before `=` or `;`
                stmt = " ".join(masked[k] for k in range(i, min(close_idx + 1, i + 4)))
                mn = _SOL_STATE_NAME_RX.search(stmt)
                vname = mn.group(1) if mn else f"state@L{i + 1}"
                full_name = f"{prefix}.{vname}"
                kind = "block" if (close_idx - first + 1) > 180 else "const"
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. SystemVerilog / Verilog (.sv, .svh, .v)
# =============================================================================

_SV_IMP_RX = re.compile(r"^\s*(?:`include|`timescale|import)\b")
_SV_MOD_RX = re.compile(r"^\s*(?:virtual\s+)?(module|interface|package|program|class)\s+(?:automatic\s+|static\s+)?([A-Za-z_][A-Za-z0-9_$]*)\b")
_SV_FUNC_RX = re.compile(
    r"^\s*(?:(?:virtual|static|automatic|local|protected|extern|pure)\s+)*(function|task)\s+"
    r"(?:(?:automatic|static)\s+)?(?:[A-Za-z0-9_:$]+\s*(?:\[[^\]]*\]\s*)?)?([A-Za-z_][A-Za-z0-9_$]*)\s*(?:\(|;)"
)
_SV_ALWAYS_RX = re.compile(r"^\s*(always_ff|always_comb|always_latch|always|initial|final)\b")
_SV_GEN_RX = re.compile(r"^\s*generate\b")
_SV_TYPEDEF_RX = re.compile(r"^\s*typedef\b")
_SV_PARAM_RX = re.compile(r"^\s*(?:localparam|parameter|`define)\s+(?:(?:logic|bit|int|integer|string|real|type|signed|unsigned|[A-Za-z0-9_:$]+)(?:\s*\[[^\]]*\]\s*|\s+))*([A-Za-z_][A-Za-z0-9_$]*)")
_SV_ASSIGN_RX = re.compile(r"^\s*assign\s+([A-Za-z_][A-Za-z0-9_$.\[\]]*)")
_SV_SIG_RX = re.compile(r"^\s*(?:logic|wire|reg|bit|int|integer|byte|shortint|longint|tri|[a-z][A-Za-z0-9_]*_(?:e|t|pkg::[A-Za-z0-9_]+))\b")
_SV_INST_RX = re.compile(r"^\s*([a-z][A-Za-z0-9_]*)\s*(?:#\s*\(|([a-z][A-Za-z0-9_]*)\s*\()")
_SV_NON_INST_KW = frozenset({"if", "else", "for", "while", "case", "casex", "casez", "unique", "priority", "begin", "end", "return", "assert", "assume", "cover", "for"})
_SV_BEGIN_RX = re.compile(r"\bbegin\b")
_SV_END_RX = re.compile(r"\bend\b")
_SV_LABEL_RX = re.compile(r"\bbegin\s*:\s*([A-Za-z_][A-Za-z0-9_]*)")


def _find_sv_end_kw(masked: Sequence[str], start_idx: int, limit_idx: int, open_kw: str, close_kw: str) -> int:
    open_rx = re.compile(rf"\b{open_kw}\b")
    close_rx = re.compile(rf"\b{close_kw}\b")
    depth = 0
    for j in range(start_idx, limit_idx):
        s = masked[j]
        depth += len(open_rx.findall(s)) - len(close_rx.findall(s))
        if j >= start_idx and depth <= 0:
            return j
    return limit_idx - 1


def _find_sv_stmt_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    """Find the end of a SystemVerilog `always*` / `initial` block (either `begin ... end` or single `;` stmt)."""
    depth = 0
    saw_begin = False
    for j in range(start_idx, limit_idx):
        s = masked[j]
        b_cnt = len(_SV_BEGIN_RX.findall(s))
        e_cnt = len(_SV_END_RX.findall(s))
        if b_cnt:
            saw_begin = True
        depth += b_cnt - e_cnt
        if saw_begin:
            if depth <= 0:
                return j
        elif ";" in s:
            return j
    return limit_idx - 1


def extract_systemverilog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SystemVerilog/Verilog (.sv/.svh/.v): modules/packages/interfaces/classes, functions/tasks, always_ff/always_comb, typedefs, params."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if _SV_IMP_RX.match(ms):
                st = _attach_c_doc(lines, i, floor)
                end_idx = i
                j = i + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _SV_IMP_RX.match(mj):
                        end_idx = j
                        j += 1
                        continue
                    break
                ename = f"{prefix}.imports" if prefix else "imports"
                events.append(_ev(path, unique(ename, st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_mod = _SV_MOD_RX.match(ms)
            if m_mod:
                kw, mname = m_mod.group(1), m_mod.group(2)
                close_kw = f"end{kw}"
                full_name = f"{prefix}.{mname}" if prefix else mname
                first = _attach_c_doc(lines, i, floor)
                close_idx = _find_sv_end_kw(masked, i, end_lim, kw, close_kw)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                # Find end of module port/parameter header `;` before recursing into body
                body_start = i
                while body_start < close_idx and ";" not in masked[body_start]:
                    body_start += 1
                if body_start + 1 < close_idx:
                    _walk(body_start + 1, close_idx, full_name)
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

            m_fn = _SV_FUNC_RX.match(ms)
            if m_fn:
                kw, fname = m_fn.group(1), m_fn.group(2)
                full_name = f"{prefix}.{fname}" if prefix else fname
                kind = "method" if prefix else "func"
                first = _attach_c_doc(lines, i, floor)
                if ms.startswith(("extern ", "pure ")):
                    close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                else:
                    close_idx = _find_sv_end_kw(masked, i, end_lim, kw, f"end{kw}")
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_alw = _SV_ALWAYS_RX.match(ms)
            if m_alw:
                kw = m_alw.group(1)
                first = _attach_c_doc(lines, i, floor)
                close_idx = _find_sv_stmt_end(masked, i, end_lim)
                # Prefer explicit `begin : block_label` name when present
                ml = _SV_LABEL_RX.search(" ".join(masked[i : min(close_idx + 1, i + 3)]))
                bname = ml.group(1) if ml else f"{kw}@L{i + 1}"
                full_name = f"{prefix}.{bname}" if prefix else bname
                events.append(_ev(path, unique(full_name, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            if _SV_GEN_RX.match(ms):
                first = _attach_c_doc(lines, i, floor)
                close_idx = _find_sv_end_kw(masked, i, end_lim, "generate", "endgenerate")
                full_name = f"{prefix}.generate@L{i + 1}" if prefix else f"generate@L{i + 1}"
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            if _SV_TYPEDEF_RX.match(ms):
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                # Ensure trailing `;` after `typedef struct { ... } name_t;`
                if ";" not in masked[close_idx]:
                    while close_idx + 1 < end_lim and ";" not in masked[close_idx]:
                        close_idx += 1
                tail = masked[close_idx].split(";", 1)[0].strip()
                tname = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", tail)
                sym = tname[-1] if tname else f"typedef@L{i + 1}"
                full_name = f"{prefix}.{sym}" if prefix else sym
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_p = _SV_PARAM_RX.match(ms)
            if m_p:
                pname = m_p.group(1)
                full_name = f"{prefix}.{pname}" if prefix else pname
                first = _attach_c_doc(lines, i, floor)
                if ms.startswith("`define"):
                    close_idx = i
                    while close_idx + 1 < end_lim and lines[close_idx].rstrip().endswith("\\"):
                        close_idx += 1
                else:
                    close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                kind = "block" if (close_idx - first + 1) > 180 else "const"
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_as = _SV_ASSIGN_RX.match(ms)
            if m_as:
                aname = m_as.group(1)
                full_name = f"{prefix}.assign_{aname}" if prefix else f"assign_{aname}"
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                kind = "block" if (close_idx - first + 1) > 180 else "const"
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            if prefix and _SV_SIG_RX.match(ms):
                first = _attach_c_doc(lines, i, floor)
                close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                j = close_idx + 1
                while j < end_lim and (close_idx - first + 1) < 120:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _SV_SIG_RX.match(mj) and not _SV_FUNC_RX.match(mj):
                        close_idx, _ = _find_brace_or_semi(masked, j, end_lim)
                        j = close_idx + 1
                        continue
                    break
                full_name = f"{prefix}.signals@L{first + 1}"
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            if prefix:
                m_inst = _SV_INST_RX.match(ms)
                if m_inst and m_inst.group(1) not in _SV_NON_INST_KW:
                    first = _attach_c_doc(lines, i, floor)
                    close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                    inst_name = m_inst.group(2) or m_inst.group(1)
                    full_name = f"{prefix}.{inst_name}"
                    events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                    floor = close_idx + 1
                    i = close_idx + 1
                    continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Nim (.nim, .nims)
# =============================================================================

_NIM_IMP_RX = re.compile(r"^(?:import|from|include|export)\b")
_NIM_PROC_RX = re.compile(
    r"^(proc|func|method|iterator|macro|template|converter)\s+(`[^`]+`|[A-Za-z_][A-Za-z0-9_]*)\*?"
)
_NIM_TYPE_BLK_RX = re.compile(r"^type\b")
_NIM_CONST_BLK_RX = re.compile(r"^(const|let|var)\b")
_NIM_WHEN_RX = re.compile(r"^(when|static)\b")
_NIM_TYPE_ITEM_RX = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_]*)\*?(?:\[[^\]]*\])?(?:\s*\{\.[^}]*\.\})?\s*=")


def _mask_nim_lines(lines: Sequence[str]) -> list[str]:
    """Blank `#` line comments, nested `#[ ... ]#` block comments, triple `\"\"\"...\"\"\"` and quoted strings."""
    out: list[str] = []
    block_depth = 0
    in_triple = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_triple:
                q = line.find('"""', i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 3 - i))
                    i = q + 3
                    in_triple = False
                continue
            if block_depth > 0:
                if line.startswith("#[", i):
                    block_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("]#", i):
                    block_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            if line.startswith("#[", i):
                block_depth = 1
                buf.append("  ")
                i += 2
                continue
            if line[i] == "#":
                buf.append(" " * (n - i))
                break
            if line.startswith('"""', i):
                in_triple = True
                buf.append("   ")
                i += 3
                continue
            if line[i] == '"':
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
            if line[i] == "'":
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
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
            buf.append(line[i])
            i += 1
        out.append("".join(buf))
    return out


def _nim_indented_end(lines: Sequence[str], masked: Sequence[str], start_idx: int, limit_idx: int, base_ind: int) -> int:
    """Scan an indentation-scoped Nim block starting at `start_idx` (indent `base_ind`)."""
    last_code = start_idx
    for j in range(start_idx + 1, limit_idx):
        raw = lines[j]
        if not raw.strip():
            continue
        cur_ind = len(raw) - len(raw.lstrip())
        ms = masked[j].strip()
        if cur_ind <= base_ind and ms:
            # Multi-line Nim signature closing line at col 0 (`): ReturnType {.async.} =`) continues the proc!
            if ms[0] in (")", "]", "}"):
                last_code = j
                continue
            return last_code
        if cur_ind > base_ind:
            last_code = j
    return last_code


def extract_nim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Nim (.nim/.nims): imports, proc/func/method/iterator/macro/template/converter, type sections, const/let/var sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_nim_lines(lines)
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
        ind = len(lines[i]) - len(lines[i].lstrip())
        if ind != 0:
            i += 1
            continue

        if _NIM_IMP_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _nim_indented_end(lines, masked, i, n, 0)
            j = end_idx + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if (len(lines[j]) - len(lines[j].lstrip())) == 0 and _NIM_IMP_RX.match(mj):
                    end_idx = _nim_indented_end(lines, masked, j, n, 0)
                    j = end_idx + 1
                    continue
                break
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_proc = _NIM_PROC_RX.match(ms)
        if m_proc:
            pname = m_proc.group(2).strip("`")
            first = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _nim_indented_end(lines, masked, i, n, 0)
            events.append(_ev(path, unique(pname, first + 1), "func", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        if _NIM_TYPE_BLK_RX.match(ms):
            first = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _nim_indented_end(lines, masked, i, n, 0)
            # Split multi-type sections into individual type events when indented definitions exist
            item_starts: list[tuple[int, str]] = []
            item_ind: int | None = None
            for k in range(i + 1, end_idx + 1):
                if not masked[k].strip():
                    continue
                ci = len(lines[k]) - len(lines[k].lstrip())
                if item_ind is None and ci > 0:
                    item_ind = ci
                if item_ind is not None and ci == item_ind:
                    mt = _NIM_TYPE_ITEM_RX.match(masked[k])
                    if mt:
                        item_starts.append((k, mt.group(1)))
            if len(item_starts) >= 2:
                hdr_end = max(first + 1, item_starts[0][0])
                events.append(_ev(path, unique("type", first + 1), "class", first + 1, hdr_end, _sig_from_line(lines[i]), lines, band or "TYPES", container_end_line=end_idx + 1))
                for idx_t, (tk, tname) in enumerate(item_starts):
                    next_lim = item_starts[idx_t + 1][0] if idx_t + 1 < len(item_starts) else end_idx + 1
                    t_end = next_lim - 1
                    while t_end > tk and not lines[t_end].strip():
                        t_end -= 1
                    events.append(_ev(path, unique(tname, tk + 1), "class", tk + 1, t_end + 1, _sig_from_line(lines[tk]), lines, band or "TYPES"))
            else:
                tname = item_starts[0][1] if item_starts else f"type@L{i + 1}"
                events.append(_ev(path, unique(tname, first + 1), "class", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_c = _NIM_CONST_BLK_RX.match(ms)
        if m_c:
            ckw = m_c.group(1)
            first = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _nim_indented_end(lines, masked, i, n, 0)
            span_len = end_idx - first + 1
            kind = "block" if span_len > 180 else "const"
            events.append(_ev(path, unique(ckw, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_w = _NIM_WHEN_RX.match(ms)
        if m_w:
            wkw = m_w.group(1)
            first = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _nim_indented_end(lines, masked, i, n, 0)
            events.append(_ev(path, unique(wkw, first + 1), "block", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        # Top-level Nim macro/DSL block (e.g. Jester `routes:`, `test "...":`)
        m_dsl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\b.*:\s*$", ms)
        if m_dsl and not lines[i][0].isspace():
            first = _attach_leading_comments(lines, i, floor, ("#",))
            end_idx = _nim_indented_end(lines, masked, i, n, 0)
            if end_idx > i:
                events.append(_ev(path, unique(m_dsl.group(1), first + 1), "block", first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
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
                events.append(_ev(path, unique(f"nim_doc_p{part}" if n > 180 else "nim_doc", cur + 1), "doc", cur + 1, ce + 1, _sig_from_line(sig), lines, b))
                cur, part = ce + 1, part + 1

    return tuple(events)


# =============================================================================
# 4. Lisp / Scheme / Emacs Lisp / Racket (.lisp, .scm, .ss, .el, .rkt)
# =============================================================================

_LISP_HEAD_RX = re.compile(r"^\s*\(\s*([A-Za-z0-9_.*+!?/<>=:-]+)\s*(.*)$")
_LISP_SYM_RX = re.compile(r"\(?\s*([A-Za-z0-9_.*+!?/<>=:-]+)")
_LISP_IMP_FORMS = frozenset({"require", "provide", "import", "export", "library", "module", "in-package", "defpackage", "use-package", "#lang"})
_LISP_FUNC_FORMS = frozenset({
    "defun", "defun*", "defmacro", "defsubst", "defgeneric", "defmethod", "defadvice",
    "define", "define-syntax", "define-syntax-rule", "define-macro", "define-record-type",
    "define/contract", "define/public", "define/override", "define-values", "cl-defun", "cl-defmethod",
    "def-ir1-translator", "defoptimizer", "deftransform", "define-vop", "defknown",
})
_LISP_CLASS_FORMS = frozenset({"defstruct", "defclass", "deftype", "define-condition", "defgroup", "cl-defstruct", "struct", "class"})
_LISP_CONST_FORMS = frozenset({"defvar", "defparameter", "defconstant", "defcustom", "defface", "defconst", "define-constant"})


def _mask_lisp_lines(lines: Sequence[str]) -> list[str]:
    """Blank `;` line comments, `#| ... |#` nested block comments, `"..."` strings, and `#\\x`/`?\\x` char literals."""
    out: list[str] = []
    block_depth = 0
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
            if block_depth > 0:
                if line.startswith("#|", i):
                    block_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("|#", i):
                    block_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            ch = line[i]
            if ch == ";":
                buf.append(" " * (n - i))
                break
            if line.startswith("#|", i):
                block_depth = 1
                buf.append("  ")
                i += 2
                continue
            if ch == "#" and i + 2 < n and line[i + 1] == "\\":
                # Common Lisp / Scheme / Racket `#\(` / `#\"` char literal
                j = i + 3
                while j < n and line[j].isalnum():
                    j += 1
                buf.append(" " * (j - i))
                i = j
                continue
            if ch == "?" and i + 1 < n and (line[i + 1] == "\\" or line[i + 1] in '()";'):
                # Emacs Lisp `?\(` / `?"` / `?(` char literal
                step = 3 if (line[i + 1] == "\\" and i + 2 < n) else 2
                buf.append(" " * step)
                i += step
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


def extract_lisp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Lisp / Scheme / Emacs Lisp / Racket (.lisp/.scm/.ss/.el/.rkt): top-level S-exp defs, macros, structs, requires."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_lisp_lines(lines)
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
        if lines[i].startswith("#lang "):
            first = _attach_leading_comments(lines, i, floor, (";",))
            events.append(_ev(path, unique("imports", first + 1), "imports", first + 1, i + 1, _sig_from_line(lines[i]), lines, b))
            floor = i + 1
            i += 1
            continue
        if not lines[i].startswith("("):
            i += 1
            continue
        first = _attach_leading_comments(lines, i, floor, (";",))
        depth = 0
        opened = False
        end_idx = i
        for j in range(i, n):
            for ch in masked[j]:
                if ch == "(":
                    opened = True
                    depth += 1
                elif ch == ")" and opened:
                    depth -= 1
                    if depth == 0:
                        end_idx = j
                        break
            if opened and depth == 0:
                end_idx = j
                break
            end_idx = j

        m_h = _LISP_HEAD_RX.match(lines[i])
        form = (m_h.group(1) if m_h else "form").lower()
        rest = m_h.group(2) if m_h else ""
        m_sym = _LISP_SYM_RX.match(rest.strip())
        if not m_sym and i + 1 <= end_idx:
            m_sym = _LISP_SYM_RX.match(lines[i + 1].strip())
        sym = m_sym.group(1) if m_sym else f"{form}@L{i + 1}"
        span_len = end_idx - first + 1

        if form in _LISP_IMP_FORMS:
            kind, name, ev_b = "imports", ("imports" if form in ("require", "import", "in-package") else sym), b
        elif form in _LISP_FUNC_FORMS or form.startswith(("def", "define")):
            if form in _LISP_CLASS_FORMS:
                kind, name, ev_b = "class", sym, band or "TYPES"
            elif form in _LISP_CONST_FORMS:
                kind, name, ev_b = ("block" if span_len > 180 else "const"), sym, b
            else:
                kind, name, ev_b = ("method" if "method" in form else "func"), sym, b
        elif form in _LISP_CLASS_FORMS:
            kind, name, ev_b = "class", sym, band or "TYPES"
        else:
            kind, name, ev_b = "block", f"{form}:{sym}" if sym != form else form, b

        events.append(_ev(path, unique(name, first + 1), kind, first + 1, end_idx + 1, _sig_from_line(lines[i]), lines, ev_b))
        floor = end_idx + 1
        i = end_idx + 1

    return tuple(events)


# =============================================================================
# 5. Groovy (.groovy, .gradle)
# =============================================================================

_GRV_IMP_RX = re.compile(r"^\s*(?:package|import)\b")
_GRV_CLS_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed)\s+)*"
    r"(class|interface|trait|enum|record)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
_GRV_METH_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|static|final|abstract|synchronized|override|default)\s+)*"
    r"(?:<[^>]+>\s+)?"
    r"(?:def|[A-Za-z_][A-Za-z0-9_.<>,\s\[\]?]*)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_GRV_NON_METH = frozenset({"if", "for", "while", "switch", "catch", "synchronized", "return", "throw", "new", "assert", "else"})


def _attach_groovy_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    in_blk = False
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if in_blk:
            cur -= 1
            if "/*" in prev:
                in_blk = False
            continue
        if prev.startswith(("//", "@")):
            cur -= 1
            continue
        if prev.endswith("*/"):
            cur -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return cur


def extract_groovy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Groovy (.groovy/.gradle): package/imports, class/interface/trait/enum containers, and typed/def methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or ms.startswith("@"):
                i += 1
                continue

            if not prefix and _GRV_IMP_RX.match(ms):
                st = _attach_groovy_doc(lines, i, floor)
                end_idx = i
                j = i + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _GRV_IMP_RX.match(mj):
                        end_idx = j
                        j += 1
                        continue
                    break
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_cls = _GRV_CLS_RX.match(ms)
            if m_cls:
                cname = m_cls.group(2)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_groovy_doc(lines, i, floor)
                close_idx, has_brace = _find_brace_or_semi(masked, i, end_lim)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if has_brace and close_idx > i + 1:
                    open_l = i
                    while open_l < close_idx and "{" not in masked[open_l]:
                        open_l += 1
                    if open_l + 1 < close_idx:
                        _walk(open_l + 1, close_idx, full_name)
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

            m_fn = _GRV_METH_RX.match(ms)
            if m_fn and m_fn.group(1) not in _GRV_NON_METH:
                # Verify it actually opens a body `{` (not a bare call statement)
                open_found = False
                for k in range(i, min(i + 5, end_lim)):
                    if "{" in masked[k]:
                        open_found = True
                        break
                    if ";" in masked[k]:
                        break
                if open_found:
                    fname = m_fn.group(1)
                    full_name = f"{prefix}.{fname}" if prefix else fname
                    kind = "method" if prefix else "func"
                    first = _attach_groovy_doc(lines, i, floor)
                    close_idx, _ = _find_brace_or_semi(masked, i, end_lim)
                    events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                    floor = close_idx + 1
                    i = close_idx + 1
                    continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 6. F# (.fs, .fsi)
# =============================================================================

_FS_IMP_RX = re.compile(r"^\s*(?:open|namespace|#r|#load)\b")
_FS_MOD_RX = re.compile(r"^\s*module\s+(?:(?:internal|private|public|rec)\s+)*([A-Za-z_][A-Za-z0-9_.']*)")
_FS_TYPE_RX = re.compile(r"^\s*(?:type|and)\s+(?:(?:internal|private|public)\s+)*([A-Za-z_][A-Za-z0-9_']*)")
_FS_LET_RX = re.compile(
    r"^\s*(?:let|and|static\s+member|override|abstract\s+member|member|default|val)\s+"
    r"(?:(?:rec|inline|mutable|private|internal|public|val)\s+)*"
    r"(?:[A-Za-z_][A-Za-z0-9_']*\.)?(\(\s*[^)\s]+\s*\)|``[^`]+``|[A-Za-z_][A-Za-z0-9_']*)"
)
_FS_TOP_STARTER_RX = re.compile(
    r"^(?:open|namespace|module|type|let|and|member|static\s+member|override|abstract\s+member|default|val|exception)\b"
)


def _mask_fsharp_lines(lines: Sequence[str]) -> list[str]:
    """Blank `//`, nested `(* ... *)` comments, triple `\"\"\"...\"\"\"` and quoted strings."""
    out: list[str] = []
    comment_depth = 0
    in_triple = False
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            if in_triple:
                q = line.find('"""', i)
                if q < 0:
                    buf.append(" " * (n - i))
                    i = n
                else:
                    buf.append(" " * (q + 3 - i))
                    i = q + 3
                    in_triple = False
                continue
            if comment_depth > 0:
                if line.startswith("(*", i):
                    comment_depth += 1
                    buf.append("  ")
                    i += 2
                elif line.startswith("*)", i):
                    comment_depth -= 1
                    buf.append("  ")
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
                continue
            if line.startswith("//", i):
                buf.append(" " * (n - i))
                break
            if line.startswith("(*", i):
                comment_depth = 1
                buf.append("  ")
                i += 2
                continue
            if line.startswith('"""', i):
                in_triple = True
                buf.append("   ")
                i += 3
                continue
            if line[i] == '"':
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
            buf.append(line[i])
            i += 1
        out.append("".join(buf))
    return out


def _attach_fsharp_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if prev.startswith(("//", "[<")):
            cur -= 1
            continue
        break
    return cur


def _fs_item_end(lines: Sequence[str], masked: Sequence[str], start_idx: int, end_lim: int, indent: int) -> int:
    last_code = start_idx
    for j in range(start_idx + 1, end_lim):
        ms = masked[j].strip()
        if not ms:
            continue
        ci = len(lines[j]) - len(lines[j].lstrip())
        if ci < indent:
            return last_code
        if ci == indent and (_FS_TOP_STARTER_RX.match(ms) or ms.startswith("[<")):
            return last_code
        last_code = j
    return last_code


def extract_fsharp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """F# (.fs/.fsi): namespace/open imports, module containers, type definitions, and let/member/override bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_fsharp_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, indent: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue
            ci = len(lines[i]) - len(lines[i].lstrip())
            if ci != indent:
                i += 1
                continue

            if _FS_IMP_RX.match(ms):
                st = _attach_fsharp_doc(lines, i, floor)
                end_idx = i
                j = i + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if (len(lines[j]) - len(lines[j].lstrip())) == indent and _FS_IMP_RX.match(mj):
                        end_idx = j
                        j += 1
                        continue
                    break
                ename = f"{prefix}.imports" if prefix else "imports"
                events.append(_ev(path, unique(ename, st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_mod = _FS_MOD_RX.match(ms)
            if m_mod:
                mname = m_mod.group(1)
                full_name = f"{prefix}.{mname}" if prefix else mname
                first = _attach_fsharp_doc(lines, i, floor)
                # Top-level `module Foo.Bar` without `=` is a file header; `module Foo =` is an indented container
                if "=" not in ms:
                    events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, i + 1, _sig_from_line(lines[i]), lines, b))
                    floor = i + 1
                    i += 1
                    continue
                close_idx = _fs_item_end(lines, masked, i, end_lim, indent)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                inner_ind: int | None = None
                for k in range(i + 1, close_idx + 1):
                    if masked[k].strip():
                        ki = len(lines[k]) - len(lines[k].lstrip())
                        if ki > indent:
                            inner_ind = ki
                            break
                if inner_ind is not None:
                    _walk(i + 1, close_idx + 1, full_name, inner_ind)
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

            m_ty = _FS_TYPE_RX.match(ms)
            if m_ty and ms.startswith("type"):
                tname = m_ty.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_fsharp_doc(lines, i, floor)
                close_idx = _fs_item_end(lines, masked, i, end_lim, indent)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_let = _FS_LET_RX.match(ms)
            if m_let:
                fname = m_let.group(1).strip("`")
                full_name = f"{prefix}.{fname}" if prefix else fname
                kind = "method" if (prefix or ms.startswith(("member", "static", "override", "abstract", "default"))) else "func"
                first = _attach_fsharp_doc(lines, i, floor)
                close_idx = _fs_item_end(lines, masked, i, end_lim, indent)
                events.append(_ev(path, unique(full_name, first + 1), kind, first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)
