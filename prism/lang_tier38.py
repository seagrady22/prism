"""Skeleton extractors for Tier-38 universal OSS languages (stdlib only):
OpenQASM (`.qasm`), Souffle Datalog (`.dl`), MiniZinc (`.mzn`, `.dzn`),
Open Shading Language (`.osl`), and GNU Linker Script (`.ld`, `.lds`).

Expands Prism v8.5 to 176 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)


def _attach_c_doc_ml(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//` and `/* ... */` comment blocks, tolerating blank lines separating license/section headers."""
    cur = idx
    k = idx - 1
    in_blk = False
    while k >= floor:
        s = lines[k].strip()
        if in_blk:
            cur = k
            if "/*" in s:
                in_blk = False
            k -= 1
            continue
        if not s:
            k -= 1
            continue
        if s.startswith("//"):
            cur = k
            k -= 1
            continue
        if s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur

__all__ = [
    "extract_openqasm_skeleton",
    "extract_datalog_skeleton",
    "extract_minizinc_skeleton",
    "extract_osl_skeleton",
    "extract_ldscript_skeleton",
]


# =============================================================================
# 1. OpenQASM (.qasm — Quantum Assembly 2.0 / 3.0)
# =============================================================================

_QASM_IMP_RX = re.compile(r"^\s*(?:OPENQASM\b|include\s+\"|pragma\b)")
_QASM_GATE_RX = re.compile(
    r"^\s*(?:opaque\s+gate|opaque|gate|def|defcal|extern)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_QASM_CAL_RX = re.compile(r"^\s*(cal|defcalgrammar)\b")
_QASM_DECL_RX = re.compile(
    r"^\s*(?:qreg|creg|qubit|bit|int|uint|float|angle|bool|complex|duration|stretch|const|input|output|let|array)\b"
)


def extract_openqasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """OpenQASM 2.0/3.0 (`.qasm`): headers/includes, `gate`/`def`/`defcal`, `cal {}`, register decls, circuit blocks."""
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
        if not ms or ms in ("{", "}", ";"):
            i += 1
            continue

        if _QASM_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _QASM_IMP_RX.match(jm):
                    _, end_i, _ = _find_open_brace_or_semi(masked, j, n)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mg = _QASM_GATE_RX.match(ms)
        if mg:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mg.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _QASM_CAL_RX.match(ms)
        if mc:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mc.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _QASM_DECL_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            j = end_i + 1
            while j < n and (j - st) < 80:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _QASM_DECL_RX.match(jm):
                    _, end_i, _ = _find_open_brace_or_semi(masked, j, n)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "const", unique("registers", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Circuit body / control flow statements — group up to 100 lines per chunk
        st = _attach_c_doc_ml(lines, i, floor)
        _, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
        if has_b:
            events.append(_mk(lines, path, st, end_i, "func", unique("circuit_block", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue
        j = end_i + 1
        while j < n and (j - st) < 100:
            jm = masked[j].strip()
            if not jm:
                j += 1
                continue
            if _QASM_IMP_RX.match(jm) or _QASM_GATE_RX.match(jm) or _QASM_CAL_RX.match(jm) or _QASM_DECL_RX.match(jm):
                break
            if "{" in jm:
                break
            _, end_i, _ = _find_open_brace_or_semi(masked, j, n)
            j = end_i + 1
        events.append(_mk(lines, path, st, end_i, "func", unique("circuit", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 2. Souffle Datalog (.dl — Logic Programming & Static Analysis Rules)
# =============================================================================

_DL_IMP_RX = re.compile(r"^\s*(?:#include\b|#define\b|#pragma\b|\.include\b|\.pragma\b)")
_DL_COMP_RX = re.compile(r"^\s*\.comp\s+([A-Za-z_][A-Za-z0-9_]*)")
_DL_DECL_RX = re.compile(
    r"^\s*\.(decl|type|number_type|symbol_type|functor|input|output|limitsize|init|override|plan|strict|printsize)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_DL_RULE_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*(?:\(|:-)")


def _dl_find_rule_end(masked: Sequence[str], start: int, limit: int) -> int:
    """Find the line ending a Datalog rule or directive (trailing `.` outside parens/strings)."""
    depth = 0
    for k in range(start, limit):
        s = masked[k]
        for ch in s:
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth = max(0, depth - 1)
        st = s.strip()
        if depth == 0 and st.endswith(".") and not st.endswith(".."):
            return k
        if k > start and depth == 0 and (_DL_DECL_RX.match(st) or _DL_COMP_RX.match(st) or _DL_IMP_RX.match(st)):
            return k - 1
    return limit - 1


def extract_datalog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Souffle Datalog (`.dl`): `#include`/`.pragma`, `.comp` containers, `.decl`/`.type`/`.input`/`.output`, rules."""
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
            if not ms or ms in ("{", "}", "."):
                i += 1
                continue

            if not prefix and _DL_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _DL_IMP_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _DL_COMP_RX.match(ms)
            if mc:
                st = _attach_c_doc_ml(lines, i, floor)
                cname = mc.group(1)
                qname = f"{prefix}{cname}"
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                if has_b:
                    body_start = open_l + 1
                    has_inner = any(
                        masked[k].strip() and masked[k].strip() not in ("{", "}")
                        for k in range(body_start, close_l)
                    )
                    if has_inner and close_l > open_l + 1:
                        events.append(
                            _mk(
                                lines, path, st, open_l, "class", unique(qname, i + 1), b,
                                _sig_from_line(lines[i]), container_end_line=close_l + 1,
                            )
                        )
                        _walk(body_start, close_l, f"{qname}.")
                    else:
                        events.append(_mk(lines, path, st, close_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                    floor = close_l + 1
                    i = floor
                    continue
                events.append(_mk(lines, path, st, close_l, "class", unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            md = _DL_DECL_RX.match(ms)
            if md:
                st = _attach_c_doc_ml(lines, i, floor)
                kw, nm = md.group(1), md.group(2)
                end_i = i
                depth = sum(1 for c in ms if c in "([{") - sum(1 for c in ms if c in ")]}")
                k = i + 1
                while k < end_lim and (depth > 0 or (kw == "type" and masked[k].strip().startswith("|"))):
                    ks = masked[k]
                    depth += sum(1 for c in ks if c in "([{") - sum(1 for c in ks if c in ")]}")
                    end_i = k
                    k += 1
                kind = "type" if kw in ("type", "number_type", "symbol_type", "decl") else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{kw}_{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mr = _DL_RULE_RX.match(ms)
            if mr:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = _dl_find_rule_end(masked, i, end_lim)
                rname = mr.group(1).replace(".", "_")
                events.append(
                    _mk(
                        lines, path, st, end_i, "method" if prefix else "func",
                        unique(f"{prefix}{rname}", i + 1), b, _sig_from_line(lines[i]),
                    )
                )
                floor = end_i + 1
                i = floor
                continue

            # Fallback for preprocessor / standalone directives
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = _dl_find_rule_end(masked, i, end_lim)
            if end_i < i:
                end_i = i
            events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}clause", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. MiniZinc (.mzn, .dzn — Constraint Modeling Language)
# =============================================================================

_MZN_IMP_RX = re.compile(r"^\s*include\s+\"")
_MZN_FUNC_RX = re.compile(
    r"^\s*(?:predicate|test|function\s+[^(;=\n]+?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_MZN_SOLVE_RX = re.compile(r"^\s*(solve|output)\b")
_MZN_CONSTR_RX = re.compile(r"^\s*constraint\b")
_MZN_ENUM_RX = re.compile(r"^\s*(?:enum|type)\s+([A-Za-z_][A-Za-z0-9_]*)")


def _mask_mzn_lines(lines: Sequence[str]) -> list[str]:
    """Mask MiniZinc `%` line comments, `/* ... */` block comments, and double-quoted strings."""
    out: list[str] = []
    in_blk = False
    for raw in lines:
        buf: list[str] = []
        i = 0
        L = len(raw)
        in_str = False
        while i < L:
            ch = raw[i]
            nxt = raw[i + 1] if i + 1 < L else ""
            if in_blk:
                if ch == "*" and nxt == "/":
                    buf.append("  ")
                    in_blk = False
                    i += 2
                else:
                    buf.append(" ")
                    i += 1
            elif in_str:
                if ch == "\\" and i + 1 < L:
                    buf.append("  ")
                    i += 2
                elif ch == '"':
                    buf.append('"')
                    in_str = False
                    i += 1
                else:
                    buf.append(" ")
                    i += 1
            else:
                if ch == "%":
                    buf.append(" " * (L - i))
                    break
                if ch == "/" and nxt == "*":
                    buf.append("  ")
                    in_blk = True
                    i += 2
                elif ch == '"':
                    buf.append('"')
                    in_str = True
                    i += 1
                else:
                    buf.append(ch)
                    i += 1
        out.append("".join(buf))
    return out


def _attach_mzn_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if s.startswith("%") or s.startswith("/*") or s.startswith("*") or s.endswith("*/"):
            st = k
            k -= 1
        else:
            break
    return st


def _mzn_find_semi(masked: Sequence[str], start: int, n: int) -> int:
    for k in range(start, n):
        if ";" in masked[k]:
            return k
    return n - 1


def extract_minizinc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """MiniZinc (`.mzn`/`.dzn`): `include`, `predicate`/`test`/`function`, `enum`/`type`, `var`/data decls, `constraint`, `solve`/`output`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_mzn_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        ms = masked[i].strip()
        if not ms or ms == ";":
            i += 1
            continue

        if _MZN_IMP_RX.match(ms):
            st = _attach_mzn_doc(lines, i, floor)
            end_i = _mzn_find_semi(masked, i, n)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _MZN_IMP_RX.match(jm):
                    end_i = _mzn_find_semi(masked, j, n)
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _MZN_FUNC_RX.match(ms)
        if mf:
            st = _attach_mzn_doc(lines, i, floor)
            end_i = _mzn_find_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        me = _MZN_ENUM_RX.match(ms)
        if me:
            st = _attach_mzn_doc(lines, i, floor)
            end_i = _mzn_find_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "type", unique(me.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mslv = _MZN_SOLVE_RX.match(ms)
        if mslv:
            st = _attach_mzn_doc(lines, i, floor)
            end_i = _mzn_find_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mslv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _MZN_CONSTR_RX.match(ms):
            st = _attach_mzn_doc(lines, i, floor)
            end_i = _mzn_find_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique("constraint", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Data assignments (.dzn) or parameter/variable declarations (.mzn)
        st = _attach_mzn_doc(lines, i, floor)
        end_i = _mzn_find_semi(masked, i, n)
        mname = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", ms)
        if not mname:
            mcolon = re.search(r":\s*([A-Za-z_][A-Za-z0-9_]*)", ms)
            nm = mcolon.group(1) if mcolon else "decl"
        else:
            nm = mname.group(1)
        kind = "block" if (end_i - st >= 30) else "const"
        events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 4. Open Shading Language (.osl — Production Ray-Tracing Shaders)
# =============================================================================

_OSL_IMP_RX = re.compile(r"^\s*#\s*(?:include|define|pragma|undef|if|ifdef|ifndef|elif|else|endif)\b")
_OSL_SHADER_RX = re.compile(
    r"^\s*(?:shader|surface|displacement|volume|light)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_OSL_STRUCT_RX = re.compile(r"^\s*struct\s+([A-Za-z_][A-Za-z0-9_]*)")
_OSL_FUNC_RX = re.compile(
    r"^\s*(?:void|int|float|color|point|vector|normal|matrix|string|closure\s+color|[A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)


def extract_osl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Open Shading Language (`.osl`): preprocessor, `shader`/`surface`/`displacement`/`volume`, `struct`, helper functions."""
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
        if not ms or ms in ("{", "}", ";"):
            i += 1
            continue

        if _OSL_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _OSL_IMP_RX.match(jm):
                    end_i = j
                    while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                        end_i += 1
                    j = end_i + 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        msh = _OSL_SHADER_RX.match(ms)
        if msh:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "class", unique(msh.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mst = _OSL_STRUCT_RX.match(ms)
        if mst:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "type", unique(mst.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mf = _OSL_FUNC_RX.match(ms)
        if mf:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_c_doc_ml(lines, i, floor)
        _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
        events.append(_mk(lines, path, st, end_i, "const", unique("decl", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 5. GNU Linker Script (.ld, .lds — Kernel/Firmware Memory Maps & ELF Sections)
# =============================================================================

_LD_IMP_RX = re.compile(
    r"^\s*(?:INCLUDE|INPUT|GROUP|OUTPUT_FORMAT|OUTPUT_ARCH|TARGET|SEARCH_DIR|STARTUP|ENTRY|EXTERN|FORCE_COMMON_ALLOCATION)\b"
)
_LD_TOP_BLOCK_RX = re.compile(r"^\s*(MEMORY|SECTIONS|PHDRS|VERSION|OVERLAY)\b")
_LD_SEC_RX = re.compile(r"^\s*(\.[A-Za-z0-9_.*-]+|/DISCARD/|[A-Za-z_][A-Za-z0-9_.-]*)\s*(?:[^;{]*?):")
_LD_ASSIGN_RX = re.compile(r"^\s*(?:PROVIDE(?:_HIDDEN)?\s*\(\s*)?([A-Za-z_.][A-Za-z0-9_.]*)\s*(?:[+\-*/&|]?=)")


def extract_ldscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GNU Linker Script (`.ld`/`.lds`): `ENTRY`/`OUTPUT_FORMAT`/`INCLUDE`, `MEMORY`/`SECTIONS`/`PHDRS`/`VERSION` containers, output sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk_sections(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";"):
                i += 1
                continue
            msec = _LD_SEC_RX.match(ms)
            if msec and ("{" in masked[i] or (i + 1 < end_lim and "{" in masked[i + 1])):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                sname = re.sub(r"[^A-Za-z0-9_]+", "_", msec.group(1)).strip("_") or "section"
                events.append(_mk(lines, path, st, end_i, "method", unique(f"{prefix}{sname}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, has_b = _find_open_brace_or_semi(masked, i, end_lim)
            if has_b:
                nm = re.sub(r"[^A-Za-z0-9_]+", "_", ms.split("{")[0].split(":")[0]).strip("_") or "block"
                events.append(_mk(lines, path, st, end_i, "method", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
            else:
                ma = _LD_ASSIGN_RX.match(ms)
                nm = (ma.group(1).lstrip(".") or "dot") if ma else "stmt"
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor

    floor = 0
    i = 0
    while i < n:
        ms = masked[i].strip()
        if not ms or ms in ("{", "}", ";"):
            i += 1
            continue

        if _LD_IMP_RX.match(ms):
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1
                    continue
                if _LD_IMP_RX.match(jm):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("directives", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mb = _LD_TOP_BLOCK_RX.match(ms)
        if mb:
            st = _attach_c_doc_ml(lines, i, floor)
            bname = mb.group(1)
            open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, n)
            if has_b:
                if bname == "SECTIONS" and close_l > open_l + 1:
                    events.append(
                        _mk(
                            lines, path, st, open_l, "class", unique(bname, i + 1), b,
                            _sig_from_line(lines[i]), container_end_line=close_l + 1,
                        )
                    )
                    _walk_sections(open_l + 1, close_l, f"{bname}.")
                else:
                    events.append(_mk(lines, path, st, close_l, "class", unique(bname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue
            events.append(_mk(lines, path, st, close_l, "class", unique(bname, i + 1), b, _sig_from_line(lines[i])))
            floor = close_l + 1
            i = floor
            continue

        st = _attach_c_doc_ml(lines, i, floor)
        _, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
        if has_b:
            events.append(_mk(lines, path, st, end_i, "func", unique("block", i + 1), b, _sig_from_line(lines[i])))
        else:
            ma = _LD_ASSIGN_RX.match(ms)
            nm = (ma.group(1).lstrip(".") or "symbol") if ma else "symbol"
            events.append(_mk(lines, path, st, end_i, "const", unique(nm, i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)
