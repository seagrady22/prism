"""Skeleton extractors for Tier-11 universal OSS languages (stdlib only):
VHDL (`.vhd`, `.vhdl`), Crystal (`.cr`), Ada (`.adb`, `.ads`), and Gleam (`.gleam`).

Expands Prism v5.8 to 40 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier9 import _attach_c_doc, _find_brace_or_semi, _mask_c_like_lines
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    ev as _ev,
    make_unique as _make_unique,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_vhdl_skeleton",
    "extract_crystal_skeleton",
    "extract_ada_skeleton",
    "extract_gleam_skeleton",
]


def _mask_dash_comment_lines(lines: Sequence[str]) -> list[str]:
    """Blank `--` comments and `"..."` strings (used by VHDL & Ada) preserving exact line count."""
    out: list[str] = []
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "-" and i + 1 < n and line[i + 1] == "-":
                buf.append(" " * (n - i))
                break
            if ch == '"':
                buf.append(" ")
                i += 1
                while i < n:
                    if line[i] == '"':
                        if i + 1 < n and line[i + 1] == '"':
                            buf.append("  ")
                            i += 2
                            continue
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


# =============================================================================
# 1. VHDL (.vhd, .vhdl)
# =============================================================================

_VHDL_IMP_RX = re.compile(r"^\s*(?:library|use)\b", re.I)
_VHDL_ENTITY_RX = re.compile(r"^\s*(entity|package(?:\s+body)?)\s+([A-Za-z_][A-Za-z0-9_]*)\s+is\b", re.I)
_VHDL_ARCH_RX = re.compile(r"^\s*architecture\s+([A-Za-z_][A-Za-z0-9_]*)\s+of\s+([A-Za-z_][A-Za-z0-9_]*)\s+is\b", re.I)
_VHDL_PROC_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*:\s*)?(?:postponed\s+)?process\b", re.I)
_VHDL_FUNC_RX = re.compile(r"^\s*(?:(?:pure|impure)\s+)?(function|procedure)\s+([A-Za-z_][A-Za-z0-9_]*|\"[^\"]+\")", re.I)
_VHDL_GEN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:for|if)\b.*\bgenerate\b", re.I)
_VHDL_LABEL_ONLY_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*$")
_VHDL_GEN_CONT_RX = re.compile(r"^\s*(?:for|if)\b.*\bgenerate\b", re.I)
_VHDL_CONC_ASSIGN_RX = re.compile(r"^\s*[A-Za-z_][A-Za-z0-9_.()]*\s*<=")
_VHDL_INST_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?:entity|component)\b", re.I)
_VHDL_TYPE_RX = re.compile(r"^\s*(?:sub)?type\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_VHDL_SIG_RX = re.compile(r"^\s*(?:signal|constant|shared\s+variable|component)\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)


def _find_vhdl_end(masked: Sequence[str], start_idx: int, limit_idx: int, end_rx: re.Pattern[str]) -> int:
    for j in range(start_idx + 1, limit_idx):
        if end_rx.match(masked[j]):
            return j
    return limit_idx - 1


def _find_vhdl_semi(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    for j in range(start_idx, limit_idx):
        if ";" in masked[j]:
            return j
    return limit_idx - 1


def extract_vhdl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """VHDL (.vhd/.vhdl): library/use imports, entity/architecture/package containers, processes, functions, generates, types."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_dash_comment_lines(lines)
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

            if not prefix and _VHDL_IMP_RX.match(ms):
                st = _attach_leading_comments(lines, i, floor, ("--",))
                end_idx = _find_vhdl_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _VHDL_IMP_RX.match(mj):
                        end_idx = _find_vhdl_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_ent = _VHDL_ENTITY_RX.match(ms)
            if m_ent:
                kw, ename = m_ent.group(1).lower(), m_ent.group(2)
                full_name = f"{prefix}.{ename}" if prefix else ename
                first = _attach_leading_comments(lines, i, floor, ("--",))
                end_rx = re.compile(rf"^\s*end\s+(?:entity\s+|package\s+(?:body\s+)?)?{re.escape(ename)}\s*;|^\s*end\s+(?:entity|package(?:\s+body)?)\s*;", re.I)
                close_idx = _find_vhdl_end(masked, i, end_lim, end_rx)
                if kw.startswith("package") and close_idx > i + 2:
                    hdr_idx = len(events)
                    hdr_sym = unique(full_name, first + 1)
                    events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                    _walk(i + 1, close_idx, full_name)
                    if len(events) > hdr_idx + 1:
                        hdr_end = max(first + 1, events[hdr_idx + 1].start_line - 1)
                        events[hdr_idx] = _ev(path, hdr_sym, "class", first + 1, hdr_end, _sig_from_line(lines[i]), lines, b, container_end_line=close_idx + 1)
                else:
                    events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_arch = _VHDL_ARCH_RX.match(ms)
            if m_arch:
                aname = f"{m_arch.group(2)}.{m_arch.group(1)}"
                full_name = f"{prefix}.{aname}" if prefix else aname
                first = _attach_leading_comments(lines, i, floor, ("--",))
                end_rx = re.compile(rf"^\s*end\s+(?:architecture\s+)?{re.escape(m_arch.group(1))}\s*;|^\s*end\s+architecture\s*;", re.I)
                close_idx = _find_vhdl_end(masked, i, end_lim, end_rx)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i + 2:
                    _walk(i + 1, close_idx, full_name)
                if len(events) > hdr_idx + 1:
                    hdr_end = max(first + 1, events[hdr_idx + 1].start_line - 1)
                    events[hdr_idx] = _ev(path, hdr_sym, "class", first + 1, hdr_end, _sig_from_line(lines[i]), lines, b, container_end_line=close_idx + 1)
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_proc = _VHDL_PROC_RX.match(ms)
            if m_proc:
                pname = m_proc.group(1) or f"process@L{i + 1}"
                full_name = f"{prefix}.{pname}" if prefix else pname
                first = _attach_leading_comments(lines, i, floor, ("--",))
                end_rx = re.compile(r"^\s*end\s+process\b", re.I)
                close_idx = _find_vhdl_end(masked, i, end_lim, end_rx)
                events.append(_ev(path, unique(full_name, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_fn = _VHDL_FUNC_RX.match(ms)
            if m_fn:
                kw, fname = m_fn.group(1).lower(), m_fn.group(2).strip('"')
                full_name = f"{prefix}.{fname}" if prefix else fname
                first = _attach_leading_comments(lines, i, floor, ("--",))
                # Distinguish prototype `;` from body `is ... end function;`
                is_body = False
                for k in range(i, min(i + 8, end_lim)):
                    if re.search(r"\bis\b", masked[k], re.I):
                        is_body = True
                        break
                    if ";" in masked[k] and ")" in masked[k]:
                        break
                if is_body:
                    end_rx = re.compile(rf"^\s*end\s+(?:{kw}\s+)?{re.escape(fname)}\s*;|^\s*end\s+{kw}\s*;", re.I)
                    close_idx = _find_vhdl_end(masked, i, end_lim, end_rx)
                else:
                    close_idx = _find_vhdl_semi(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "method" if prefix else "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_gen = _VHDL_GEN_RX.match(ms)
            if not m_gen:
                mlbl = _VHDL_LABEL_ONLY_RX.match(ms)
                if mlbl and i + 1 < end_lim and _VHDL_GEN_CONT_RX.match(masked[i + 1].strip()):
                    m_gen = mlbl
            if m_gen:
                gname = m_gen.group(1)
                full_name = f"{prefix}.{gname}" if prefix else gname
                first = _attach_leading_comments(lines, i, floor, ("--",))
                gen_start = i if _VHDL_GEN_RX.match(ms) else i + 1
                depth = 1
                close_idx = gen_start
                for j in range(gen_start + 1, end_lim):
                    mj = masked[j]
                    if re.search(r"\bgenerate\b", mj, re.I) and not re.search(r"\bend\s+generate\b", mj, re.I):
                        depth += 1
                    elif re.search(r"\bend\s+generate\b", mj, re.I):
                        depth -= 1
                        if depth <= 0:
                            close_idx = j
                            break
                    close_idx = j
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_inst = _VHDL_INST_RX.match(ms)
            if m_inst:
                iname = m_inst.group(1)
                full_name = f"{prefix}.{iname}" if prefix else iname
                first = _attach_leading_comments(lines, i, floor, ("--",))
                close_idx = _find_vhdl_semi(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "block", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_ty = _VHDL_TYPE_RX.match(ms)
            if m_ty:
                tname = m_ty.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_leading_comments(lines, i, floor, ("--",))
                if re.search(r"\brecord\b", ms, re.I):
                    close_idx = _find_vhdl_end(masked, i, end_lim, re.compile(r"^\s*end\s+record\b", re.I))
                else:
                    close_idx = _find_vhdl_semi(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_sig = _VHDL_SIG_RX.match(ms)
            if m_sig:
                first = _attach_leading_comments(lines, i, floor, ("--",))
                close_idx = _find_vhdl_semi(masked, i, end_lim)
                j = close_idx + 1
                while j < end_lim and (close_idx - first + 1) < 120:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _VHDL_SIG_RX.match(mj):
                        close_idx = _find_vhdl_semi(masked, j, end_lim)
                        j = close_idx + 1
                        continue
                    break
                sname = f"{prefix}.signals@L{first + 1}" if prefix else f"signals@L{first + 1}"
                events.append(_ev(path, unique(sname, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            if prefix and _VHDL_CONC_ASSIGN_RX.match(ms):
                first = _attach_leading_comments(lines, i, floor, ("--",))
                close_idx = _find_vhdl_semi(masked, i, end_lim)
                j = close_idx + 1
                while j < end_lim and (close_idx - first + 1) < 120:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _VHDL_CONC_ASSIGN_RX.match(mj):
                        close_idx = _find_vhdl_semi(masked, j, end_lim)
                        j = close_idx + 1
                        continue
                    break
                aname = f"{prefix}.assigns@L{first + 1}"
                events.append(_ev(path, unique(aname, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. Crystal (.cr)
# =============================================================================

_CR_REQ_RX = re.compile(r"^\s*require\s+[\"']")
_CR_CLS_RX = re.compile(r"^\s*(?:(?:abstract|private)\s+)*(class|struct|module|enum|lib|annotation)\s+([A-Za-z_][A-Za-z0-9_:]*)")
_CR_DEF_RX = re.compile(r"^\s*(?:(?:private|protected|abstract)\s+)*(def|macro|fun)\s+(self\.|[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_?!]*=?|[^\s(]+)")
_CR_OPEN_RX = re.compile(r"(?<![.@:])\b(?:class|struct|module|enum|lib|def|macro|if|unless|case|while|until|begin|do|select)\b")
_CR_CLOSE_RX = re.compile(r"(?<![.@:])\bend\b")
_CR_CONST_RX = re.compile(r"^\s*(?:alias\s+([A-Za-z_][A-Za-z0-9_]*)|([A-Z][A-Z0-9_]*)\s*=)")


def _mask_crystal_lines(lines: Sequence[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        buf: list[str] = []
        i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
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


def _find_crystal_end(masked: Sequence[str], start_idx: int, limit_idx: int) -> int:
    depth = 0
    for j in range(start_idx, limit_idx):
        s = masked[j].strip()
        if not s:
            continue
        # Ignore modifier `if`/`unless` after a statement (`return if x`)
        opens = 0
        if re.match(r"^(?:(?:abstract|private|protected)\s+)*(?:class|struct|module|enum|lib|def|macro|if|unless|case|while|until|begin|select)\b", s):
            opens += 1
        elif re.search(r"\bdo\b(?:\s*\|[^|]*\|)?\s*$", s):
            opens += 1
        if re.search(r"=\s*(?:if|unless|case|begin)\b", s):
            opens += 1
        closes = len(_CR_CLOSE_RX.findall(s))
        depth += opens - closes
        if j >= start_idx and depth <= 0:
            return j
    return limit_idx - 1


def extract_crystal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Crystal (.cr): require imports, class/struct/module/enum containers, def/macro methods, constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_crystal_lines(lines)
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

            if not prefix and _CR_REQ_RX.match(lines[i]):
                st = _attach_leading_comments(lines, i, floor, ("#",))
                end_idx = i
                j = i + 1
                while j < end_lim:
                    if not lines[j].strip():
                        j += 1
                        continue
                    if _CR_REQ_RX.match(lines[j]):
                        end_idx = j
                        j += 1
                        continue
                    break
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_cls = _CR_CLS_RX.match(ms)
            if m_cls:
                kw, cname = m_cls.group(1), m_cls.group(2)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_leading_comments(lines, i, floor, ("#",))
                if kw == "annotation" or re.search(r"\bend\s*$", ms):
                    close_idx = i
                else:
                    close_idx = _find_crystal_end(masked, i, end_lim)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i + 1 and kw in ("class", "struct", "module"):
                    _walk(i + 1, close_idx, full_name)
                if len(events) > hdr_idx + 1:
                    hdr_end = max(first + 1, events[hdr_idx + 1].start_line - 1)
                    events[hdr_idx] = _ev(path, hdr_sym, "class", first + 1, hdr_end, _sig_from_line(lines[i]), lines, b, container_end_line=close_idx + 1)
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_def = _CR_DEF_RX.match(ms)
            if m_def:
                kw = m_def.group(1)
                recv = m_def.group(2) or ""
                fname = recv + m_def.group(3)
                full_name = f"{prefix}.{fname}" if prefix else fname
                first = _attach_leading_comments(lines, i, floor, ("#",))
                if ms.startswith("abstract ") or kw == "fun":
                    close_idx = i
                else:
                    close_idx = _find_crystal_end(masked, i, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "method" if prefix else "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_c = _CR_CONST_RX.match(ms)
            if m_c:
                cname = m_c.group(1) or m_c.group(2)
                full_name = f"{prefix}.{cname}" if prefix else cname
                first = _attach_leading_comments(lines, i, floor, ("#",))
                events.append(_ev(path, unique(full_name, first + 1), "const", first + 1, i + 1, _sig_from_line(lines[i]), lines, b))
                floor = i + 1
                i += 1
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Ada (.adb, .ads)
# =============================================================================

_ADA_IMP_RX = re.compile(r"^\s*(?:(?:limited|private)\s+)?(?:with|use|pragma)\b", re.I)
_ADA_PKG_RX = re.compile(r"^\s*(?:private\s+)?package\s+(?:body\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s+is\b", re.I)
_ADA_SUB_RX = re.compile(r"^\s*(?:(?:overriding|not\s+overriding)\s+)?(procedure|function)\s+([A-Za-z_][A-Za-z0-9_.]*|\"[^\"]+\")", re.I)
_ADA_TYPE_RX = re.compile(r"^\s*(?:sub)?type\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)


def extract_ada_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ada (.adb/.ads): with/use/pragma imports, package/package body containers, procedures, functions, types."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_dash_comment_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_ada_doc(idx: int, cur_floor: int) -> int:
        cur = idx
        k = idx - 1
        while k >= cur_floor:
            s = lines[k].strip()
            if not s:
                k -= 1
                continue
            if s.startswith("--"):
                cur = k
                k -= 1
                continue
            break
        return cur

    def _find_ada_decl_term(start_idx: int, lim: int) -> tuple[bool, int]:
        """Paren-aware scan of Ada subprogram header: returns (is_body, term_line_idx)."""
        pdepth = 0
        for k in range(start_idx, lim):
            mk = masked[k]
            # Track parens across the signature so parameter-list `;` never ends the decl
            out_chars: list[str] = []
            for ch in mk:
                if ch == "(":
                    pdepth += 1
                    out_chars.append(" ")
                elif ch == ")":
                    pdepth = max(0, pdepth - 1)
                    out_chars.append(" ")
                elif pdepth == 0:
                    out_chars.append(ch)
                else:
                    out_chars.append(" ")
            top = "".join(out_chars)
            if pdepth == 0:
                if re.search(r"\bis\s+(?:separate|new|null|abstract)\b", top, re.I):
                    return (False, _find_vhdl_semi(masked, k, lim))
                if re.search(r"\bis\s*$", top, re.I) or re.search(r"\bis\s+(?!\()", top, re.I):
                    # Expression function `is (...)` has `(` right after `is` (already spaces if parens opened)
                    if "(" in mk[mk.lower().find("is") + 2 :]:
                        return (False, _find_vhdl_semi(masked, k, lim))
                    return (True, k)
                if ";" in top:
                    return (False, k)
        return (False, min(start_idx, lim - 1))

    def _attach_ada_trailing(close_idx: int, lim: int) -> int:
        """Attach trailing Ada `.ads` doc comments (`-- ...`) and immediately bound `pragma` lines."""
        en = close_idx
        j = en + 1
        while j < lim:
            raw_s = lines[j].strip()
            ms_j = masked[j].strip()
            if raw_s.startswith("--"):
                en = j
                j += 1
                continue
            if re.match(r"^pragma\s+(?:Import|Export|Inline|Convention|Pure|Preelaborate|Obsolescent)\b", ms_j, re.I):
                en = _find_vhdl_semi(masked, j, lim)
                j = en + 1
                continue
            break
        return en

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not prefix and _ADA_IMP_RX.match(ms):
                st = _attach_ada_doc(i, floor)
                end_idx = _find_vhdl_semi(masked, i, end_lim)
                j = end_idx + 1
                while j < end_lim:
                    mj = masked[j].strip()
                    if not mj:
                        j += 1
                        continue
                    if _ADA_IMP_RX.match(mj):
                        end_idx = _find_vhdl_semi(masked, j, end_lim)
                        j = end_idx + 1
                        continue
                    break
                events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = end_idx + 1
                i = end_idx + 1
                continue

            m_pkg = _ADA_PKG_RX.match(ms)
            if m_pkg:
                pname = m_pkg.group(1)
                full_name = f"{prefix}.{pname}" if prefix else pname
                first = _attach_ada_doc(i, floor)
                end_rx = re.compile(rf"^\s*end\s+{re.escape(pname)}\s*;", re.I)
                close_idx = _find_vhdl_end(masked, i, end_lim, end_rx)
                hdr_idx = len(events)
                hdr_sym = unique(full_name, first + 1)
                events.append(_ev(path, hdr_sym, "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                if close_idx > i + 2:
                    _walk(i + 1, close_idx, full_name)
                if len(events) > hdr_idx + 1:
                    hdr_end = max(first + 1, events[hdr_idx + 1].start_line - 1)
                    events[hdr_idx] = _ev(path, hdr_sym, "class", first + 1, hdr_end, _sig_from_line(lines[i]), lines, b, container_end_line=close_idx + 1)
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_sub = _ADA_SUB_RX.match(ms)
            if m_sub:
                sname = m_sub.group(2).strip('"')
                full_name = f"{prefix}.{sname}" if prefix else sname
                first = _attach_ada_doc(i, floor)
                is_body, term_idx = _find_ada_decl_term(i, end_lim)
                if is_body:
                    end_rx = re.compile(rf"^\s*end\s+{re.escape(sname)}\s*;", re.I)
                    close_idx = _find_vhdl_end(masked, term_idx, end_lim, end_rx)
                else:
                    close_idx = _attach_ada_trailing(term_idx, end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "method" if prefix else "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            m_ty = _ADA_TYPE_RX.match(ms)
            if m_ty:
                tname = m_ty.group(1)
                full_name = f"{prefix}.{tname}" if prefix else tname
                first = _attach_ada_doc(i, floor)
                if re.search(r"\brecord\b", " ".join(masked[i : min(i + 3, end_lim)]), re.I) and not re.search(r"\bnull\s+record\b", ms, re.I):
                    close_idx = _find_vhdl_end(masked, i, end_lim, re.compile(r"^\s*end\s+record\s*;", re.I))
                else:
                    close_idx = _attach_ada_trailing(_find_vhdl_semi(masked, i, end_lim), end_lim)
                events.append(_ev(path, unique(full_name, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
                floor = close_idx + 1
                i = close_idx + 1
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. Gleam (.gleam)
# =============================================================================

_GLM_IMP_RX = re.compile(r"^\s*import\s+[A-Za-z0-9_/]+")
_GLM_FN_RX = re.compile(r"^\s*(?:pub\s+)?fn\s+([a-z_][a-z0-9_]*)\s*\(")
_GLM_TYPE_RX = re.compile(r"^\s*(?:pub\s+)?(?:opaque\s+)?type\s+([A-Z][A-Za-z0-9_]*)")
_GLM_CONST_RX = re.compile(r"^\s*(?:pub\s+)?const\s+([a-z_][a-z0-9_]*)")


def _attach_gleam_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    while cur > floor:
        prev = lines[cur - 1].strip()
        if not prev:
            break
        if prev.startswith(("//", "@")):
            cur -= 1
            continue
        break
    return cur


def extract_gleam_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Gleam (.gleam): import headers, pub/private types, functions, and constants with `@external` / `///` attached."""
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
        if not ms or ms.startswith("@"):
            i += 1
            continue

        if _GLM_IMP_RX.match(ms):
            st = _attach_gleam_doc(lines, i, floor)
            end_idx = i
            j = i + 1
            while j < n:
                mj = masked[j].strip()
                if not mj:
                    j += 1
                    continue
                if _GLM_IMP_RX.match(mj):
                    end_idx = j
                    j += 1
                    continue
                break
            events.append(_ev(path, unique("imports", st + 1), "imports", st + 1, end_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = end_idx + 1
            i = end_idx + 1
            continue

        m_fn = _GLM_FN_RX.match(ms)
        if m_fn:
            fname = m_fn.group(1)
            first = _attach_gleam_doc(lines, i, floor)
            # Check if `@external` stub (no `{` body) or normal `{ ... }` body
            has_brace = False
            pd = 0
            sig_end = i
            for k in range(i, min(i + 15, n)):
                for ch in masked[k]:
                    if ch == "(":
                        pd += 1
                    elif ch == ")":
                        pd = max(0, pd - 1)
                    elif ch == "{" and pd == 0:
                        has_brace = True
                        break
                sig_end = k
                if has_brace:
                    break
                if k > i and pd == 0 and (
                    _GLM_FN_RX.match(masked[k].strip())
                    or _GLM_TYPE_RX.match(masked[k].strip())
                    or _GLM_CONST_RX.match(masked[k].strip())
                    or lines[k].lstrip().startswith(("@", "///"))
                ):
                    sig_end = k - 1
                    break
            if has_brace:
                close_idx, _ = _find_brace_or_semi(masked, i, n)
            else:
                close_idx = sig_end
                while close_idx > i and not lines[close_idx].strip():
                    close_idx -= 1
            events.append(_ev(path, unique(fname, first + 1), "func", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_ty = _GLM_TYPE_RX.match(ms)
        if m_ty:
            tname = m_ty.group(1)
            first = _attach_gleam_doc(lines, i, floor)
            if "{" in ms or (i + 1 < n and "{" in masked[i + 1] and "=" not in ms):
                close_idx, _ = _find_brace_or_semi(masked, i, n)
            else:
                close_idx = i
            events.append(_ev(path, unique(tname, first + 1), "class", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, band or "TYPES"))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        m_c = _GLM_CONST_RX.match(ms)
        if m_c:
            cname = m_c.group(1)
            first = _attach_gleam_doc(lines, i, floor)
            close_idx = i
            if "{" in ms:
                close_idx, _ = _find_brace_or_semi(masked, i, n)
            events.append(_ev(path, unique(cname, first + 1), "const", first + 1, close_idx + 1, _sig_from_line(lines[i]), lines, b))
            floor = close_idx + 1
            i = close_idx + 1
            continue

        i += 1

    return tuple(events)
