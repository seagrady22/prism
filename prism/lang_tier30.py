"""Skeleton extractors for Tier-30 universal OSS languages (stdlib only):
Fennel (`.fnl`), Bluespec SystemVerilog (`.bsv`), Ballerina (`.bal`),
Q# (`.qs`), and Hy Lisp (`.hy`).

Expands Prism v7.7 to 136 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_fennel_skeleton",
    "extract_bluespec_skeleton",
    "extract_ballerina_skeleton",
    "extract_qsharp_skeleton",
    "extract_hy_skeleton",
]


def _mask_semi_lisp(lines: Sequence[str]) -> list[str]:
    """Mask `;` line comments and `"..."` strings for Lisp dialects (Fennel, Hy)."""
    out: list[str] = []
    in_dq = False
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if in_dq:
                if ch == "\\" and i + 1 < n:
                    buf.append("  "); i += 2
                elif ch == '"':
                    in_dq = False; buf.append(" "); i += 1
                else:
                    buf.append(" "); i += 1
                continue
            if ch == ";":
                buf.append(" " * (n - i)); break
            if ch == '"':
                in_dq = True; buf.append(" "); i += 1; continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def _find_lisp_form_end(masked: Sequence[str], start_i: int, n: int) -> int:
    depth = 0
    started = False
    for j in range(start_i, n):
        for ch in masked[j]:
            if ch in "([{":
                depth += 1; started = True
            elif ch in ")]}" and depth > 0:
                depth -= 1
                if started and depth == 0:
                    return j
    return n - 1


# =============================================================================
# 1. Fennel (.fnl — Lisp-to-Lua Language)
# =============================================================================

_FNL_HEAD_RX = re.compile(r"^\s*\(\s*([A-Za-z0-9_?!*+/<>=.-]+)(?:\s+([A-Za-z0-9_?!*+/<>=.:-]+))?")
_FNL_IMP_KW = frozenset({"import-macros", "require-macros", "include"})
_FNL_FN_KW = frozenset({"fn", "macro", "macros", "lambda", "λ", "hashfn"})
_FNL_VAR_KW = frozenset({"local", "var", "global", "let"})


def extract_fennel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Fennel (`.fnl`): `(import-macros/local require)`, `(fn/macro/lambda)`, `(local/var/global)`, top-level forms."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_semi_lisp(lines)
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

        mh = _FNL_HEAD_RX.match(ms)
        if mh:
            kw, arg = mh.group(1), mh.group(2) or ""
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _find_lisp_form_end(masked, i, n)
            raw_chunk = "\n".join(lines[i : end_i + 1])
            is_imp = kw in _FNL_IMP_KW or (kw in _FNL_VAR_KW and "(require " in raw_chunk)
            if is_imp:
                j = end_i + 1
                while j < n:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    jmh = _FNL_HEAD_RX.match(jm)
                    if jmh and (jmh.group(1) in _FNL_IMP_KW or (jmh.group(1) in _FNL_VAR_KW and "(require " in lines[j])):
                        end_i = _find_lisp_form_end(masked, j, n)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            elif kw in _FNL_FN_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"{kw}_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            elif kw in _FNL_VAR_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"{kw}_L{i + 1}"
                kind = "block" if (end_i - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            else:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{kw}_{arg}" if arg else kw).strip("_") or f"form_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Bare top-level table/literal return e.g. `{: foo : bar}`
        if ms[0] in "{[":
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _find_lisp_form_end(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "block", unique(f"export_L{i + 1}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. Bluespec SystemVerilog (.bsv — Guarded Atomic Action HDL)
# =============================================================================

_BSV_IMP_RX = re.compile(r"^\s*(?:package|import|export|`include|`define)\b")
_BSV_MOD_RX = re.compile(r"^\s*(?:module|interface|typeclass|instance)\b(?:\s*#?\s*\([^)]*\))?(?:\s*\[[^\]]*\])?\s+([A-Za-z_][A-Za-z0-9_]*)")
_BSV_FN_RX = re.compile(
    r"^\s*(?:rule\s+([A-Za-z_][A-Za-z0-9_]*)|(?:function|method)\s+(?:[A-Za-z0-9_#()<>:, \t]+?\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|;|=|$))"
)
_BSV_TYPE_RX = re.compile(r"^\s*typedef\b")
_BSV_END_MAP = {
    "module": "endmodule",
    "interface": "endinterface",
    "typeclass": "endtypeclass",
    "instance": "endinstance",
    "function": "endfunction",
    "method": "endmethod",
    "rule": "endrule",
}


def extract_bluespec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Bluespec SystemVerilog (`.bsv`): `package`/`import`, `typedef`, `interface`/`module` with nested `rule`/`method`, `function`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_bsv_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.startswith("(*") and prev.endswith("*)"):
                st -= 1
                st = _attach_c_doc_ml(lines, st, fl)
                continue
            break
        return st

    def _find_end_kw(start_i: int, end_lim: int, open_kw: str, end_kw: str) -> int:
        open_rx = re.compile(rf"\b{open_kw}\b")
        close_rx = re.compile(rf"\b{end_kw}\b")
        depth = 0
        for j in range(start_i, end_lim):
            jm = masked[j]
            depth += len(open_rx.findall(jm))
            depth -= len(close_rx.findall(jm))
            if depth <= 0:
                return j
        return end_lim - 1

    def _walk(start_i: int, end_lim: int, prefix: str, in_mod: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms.startswith("endpackage") or (ms.startswith("(*") and ms.endswith("*)")):
                i += 1
                continue

            if _BSV_IMP_RX.match(lines[i]) and not in_mod:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    if not masked[j].strip():
                        j += 1; continue
                    if _BSV_IMP_RX.match(lines[j]):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            if _BSV_TYPE_RX.match(ms) and not in_mod:
                st = _attach_bsv_doc(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                # Scan to final `;` if brace closed before alias (`typedef struct { ... } Foo;`)
                while end_i + 1 < end_lim and ";" not in masked[end_i]:
                    end_i += 1
                m_nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:#\s*\([^)]*\))?\s*;", masked[end_i])
                nm = m_nm.group(1) if m_nm else f"typedef_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "class", unique(f"{prefix}{nm}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mmod = _BSV_MOD_RX.match(ms)
            if mmod and not in_mod:
                kw = ms.split()[0]
                end_kw = _BSV_END_MAP[kw]
                st = _attach_bsv_doc(i, floor)
                end_i = _find_end_kw(i, end_lim, kw, end_kw)
                nm = mmod.group(1)
                sym = unique(f"{prefix}{nm}", i + 1)
                if kw == "module" and end_i > i + 1:
                    before = len(events)
                    _walk(i + 1, end_i, f"{sym}.", in_mod=True)
                    if len(events) > before:
                        head_end = max(i, events[before].start_line - 2)
                        while head_end > i and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mfn = _BSV_FN_RX.match(ms)
            if mfn:
                kw = ms.split()[0]
                if kw in _BSV_END_MAP:
                    st = _attach_bsv_doc(i, floor)
                    # One-line `function ... = ...;` vs `function ... endfunction`
                    if kw in ("function", "method") and "=" in ms and ";" in ms and _BSV_END_MAP[kw] not in ms:
                        end_i = i
                    else:
                        end_i = _find_end_kw(i, end_lim, kw, _BSV_END_MAP[kw])
                    nm = mfn.group(1) or mfn.group(2) or f"{kw}_L{i + 1}"
                    events.append(_mk(lines, path, st, end_i, "method" if in_mod else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Ballerina (.bal — Cloud-Native Network Programming Language)
# =============================================================================

_BAL_IMP_RX = re.compile(r"^\s*import\s+")
_BAL_CLS_RX = re.compile(
    r"^\s*(?:(?:public|isolated|client|service|distinct|readonly)\s+)*(class|service|object)\b(?:\s+([A-Za-z_][A-Za-z0-9_/.-]*))?"
)
_BAL_TYPE_RX = re.compile(r"^\s*(?:public\s+)?(?:type|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")
_BAL_FN_RX = re.compile(
    r"^\s*(?:(?:public|private|isolated|transactional|remote|resource)\s+)*function\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)?([A-Za-z0-9_./\[\]-]+)\s*\("
)
_BAL_CONST_RX = re.compile(r"^\s*(?:public\s+)?(?:const|final|configurable|listener)\s+")


def extract_ballerina_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ballerina (`.bal`): `import`, `type`/`enum`, `class`/`service` containers with `function`/`resource`/`remote` methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_bal_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.startswith(("#", "@")):
                st -= 1
                st = _attach_c_doc_ml(lines, st, fl)
                continue
            break
        return st

    def _walk(start_i: int, end_lim: int, prefix: str, in_cls: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms.startswith(("#", "@")):
                i += 1
                continue

            if _BAL_IMP_RX.match(ms) and not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _BAL_IMP_RX.match(jm):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _BAL_CLS_RX.match(ms)
            if mc and not in_cls and "{" in "\n".join(masked[i : min(end_lim, i + 4)]):
                kw, raw_nm = mc.group(1), mc.group(2) or f"{mc.group(1)}_L{i + 1}"
                nm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_") or f"{kw}_L{i + 1}"
                st = _attach_bal_doc(i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_cls=True)
                    if len(events) > before:
                        head_end = max(open_idx, events[before].start_line - 2)
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    else:
                        events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mt = _BAL_TYPE_RX.match(ms)
            if mt and not in_cls:
                st = _attach_bal_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{mt.group(1)}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _BAL_FN_RX.match(ms)
            if mf:
                st = _attach_bal_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                nm = re.sub(r"[^A-Za-z0-9_]+", "_", mf.group(1)).strip("_") or f"fn_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "method" if in_cls else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            if _BAL_CONST_RX.match(ms) and not in_cls:
                st = _attach_bal_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                m_nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;)", ms)
                nm = m_nm.group(1) if m_nm else f"const_L{i + 1}"
                kind = "block" if (end_idx - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. Q# (.qs — Microsoft Quantum Programming Language)
# =============================================================================

_QS_NS_RX = re.compile(r"^\s*namespace\s+([A-Za-z_][A-Za-z0-9_.]*)")
_QS_IMP_RX = re.compile(r"^\s*(?:open|import|export)\s+")
_QS_OP_RX = re.compile(r"^\s*(?:(?:internal|public)\s+)?(operation|function)\s+([A-Za-z_][A-Za-z0-9_]*)")
_QS_TYPE_RX = re.compile(r"^\s*(?:(?:internal|public)\s+)?(newtype|struct)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_qsharp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Q# (`.qs`): `namespace`, `open`/`import`, `newtype`/`struct`, `operation`/`function` with `@Attr` & `///` docs."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_qs_doc(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev = lines[st - 1].strip()
            if prev.startswith("@"):
                st -= 1
                st = _attach_c_doc_ml(lines, st, fl)
                continue
            break
        return st

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms.startswith("@"):
                i += 1
                continue

            mns = _QS_NS_RX.match(ms)
            if mns:
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{mns.group(1)}", i + 1)
                if has_b and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.")
                    if len(events) > before:
                        head_end = max(open_idx, events[before].start_line - 2)
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_idx + 1))
                    else:
                        events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            if _QS_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _QS_IMP_RX.match(jm):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mt = _QS_TYPE_RX.match(ms)
            if mt:
                st = _attach_qs_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "class", unique(f"{prefix}{mt.group(2)}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mo = _QS_OP_RX.match(ms)
            if mo:
                st = _attach_qs_doc(i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "func", unique(f"{prefix}{mo.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. Hy (.hy — Lisp Dialect Embedded in Python AST)
# =============================================================================

_HY_HEAD_RX = re.compile(r"^\s*\(\s*([A-Za-z0-9_?!*+/<>=.-]+)(?:\s+(?:\[[^\]]*\]\s+)?([A-Za-z0-9_?!*+/<>=.:-]+))?")
_HY_IMP_KW = frozenset({"import", "require"})
_HY_CLS_KW = frozenset({"defclass"})
_HY_FN_KW = frozenset({"defn", "defn/a", "defmacro", "defmacro/g!", "defreader", "defmain"})
_HY_VAR_KW = frozenset({"setv", "def"})


def extract_hy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Hy Lisp (`.hy`): `(import/require)`, `(defclass)`, `(defn/defmacro/defreader)`, `(setv)`, top-level forms."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_semi_lisp(lines)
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

        mh = _HY_HEAD_RX.match(ms)
        if mh:
            kw, arg = mh.group(1), mh.group(2) or ""
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = _find_lisp_form_end(masked, i, n)
            if kw in _HY_IMP_KW:
                j = end_i + 1
                while j < n:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    jmh = _HY_HEAD_RX.match(jm)
                    if jmh and jmh.group(1) in _HY_IMP_KW:
                        end_i = _find_lisp_form_end(masked, j, n)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            elif kw in _HY_CLS_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"class_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), band or "TYPES", _sig_from_line(lines[i])))
            elif kw in _HY_FN_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"{kw}_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            elif kw in _HY_VAR_KW:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", arg).strip("_") or f"{kw}_L{i + 1}"
                kind = "block" if (end_i - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            else:
                nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{kw}_{arg}" if arg else kw).strip("_") or f"form_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)
