"""Skeleton extractors for Tier-45 universal OSS languages (stdlib only):
reStructuredText (`.rst`), AsciiDoc (`.adoc`, `.asciidoc`),
Windows Batch (`.bat`, `.cmd`), Yul / EVM IR (`.yul`), and SMT-LIB 2 (`.smt2`).

Expands Prism v9.2 to 211 universal languages (100% Python stdlib, zero external deps).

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

__all__ = [
    "extract_rst_skeleton",
    "extract_asciidoc_skeleton",
    "extract_batch_skeleton",
    "extract_yul_skeleton",
    "extract_smt2_skeleton",
]


def _attach_c_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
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


# =============================================================================
# 1. reStructuredText (.rst)
# =============================================================================

_RST_ADORN_CHARS = set("=-~^\"'`+#*_:.")
_RST_DIR_RX = re.compile(r"^\.\.\s+([A-Za-z0-9_.:-]+)::\s*(.*)$")
_RST_REF_RX = re.compile(r"^\.\.\s+_([^:]+):\s*(.*)$")
_RST_FIELD_RX = re.compile(r"^:([A-Za-z0-9_ .-]+):\s*(.*)$")


def _is_rst_adorn(line: str) -> str | None:
    s = line.strip()
    if len(s) >= 3 and len(set(s)) == 1 and s[0] in _RST_ADORN_CHARS:
        return s[0]
    return None


def extract_rst_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """reStructuredText (`.rst`): adorned section headings (with optional overline), directives, targets."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    # First pass: locate all headings (overline+title+underline OR title+underline)
    headings: list[tuple[int, int, str]] = []  # (start_idx, adorn_end_idx, title)
    i = 0
    while i < n:
        ch = _is_rst_adorn(lines[i])
        # Case A: overline + title + matching underline
        if (
            ch is not None
            and i + 2 < n
            and lines[i + 1].strip()
            and _is_rst_adorn(lines[i + 2]) == ch
            and len(lines[i + 2].strip()) >= len(lines[i + 1].strip())
        ):
            headings.append((i, i + 2, lines[i + 1].strip()))
            i += 3
            continue
        # Case B: title + underline (not preceded by matching overline)
        if (
            lines[i].strip()
            and not lines[i][0].isspace()
            and not lines[i].lstrip().startswith("..")
            and i + 1 < n
            and _is_rst_adorn(lines[i + 1]) is not None
            and len(lines[i + 1].strip()) >= min(3, len(lines[i].strip()))
            and len(lines[i + 1].strip()) >= max(3, len(lines[i].strip()) - 2)
        ):
            headings.append((i, i + 1, lines[i].strip()))
            i += 2
            continue
        i += 1

    events: list[SkeletonEvent] = []
    if headings:
        # Preamble before first heading (metadata, comments, targets, directives)
        first_start = headings[0][0]
        # Attach leading `.. _label:` right before first heading if adjacent
        p_end = first_start - 1
        while p_end >= 0 and not lines[p_end].strip():
            p_end -= 1
        if p_end >= 0:
            p_start = 0
            while p_start <= p_end and not lines[p_start].strip():
                p_start += 1
            if p_start <= p_end:
                events.append(
                    _mk(lines, path, p_start, p_end, "imports", unique("preamble", p_start + 1), b, _sig_from_line(lines[p_start]))
                )

        floor = (events[-1].end_line) if events else 0
        for idx_h, (h_start, h_adorn_end, title) in enumerate(headings):
            next_start = headings[idx_h + 1][0] if idx_h + 1 < len(headings) else n
            # Check if a `.. _target:` sits immediately before h_start
            st = h_start
            k = h_start - 1
            while k >= floor and not lines[k].strip():
                k -= 1
            if k >= floor and _RST_REF_RX.match(lines[k]):
                st = k
            # End of this section is last non-empty line before next heading's target/start
            en = next_start - 1
            if idx_h + 1 < len(headings):
                # Do not steal a target immediately preceding next heading
                nk = next_start - 1
                while nk > h_adorn_end and not lines[nk].strip():
                    nk -= 1
                if nk > h_adorn_end and _RST_REF_RX.match(lines[nk]):
                    en = nk - 1
            while en > h_adorn_end and not lines[en].strip():
                en -= 1
            en = max(h_adorn_end, en)
            st = max(st, floor)
            if en >= st:
                events.append(
                    _mk(lines, path, st, en, "section", unique(title[:64], h_start + 1), b, title)
                )
                floor = en + 1
    else:
        # No section headings: extract top-level directives / targets
        floor = 0
        i = 0
        while i < n:
            m_d = _RST_DIR_RX.match(lines[i])
            m_r = _RST_REF_RX.match(lines[i])
            if m_d or m_r:
                st = i
                # Attach preceding comments
                k = i - 1
                while k >= floor and (not lines[k].strip() or lines[k].startswith(".. ")):
                    if lines[k].startswith(".. ") and not _RST_DIR_RX.match(lines[k]) and not _RST_REF_RX.match(lines[k]):
                        st = k
                        k -= 1
                    elif not lines[k].strip():
                        k -= 1
                    else:
                        break
                # Consume indented directive body
                en = i
                j = i + 1
                while j < n:
                    if not lines[j].strip():
                        j += 1
                        continue
                    if lines[j][0].isspace():
                        en = j
                        j += 1
                        continue
                    break
                name = (f"{m_d.group(1)}:{m_d.group(2).strip()}" if m_d else f"ref:{m_r.group(1).strip()}")[:64]
                kind = "block" if m_d else "const"
                st = max(st, floor)
                events.append(_mk(lines, path, st, en, kind, unique(name, i + 1), b, _sig_from_line(lines[i])))
                floor = en + 1
                i = en + 1
                continue
            i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "section", unique("document", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 2. AsciiDoc (.adoc, .asciidoc)
# =============================================================================

_ADOC_HEAD_RX = re.compile(r"^(={1,6})\s+(.+?)\s*$")
_ADOC_ATTR_RX = re.compile(r"^:([A-Za-z0-9_!-][A-Za-z0-9_.-]*):\s*(.*)$")
_ADOC_INC_RX = re.compile(r"^include::([^\[]+)\[")
_ADOC_ANCHOR_RX = re.compile(r"^(?:\[\[[^\]]+\]\]|\[#[A-Za-z0-9_.-][^\]]*\])$")
_ADOC_DELIM_RX = re.compile(r"^(----|====|\*\*\*\*|////|\+\+\+\+|\.\.\.\.|____)\s*$")


def extract_asciidoc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """AsciiDoc (`.adoc`/`.asciidoc`): ATX `=`..`======` sections (ignoring delimited code/comment blocks), header attrs, includes."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    # Identify headings outside delimited blocks
    headings: list[tuple[int, str]] = []
    delim: str | None = None
    for i, ln in enumerate(lines):
        m_del = _ADOC_DELIM_RX.match(ln)
        if m_del:
            tok = m_del.group(1)
            if delim is None:
                delim = tok
            elif delim == tok:
                delim = None
            continue
        if delim is not None:
            continue
        m_h = _ADOC_HEAD_RX.match(ln)
        if m_h:
            headings.append((i, m_h.group(2).strip()))

    events: list[SkeletonEvent] = []
    if headings:
        # Preamble before first heading
        first_h = headings[0][0]
        p_end = first_h - 1
        while p_end >= 0 and (not lines[p_end].strip() or _ADOC_ANCHOR_RX.match(lines[p_end].strip()) or lines[p_end].startswith("//")):
            p_end -= 1
        if p_end >= 0:
            p_start = 0
            while p_start <= p_end and not lines[p_start].strip():
                p_start += 1
            if p_start <= p_end:
                events.append(
                    _mk(lines, path, p_start, p_end, "imports", unique("preamble", p_start + 1), b, _sig_from_line(lines[p_start]))
                )
        floor = events[-1].end_line if events else 0
        for idx_h, (h_idx, title) in enumerate(headings):
            st = h_idx
            k = h_idx - 1
            while k >= floor:
                s = lines[k].strip()
                if not s:
                    k -= 1
                    continue
                if _ADOC_ANCHOR_RX.match(s) or s.startswith("//"):
                    st = k
                    k -= 1
                    continue
                break
            next_h = headings[idx_h + 1][0] if idx_h + 1 < len(headings) else n
            en = next_h - 1
            if idx_h + 1 < len(headings):
                # Do not steal anchor/comment attached to next heading
                nk = next_h - 1
                while nk > h_idx:
                    ns = lines[nk].strip()
                    if not ns:
                        nk -= 1
                        continue
                    if _ADOC_ANCHOR_RX.match(ns) or ns.startswith("//"):
                        en = nk - 1
                        nk -= 1
                        continue
                    break
            while en > h_idx and not lines[en].strip():
                en -= 1
            en = max(h_idx, en)
            st = max(st, floor)
            events.append(_mk(lines, path, st, en, "section", unique(title[:64], h_idx + 1), b, _sig_from_line(lines[h_idx])))
            floor = en + 1
    else:
        # Attribute/include-only files (common in Antora partials)
        floor = 0
        i = 0
        while i < n:
            if _ADOC_ATTR_RX.match(lines[i]) or _ADOC_INC_RX.match(lines[i]):
                st = i
                k = i - 1
                while k >= floor and (not lines[k].strip() or lines[k].startswith("//")):
                    if lines[k].startswith("//"):
                        st = k
                    k -= 1
                j = i
                while j + 1 < n and (_ADOC_ATTR_RX.match(lines[j + 1]) or _ADOC_INC_RX.match(lines[j + 1])):
                    j += 1
                kind = "imports" if _ADOC_INC_RX.match(lines[i]) else "const"
                st = max(st, floor)
                events.append(_mk(lines, path, st, j, kind, unique("attrs" if kind == "const" else "includes", i + 1), b, _sig_from_line(lines[i])))
                floor = j + 1
                i = j + 1
                continue
            i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "section", unique("document", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 3. Windows Batch (.bat, .cmd)
# =============================================================================

_BAT_LABEL_RX = re.compile(r"^\s*:([A-Za-z_][A-Za-z0-9_.-]*)\s*$")
_BAT_CMT_RX = re.compile(r"^\s*(?:@?rem\b|::)", re.IGNORECASE)
_BAT_SET_RX = re.compile(r"^\s*@?set\s+(?:/[ap]\s+)?\"?([A-Za-z_][A-Za-z0-9_.-]*)=", re.IGNORECASE)
_BAT_CALL_RX = re.compile(r"^\s*@?call\s+([^\s&|]+)", re.IGNORECASE)


def _attach_bat_comments(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if _BAT_CMT_RX.match(s):
            cur = k
            k -= 1
            continue
        break
    return cur


def extract_batch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Windows Batch (`.bat`/`.cmd`): main entry block + `:label` subroutines with `REM`/`::` doc attachment."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    labels: list[tuple[int, str]] = []
    for i, ln in enumerate(lines):
        if _BAT_CMT_RX.match(ln):
            continue
        m = _BAT_LABEL_RX.match(ln)
        if m:
            lbl = m.group(1)
            if lbl.lower() != "eof":
                labels.append((i, lbl))

    events: list[SkeletonEvent] = []
    if labels:
        # Entry/main block before first label
        first_l = labels[0][0]
        first_st = _attach_bat_comments(lines, first_l, 0)
        main_end = first_st - 1
        while main_end >= 0 and not lines[main_end].strip():
            main_end -= 1
        if main_end >= 0:
            main_start = 0
            while main_start <= main_end and not lines[main_start].strip():
                main_start += 1
            if main_start <= main_end:
                # Include leading comments from line 0
                events.append(
                    _mk(lines, path, 0, main_end, "function", unique("main", 1), b, _sig_from_line(lines[main_start]))
                )
        floor = events[-1].end_line if events else 0
        for idx_l, (l_idx, lname) in enumerate(labels):
            st = _attach_bat_comments(lines, l_idx, floor)
            next_l = labels[idx_l + 1][0] if idx_l + 1 < len(labels) else n
            if idx_l + 1 < len(labels):
                next_st = _attach_bat_comments(lines, next_l, l_idx + 1)
                en = next_st - 1
            else:
                en = n - 1
            while en > l_idx and not lines[en].strip():
                en -= 1
            en = max(l_idx, en)
            st = max(st, floor)
            events.append(_mk(lines, path, st, en, "function", unique(lname, l_idx + 1), b, _sig_from_line(lines[l_idx])))
            floor = en + 1
    else:
        # No labels: chunk logical script blocks or emit whole script as main
        first_code = 0
        while first_code < n and (not lines[first_code].strip() or _BAT_CMT_RX.match(lines[first_code])):
            first_code += 1
        sig = _sig_from_line(lines[first_code]) if first_code < n else _sig_from_line(lines[0])
        events.append(_mk(lines, path, 0, n - 1, "function", unique("main", 1), b, sig))
    return tuple(events)


# =============================================================================
# 4. Yul / EVM IR (.yul)
# =============================================================================

_YUL_OBJ_RX = re.compile(r"^\s*object\s+\"([^\"]+)\"\s*\{?")
_YUL_CODE_RX = re.compile(r"^\s*(code)\s*\{?")
_YUL_DATA_RX = re.compile(r"^\s*data\s+\"([^\"]+)\"")
_YUL_FN_RX = re.compile(r"^\s*function\s+([A-Za-z_$][A-Za-z0-9_$.]*)\s*\(")
_YUL_STMT_RX = re.compile(r"^\s*(?:let\s+([A-Za-z_$][A-Za-z0-9_$.]*)|switch\b|if\b|for\b|\{)")


def extract_yul_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Yul / EVM IR (`.yul`): `object "..."` containers, `code {}` containers, `data "..."`, and `function` defs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []

    def _scan(lo: int, hi_excl: int, prefix: str) -> None:
        floor = lo
        i = lo
        while i < hi_excl:
            ml = masked[i]
            if not ml.strip():
                i += 1
                continue
            m_obj = _YUL_OBJ_RX.match(lines[i]) if ml.lstrip().startswith("object") else None
            m_code = _YUL_CODE_RX.match(ml)
            m_data = _YUL_DATA_RX.match(lines[i]) if ml.lstrip().startswith("data") else None
            m_fn = _YUL_FN_RX.match(ml)

            if m_obj or m_code:
                raw_name = m_obj.group(1) if m_obj else "code"
                qname = f"{prefix}.{raw_name}" if prefix else raw_name
                kind = "module" if m_obj else "class"
                st = _attach_c_doc_blank(lines, i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                if has_b and close_l > open_l:
                    inner_lo = open_l + 1
                    inner_hi = close_l  # exclusive
                    first_inner: int | None = None
                    for k in range(inner_lo, inner_hi):
                        mk = masked[k]
                        if _YUL_OBJ_RX.match(lines[k]) or _YUL_CODE_RX.match(mk) or _YUL_DATA_RX.match(lines[k]) or _YUL_FN_RX.match(mk):
                            first_inner = k
                            break
                    if first_inner is not None:
                        first_st = _attach_c_doc_blank(lines, first_inner, inner_lo)
                        hdr_end = max(open_l, first_st - 1)
                        events.append(
                            _mk(
                                lines, path, st, hdr_end, kind, unique(qname, i + 1), b,
                                _sig_from_line(lines[i]), container_end_line=close_l + 1,
                            )
                        )
                        _scan(hdr_end + 1, inner_hi, qname)
                    else:
                        events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                    floor = close_l + 1
                    i = max(i + 1, close_l + 1)
                    continue
                else:
                    events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                    floor = close_l + 1
                    i = max(i + 1, close_l + 1)
                    continue

            if m_fn:
                fname = f"{prefix}.{m_fn.group(1)}" if prefix else m_fn.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                _open_l, close_l, _has_b = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                events.append(_mk(lines, path, st, close_l, "function", unique(fname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, close_l + 1)
                continue

            if m_data:
                dname = f"{prefix}.data:{m_data.group(1)}" if prefix else f"data:{m_data.group(1)}"
                st = _attach_c_doc_blank(lines, i, floor)
                events.append(_mk(lines, path, st, i, "const", unique(dname, i + 1), b, _sig_from_line(lines[i])))
                floor = i + 1
                i += 1
                continue

            # Top-level bare block `{ ... }` (very common in standalone Yul test/IR files)
            if ml.strip() == "{":
                st = _attach_c_doc_blank(lines, i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                if has_b and close_l > open_l:
                    inner_lo = open_l + 1
                    inner_hi = close_l
                    first_inner = None
                    for k in range(inner_lo, inner_hi):
                        mk = masked[k]
                        if _YUL_OBJ_RX.match(mk) or _YUL_CODE_RX.match(mk) or _YUL_FN_RX.match(mk):
                            first_inner = k
                            break
                    if first_inner is not None:
                        first_st = _attach_c_doc_blank(lines, first_inner, inner_lo)
                        hdr_end = max(open_l, first_st - 1)
                        qname = f"{prefix}.block" if prefix else "block"
                        events.append(
                            _mk(
                                lines, path, st, hdr_end, "block", unique(qname, i + 1), b,
                                _sig_from_line(lines[i]), container_end_line=close_l + 1,
                            )
                        )
                        _scan(hdr_end + 1, inner_hi, prefix)
                    else:
                        events.append(_mk(lines, path, st, close_l, "block", unique("block", i + 1), b, _sig_from_line(lines[i])))
                    floor = close_l + 1
                    i = max(i + 1, close_l + 1)
                    continue
            i += 1

    _scan(0, n, "")
    if not events:
        events.append(_mk(lines, path, 0, n - 1, "module", unique("yul_unit", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 5. SMT-LIB 2 (.smt2)
# =============================================================================

_SMT_HEAD_RX = re.compile(r"^\s*\(\s*([A-Za-z0-9_!+-]+)(?:\s+(\|[^|]*\||[A-Za-z0-9_!.$+-]+))?")
_SMT_KIND_MAP = {
    "set-logic": "imports",
    "set-option": "imports",
    "set-info": "imports",
    "declare-sort": "type",
    "define-sort": "type",
    "declare-datatype": "type",
    "declare-datatypes": "type",
    "declare-const": "const",
    "declare-fun": "function",
    "define-fun": "function",
    "define-fun-rec": "function",
    "define-funs-rec": "function",
    "assert": "block",
    "check-sat": "function",
    "check-sat-assuming": "function",
    "get-model": "function",
    "get-value": "function",
    "get-unsat-core": "function",
    "push": "block",
    "pop": "block",
    "exit": "block",
}


def _mask_smt2_lines(lines: Sequence[str]) -> list[str]:
    """Mask `;` line comments, `"..."` strings, and `|...|` quoted symbols for balanced paren scanning."""
    out: list[str] = []
    in_str = False
    in_bar = False
    for raw in lines:
        chars: list[str] = []
        i = 0
        L = len(raw)
        while i < L:
            c = raw[i]
            if in_str:
                if c == '"' and i + 1 < L and raw[i + 1] == '"':
                    chars.append("  ")
                    i += 2
                    continue
                if c == '"':
                    in_str = False
                chars.append(" ")
                i += 1
                continue
            if in_bar:
                if c == "|":
                    in_bar = False
                chars.append(" ")
                i += 1
                continue
            if c == ";":
                chars.append(" " * (L - i))
                break
            if c == '"':
                in_str = True
                chars.append(" ")
                i += 1
                continue
            if c == "|":
                in_bar = True
                chars.append(" ")
                i += 1
                continue
            chars.append(c)
            i += 1
        out.append("".join(chars))
    return out


def _attach_semi_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if s.startswith(";"):
            cur = k
            k -= 1
            continue
        break
    return cur


def extract_smt2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SMT-LIB 2 (`.smt2`): top-level S-expression commands (`set-logic`, `declare-*`, `define-*`, `assert`, `check-sat`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_smt2_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []

    floor = 0
    i = 0
    while i < n:
        ml = masked[i]
        if not ml.strip():
            i += 1
            continue
        if "(" not in ml:
            i += 1
            continue
        st = _attach_semi_doc_blank(lines, i, floor)
        # Find matching balanced `)` across lines
        depth = 0
        end_l = i
        j = i
        started = False
        while j < n:
            for ch in masked[j]:
                if ch == "(":
                    depth += 1
                    started = True
                elif ch == ")":
                    depth -= 1
            end_l = j
            if started and depth <= 0:
                break
            j += 1

        m = _SMT_HEAD_RX.match(lines[i])
        cmd = m.group(1) if m else "expr"
        sym = (m.group(2) or "").strip("|") if m else ""
        kind = _SMT_KIND_MAP.get(cmd, "block")

        # Coalesce consecutive single-line `set-info` / `set-option` / `set-logic` headers into one imports block
        if kind == "imports" and end_l == i:
            k = end_l + 1
            while k < n:
                if not masked[k].strip():
                    k += 1
                    continue
                mk = _SMT_HEAD_RX.match(lines[k])
                if mk and _SMT_KIND_MAP.get(mk.group(1), "") == "imports" and masked[k].count("(") == masked[k].count(")"):
                    end_l = k
                    k += 1
                    continue
                break
            name = "smt_header"
        else:
            name = f"{cmd}:{sym}" if sym and cmd not in ("assert", "check-sat", "push", "pop", "exit") else cmd

        events.append(_mk(lines, path, st, end_l, kind, unique(name[:64], i + 1), b, _sig_from_line(lines[i])))
        floor = end_l + 1
        i = end_l + 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "block", unique("smt2_script", 1), b, _sig_from_line(lines[0])))
    return tuple(events)
