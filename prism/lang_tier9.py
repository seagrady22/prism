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

from prism.lang_script_sci import _attach_leading_comments, _ev, _make_unique, _sig_from_line
from prism.skeleton import SkeletonEvent, infer_se_band

__all__ = [
    "extract_solidity_skeleton",
    "extract_systemverilog_skeleton",
    "extract_nim_skeleton",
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
    lines = source.splitlines()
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
_SV_PARAM_RX = re.compile(r"^\s*(?:localparam|parameter|`define)\s+(?:(?:logic|bit|int|integer|string|real|type|signed|unsigned|[A-Za-z0-9_:$]+)\s*(?:\[[^\]]*\]\s*)?)*([A-Za-z_][A-Za-z0-9_$]*)")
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
    lines = source.splitlines()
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
    lines = source.splitlines()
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

        i += 1

    return tuple(events)
