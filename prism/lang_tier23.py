"""Skeleton extractors for Tier-23 universal OSS languages (stdlib only):
WebAssembly Interface Types / WIT (`.wit`), HLSL (`.hlsl`, `.hlsli`),
WebIDL (`.webidl`, `.idl`), Prolog (`.pro`, `.prolog`), and Isabelle/HOL (`.thy`).

Expands Prism v7.0 to **100 UNIVERSAL LANGUAGES** (100% Python stdlib, zero external deps).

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
    "extract_wit_skeleton",
    "extract_hlsl_skeleton",
    "extract_webidl_skeleton",
    "extract_pony_skeleton",
    "extract_prolog_skeleton",
    "extract_isabelle_skeleton",
]


# =============================================================================
# 1. WebAssembly Interface Types — WIT (.wit)
# =============================================================================

_WIT_IMP_RX = re.compile(r"^\s*(?:package|use|include|import|export)\b")
_WIT_CONT_RX = re.compile(r"^\s*(world|interface|resource|record|variant|enum|flags)\s+([a-zA-Z0-9_-]+)")
_WIT_TYPE_RX = re.compile(r"^\s*type\s+([a-zA-Z0-9_-]+)")
_WIT_FN_RX = re.compile(r"^\s*([a-zA-Z0-9_-]+)\s*:\s*(?:static\s+)?func\b|^\s*(constructor)\s*\(")


def _attach_wit_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    """Attach leading `///`/`//`/`/* */` doc comments AND WASI `@since(...)`/`@unstable(...)`/`@deprecated(...)` gates."""
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        prev = lines[st - 1].strip()
        if prev.startswith("@"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, floor)
            continue
        break
    return st


def extract_wit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WIT (`.wit`): package/use/import/export, world/interface/resource/record/variant/enum/flags + func decls."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _walk(start_i: int, end_lim: int, prefix: str, in_cont: bool = False) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue

            if not in_cont and _WIT_IMP_RX.match(ms):
                st = _attach_wit_doc(lines, i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
                j = end_i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _WIT_IMP_RX.match(jm):
                        _, end_i, _ = _find_open_brace_or_semi(masked, j, end_lim)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique(f"{prefix}imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _WIT_CONT_RX.match(ms)
            if mc:
                kw, nm = mc.group(1), mc.group(2)
                st = _attach_wit_doc(lines, i, floor)
                open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, end_lim)
                sym = unique(f"{prefix}{nm}", i + 1)
                if has_b and kw in ("world", "interface", "resource") and end_idx > open_idx + 1:
                    before = len(events)
                    _walk(open_idx + 1, end_idx, f"{sym}.", in_cont=True)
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

            if in_cont and _WIT_IMP_RX.match(ms):
                st = _attach_wit_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "imports", unique(f"{prefix}use", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mf = _WIT_FN_RX.match(ms)
            if mf:
                nm = mf.group(1) or mf.group(2)
                st = _attach_wit_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "method" if in_cont else "func", unique(f"{prefix}{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            mt = _WIT_TYPE_RX.match(ms)
            if mt:
                st = _attach_wit_doc(lines, i, floor)
                _, end_idx, _ = _find_open_brace_or_semi(masked, i, end_lim)
                events.append(_mk(lines, path, st, end_idx, "const", unique(f"{prefix}{mt.group(1)}", i + 1), band or "TYPES", _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. HLSL (.hlsl, .hlsli — DirectX / GPU Shaders)
# =============================================================================

_HLSL_IMP_RX = re.compile(r"^\s*#\s*(?:include|pragma)\b")
_HLSL_DEF_RX = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_HLSL_CONT_RX = re.compile(r"^\s*(?:struct|cbuffer|tbuffer|interface|class|namespace)\s+([A-Za-z_][A-Za-z0-9_]*)")
_HLSL_FN_RX = re.compile(
    r"^\s*(?:(?:static|inline|groupshared|extern|export|precise|nointerpolation)\s+)*"
    r"[A-Za-z_][A-Za-z0-9_<>:]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_HLSL_RES_RX = re.compile(
    r"^\s*(?:groupshared\s+|static\s+|const\s+|uniform\s+|globallycoherent\s+)*"
    r"(?:RW|RasterizerOrdered)?(?:Texture|Buffer|StructuredBuffer|ByteAddressBuffer|ConstantBuffer|SamplerState|SamplerComparisonState|AppendStructuredBuffer|ConsumeStructuredBuffer|RaytracingAccelerationStructure)[A-Za-z0-9_<>]*\s+([A-Za-z_][A-Za-z0-9_]*)"
)


def _attach_hlsl_doc(lines: Sequence[str], idx: int, floor: int) -> int:
    st = _attach_c_doc_ml(lines, idx, floor)
    while st > floor:
        prev = lines[st - 1].strip()
        if prev.startswith("[") and prev.endswith("]"):
            st -= 1
            st = _attach_c_doc_ml(lines, st, floor)
            continue
        break
    return st


def extract_hlsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """HLSL (`.hlsl`, `.hlsli`): `#include`/`#define`, `cbuffer`/`struct`, shader resources, `[numthreads]` kernels."""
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
        if not ms:
            i += 1
            continue

        if _HLSL_IMP_RX.match(lines[i]):
            st = _attach_hlsl_doc(lines, i, floor)
            end_i = i
            j = i + 1
            while j < n:
                if not masked[j].strip():
                    j += 1
                    continue
                if _HLSL_IMP_RX.match(lines[j]):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        md = _HLSL_DEF_RX.match(lines[i])
        if md:
            st = _attach_hlsl_doc(lines, i, floor)
            end_i = i
            while end_i + 1 < n and lines[end_i].rstrip().endswith("\\"):
                end_i += 1
            events.append(_mk(lines, path, st, end_i, "const", unique(md.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if lines[i].lstrip().startswith("#"):
            i += 1
            continue

        mc = _HLSL_CONT_RX.match(ms)
        if mc:
            st = _attach_hlsl_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "class", unique(mc.group(1), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mr = _HLSL_RES_RX.match(ms)
        if mr:
            st = _attach_hlsl_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(mr.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mf = _HLSL_FN_RX.match(ms)
        if mf and mf.group(1) not in ("if", "for", "while", "switch", "return"):
            open_idx, end_idx, has_b = _find_open_brace_or_semi(masked, i, n)
            if has_b:
                st = _attach_hlsl_doc(lines, i, floor)
                events.append(_mk(lines, path, st, end_idx, "func", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
                floor = end_idx + 1
                i = floor
                continue

        i += 1

    return tuple(events)


# =============================================================================
# 3. WebIDL (.webidl, .idl)
# =============================================================================

_WIDL_CONT_RX = re.compile(
    r"^\s*(?:partial\s+)?(interface\s+mixin|interface|dictionary|namespace|enum|callback\s+interface)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_WIDL_DECL_RX = re.compile(r"^\s*(?:typedef|callback)\s+.*?([A-Za-z_][A-Za-z0-9_]*)\s*[;=]")
_WIDL_INC_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+includes\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_webidl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """WebIDL (`.webidl`, `.idl`): interface/mixin/dictionary/namespace/enum/typedef/callback with `[ExtendedAttrs]`."""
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
        if not ms:
            i += 1
            continue

        mc = _WIDL_CONT_RX.match(ms)
        if mc:
            st = _attach_hlsl_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "class", unique(mc.group(2), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        mi = _WIDL_INC_RX.match(ms)
        if mi:
            st = _attach_hlsl_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "imports", unique(f"{mi.group(1)}_includes_{mi.group(2)}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        md = _WIDL_DECL_RX.match(ms)
        if md:
            st = _attach_hlsl_doc(lines, i, floor)
            _, end_idx, _ = _find_open_brace_or_semi(masked, i, n)
            events.append(_mk(lines, path, st, end_idx, "const", unique(md.group(1), i + 1), band or "TYPES", _sig_from_line(lines[i])))
            floor = end_idx + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4a. Pony (.pony — Actor Reference-Capabilities Language)
# =============================================================================

_PONY_IMP_RX = re.compile(r"^(?:use)\b")
_PONY_TYPE_RX = re.compile(r"^(actor|class|primitive|struct|trait|interface|type)\s+(?:(?:iso|trn|ref|val|box|tag)\s+)?([A-Za-z_][A-Za-z0-9_]*)")
_PONY_METH_RX = re.compile(r"^\s+(fun|be|new)\s+(?:(?:iso|trn|ref|val|box|tag)\s+)?([A-Za-z_][A-Za-z0-9_']*)")
_PONY_FIELD_RX = re.compile(r"^\s+(?:let|var|embed)\s+([A-Za-z_][A-Za-z0-9_']*)")


def extract_pony_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Pony (`.pony`): `use`, `actor`/`class`/`primitive`/`struct`/`trait`/`interface` + `fun`/`be`/`new` methods."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str, str]] = []  # (line0, kind, name, prefix_owner)
    cur_owner = ""
    for i in range(n):
        raw = masked[i]
        s = raw.strip()
        if not s:
            continue
        if not raw[0].isspace():
            if _PONY_IMP_RX.match(s):
                anchors.append((i, "imports", "imports", ""))
                cur_owner = ""
                continue
            mt = _PONY_TYPE_RX.match(s)
            if mt:
                cur_owner = mt.group(2)
                anchors.append((i, "class", cur_owner, ""))
                continue
        elif cur_owner:
            mm = _PONY_METH_RX.match(raw)
            if mm:
                anchors.append((i, "method", f"{cur_owner}.{mm.group(2)}", cur_owner))
                continue
            mf = _PONY_FIELD_RX.match(raw)
            if mf and len(raw) - len(raw.lstrip()) <= 2:
                anchors.append((i, "const", f"{cur_owner}.{mf.group(1)}", cur_owner))

    floor = 0
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm, _ = anchors[idx_a]
        if k == "imports":
            st = _attach_c_doc_ml(lines, li, floor)
            j = idx_a
            while j + 1 < len(anchors) and anchors[j + 1][1] == "imports":
                j += 1
            nxt = anchors[j + 1][0] if j + 1 < len(anchors) else n
            nxt_doc = _attach_c_doc_ml(lines, nxt, anchors[j][0] + 1) if nxt < n else n
            end_i = max(anchors[j][0], nxt_doc - 1)
            while end_i > anchors[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_a = j + 1
            continue

        st = _attach_c_doc_ml(lines, li, floor)
        nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        nxt_doc = _attach_c_doc_ml(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique(nm, li + 1), band or ("TYPES" if k == "class" else b), _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_a += 1

    return tuple(events)


# =============================================================================
# 4. Prolog (.pro, .prolog)
# =============================================================================

_PRO_DIR_RX = re.compile(r"^:-\s*(module|use_module|ensure_loaded|include|reexport|dynamic|multifile|discontiguous|meta_predicate|op|initialization)\b")
_PRO_PRED_RX = re.compile(r"^([a-z][A-Za-z0-9_]*)\s*(?:\(|:-|-->|\.)")


def _attach_prolog_doc(lines: Sequence[str], idx: int, floor: int) -> int:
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
        if prev.startswith("%"):
            st -= 1
            continue
        if prev.endswith("*/"):
            st -= 1
            if "/*" not in prev:
                in_blk = True
            continue
        break
    return st


def extract_prolog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Prolog (`.pro`, `.prolog`): `:- module`/`use_module` directives, merged predicate clauses & DCG rules."""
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
            if "*/" in s:
                in_blk = False
            continue
        if s.startswith("/*"):
            if "*/" not in s:
                in_blk = True
            continue
        if not s or s.startswith("%") or raw[0].isspace():
            continue
        md = _PRO_DIR_RX.match(s)
        if md:
            kw = md.group(1)
            k = "imports" if kw in ("module", "use_module", "ensure_loaded", "include", "reexport") else "const"
            anchors.append((i, k, kw))
            continue
        mp = _PRO_PRED_RX.match(s)
        if mp:
            anchors.append((i, "func", mp.group(1)))

    # Merge consecutive clauses of the same predicate name into one event
    merged: list[tuple[int, str, str]] = []
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k in ("func", "imports"):
            j = idx_a + 1
            while j < len(anchors) and anchors[j][1] == k and (k == "imports" or anchors[j][2] == nm):
                j += 1
            merged.append((li, k, nm))
            idx_a = j
            continue
        merged.append((li, k, nm))
        idx_a += 1

    floor = 0
    for idx_m, (li, k, nm) in enumerate(merged):
        st = _attach_prolog_doc(lines, li, floor)
        nxt = merged[idx_m + 1][0] if idx_m + 1 < len(merged) else n
        nxt_doc = _attach_prolog_doc(lines, nxt, li + 1) if nxt < n else n
        end_i = max(li, nxt_doc - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, k, unique("imports" if k == "imports" else nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1

    return tuple(events)


# =============================================================================
# 5. Isabelle/HOL (.thy)
# =============================================================================

_ISA_HDR_RX = re.compile(r"^(?:theory|imports|begin)\b")
_ISA_TYPE_RX = re.compile(r"^(datatype|codatatype|type_synonym|record|locale|class|instantiation|context)\s+([A-Za-z_][A-Za-z0-9_']*)")
_ISA_DEF_RX = re.compile(
    r"^(definition|fun|primrec|function|inductive|coinductive|abbreviation|consts|axiomatization|lemma|theorem|corollary|proposition|schematic_goal)\b"
    r"(?:\s+(?:\([^)]*\)\s+)?([A-Za-z_][A-Za-z0-9_'.]*))?"
)


def extract_isabelle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Isabelle/HOL (`.thy`): theory/imports, datatype/locale/class, definition/fun/primrec/lemma/theorem."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    for i, raw in enumerate(lines):
        if not raw or raw[0].isspace():
            continue
        s = raw.strip()
        if _ISA_HDR_RX.match(s):
            anchors.append((i, "imports", "imports"))
            continue
        mt = _ISA_TYPE_RX.match(s)
        if mt:
            anchors.append((i, "class", mt.group(2)))
            continue
        md = _ISA_DEF_RX.match(s)
        if md:
            nm = md.group(2) or f"{md.group(1)}_L{i + 1}"
            anchors.append((i, "func", nm))

    floor = 0
    idx_a = 0
    while idx_a < len(anchors):
        li, k, nm = anchors[idx_a]
        if k == "imports":
            j = idx_a
            while j + 1 < len(anchors) and anchors[j + 1][1] == "imports":
                j += 1
            nxt = anchors[j + 1][0] if j + 1 < len(anchors) else n
            end_i = max(anchors[j][0], nxt - 1)
            while end_i > anchors[j][0] and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, li, end_i, "imports", unique("imports", li + 1), b, _sig_from_line(lines[li])))
            floor = end_i + 1
            idx_a = j + 1
            continue

        nxt = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        end_i = max(li, nxt - 1)
        while end_i > li and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, li, end_i, k, unique(nm, li + 1), b, _sig_from_line(lines[li])))
        floor = end_i + 1
        idx_a += 1

    return tuple(events)
