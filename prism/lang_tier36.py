"""Skeleton extractors for Tier-36 universal OSS languages (stdlib only):
Less (`.less`), Processing (`.pde`), GameMaker Language (`.gml`), Ink (`.ink`), and Tact (`.tact`).

Expands Prism v8.3 to 166 universal languages (100% Python stdlib, zero external deps).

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
    "extract_less_skeleton",
    "extract_processing_skeleton",
    "extract_gml_skeleton",
    "extract_ink_skeleton",
    "extract_tact_skeleton",
]


# =============================================================================
# 1. Less (.less — CSS Preprocessor with Mixins & Variables)
# =============================================================================

_LESS_IMP_RX = re.compile(r"^\s*@(?:import|plugin|charset|namespace)\b")
_LESS_VAR_RX = re.compile(r"^\s*(@[A-Za-z_][A-Za-z0-9_-]*)\s*:")
_LESS_MIXIN_RX = re.compile(r"^\s*([.#][A-Za-z_][A-Za-z0-9_-]*)\s*\(")
_LESS_AT_RX = re.compile(r"^\s*(@(?:media|keyframes|supports|layer|container|font-face|page|document)\b[^{]*)")


def _attach_less_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `//` and `/* ... */` comment blocks (tolerating blank lines separating CSS/Less banner comments)."""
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


