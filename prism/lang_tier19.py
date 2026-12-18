"""Skeleton extractors for Tier-19 universal OSS languages (stdlib only):
Idris 2 (`.idr`), Agda (`.agda`), Dhall (`.dhall`), Haxe (`.hx`),
and Assembly (`.s`, `.S`, `.asm` — GAS/ARM/NASM/YASM/x264/dav1d).

Expands Prism v6.6 to 80 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _find_matching_brace, _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.lang_tier16 import _attach_elm_doc, _mask_elm_lines
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_idris_skeleton",
    "extract_agda_skeleton",
    "extract_dhall_skeleton",
    "extract_haxe_skeleton",
    "extract_asm_skeleton",
]


def _clean_unicode_sym(raw: str, line_no: int) -> str:
    s = re.sub(r"[^A-Za-z0-9_'.-]+", "_", raw).strip("_")
    return s if s else f"op_L{line_no}"


# =============================================================================
# 1. Idris 2 (.idr)
# =============================================================================

_IDR_IMP_RX = re.compile(r"^(?:module|import|%default|%language|%hide|%inline|%foreign|%transform|%hint)\b")
_IDR_VIS = r"(?:(?:public\s+export|export|private|total|covering|partial|mutual|parameters)\s+)*"
_IDR_TYPE_RX = re.compile(r"^" + _IDR_VIS + r"(?:data|record|interface|implementation|namespace)\s+([A-Za-z_][A-Za-z0-9_'.]*)")
_IDR_SIG_RX = re.compile(r"^" + _IDR_VIS + r"([a-zA-Z_][A-Za-z0-9_']*)\s*:(?!:)")
_IDR_DEF_RX = re.compile(r"^" + _IDR_VIS + r"([a-z_][A-Za-z0-9_']*)\b")


def _attach_idris_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    in_blk = False
    while st > floor:
        prev = lines[st - 1].strip()
        if in_blk:
            st -= 1
            if "{-" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith(("--", "|||", "%inline", "%tcinline", "%hint", "%default", "%foreign", "export", "public export", "private", "total", "covering", "partial")):
            # Only absorb bare visibility/pragma lines, not lines with `:` or `=`
            if prev.startswith(("--", "|||", "%")) or (":" not in prev and "=" not in prev and " " not in prev.replace("public export", "public_export")):
                st -= 1
                continue
        if prev.endswith("-}"):
            st -= 1
            if "{-" not in prev:
                in_blk = True
            continue
        break
    return st


def extract_idris_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Idris 2 (`.idr`): module/import/pragmas, data/record/interface/namespace, col-0 typed functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_elm_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    for i in range(n):
        raw = masked[i]
        if not raw or raw[0].isspace():
            continue
        s = raw.strip()
        if s.startswith("|||"):
            continue
        if _IDR_IMP_RX.match(s):
            anchors.append((i, "imports", "imports"))
            continue
        mt = _IDR_TYPE_RX.match(s)
        if mt:
            anchors.append((i, "class", _clean_unicode_sym(mt.group(1), i + 1)))
            continue
        ms = _IDR_SIG_RX.match(s)
        if ms and ms.group(1) not in ("where", "in", "else", "then", "of", "do", "case", "let", "infix", "infixl", "infixr", "prefix"):
            anchors.append((i, "sig", ms.group(1)))
            continue
        md = _IDR_DEF_RX.match(s)
        if md and md.group(1) not in ("where", "in", "else", "then", "of", "do", "case", "let", "infix", "infixl", "infixr", "prefix", "using", "mutual", "parameters", "public", "export", "private", "total", "covering", "partial"):
            anchors.append((i, "func", md.group(1)))

    merged: list[tuple[int, str, str]] = []
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k in ("sig", "func"):
            j = idx_a + 1
            while j < len(anchors) and anchors[j][1] == "func" and anchors[j][2] == nm:
                j += 1
            merged.append((li, "func", nm))
            idx_a = j
            continue
        merged.append((li, k, nm))
        idx_a += 1

    floor = 0
    idx_m = 0
    while idx_m < len(merged):
        li, k, nm = merged[idx_m]
        if k == "imports":
            st = _attach_idris_doc(lines, li, floor)
            j = idx_m
            while j + 1 < len(merged) and merged[j + 1][1] == "imports":
                j += 1
            nxt = merged[j + 1][0] if j + 1 < len(merged) else n
            nxt_doc = _attach_idris_doc(lines, nxt, merged[j][0] + 1) if nxt < n else n
            end_i = max(merged[j][0], nxt_doc - 1)
            while end_i > merged[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_m = j + 1
            continue

        st = _attach_idris_doc(lines, li, floor)
        nxt = merged[idx_m + 1][0] if idx_m + 1 < len(merged) else n
        nxt_doc = _attach_idris_doc(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_m += 1

    return tuple(events)


# =============================================================================
# 2. Agda (.agda)
# =============================================================================

_AGDA_IMP_RX = re.compile(r"^(?:module|open\s+import|import|open|infix[lr]?|variable|pattern|syntax)\b")
_AGDA_TYPE_RX = re.compile(r"^(?:(?:private|abstract|instance|opaque)\s+)*(data|record|postulate)\s+([^\s:(){}]+)")
_AGDA_SIG_RX = re.compile(r"^([^\s:(){};.@\"=]+)\s*:(?!:)")
_AGDA_DEF_RX = re.compile(r"^([^\s:(){};.@\"=]+)\b")


def extract_agda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Agda (`.agda`): module/open import, data/record/postulate, col-0 typed defs & pattern-match clauses."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_elm_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    for i in range(n):
        raw = masked[i]
        if not raw or raw[0].isspace():
            continue
        s = raw.strip()
        if s.startswith("{-#"):
            anchors.append((i, "imports", "imports"))
            continue
        if _AGDA_IMP_RX.match(s):
            anchors.append((i, "imports", "imports"))
            continue
        mt = _AGDA_TYPE_RX.match(s)
        if mt:
            kind = "const" if mt.group(1) == "postulate" else "class"
            anchors.append((i, kind, _clean_unicode_sym(mt.group(2), i + 1)))
            continue
        ms = _AGDA_SIG_RX.match(s)
        if ms and ms.group(1) not in ("where", "with", "rewrite", "private", "abstract", "instance", "mutual", "opaque", "unfolding", "let", "in"):
            anchors.append((i, "sig", _clean_unicode_sym(ms.group(1), i + 1)))
            continue
        md = _AGDA_DEF_RX.match(s)
        if md and md.group(1) not in ("where", "with", "rewrite", "private", "abstract", "instance", "mutual", "opaque", "unfolding", "let", "in", "field", "constructor"):
            anchors.append((i, "func", _clean_unicode_sym(md.group(1), i + 1)))

    merged: list[tuple[int, str, str]] = []
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k in ("sig", "func"):
            j = idx_a + 1
            while j < len(anchors) and anchors[j][1] == "func" and anchors[j][2] == nm:
                j += 1
            merged.append((li, "func", nm))
            idx_a = j
            continue
        merged.append((li, k, nm))
        idx_a += 1

    floor = 0
    idx_m = 0
    while idx_m < len(merged):
        li, k, nm = merged[idx_m]
        if k == "imports":
            st = _attach_elm_doc(lines, li, floor)
            j = idx_m
            while j + 1 < len(merged) and merged[j + 1][1] == "imports":
                j += 1
            nxt = merged[j + 1][0] if j + 1 < len(merged) else n
            nxt_doc = _attach_elm_doc(lines, nxt, merged[j][0] + 1) if nxt < n else n
            end_i = max(merged[j][0], nxt_doc - 1)
            while end_i > merged[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_m = j + 1
            continue

        st = _attach_elm_doc(lines, li, floor)
        nxt = merged[idx_m + 1][0] if idx_m + 1 < len(merged) else n
        nxt_doc = _attach_elm_doc(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_m += 1

    return tuple(events)


# =============================================================================
# 3. Dhall (.dhall)
# =============================================================================

_DHALL_LET_RX = re.compile(r"^\s*let\s+([A-Za-z_][A-Za-z0-9_/-]*)")
_DHALL_IMP_VAL_RX = re.compile(r"=\s*(?:\.\.?/|/|https?://|env:|missing\b)")
_DHALL_FIELD_RX = re.compile(r"^\s*(?:,\s*)?([A-Za-z_][A-Za-z0-9_/-]*|`[^`]+`)\s*(?:=|:)")


def extract_dhall_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Dhall (`.dhall`): `let` bindings/imports, top-level record fields, and lambda/type expressions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_elm_lines(lines)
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

        # Top-level `let name = ...` bindings
        ml = _DHALL_LET_RX.match(ms)
        if ml and not lines[i][0].isspace():
            st = _attach_elm_doc(lines, i, floor)
            # Find end of this `let` binding (before next col-0 `let` or `in`)
            depth = 0
            end_i = i
            for j in range(i, n):
                if j > i and depth == 0 and masked[j] and not masked[j][0].isspace():
                    s_j = masked[j].strip()
                    if s_j.startswith("let ") or s_j == "in" or s_j.startswith("in "):
                        break
                for ch in masked[j]:
                    if ch in "{([":
                        depth += 1
                    elif ch in "})]":
                        depth = max(0, depth - 1)
                if masked[j].strip():
                    end_i = j
            rhs = "\n".join(lines[i : min(end_i + 1, i + 4)])
            if _DHALL_IMP_VAL_RX.search(rhs):
                kind = "imports"
            elif re.search(r"=\s*(?:\\|λ|forall\b|∀)", rhs):
                kind = "func"
            else:
                kind = "const"
            events.append(_mk(lines, path, st, end_i, kind, unique(ml.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Top-level record `{ field = ..., ... }` (e.g., package.dhall or Kubernetes schema)
        if ms.startswith(("{", "in {")):
            st = _attach_elm_doc(lines, i, floor)
            open_idx, close_idx = _find_matching_brace(masked, i, n)
            if open_idx >= 0 and close_idx > open_idx + 1:
                # Walk top-level fields inside `{ ... }`
                before = len(events)
                f_floor = open_idx + 1
                k = open_idx + 1
                while k < close_idx:
                    km = masked[k].strip()
                    if not km or km in (",", "{", "}"):
                        k += 1
                        continue
                    mf = _DHALL_FIELD_RX.match(lines[k])
                    if mf:
                        f_st = _attach_elm_doc(lines, k, f_floor)
                        # Advance until comma at depth 0 or close_idx
                        depth = 0
                        f_end = k
                        for t in range(k, close_idx):
                            line_t = masked[t]
                            # Leading comma style `, field = ...`
                            scan_t = line_t.lstrip()[1:] if t == k and line_t.lstrip().startswith(",") else line_t
                            if t > k and depth == 0 and line_t.lstrip().startswith(","):
                                break
                            for ch in scan_t:
                                if ch in "{([":
                                    depth += 1
                                elif ch in "})]":
                                    depth = max(0, depth - 1)
                            if line_t.strip():
                                f_end = t
                            if depth == 0 and line_t.rstrip().endswith(","):
                                break
                        nm = mf.group(1).strip("`")
                        events.append(_mk(lines, path, f_st, f_end, "const", unique(nm, k + 1), b, _sig_from_line(lines[k])))
                        f_floor = f_end + 1
                        k = f_floor
                        continue
                    k += 1
                if len(events) > before:
                    head_end = events[before].start_line - 2
                    while head_end > open_idx and not lines[head_end].strip():
                        head_end -= 1
                    head_end = max(open_idx, head_end)
                    if head_end >= st and head_end < events[before].start_line - 1:
                        events.insert(
                            before,
                            _mk(lines, path, st, head_end, "class", unique("record", i + 1), b, _sig_from_line(lines[i]), container_end_line=close_idx + 1),
                        )
                else:
                    events.append(_mk(lines, path, st, close_idx, "class", unique("record", i + 1), b, _sig_from_line(lines[i])))
                floor = close_idx + 1
                i = floor
                continue

        # Fallback: whole remaining Dhall expression (e.g. a single function file `\ (x : a) -> ...`)
        st = _attach_elm_doc(lines, i, floor)
        end_i = n - 1
        while end_i > i and not lines[end_i].strip():
            end_i -= 1
        kind = "func" if re.match(r"^(?:in\s+)?(?:\\|λ|forall\b|∀)", ms) else "const"
        events.append(_mk(lines, path, st, end_i, kind, unique("expr", i + 1), b, _sig_from_line(lines[i])))
        break

    return tuple(events)


# =============================================================================
# 4. Haxe (.hx)
# =============================================================================

_HX_META = r"(?:@[A-Za-z0-9_:]+(?:\([^)]*\))?\s+)*"
_HX_IMP_RX = re.compile(r"^\s*(?:package|import|using)\b")
_HX_CONT_RX = re.compile(
    r"^\s*" + _HX_META + r"(?:(?:extern|private|final|abstract)\s+)*(class|interface|enum|typedef|abstract)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_HX_FN_RX = re.compile(
    r"^\s*" + _HX_META + r"(?:(?:public|private|static|inline|override|dynamic|macro|extern|final|overload)\s+)*function\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_HX_VAR_RX = re.compile(
    r"^\s*" + _HX_META + r"(?:(?:public|private|static|inline|extern|final)\s+)*(?:var|final)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def _attach_hx_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        prev = lines[st - 1].strip()
        if prev.startswith("@:") or prev.startswith("@"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, floor)
            continue
        break
    return st


def extract_haxe_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Haxe (`.hx`): package/import/using, class/interface/enum/abstract/typedef + methods & fields."""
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
            if not ms or ms.startswith("#"):
                i += 1
                continue

            if not prefix and _HX_IMP_RX.match(ms):
                st = _attach_hx_doc(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm or jm.startswith("#"):
                        j += 1
                        continue
                    if _HX_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _HX_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_hx_doc(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("class", "interface", "abstract") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_type=True)
                    if len(events) > before:
                        head_end = events[before].start_line - 2
                        while head_end > open_idx and not lines[head_end].strip():
                            head_end -= 1
                        head_end = max(open_idx, head_end)
                        if head_end >= st and head_end < events[before].start_line - 1:
                            events.insert(
                                before,
                                _mk(lines, path, st, head_end, "class", sym, band or "TYPES", _sig_from_line(lines[i]), container_end_line=end_idx + 1),
                            )
                    else:
                        events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                else:
                    events.append(_mk(lines, path, st, end_idx, "class", sym, band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _HX_FN_RX.match(ms)
            if mf:
                st = _attach_hx_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                kind = "method" if in_type else "func"
                events.append(_mk(lines, path, st, end_idx, kind, unique(f"{prefix}{mf.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mv = _HX_VAR_RX.match(ms)
            if mv:
                st = _attach_hx_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mv.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. Assembly (.s, .S, .asm — GAS / ARM / NASM / YASM / x264 / dav1d)
# =============================================================================

_ASM_IMP_RX = re.compile(
    r"^\s*(?:%(?:include|define|xdefine|assign|use)|#(?:include|define|ifdef|ifndef|endif)|"
    r"\.(?:include|arch|cpu|fpu|syntax|file|section|text|data|rodata|bss|globl|global|extern|type|align|p2align)|"
    r"(?:SECTION|SEGMENT|BITS|EXTERN|GLOBAL|DEFAULT|CPU|SECTION_RODATA|SECTION_TEXT)\b)",
    re.I,
)
_ASM_MACRO_START_RX = re.compile(r"^\s*(?:%macro|\.macro)\s+([A-Za-z_.][A-Za-z0-9_.$]*)", re.I)
_ASM_MACRO_END_RX = re.compile(r"^\s*(?:%endmacro|\.endm)\b", re.I)
_ASM_CGLOBAL_RX = re.compile(r"^\s*(?:cglobal|cvisible|function|ENTRY|SYM_FUNC_START|SYM_CODE_START|LEAF|ENDPROC)\s*[\s(]\s*([A-Za-z_.][A-Za-z0-9_.$]*)")
_ASM_LABEL_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.$]*):\s*(?:[;#@]|//|/\*|$)")


def _attach_asm_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = idx
    in_blk = False
    while st > floor:
        prev = lines[st - 1].strip()
        if in_blk:
            st -= 1
            if "/*" in prev:
                in_blk = False
            continue
        if not prev:
            break
        if prev.startswith((";", "//", "#", "@", ".globl", ".global", ".type", ".align", ".p2align", ".balign", "INIT_")):
            st -= 1
            continue
        if prev.endswith("*/"):
            st -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return st


def extract_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Assembly (`.s`, `.S`, `.asm`): headers/includes/sections, `%macro`/`.macro`, `cglobal`/`function`/`ENTRY` & global labels."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    # First locate explicit macro blocks (`%macro ... %endmacro`, `.macro ... .endm`) so labels inside macros aren't split
    macro_ranges: dict[int, tuple[int, str]] = {}
    inside_macro_end = -1
    for i in range(n):
        if i <= inside_macro_end:
            continue
        mm = _ASM_MACRO_START_RX.match(lines[i])
        if mm:
            end_m = i
            for j in range(i + 1, n):
                if _ASM_MACRO_END_RX.match(lines[j]):
                    end_m = j
                    break
            else:
                end_m = n - 1
            macro_ranges[i] = (end_m, mm.group(1))
            inside_macro_end = end_m

    # Build anchors outside macro bodies
    anchors: list[tuple[int, int, str, str]] = []  # (start_line_0, explicit_end_0_or_-1, kind, name)
    i = 0
    while i < n:
        if i in macro_ranges:
            end_m, nm = macro_ranges[i]
            anchors.append((i, end_m, "func", nm))
            i = end_m + 1
            continue
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith((";", "//", "/*", "*")):
            i += 1
            continue
        mcg = _ASM_CGLOBAL_RX.match(ln)
        if mcg:
            nm = mcg.group(1).rstrip(",")
            anchors.append((i, -1, "func", nm))
            i += 1
            continue
        ml = _ASM_LABEL_RX.match(ln)
        if ml and not ml.group(1).startswith((".L", "L", "_L")):
            anchors.append((i, -1, "func", ml.group(1)))
            i += 1
            continue
        if _ASM_IMP_RX.match(ln) and not anchors:
            anchors.append((i, -1, "imports", "imports"))
            i += 1
            continue
        i += 1

    floor = 0
    idx_a = 0
    while idx_a < len(anchors):
        li, exp_end, k, nm = anchors[idx_a]
        if k == "imports":
            st = _attach_asm_doc(lines, li, floor)
            j = idx_a
            while j + 1 < len(anchors) and anchors[j + 1][2] == "imports":
                j += 1
            nxt = anchors[j + 1][0] if j + 1 < len(anchors) else n
            nxt_doc = _attach_asm_doc(lines, nxt, anchors[j][0] + 1) if nxt < n else n
            end_i = max(anchors[j][0], nxt_doc - 1)
            while end_i > anchors[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_a = j + 1
            continue

        st = _attach_asm_doc(lines, li, floor)
        if exp_end >= 0:
            end_i = exp_end
        else:
            nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
            nxt_doc = _attach_asm_doc(lines, nxt, li + 1) if nxt < n else n
            end_i = max(li, nxt_doc - 1)
            while end_i > li and not lines[end_i].strip():
                end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_a += 1

    return tuple(events)
