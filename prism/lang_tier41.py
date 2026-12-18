"""Skeleton extractors for Tier-41 universal OSS languages (stdlib only):
SPIR-V Assembly (`.spvasm`), Viper (`.vpr`), Oberon (`.ob2`, `.obn`),
Dylan (`.dylan`), and Lobster (`.lobster`).

Expands Prism v8.8 to 191 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _find_open_brace_or_semi
from prism.lang_tier13 import _attach_c_doc_ml
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_spvasm_skeleton",
    "extract_viper_skeleton",
    "extract_oberon_skeleton",
    "extract_dylan_skeleton",
    "extract_lobster_skeleton",
]


# =============================================================================
# 1. SPIR-V Assembly (.spvasm — Khronos GPU Shader IR Disassembly)
# =============================================================================

_SPV_HDR_RX = re.compile(r"^\s*Op(?:Capability|Extension|ExtInstImport|MemoryModel|EntryPoint|ExecutionMode|Source|Name|MemberName|Decorate|MemberDecorate|ModuleProcessed)\b")
_SPV_TYPE_RX = re.compile(r"^\s*(%[A-Za-z0-9_.-]+)\s*=\s*Op(?:Type[A-Za-z0-9_]+|Constant[A-Za-z0-9_]*|SpecConstant[A-Za-z0-9_]*|Variable|Undef)\b")
_SPV_FN_RX = re.compile(r"^\s*(%[A-Za-z0-9_.-]+)\s*=\s*OpFunction\b")
_SPV_FN_END_RX = re.compile(r"^\s*OpFunctionEnd\b")


def extract_spvasm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SPIR-V Assembly (`.spvasm`): capabilities/decorations/entry points, types/constants, `OpFunction...OpFunctionEnd`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith(";"):
            i += 1
            continue

        mfn = _SPV_FN_RX.match(s)
        if mfn:
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            j = i + 1
            while j < n:
                end_i = j
                if _SPV_FN_END_RX.match(lines[j].strip()):
                    break
                j += 1
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", mfn.group(1)).strip("_") or "fn"
            events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _SPV_HDR_RX.match(s) or re.match(r"^\s*%[A-Za-z0-9_.-]+\s*=\s*OpExtInstImport\b", s):
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            j = i + 1
            while j < n and (j - st) < 80:
                js = lines[j].strip()
                if not js or js.startswith(";"):
                    j += 1
                    continue
                if _SPV_HDR_RX.match(js) or "OpExtInstImport" in js:
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("header", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if _SPV_TYPE_RX.match(s):
            st = _attach_leading_comments(lines, i, floor, (";",))
            end_i = i
            j = i + 1
            while j < n and (j - st) < 80:
                js = lines[j].strip()
                if not js or js.startswith(";"):
                    j += 1
                    continue
                if _SPV_TYPE_RX.match(js):
                    end_i = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, end_i, "type", unique("types_consts", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        # Fallback chunk
        st = _attach_leading_comments(lines, i, floor, (";",))
        end_i = i
        j = i + 1
        while j < n and (j - st) < 60:
            js = lines[j].strip()
            if not js or js.startswith(";"):
                j += 1
                continue
            if _SPV_FN_RX.match(js) or _SPV_HDR_RX.match(js) or _SPV_TYPE_RX.match(js):
                break
            end_i = j
            j += 1
        events.append(_mk(lines, path, st, end_i, "block", unique("spv_ops", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    return tuple(events)


# =============================================================================
# 2. Viper (.vpr — ETH Zurich Deductive Verification IR: Prusti / Nagini / Gobra)
# =============================================================================

_VPR_IMP_RX = re.compile(r"^\s*import\s+")
_VPR_DOM_RX = re.compile(r"^\s*(domain|adt)\s+([A-Za-z_][A-Za-z0-9_$]*)")
_VPR_FN_RX = re.compile(r"^\s*(method|function|predicate|axiom|macro|define)\s+([A-Za-z_][A-Za-z0-9_$]*)")
_VPR_FLD_RX = re.compile(r"^\s*field\s+([A-Za-z_][A-Za-z0-9_$]*)")


def extract_viper_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Viper (`.vpr`): `import`, `domain`/`adt` containers, `field`, `method`/`function`/`predicate`/`axiom`/`define`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _find_vpr_end(start_i: int, end_lim: int) -> tuple[int, int, bool]:
        # Viper `method`/`function`/`predicate` may have `requires`/`ensures` clauses before `{ ... }` or may be bodyless
        open_l = -1
        for k in range(start_i, end_lim):
            ms = masked[k].strip()
            if k > start_i and open_l < 0 and (
                _VPR_IMP_RX.match(ms) or _VPR_DOM_RX.match(ms) or _VPR_FN_RX.match(ms) or _VPR_FLD_RX.match(ms)
            ):
                # Bodyless abstract decl ended on previous non-blank line
                prev = k - 1
                while prev > start_i and not masked[prev].strip():
                    prev -= 1
                return -1, prev, False
            if "{" in masked[k]:
                open_l = k
                depth = 0
                for j in range(k, end_lim):
                    for ch in masked[j]:
                        if ch == "{":
                            depth += 1
                        elif ch == "}":
                            depth -= 1
                            if depth == 0:
                                return open_l, j, True
                return open_l, end_lim - 1, True
        prev = end_lim - 1
        while prev > start_i and not masked[prev].strip():
            prev -= 1
        return -1, max(start_i, prev), False

    def _walk(start_i: int, end_lim: int, prefix: str) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}"):
                i += 1
                continue

            if not prefix and _VPR_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if _VPR_IMP_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            md = _VPR_DOM_RX.match(ms)
            if md:
                st = _attach_c_doc_ml(lines, i, floor)
                dname = f"{prefix}{md.group(2)}"
                open_l, close_l, has_b = _find_vpr_end(i, end_lim)
                if has_b and close_l > open_l + 1:
                    events.append(
                        _mk(lines, path, st, open_l, "class", unique(dname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                    )
                    _walk(open_l + 1, close_l, f"{dname}.")
                else:
                    events.append(_mk(lines, path, st, close_l, "class", unique(dname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            mf = _VPR_FN_RX.match(ms)
            if mf:
                st = _attach_c_doc_ml(lines, i, floor)
                _, end_i, _ = _find_vpr_end(i, end_lim)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mf.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mfld = _VPR_FLD_RX.match(ms)
            if mfld:
                st = _attach_c_doc_ml(lines, i, floor)
                events.append(_mk(lines, path, st, i, "const", unique(f"{prefix}{mfld.group(1)}", i + 1), b, _sig_from_line(lines[i])))
                floor = i + 1
                i = floor
                continue

            st = _attach_c_doc_ml(lines, i, floor)
            _, end_i, _ = _find_open_brace_or_semi(masked, i, end_lim)
            if end_i > i + 60:
                end_i = i
            events.append(_mk(lines, path, st, end_i, "const", unique(f"{prefix}decl", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 3. Oberon (.ob2, .obn — Niklaus Wirth's Oberon / Oberon-2 Systems Language)
# =============================================================================

_OB_MOD_RX = re.compile(r"^\s*MODULE\s+([A-Za-z_][A-Za-z0-9_]*)")
_OB_IMP_RX = re.compile(r"^\s*IMPORT\b")
_OB_PROC_RX = re.compile(r"^\s*PROCEDURE\s*(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\*?")
_OB_SEC_RX = re.compile(r"^\s*(CONST|TYPE|VAR|BEGIN)\b")


def extract_oberon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Oberon (`.ob2`/`.obn`): `MODULE`, `IMPORT`, `CONST`/`TYPE`/`VAR` sections, `PROCEDURE ... END name;`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _attach_ob_doc(idx: int, cur_floor: int) -> int:
        st = idx
        k = idx - 1
        in_blk = False
        while k >= cur_floor:
            s = lines[k].strip()
            if in_blk:
                st = k
                if "(*" in s:
                    in_blk = False
                k -= 1
                continue
            if not s:
                k -= 1
                continue
            if s.endswith("*)"):
                st = k
                if "(*" not in s:
                    in_blk = True
                k -= 1
                continue
            break
        return st

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("END "):
            i += 1
            continue
        if s.startswith("(*"):
            end_c = i
            if "*)" not in s:
                while end_c + 1 < n and "*)" not in lines[end_c]:
                    end_c += 1
            # Emit standalone `(** ... *)` multi-line doc/example blocks (e.g. OBNC library docs)
            if s.startswith("(**") and (end_c - i + 1) >= 4:
                sig_l = lines[i]
                for sk in range(i, end_c + 1):
                    if lines[sk].strip() not in ("(**", "(*", "*)"):
                        sig_l = lines[sk]
                        break
                events.append(_mk(lines, path, i, end_c, "doc", unique("__doc__", i + 1), b, _sig_from_line(sig_l)))
                floor = end_c + 1
            i = end_c + 1
            continue

        mm = _OB_MOD_RX.match(s)
        if mm:
            st = _attach_ob_doc(i, floor)
            events.append(_mk(lines, path, st, i, "class", unique(mm.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = i + 1
            i = floor
            continue

        if _OB_IMP_RX.match(s):
            st = _attach_ob_doc(i, floor)
            end_i = i
            while end_i < n and ";" not in lines[end_i]:
                end_i += 1
            end_i = min(end_i, n - 1)
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mp = _OB_PROC_RX.match(s)
        if mp:
            pname = mp.group(1)
            st = _attach_ob_doc(i, floor)
            end_rx = re.compile(r"^\s*END\s+" + re.escape(pname) + r"\s*;")
            end_i = i
            if not s.rstrip().endswith(";"):
                pass
            # Forward declaration (`PROCEDURE ^Name`) vs full body
            if "^" in lines[i].split(pname, 1)[0]:
                end_i = i
            else:
                for j in range(i + 1, n):
                    if end_rx.match(lines[j]):
                        end_i = j
                        break
                    if _OB_PROC_RX.match(lines[j].strip()) and (len(lines[j]) - len(lines[j].lstrip())) == (len(lines[i]) - len(lines[i].lstrip())):
                        # Was likely a definition-module signature without body
                        end_i = i
                        break
                else:
                    end_i = i
            events.append(_mk(lines, path, st, end_i, "func", unique(pname, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        ms = _OB_SEC_RX.match(s)
        if ms:
            kw = ms.group(1)
            st = _attach_ob_doc(i, floor)
            end_i = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if _OB_PROC_RX.match(js) or _OB_SEC_RX.match(js) or js.startswith("END "):
                    break
                if js:
                    end_i = j
                j += 1
            kind = "type" if kw == "TYPE" else ("func" if kw == "BEGIN" else "const")
            events.append(_mk(lines, path, st, end_i, kind, unique(kw.lower(), i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. Dylan (.dylan — Multi-Dispatch Functional/OO Language)
# =============================================================================

_DYL_HDR_RX = re.compile(r"^(?:Module|Synopsis|Author|Copyright|License|Library)\s*:", re.I)
_DYL_DEF_RX = re.compile(
    r"^\s*define\s+(?:(?:open|sealed|abstract|concrete|primary|free|inline|inline-only|may-inline|not-inline|movable|flushable|functional|sideways|dynamic|locked|thread|virtual|atomic|inherited|exported)\s+)*"
    r"([A-Za-z][A-Za-z0-9_-]*)\s+"
    r"([A-Za-z0-9_<>$*+!?/%=-]+)"
)
_DYL_END_RX = re.compile(r"^\s*end(?:\s+[A-Za-z][A-Za-z0-9_-]*)?(?:\s*;|\s*$)")


def extract_dylan_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Dylan (`.dylan`): file header (`Module:`), `define library/module/class/method/function/generic/macro/constant`."""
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

    # Optional interchange header block (`Module: ...`) at top of file
    if i < n and _DYL_HDR_RX.match(lines[i]):
        j = i + 1
        while j < n and lines[j].strip():
            j += 1
        end_i = j - 1
        events.append(_mk(lines, path, i, end_i, "imports", unique("header", i + 1), b, _sig_from_line(lines[i])))
        floor = end_i + 1
        i = floor

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        md = _DYL_DEF_RX.match(ms)
        if md:
            kw, raw_nm = md.group(1), md.group(2)
            nm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_nm).strip("_") or kw
            st = _attach_c_doc_ml(lines, i, floor)
            if kw in ("constant", "variable", "generic", "domain") or (
                kw not in ("library", "module", "class", "method", "function", "macro", "C-struct", "C-function", "C-subtype", "C-mapped-subtype")
                and ms.rstrip().endswith(";")
                and not re.search(r"\bend\b", ms)
            ):
                end_i = i
                while end_i < n and ";" not in masked[end_i]:
                    end_i += 1
                end_i = min(end_i, n - 1)
                kind = "func" if kw == "generic" else "const"
            else:
                # Multi-line `define ... end` block (starts at col 0, ends at col 0 `end`)
                base_ind = len(lines[i]) - len(lines[i].lstrip())
                end_i = i
                if not re.search(r"\bend\b", ms):
                    for j in range(i + 1, n):
                        jm = masked[j].strip()
                        jind = len(lines[j]) - len(lines[j].lstrip())
                        if jind <= base_ind and _DYL_END_RX.match(jm):
                            end_i = j
                            break
                        if jind <= base_ind and _DYL_DEF_RX.match(jm):
                            end_i = j - 1
                            break
                    else:
                        end_i = n - 1
                kind = "class" if kw in ("library", "module", "class", "binary-data", "C-struct", "C-subtype", "C-mapped-subtype") else "func"
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 5. Lobster (.lobster — Compile-Time Reference-Counted Game/Systems Language)
# =============================================================================