def extract_less_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Less (`.less`): `@import`, `@var:` declarations, `.mixin(...)` functions, `@media`/selector rule blocks."""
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
            i += 1; continue

        if _LESS_IMP_RX.match(ms):
            st = _attach_less_doc(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, n)
            j = end_i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm: j += 1; continue
                if _LESS_IMP_RX.match(jm):
                    _, end_i, _ = _find_open_brace_or_semi(masked, j, n)
                    j = end_i + 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mv = _LESS_VAR_RX.match(ms)
        if mv:
            st = _attach_less_doc(lines, i, floor)
            _, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
            if not has_b:
                # Group consecutive single-line @var declarations only if large? Emit individually for clean symbols
                pass
            kind = "block" if (end_i - st >= 25) else "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(mv.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mm = _LESS_MIXIN_RX.match(ms)
        if mm:
            open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
            st = _attach_less_doc(lines, i, floor)
            nm = re.sub(r"[^A-Za-z0-9_-]+", "_", mm.group(1)).strip("_") or f"mixin_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "func" if has_b else "const", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        # Selector / @media / @keyframes rule block
        open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, n)
        if has_b and open_l >= 0:
            st = _attach_less_doc(lines, i, floor)
            ma = _LESS_AT_RX.match(ms)
            raw_nm = ma.group(1).strip() if ma else ms.split("{", 1)[0].strip()
            nm = re.sub(r"[^A-Za-z0-9_@.-]+", "_", raw_nm).strip("_")[:48] or f"rule_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "block", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        i += 1

    return tuple(events)


# =============================================================================
# 2. Processing (.pde — Creative Coding Java-Based Language)
# =============================================================================

_PDE_IMP_RX = re.compile(r"^\s*import\s+")
_PDE_CLS_RX = re.compile(r"^\s*(?:(?:public|private|protected|abstract|final|static)\s+)*(class|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)")
_PDE_FN_RX = re.compile(
    r"^\s*(?:(?:public|private|protected|static|final|synchronized|abstract|override)\s+)*"
    r"(?:void|[A-Za-z_][A-Za-z0-9_<>,.\[\]\s]*?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_PDE_SKIP = frozenset({"if", "for", "while", "switch", "catch", "return", "new", "else", "synchronized", "assert"})


def extract_processing_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Processing (`.pde`): `import`, `class`/`interface`/`enum` containers with methods, `setup()`/`draw()`/functions, globals."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(lo: int, hi: int, pfx: str, in_cls: bool) -> None:
        floor = lo
        i = lo
        while i < hi:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or ms.startswith("@"):
                i += 1; continue

            if not in_cls and _PDE_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                j = end_i + 1
                while j < hi:
                    jm = masked[j].strip()
                    if not jm: j += 1; continue
                    if _PDE_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, hi)
                        j = end_i + 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mc = _PDE_CLS_RX.match(ms)
            if mc:
                nm = f"{pfx}{mc.group(2)}"
                st = _attach_c_doc_ml(lines, i, floor)
                open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, hi)
                sym = unique(nm, i + 1)
                if has_b and open_l >= 0 and end_i > open_l + 1:
                    before = len(events)
                    _walk(open_l + 1, end_i, f"{sym}.", True)
                    if len(events) > before and events[before].start_line > st + 1:
                        h_e = max(open_l, events[before].start_line - 2)
                        events.insert(before, _mk(lines, path, st, h_e, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    elif len(events) == before:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            # Constructor inside class or regular function/method
            m_ctor = re.match(r"^\s*(?:(?:public|private|protected)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(", ms) if in_cls else None
            mf = _PDE_FN_RX.match(ms) or m_ctor
            if mf and mf.group(1) not in _PDE_SKIP and "=" not in ms.split("(", 1)[0]:
                open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, hi)
                if has_b and open_l >= 0:
                    st = _attach_c_doc_ml(lines, i, floor)
                    events.append(_mk(lines, path, st, end_i, "method" if in_cls else "func", unique(f"{pfx}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1; i = floor; continue

            if not in_cls:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                m_id = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|\[)", ms)
                nm = m_id.group(1) if m_id else f"decl_L{i + 1}"
                kind = "block" if (end_i - st >= 25) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            i += 1

    _walk(0, n, "", False)
    return tuple(events)


# =============================================================================
# 3. GameMaker Language (.gml)
# =============================================================================

_GML_MACRO_RX = re.compile(r"^\s*#macro\s+([A-Za-z_][A-Za-z0-9_]*)")
_GML_ENUM_RX = re.compile(r"^\s*enum\s+([A-Za-z_][A-Za-z0-9_]*)")
_GML_FN_RX = re.compile(r"^\s*(?:static\s+)?(?:function\s+([A-Za-z_][A-Za-z0-9_]*)|([A-Za-z_][A-Za-z0-9_]*)\s*=\s*function)\s*\(")


def extract_gml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """GameMaker Language (`.gml`): `#macro`, `enum`, `function` / `constructor` structs, and legacy script bodies."""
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
        if not ms or ms.startswith("#region") or ms.startswith("#endregion"):
            i += 1; continue

        mm = _GML_MACRO_RX.match(ms)
        if mm:
            st = _attach_c_doc_ml(lines, i, floor)
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            events.append(_mk(lines, path, st, end_i, "const", unique(mm.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        me = _GML_ENUM_RX.match(ms)
        if me:
            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i = _find_matching_brace(masked, i, n)
            events.append(_mk(lines, path, st, end_i, "class", unique(me.group(1), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_i + 1; i = floor; continue

        mf = _GML_FN_RX.match(ms)
        if mf:
            nm = mf.group(1) or mf.group(2)
            st = _attach_c_doc_ml(lines, i, floor)
            open_l, end_i = _find_matching_brace(masked, i, n)
            is_ctor = "constructor" in " ".join(masked[i : min(n, (open_l if open_l >= 0 else i) + 1)])
            kind = "class" if is_ctor else "func"
            events.append(_mk(lines, path, st, end_i if open_l >= 0 else i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = (end_i if open_l >= 0 else i) + 1; i = floor; continue

        i += 1

    # Legacy GML script (entire file is a single script body without `function` keyword)
    if not events:
        first_c = next((k for k in range(n) if lines[k].strip()), -1)
        if first_c >= 0:
            last_c = n - 1
            while last_c > first_c and not lines[last_c].strip():
                last_c -= 1
            events.append(_mk(lines, path, first_c, last_c, "func", unique("script_main", first_c + 1), b, _sig_from_line(lines[first_c])))

    return tuple(events)


# =============================================================================
# 4. Ink (.ink — Inkle Narrative Scripting Language)
# =============================================================================

_INK_IMP_RX = re.compile(r"^\s*(?:INCLUDE|EXTERNAL)\s+")
_INK_VAR_RX = re.compile(r"^\s*(?:VAR|CONST|LIST)\s+([A-Za-z_][A-Za-z0-9_]*)")
_INK_KNOT_RX = re.compile(r"^\s*={2,}\s*(function\s+)?([A-Za-z_][A-Za-z0-9_]*)")
_INK_STITCH_RX = re.compile(r"^\s*=\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_ink_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ink (`.ink`): `INCLUDE`/`EXTERNAL`, `VAR`/`CONST`/`LIST`, `=== knot ===` / `=== function fn ===`, `= stitch`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    cur_knot = ""
    for i in range(n):
        ms = masked[i].strip()
        if not ms: continue
        if _INK_IMP_RX.match(ms):
            anchors.append((i, "imports", "imports")); continue
        mv = _INK_VAR_RX.match(ms)
        if mv:
            anchors.append((i, "const", mv.group(1))); continue
        mk = _INK_KNOT_RX.match(ms)
        if mk:
            is_fn, nm = bool(mk.group(1)), mk.group(2)
            cur_knot = "" if is_fn else nm
            anchors.append((i, "func" if is_fn else "class", nm)); continue
        ms_t = _INK_STITCH_RX.match(ms)
        if ms_t:
            nm = f"{cur_knot}.{ms_t.group(1)}" if cur_knot else ms_t.group(1)
            anchors.append((i, "method" if cur_knot else "func", nm)); continue

    events: list[SkeletonEvent] = []
    if not anchors:
        first_c = next((k for k in range(n) if lines[k].strip()), -1)
        if first_c >= 0:
            last_c = n - 1
            while last_c > first_c and not lines[last_c].strip():
                last_c -= 1
            events.append(_mk(lines, path, first_c, last_c, "block", unique("story", first_c + 1), b, _sig_from_line(lines[first_c])))
        return tuple(events)

    floor = 0
    first_st = _attach_c_doc_ml(lines, anchors[0][0], 0)
    if any(masked[k].strip() for k in range(0, first_st)):
        end_p = first_st - 1
        while end_p > 0 and not lines[end_p].strip():
            end_p -= 1
        events.append(_mk(lines, path, 0, end_p, "block", unique("intro", 1), b, _sig_from_line(lines[0])))
        floor = end_p + 1

    idx = 0
    while idx < len(anchors):
        li, kind, nm = anchors[idx]
        st = _attach_c_doc_ml(lines, li, floor)
        if kind == "imports":
            last_idx = idx
            while last_idx + 1 < len(anchors) and anchors[last_idx + 1][1] == "imports":
                last_idx += 1
            end_i = anchors[last_idx][0]
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1; idx = last_idx + 1; continue
        nxt_li = anchors[idx + 1][0] if idx + 1 < len(anchors) else n
        end_i = _attach_c_doc_ml(lines, nxt_li, li + 1) - 1 if idx + 1 < len(anchors) else n - 1
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, max(li, end_i), kind, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = max(li, end_i) + 1; idx += 1

    return tuple(events)


# =============================================================================
# 5. Tact (.tact — TON Blockchain Smart Contract Language)
# =============================================================================

_TA_IMP_RX = re.compile(r"^\s*(?:import|primitive)\b")
_TA_CTR_RX = re.compile(r"^\s*(?:@interface\([^)]*\)\s*)*(contract|trait|struct|message)\s+([A-Za-z_][A-Za-z0-9_]*)")
_TA_FN_RX = re.compile(
    r"^\s*(?:(?:get|extends|mutates|virtual|override|inline|abstract|native|asm)\s+)*"
    r"(?:(fun)\s+([A-Za-z_][A-Za-z0-9_]*)|(init|receive|bounced|external)\s*\()"
)
_TA_CONST_RX = re.compile(r"^\s*(?:(?:virtual|override|abstract)\s+)*const\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_tact_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Tact (`.tact`): `import`, `contract`/`trait`/`struct`/`message` containers with `init`/`receive`/`get fun`/`fun`, top-level `fun`/`const`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_ta(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl and masked[st - 1].lstrip().startswith("@"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, fl)
        return st

    def _walk(lo: int, hi: int, pfx: str, in_ctr: bool) -> None:
        floor = lo
        i = lo
        while i < hi:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", ";") or ms.startswith("@"):
                i += 1; continue

            if not in_ctr and _TA_IMP_RX.match(ms):
                st = _attach_ta(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                j = end_i + 1
                while j < hi:
                    jm = masked[j].strip()
                    if not jm: j += 1; continue
                    if _TA_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, hi)
                        j = end_i + 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mc = _TA_CTR_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_ta(i, floor)
                open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, hi)
                sym = unique(f"{pfx}{nm}", i + 1)
                if has_b and kw in ("contract", "trait") and open_l >= 0 and end_i > open_l + 1:
                    before = len(events)
                    _walk(open_l + 1, end_i, f"{sym}.", True)
                    if len(events) > before and events[before].start_line > st + 1:
                        h_e = max(open_l, events[before].start_line - 2)
                        events.insert(before, _mk(lines, path, st, h_e, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    elif len(events) == before:
                        events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_i, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mf = _TA_FN_RX.match(ms)
            if mf:
                nm = mf.group(2) or mf.group(3)
                st = _attach_ta(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                events.append(_mk(lines, path, st, end_i, "method" if in_ctr else "func", unique(f"{pfx}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            mco = _TA_CONST_RX.match(ms)
            if mco:
                st = _attach_ta(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                events.append(_mk(lines, path, st, end_i, "const", unique(f"{pfx}{mco.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1; i = floor; continue

            i += 1

    _walk(0, n, "", False)
    return tuple(events)
