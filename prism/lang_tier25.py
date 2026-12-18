"""Skeleton extractors for Tier-25 universal OSS languages (stdlib only):
Mojo (`.mojo`), Chapel (`.chpl`), Modelica (`.mo`),
Nushell (`.nu`), and Standard ML (`.sml`, `.sig`).

Expands Prism v7.2 to 111 universal languages (100% Python stdlib, zero external deps).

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
    "extract_mojo_skeleton",
    "extract_chapel_skeleton",
    "extract_modelica_skeleton",
    "extract_nushell_skeleton",
    "extract_sml_skeleton",
]


# =============================================================================
# 1. Mojo (.mojo — Modular Systems/GPU Python Superset)
# =============================================================================

_MOJO_IMP_RX = re.compile(r"^(?:from\s+\S+\s+import\b|import\s+\S+)")
_MOJO_CONT_RX = re.compile(r"^(?:struct|trait|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_MOJO_FN_RX = re.compile(r"^(?:(?:async|static|comptime)\s+)*(?:fn|def)\s+([A-Za-z_][A-Za-z0-9_]*)")
_MOJO_ALIAS_RX = re.compile(r"^(?:alias|comptime|var|let)\s+([A-Za-z_][A-Za-z0-9_]*)")


def _mojo_indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _attach_mojo_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    while st > floor:
        prev = lines[st - 1].strip()
        if not prev:
            break
        if prev.startswith(("#", "@")):
            st -= 1
            continue
        break
    return st


def extract_mojo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Mojo (`.mojo`): imports, `struct`/`trait`/`class` containers, `fn`/`def` methods, `alias`/`comptime` constants."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _block_end(start_i: int, end_lim: int, base_ind: int) -> int:
        # First advance past multi-line signature `(...)` / `[...]` until `:`
        depth = 0
        j = start_i
        sig_end = start_i
        while j < end_lim:
            code = lines[j].split("#", 1)[0]
            for ch in code:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth = max(0, depth - 1)
            sig_end = j
            if depth == 0 and code.rstrip().endswith(":"):
                break
            if depth == 0 and j > start_i:
                break
            j += 1
        end_i = sig_end
        k = sig_end + 1
        while k < end_lim:
            s = lines[k].strip()
            if not s or s.startswith("#"):
                k += 1
                continue
            if _mojo_indent(lines[k]) > base_ind:
                end_i = k
                k += 1
                continue
            break
        return end_i

    def _walk(start_i: int, end_lim: int, prefix: str, indent: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            s = lines[i].strip()
            if not s or s.startswith("#") or _mojo_indent(lines[i]) != indent:
                i += 1
                continue

            if not prefix and _MOJO_IMP_RX.match(s):
                st = _attach_mojo_doc(lines, i, floor)
                end_i = i
                j = i
                while j < end_lim:
                    js = lines[j].strip()
                    if not js or js.startswith("#"):
                        j += 1
                        continue
                    if _mojo_indent(lines[j]) == indent and _MOJO_IMP_RX.match(js):
                        # Handle parenthesized multi-line import
                        if "(" in js and ")" not in js:
                            while j + 1 < end_lim and ")" not in lines[j]:
                                j += 1
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _MOJO_CONT_RX.match(s)
            if mc:
                st = _attach_mojo_doc(lines, i, floor)
                end_i = _block_end(i, end_lim, indent)
                sym = unique(f"{prefix}{mc.group(1)}", i + 1)
                child_ind = next((_mojo_indent(lines[k]) for k in range(i + 1, end_i + 1) if lines[k].strip() and not lines[k].lstrip().startswith("#") and _mojo_indent(lines[k]) > indent), None)
                before = len(events)
                if child_ind is not None:
                    _walk(i + 1, end_i + 1, f"{sym}.", child_ind)
                if len(events) > before:
                    head_end = max(i, events[before].start_line - 2)
                    while head_end > i and not lines[head_end].strip():
                        head_end -= 1
                    if head_end >= st and head_end < events[before].start_line - 1:
                        events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _MOJO_FN_RX.match(s)
            if mf:
                st = _attach_mojo_doc(lines, i, floor)
                end_i = _block_end(i, end_lim, indent)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            ma = _MOJO_ALIAS_RX.match(s)
            if ma:
                st = _attach_mojo_doc(lines, i, floor)
                depth = sum(lines[i].count(c) - lines[i].count(d) for c, d in (("(", ")"), ("[", "]"), ("{", "}")))
                end_i = i
                while end_i + 1 < end_lim and depth > 0:
                    end_i += 1
                    depth += sum(lines[end_i].count(c) - lines[end_i].count(d) for c, d in (("(", ")"), ("[", "]"), ("{", "}")))
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{ma.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)


# =============================================================================
# 2. Chapel (.chpl — Cray/HPE Parallel HPC Language)
# =============================================================================

_CHPL_IMP_RX = re.compile(r"^\s*(?:(?:public|private)\s+)?(?:use|import|include)\b")
_CHPL_CONT_RX = re.compile(r"^\s*(?:(?:public|private|pragma\s+\"[^\"]*\"\s+)*)(module|class|record|union|interface)\s+([A-Za-z_][A-Za-z0-9_]*)")
_CHPL_FN_RX = re.compile(r"^\s*(?:(?:public|private|inline|override|export|extern|pragma\s+\"[^\"]*\"\s+)*)(?:proc|iter|operator)\s+(?:[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_]*|[^\s(]+)")
_CHPL_CONST_RX = re.compile(r"^\s*(?:(?:public|private|config|extern)\s+)*(?:param|const|type|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_chapel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Chapel (`.chpl`): `use`/`import`, `module`/`class`/`record`, `proc`/`iter`/`operator`, `config param`/`const`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_type: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not in_type and _CHPL_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _CHPL_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _CHPL_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_type=(kw != "module"))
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

            mf = _CHPL_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                nm = re.sub(r"[^A-Za-z0-9_]+", "_", mf.group(1)).strip("_") or f"op_L{i + 1}"
                events.append(_mk(lines, path, st, end_idx, "method" if in_type else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mco = _CHPL_CONST_RX.match(ms)
            if mco:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mco.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Modelica (.mo — Multi-Domain Physical System Modeling)
# =============================================================================

_MO_IMP_RX = re.compile(r"^\s*(?:within|import|extends)\b")
_MO_DECL_RX = re.compile(
    r"^\s*(?:(?:encapsulated|partial|expandable|impure|pure|replaceable|redeclare)\s+)*"
    r"(package|model|block|connector|record|function|class|type)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_modelica_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Modelica (`.mo`): `within`/`import`, nested `package`/`model`/`block`/`function`/`record` ... `end Name;`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _find_mo_end(start_i: int, end_lim: int, name: str) -> int:
        end_rx = re.compile(rf"^\s*end\s+{re.escape(name)}\s*;")
        for j in range(start_i, end_lim):
            if end_rx.match(masked[j]):
                return j
            if j == start_i and ";" in masked[j] and "=" in masked[j]:
                return j
        return end_lim - 1

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if _MO_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _MO_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _MO_DECL_RX.match(ms)
            if md:
                kw, nm = md.group(1), md.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = _find_mo_end(i, end_lim, nm)
                sym = unique(f"{prefix}{nm}", i + 1)
                if kw in ("package", "model", "block") and end_i > i + 2:
                    before = len(events)
                    _walk(i + 1, end_i, f"{sym}.")
                    if len(events) > before:
                        head_end = max(i, events[before].start_line - 2)
                        while head_end > i and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    kind = "func" if kw == "function" else "class"
                    events.append(_mk(lines, path, st, end_i, kind, sym, b if kind == "func" else (band or "TYPES"), _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 4. Nushell (.nu — Structured Typed Data Shell)
# =============================================================================

_NU_IMP_RX = re.compile(r"^\s*(?:export\s+)?(?:use|source|overlay\s+use|module)\b")
_NU_DEF_RX = re.compile(r"^\s*(?:export\s+)?(?:def|extern|alias)\s+(?:--env\s+|--wrapped\s+)*\"?([A-Za-z0-9_.:/-]+(?:\s+[A-Za-z0-9_.-]+)?)\"?")
_NU_CONST_RX = re.compile(r"^\s*(?:export\s+)?(?:const|let|mut)\s+([A-Za-z_][A-Za-z0-9_-]*)")


def extract_nushell_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Nushell (`.nu`): `use`/`source`/`module`, `def`/`export def`/`extern`/`alias`, `const`/`let`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _find_nu_block(start_i: int) -> int:
        depth = 0
        opened = False
        for j in range(start_i, n):
            code = lines[j].split("#", 1)[0]
            in_q = ""
            for ch in code:
                if in_q:
                    if ch == in_q:
                        in_q = ""
                    continue
                if ch in ('"', "'", "`"):
                    in_q = ch
                elif ch in "{[(":
                    depth += 1
                    opened = True
                elif ch in "}])":
                    depth = max(0, depth - 1)
            if opened and depth == 0:
                return j
            if not opened and j >= start_i + 4:
                return start_i
        return n - 1 if opened else start_i

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#") or lines[i][0].isspace():
            i += 1
            continue

        if _NU_IMP_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_nu_block(i) if "{" in s else i
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _NU_DEF_RX.match(s)
        if md:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_nu_block(i)
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", md.group(1).strip()).strip("_") or f"cmd_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _NU_CONST_RX.match(s)
        if mc:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_nu_block(i) if any(c in s for c in "{[(") else i
            events.append(_mk(lines, path, st, end_i, "const", unique(mc.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. Standard ML (.sml, .sig — MLton / CakeML / SML/NJ)
# =============================================================================

_SML_IMP_RX = re.compile(r"^\s*(?:open|local|infix[rl]?|nonfix)\b")
_SML_CONT_RX = re.compile(r"^\s*(structure|signature|functor)\s+([A-Za-z_][A-Za-z0-9_']*)")
_SML_TYPE_RX = re.compile(r"^\s*(?:datatype|eqtype|type|exception|abstype)\s+(?:'[a-z0-9_]+\s+|\([^)]*\)\s+)?([A-Za-z_][A-Za-z0-9_']*)")
_SML_FN_RX = re.compile(r"^\s*(?:fun|val)\s+(?:rec\s+)?([A-Za-z_][A-Za-z0-9_']*)")


def extract_sml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Standard ML (`.sml`, `.sig`): `structure`/`signature`/`functor`, `datatype`/`type`/`exception`, `fun`/`val`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    in_blk = 0
    for i, raw in enumerate(lines):
        s = raw.strip()
        if "(*" in s:
            in_blk += s.count("(*")
        if "*)" in s:
            in_blk = max(0, in_blk - s.count("*)"))
            if in_blk == 0 and s.endswith("*)"):
                continue
        if in_blk > 0 or not s:
            continue
        indent = len(raw) - len(raw.lstrip())
        if indent > 3:
            continue
        if _SML_IMP_RX.match(s) and indent == 0:
            anchors.append((i, "imports", "imports"))
            continue
        mc = _SML_CONT_RX.match(s)
        if mc:
            anchors.append((i, "class", mc.group(2)))
            continue
        mt = _SML_TYPE_RX.match(s)
        if mt:
            anchors.append((i, "class", mt.group(1)))
            continue
        mf = _SML_FN_RX.match(s)
        if mf:
            anchors.append((i, "func", mf.group(1)))

    merged: list[tuple[int, str, str]] = []
    idx = 0
    while idx < len(anchors):
        li, k, nm = anchors[idx]
        if k == "imports":
            j = idx + 1
            while j < len(anchors) and anchors[j][1] == "imports":
                j += 1
            merged.append((li, k, nm))
            idx = j
            continue
        merged.append((li, k, nm))
        idx += 1

    floor = 0
    for idx_m, (li, k, nm) in enumerate(merged):
        st = li
        while st > floor and lines[st - 1].strip().startswith("(*") and lines[st - 1].strip().endswith("*)"):
            st -= 1
        nxt = merged[idx_m + 1][0] if idx_m + 1 < len(merged) else n
        end_i = max(li, nxt - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique("imports" if k == "imports" else nm, li + 1), band or ("TYPES" if k == "class" else b), _sig_from_line(lines[li])))
        floor = end_i + 1

    return tuple(events)