_LOB_IMP_RX = re.compile(r"^\s*(?:import|include)\b")
_LOB_CLS_RX = re.compile(r"^\s*(?:abstract\s+|private\s+)?(class|struct|enum|enum_flags|namespace)\s+([A-Za-z_][A-Za-z0-9_]*)")
_LOB_DEF_RX = re.compile(r"^\s*(?:private\s+)?(def|fn)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|<|\{|:)")
_LOB_VAR_RX = re.compile(r"^\s*(?:private\s+)?(let|var)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_lobster_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Lobster (`.lobster`): `import`, `class`/`struct`/`enum`/`namespace` containers, `def` methods/functions, `let`/`var`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _ind_block_end(start_i: int, end_lim: int, base_ind: int) -> int:
        last = start_i
        for j in range(start_i + 1, end_lim):
            if not lines[j].strip():
                continue
            ind = len(lines[j]) - len(lines[j].lstrip())
            if ind > base_ind:
                last = j
            else:
                break
        return last

    def _walk(start_i: int, end_lim: int, prefix: str, target_ind: int) -> None:
        floor = start_i
        i = start_i
        while i < end_lim:
            ms = masked[i].strip()
            if not ms:
                i += 1
                continue
            ind = len(lines[i]) - len(lines[i].lstrip())
            if ind != target_ind:
                i += 1
                continue

            if not prefix and _LOB_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < end_lim:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1
                        continue
                    if (len(lines[j]) - len(lines[j].lstrip())) == target_ind and _LOB_IMP_RX.match(jm):
                        end_i = j
                        j += 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _LOB_CLS_RX.match(ms)
            if mc:
                kw, cname = mc.group(1), mc.group(2)
                qname = f"{prefix}{cname}"
                st = _attach_c_doc_ml(lines, i, floor)
                close_l = _ind_block_end(i, end_lim, ind)
                if kw in ("class", "struct", "namespace") and close_l > i:
                    inner_ind = next(
                        (len(lines[k]) - len(lines[k].lstrip()) for k in range(i + 1, close_l + 1) if masked[k].strip()),
                        None,
                    )
                    has_defs = inner_ind is not None and any(
                        _LOB_DEF_RX.match(masked[k].strip()) and (len(lines[k]) - len(lines[k].lstrip())) == inner_ind
                        for k in range(i + 1, close_l + 1)
                    )
                    if has_defs and inner_ind is not None:
                        hdr_idx = len(events)
                        sym = unique(qname, i + 1)
                        events.append(_mk(lines, path, st, close_l, "class", sym, b, _sig_from_line(lines[i])))
                        _walk(i + 1, close_l + 1, f"{qname}.", inner_ind)
                        if len(events) > hdr_idx + 1:
                            hdr_end = max(st, events[hdr_idx + 1].start_line - 2)
                            events[hdr_idx] = _mk(lines, path, st, hdr_end, "class", sym, b, _sig_from_line(lines[i]), container_end_line=close_l + 1)
                        floor = close_l + 1
                        i = floor
                        continue
                kind = "type" if kw in ("enum", "enum_flags") else "class"
                events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = floor
                continue

            md = _LOB_DEF_RX.match(ms)
            if md:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = _ind_block_end(i, end_lim, ind)
                kind = "method" if prefix else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{md.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mv = _LOB_VAR_RX.match(ms)
            if mv:
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = _ind_block_end(i, end_lim, ind)
                kind = "block" if (end_i - st >= 25) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(f"{prefix}{mv.group(2)}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "", 0)
    return tuple(events)
