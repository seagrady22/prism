"""Skeleton extractors for Tier-24 universal OSS languages (stdlib only):
GDScript (`.gd`), QML (`.qml`), ReScript (`.res`, `.resi`),
F* (`.fst`, `.fsti`), and P4 (`.p4`).

Expands Prism v7.1 beyond 100 to 105 universal languages (100% Python stdlib, zero external deps).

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
    "extract_gdscript_skeleton",
    "extract_qml_skeleton",
    "extract_rescript_skeleton",
    "extract_fstar_skeleton",
    "extract_p4_skeleton",
]


# =============================================================================
# 1. GDScript (.gd — Godot Engine)
# =============================================================================

_GD_HDR_RX = re.compile(r"^(?:@tool\b|@icon\b|class_name\b|extends\b)")
_GD_CLASS_RX = re.compile(r"^class\s+([A-Za-z_][A-Za-z0-9_]*)")
_GD_FN_RX = re.compile(r"^(?:static\s+)?func\s+([A-Za-z_][A-Za-z0-9_]*)")
_GD_SIG_RX = re.compile(r"^signal\s+([A-Za-z_][A-Za-z0-9_]*)")
_GD_ENUM_RX = re.compile(r"^enum(?:\s+([A-Za-z_][A-Za-z0-9_]*))?\s*\{")
_GD_VAR_RX = re.compile(r"^(?:@[A-Za-z_][A-Za-z0-9_]*(?:\([^)]*\))?\s+)*(const|var)\s+([A-Za-z_][A-Za-z0-9_]*)")


def _gd_indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _attach_gd_doc(lines: Sequence[str], idx: int, floor: int) -> int:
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


def extract_gdscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GDScript (`.gd`): `extends`/`class_name`, `signal`/`enum`/`const`/`var`, `class` containers & `func` methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _block_end(start_i: int, end_lim: int, base_ind: int) -> int:
        # Advance past multi-line `(...)` signatures like `func foo(\n  a: int,\n) -> void:`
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
            if depth == 0 and (code.rstrip().endswith(":") or j == start_i and "(" not in code):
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
            if _gd_indent(lines[k]) > base_ind:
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
            if not s or s.startswith("#") or _gd_indent(lines[i]) != indent:
                i += 1
                continue

            if not prefix and _GD_HDR_RX.match(s):
                st = _attach_gd_doc(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    js = lines[j].strip()
                    if not js or js.startswith("#"):
                        j += 1
                        continue
                    if _gd_indent(lines[j]) == indent and _GD_HDR_RX.match(js):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("header", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _GD_CLASS_RX.match(s)
            if mc:
                st = _attach_gd_doc(lines, i, floor)
                end_i = _block_end(i, end_lim, indent)
                sym = unique(f"{prefix}{mc.group(1)}", i + 1)
                child_ind = next((_gd_indent(lines[k]) for k in range(i + 1, end_i + 1) if lines[k].strip() and not lines[k].lstrip().startswith("#")), None)
                before = len(events)
                if child_ind is not None and child_ind > indent:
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

            mf = _GD_FN_RX.match(s)
            if mf:
                st = _attach_gd_doc(lines, i, floor)
                end_i = _block_end(i, end_lim, indent)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            me = _GD_ENUM_RX.match(s)
            if me:
                st = _attach_gd_doc(lines, i, floor)
                _, end_i = _find_matching_brace(lines, i, end_lim)
                if end_i < i:
                    end_i = i
                nm = me.group(1) or f"enum_L{i + 1}"
                events.append(_mk(lines, path, st, end_i, "class", unique(f"{prefix}{nm}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            msig = _GD_SIG_RX.match(s)
            if msig:
                st = _attach_gd_doc(lines, i, floor)
                events.append(_mk(lines, path, st, i, "const", unique(f"{prefix}{msig.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = i + 1
                i = floor
                continue

            mv = _GD_VAR_RX.match(s)
            if mv:
                st = _attach_gd_doc(lines, i, floor)
                end_i = _block_end(i, end_lim, indent)
                # Handle multi-line `[ ... ]` or `{ ... }` initializers at same indent
                depth = sum(lines[i].count(c) - lines[i].count(d) for c, d in (("(", ")"), ("[", "]"), ("{", "}")))
                if depth > 0:
                    j = i
                    while j + 1 < end_lim and depth > 0:
                        j += 1
                        depth += sum(lines[j].count(c) - lines[j].count(d) for c, d in (("(", ")"), ("[", "]"), ("{", "}")))
                    end_i = max(end_i, j)
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{mv.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)


# =============================================================================
# 2. QML (.qml — Qt Declarative UI + JS)
# =============================================================================

_QML_IMP_RX = re.compile(r"^\s*(?:import|pragma)\b")
_QML_OBJ_RX = re.compile(r"^\s*(?:([A-Za-z_][A-Za-z0-9_]*)\s*:\s*)?([A-Z][A-Za-z0-9_.]*)\s*\{")
_QML_FN_RX = re.compile(r"^\s*function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_QML_PROP_RX = re.compile(r"^\s*(?:default\s+|readonly\s+|required\s+)*(?:property\s+[A-Za-z0-9_<>.]+\s+|signal\s+|component\s+)([A-Za-z_][A-Za-z0-9_]*)")
_QML_HANDLER_RX = re.compile(r"^\s*(on[A-Z][A-Za-z0-9_]*)\s*:")


def extract_qml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """QML (`.qml`): `import`/`pragma`, nested QML object tree, `property`/`signal`, `function` & `on*:` handlers."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, depth_lim: int = 0) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not prefix and _QML_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _QML_IMP_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _QML_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method" if prefix else "func", unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mo = _QML_OBJ_RX.match(ms)
            if mo:
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, close_idx = _find_matching_brace(masked, i, end_lim)
                if open_idx < 0:
                    close_idx = i
                nm = mo.group(1) or mo.group(2).split(".")[-1]
                # Check if `id: foo` appears inside first 5 lines
                for k in range(open_idx + 1, min(close_idx, open_idx + 6)):
                    mid = re.match(r"^\s*id\s*:\s*([A-Za-z_][A-Za-z0-9_]*)", masked[k])
                    if mid:
                        nm = f"{nm}_{mid.group(1)}"
                        break
                sym = unique(f"{prefix}{nm}", i + 1)
                if open_idx >= 0 and close_idx > open_idx + 1 and depth_lim < 3:
                    before = len(events)
                    _walk(open_idx + 1, close_idx, f"{sym}.", depth_lim + 1)
                    if len(events) > before:
                        head_end = max(open_idx, events[before].start_line - 2)
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=close_idx + 1))
                    else:
                        events.append(_mk(lines, path, st, close_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, close_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = close_idx + 1
                i = floor
                continue

            mp = _QML_PROP_RX.match(ms)
            if mp:
                st = _attach_c_doc_ml(lines, i, floor)
                if "{" in masked[i]:
                    _, end_i = _find_matching_brace(masked, i, end_lim)
                else:
                    end_i = i
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{mp.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mh = _QML_HANDLER_RX.match(ms)
            if mh:
                st = _attach_c_doc_ml(lines, i, floor)
                if "{" in masked[i]:
                    _, end_i = _find_matching_brace(masked, i, end_lim)
                else:
                    end_i = i
                events.append(_mk(lines, path, st, end_i, "method", unique(f"{prefix}{mh.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. ReScript (.res, .resi)
# =============================================================================

_RES_IMP_RX = re.compile(r"^\s*(?:open|include)\b")
_RES_MOD_RX = re.compile(r"^\s*module(?:\s+type)?(?:\s+rec)?\s+([A-Za-z_][A-Za-z0-9_]*)")
_RES_TYPE_RX = re.compile(r"^\s*(?:type|exception)\s+(?:rec\s+)?([A-Za-z_][A-Za-z0-9_']*)")
_RES_VAL_RX = re.compile(r"^\s*(?:let|external)\s+(?:rec\s+)?([A-Za-z_][A-Za-z0-9_']*)")


def _attach_res_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        prev = lines[st - 1].strip()
        if prev.startswith("@"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, floor)
            continue
        break
    return st


def extract_rescript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ReScript (`.res`, `.resi`): `open`/`include`, `module` containers, `type`/`exception`, `let`/`external` bindings."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _item_end(start_i: int, end_lim: int, base_ind: int) -> int:
        depth = 0
        last = start_i
        for j in range(start_i, end_lim):
            jm = masked[j]
            js = jm.strip()
            if j > start_i and depth == 0 and js:
                ci = len(lines[j]) - len(lines[j].lstrip())
                if ci < base_ind:
                    return last
                if ci == base_ind and (
                    js.startswith("@")
                    or _RES_IMP_RX.match(js)
                    or _RES_MOD_RX.match(js)
                    or _RES_TYPE_RX.match(js)
                    or _RES_VAL_RX.match(js)
                ):
                    return last
            for ch in jm:
                if ch in "{[(":
                    depth += 1
                elif ch in "}])":
                    depth = max(0, depth - 1)
            if js:
                last = j
        return last

    def _walk(start_i: int, end_lim: int, prefix: str, indent: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or (len(lines[i]) - len(lines[i].lstrip())) != indent:
                i += 1
                continue

            if not prefix and _RES_IMP_RX.match(ms):
                st = _attach_res_doc(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if (len(lines[j]) - len(lines[j].lstrip())) == indent and _RES_IMP_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mm = _RES_MOD_RX.match(ms)
            if mm:
                st = _attach_res_doc(lines, i, floor)
                sym = unique(f"{prefix}{mm.group(1)}", i + 1)
                if "{" in masked[i]:
                    open_idx, close_idx = _find_matching_brace(masked, i, end_lim)
                    if open_idx >= 0 and close_idx > open_idx + 1:
                        child_ind = next((len(lines[k]) - len(lines[k].lstrip()) for k in range(open_idx + 1, close_idx) if masked[k].strip()), None)
                        before = len(events)
                        if child_ind is not None and child_ind > indent:
                            _walk(open_idx + 1, close_idx, f"{sym}.", child_ind)
                        if len(events) > before:
                            head_end = max(open_idx, events[before].start_line - 2)
                            while head_end > open_idx and not lines[head_end].strip():
                                head_end -= 1
                            if head_end >= st and head_end < events[before].start_line - 1:
                                events.insert(before, _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=close_idx + 1))
                        else:
                            events.append(_mk(lines, path, st, close_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                        floor = close_idx + 1
                        i = floor
                        continue
                end_i = _item_end(i, end_lim, indent)
                events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mt = _RES_TYPE_RX.match(ms)
            if mt:
                st = _attach_res_doc(lines, i, floor)
                end_i = _item_end(i, end_lim, indent)
                events.append(_mk(lines, path, st, end_i, "class", unique(f"{prefix}{mt.group(1)}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mv = _RES_VAL_RX.match(ms)
            if mv:
                st = _attach_res_doc(lines, i, floor)
                end_i = _item_end(i, end_lim, indent)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mv.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)


# =============================================================================
# 4. F* (.fst, .fsti — Formally Verified Proof & Crypto Language)
# =============================================================================

_FST_IMP_RX = re.compile(r"^(?:module\s+[A-Za-z0-9_.]+\s*$|open\s+|friend\s+|include\s+)")
_FST_TYPE_RX = re.compile(r"^(?:noeq\s+|unopteq\s+)?(?:type|class|instance|exception|effect|new_effect|layered_effect)\s+([A-Za-z_][A-Za-z0-9_']*)")
_FST_VAL_RX = re.compile(r"^(?:(?:inline_for_extraction|noextract|unfold|irreducible|private|abstract|ghost|opaque_to_smt)\s+)*(?:val|let(?:\s+rec)?|and|assume\s+val)\s+(?:\(\s*([^)\s]+)\s*\)|([A-Za-z_][A-Za-z0-9_']*))")
_FST_MOD_ALIAS_RX = re.compile(r"^module\s+([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _attach_fst_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    in_blk = False
    while st > floor:
        prev = lines[st - 1].strip()
        if in_blk:
            st -= 1
            if "(*" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith(("//", "[", "#")):
            st -= 1
            continue
        if prev.endswith("*)"):
            st -= 1
            if "(*" not in prev:
                in_blk = True
            continue
        break
    return st


def extract_fstar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """F* (`.fst`, `.fsti`): `module`/`open`/`friend`, `type`/`effect`/`class`, `val`/`let` proofs & HACL* kernels."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    in_blk = False
    for i, raw in enumerate(lines):
        s = raw.strip()
        if in_blk:
            if "*)" in s:
                in_blk = False
            continue
        if s.startswith("(*"):
            if "*)" not in s:
                in_blk = True
            continue
        if not s or raw[0].isspace() or s.startswith("//"):
            continue
        if _FST_IMP_RX.match(s) or _FST_MOD_ALIAS_RX.match(s):
            anchors.append((i, "imports", "imports"))
            continue
        mt = _FST_TYPE_RX.match(s)
        if mt:
            anchors.append((i, "class", mt.group(1)))
            continue
        mv = _FST_VAL_RX.match(s)
        if mv:
            nm = mv.group(1) or mv.group(2) or f"fn_L{i + 1}"
            anchors.append((i, "func", nm))

    # Merge consecutive `imports` AND merge `val foo` directly followed by `let foo`? Keep separate or merge imports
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
        st = _attach_fst_doc(lines, li, floor)
        nxt = merged[idx_m + 1][0] if idx_m + 1 < len(merged) else n
        nxt_doc = _attach_fst_doc(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique("imports" if k == "imports" else nm, li + 1), band or ("TYPES" if k == "class" else b), _sig_from_line(lines[li])))
        floor = end_i + 1

    return tuple(events)


# =============================================================================
# 5. P4 (.p4 — Programmable Network Switch Dataplane Language)
# =============================================================================

_P4_IMP_RX = re.compile(r"^\s*#\s*(?:include|pragma)\b")
_P4_DEF_RX = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_P4_ANN_PREFIX = r"(?:@[A-Za-z_][A-Za-z0-9_]*(?:\s*(?:\[[^\]]*\]|\([^)]*\)))?\s+)*"
_P4_CONT_RX = re.compile(r"^\s*" + _P4_ANN_PREFIX + r"(parser|control|package|header|header_union|struct|enum|extern)\s+([A-Za-z_][A-Za-z0-9_]*)")
_P4_MEM_RX = re.compile(r"^\s*" + _P4_ANN_PREFIX + r"(state|action|table|apply)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")
_P4_TYPEDEF_RX = re.compile(r"^\s*" + _P4_ANN_PREFIX + r"(?:typedef|type|const)\s+.*?([A-Za-z_][A-Za-z0-9_]*)\s*[;=]")


def extract_p4_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """P4-16 (`.p4`): `#include`/`#define`, `header`/`struct`/`parser`/`control`/`package` + `state`/`action`/`table`/`apply`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_ctrl: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not in_ctrl and _P4_IMP_RX.match(lines[i]):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    if not masked[j].strip():
                        j += 1
                        continue
                    if _P4_IMP_RX.match(lines[j]):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _P4_DEF_RX.match(lines[i])
            if md:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                while end_i + 1 < end_lim and lines[end_i].rstrip().endswith("\\"):
                    end_i += 1
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}{md.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            if lines[i].lstrip().startswith("#"):
                i += 1
                continue

            mc = _P4_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_c_doc_ml(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("parser", "control", "extern") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_ctrl=True)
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

            mm = _P4_MEM_RX.match(ms)
            if mm and (in_ctrl or mm.group(1) == "action"):
                kw, nm = mm.group(1), mm.group(2) or mm.group(1)
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method" if in_ctrl else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mt = _P4_TYPEDEF_RX.match(ms)
            if mt:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mt.group(1)}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)
