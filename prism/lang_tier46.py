"""Skeleton extractors for Tier-46 universal OSS languages (stdlib only):
Org-mode (`.org`), Sway / Fuel Smart Contracts (`.sw`),
Unreal Engine Shader (`.usf`, `.ush`), Synopsys/Xilinx Timing Constraints (`.sdc`, `.xdc`),
and RON — Rusty Object Notation (`.ron`).

Expands Prism v9.3 to 216 universal languages (100% Python stdlib, zero external deps).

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
    "extract_org_skeleton",
    "extract_sway_skeleton",
    "extract_usf_skeleton",
    "extract_sdc_skeleton",
    "extract_ron_skeleton",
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
        if s.startswith("//") or s.startswith("#["):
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
# 1. Org-mode (.org)
# =============================================================================

_ORG_HEAD_RX = re.compile(r"^(\*+)\s+(.+?)\s*$")
_ORG_BEGIN_SRC_RX = re.compile(r"^\s*#\+BEGIN_", re.I)
_ORG_END_SRC_RX = re.compile(r"^\s*#\+END_", re.I)
_ORG_KW_RX = re.compile(r"^\s*#\+([A-Za-z0-9_]+):", re.I)


def extract_org_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Emacs Org-mode (`.org`): `#+TITLE`/`#+OPTIONS` preamble + `*`..`******` outline sections (ignoring `#+BEGIN_*` blocks)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    headings: list[tuple[int, str]] = []
    in_block = False
    for i, ln in enumerate(lines):
        if not in_block and _ORG_BEGIN_SRC_RX.match(ln):
            in_block = True
            continue
        if in_block:
            if _ORG_END_SRC_RX.match(ln):
                in_block = False
            continue
        m = _ORG_HEAD_RX.match(ln)
        if m:
            headings.append((i, m.group(2).strip()))

    events: list[SkeletonEvent] = []
    if headings:
        first_h = headings[0][0]
        p_end = first_h - 1
        while p_end >= 0 and not lines[p_end].strip():
            p_end -= 1
        if p_end >= 0:
            p_start = 0
            while p_start <= p_end and not lines[p_start].strip():
                p_start += 1
            if p_start <= p_end:
                events.append(_mk(lines, path, p_start, p_end, "imports", unique("preamble", p_start + 1), b, _sig_from_line(lines[p_start])))
        for idx_h, (h_idx, title) in enumerate(headings):
            next_h = headings[idx_h + 1][0] if idx_h + 1 < len(headings) else n
            en = next_h - 1
            while en > h_idx and not lines[en].strip():
                en -= 1
            en = max(h_idx, en)
            events.append(_mk(lines, path, h_idx, en, "section", unique(title[:64], h_idx + 1), b, _sig_from_line(lines[h_idx])))
    else:
        events.append(_mk(lines, path, 0, n - 1, "section", unique("document", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 2. Sway (.sw — Fuel Network Rust-like Smart Contract Language)
# =============================================================================

_SWAY_IMP_RX = re.compile(r"^\s*(?:library|contract|script|predicate|mod|dep|use)\b")
_SWAY_CONT_RX = re.compile(
    r"^\s*(?:pub\s+)?(abi|trait|impl|storage|struct|enum)(?:\s+([A-Za-z_][A-Za-z0-9_<>: ,]*)|\s*\{)"
)
_SWAY_FN_RX = re.compile(r"^\s*(?:pub\s+)?(?:inline\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)")
_SWAY_CONST_RX = re.compile(r"^\s*(?:pub\s+)?(?:const|configurable|type)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_sway_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Sway (`.sw`): `contract`/`library`/`use`/`mod`, `abi`/`trait`/`impl`/`storage`/`struct`/`enum`, `fn`, `const`/`configurable`."""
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
            ml = masked[i].strip()
            if not ml:
                i += 1
                continue
            if not prefix and _SWAY_IMP_RX.match(ml):
                st = _attach_c_doc_blank(lines, i, floor)
                end_i = i
                if "{" in ml and "}" not in ml:
                    _, end_i, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                elif ";" not in ml:
                    j = i
                    while j + 1 < hi_excl and ";" not in masked[j] and "{" not in masked[j]:
                        j += 1
                    end_i = j
                # Coalesce adjacent top-level `use`/`mod`/`dep`/`library` lines
                k = end_i + 1
                while k < hi_excl:
                    mk = masked[k].strip()
                    if not mk:
                        k += 1
                        continue
                    if _SWAY_IMP_RX.match(mk) and "{" not in mk and ";" in mk:
                        end_i = k
                        k += 1
                        continue
                    break
                end_i = max(i, min(end_i, hi_excl - 1))
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = max(i + 1, end_i + 1)
                continue

            mc = _SWAY_CONT_RX.match(ml)
            if mc:
                kw = mc.group(1)
                raw_nm = (mc.group(2) or "").split("{", 1)[0].split("where", 1)[0].strip()
                raw_nm = re.sub(r"\s+", "_", raw_nm)[:48] or kw
                qname = f"{prefix}.{raw_nm}" if prefix else raw_nm
                st = _attach_c_doc_blank(lines, i, floor)
                open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                kind = "class" if kw in ("abi", "trait", "impl", "storage") else "type"
                if has_b and kw in ("abi", "trait", "impl") and close_l > open_l:
                    first_fn = None
                    for k in range(open_l + 1, close_l):
                        if _SWAY_FN_RX.match(masked[k].strip()) or _SWAY_CONST_RX.match(masked[k].strip()):
                            first_fn = k
                            break
                    if first_fn is not None:
                        fst = _attach_c_doc_blank(lines, first_fn, open_l + 1)
                        hdr_end = max(open_l, fst - 1)
                        events.append(_mk(lines, path, st, hdr_end, kind, unique(qname, i + 1), b, _sig_from_line(lines[i]), container_end_line=close_l + 1))
                        _scan(hdr_end + 1, close_l, qname)
                        floor = close_l + 1
                        i = max(i + 1, close_l + 1)
                        continue
                events.append(_mk(lines, path, st, close_l, kind, unique(qname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, close_l + 1)
                continue

            mf = _SWAY_FN_RX.match(ml)
            if mf:
                fname = f"{prefix}.{mf.group(1)}" if prefix else mf.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                _, close_l, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                kind = "method" if prefix else "function"
                events.append(_mk(lines, path, st, close_l, kind, unique(fname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, close_l + 1)
                continue

            mk = _SWAY_CONST_RX.match(ml)
            if mk:
                cname = f"{prefix}.{mk.group(1)}" if prefix else mk.group(1)
                st = _attach_c_doc_blank(lines, i, floor)
                _, close_l, _ = _find_open_brace_or_semi(masked, i, hi_excl)
                close_l = max(i, min(close_l, hi_excl - 1))
                events.append(_mk(lines, path, st, close_l, "const", unique(cname, i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, close_l + 1)
                continue

            i += 1

    _scan(0, n, "")
    if not events:
        events.append(_mk(lines, path, 0, n - 1, "module", unique("sway_unit", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 3. Unreal Engine Shader (.usf, .ush)
# =============================================================================

_USF_INC_RX = re.compile(r"^\s*#\s*(?:include|pragma|define)\b")
_USF_STRUCT_RX = re.compile(r"^\s*(?:struct|cbuffer|tbuffer|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_USF_FN_RX = re.compile(
    r"^\s*(?:(?:static|inline|groupshared|const|precise|nointerpolation|export|extern|INLINE|FORCEINLINE|HLSL_INLINE)\s+)*"
    r"[A-Za-z_][A-Za-z0-9_<>:]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_USF_MACRO_FN_RX = re.compile(r"^\s*([A-Z][A-Z0-9_]*(?:MAIN|FUNC|SHADER|KERNEL))\s*\(")
_USF_SKIP_FN = frozenset({"if", "for", "while", "switch", "return", "elif", "defined", "else"})


def extract_usf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Unreal Engine Shader (`.usf`/`.ush`): `#include`/`#define` headers, `struct`/`cbuffer`, and HLSL/USF shader functions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        raw = lines[i].strip()
        ml = masked[i].strip()
        if not raw:
            i += 1
            continue

        # Preprocessor include/pragma/define blocks (coalesce adjacent `#include`/`#pragma`)
        if raw.startswith("#include") or raw.startswith("#pragma"):
            st = _attach_c_doc_blank(lines, i, floor)
            en = i
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    j += 1
                    continue
                if js.startswith("#include") or js.startswith("#pragma"):
                    en = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("includes", i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        if raw.startswith("#define"):
            st = _attach_c_doc_blank(lines, i, floor)
            en = i
            while en + 1 < n and lines[en].rstrip().endswith("\\"):
                en += 1
            parts = raw.split()
            mname = parts[1].split("(")[0] if len(parts) > 1 else "macro"
            events.append(_mk(lines, path, st, en, "const", unique(mname, i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue

        if not ml or ml.startswith("#"):
            i += 1
            continue

        ms = _USF_STRUCT_RX.match(ml)
        if ms:
            st = _attach_c_doc_blank(lines, i, floor)
            _, close_l, _ = _find_open_brace_or_semi(masked, i, n)
            close_l = max(i, min(close_l, n - 1))
            events.append(_mk(lines, path, st, close_l, "type", unique(ms.group(1), i + 1), b, _sig_from_line(lines[i])))
            floor = close_l + 1
            i = max(i + 1, close_l + 1)
            continue

        mf = _USF_FN_RX.match(ml) or _USF_MACRO_FN_RX.match(ml)
        if mf and mf.group(1) not in _USF_SKIP_FN and not lines[i][0].isspace():
            st = _attach_c_doc_blank(lines, i, floor)
            open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, n)
            close_l = max(i, min(close_l, n - 1))
            if has_b:
                events.append(_mk(lines, path, st, close_l, "function", unique(mf.group(1), i + 1), b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, close_l + 1)
                continue

        i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "module", unique("shader_unit", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 4. Synopsys / Xilinx Timing & Physical Constraints (.sdc, .xdc)
# =============================================================================

_SDC_CMD_RX = re.compile(
    r"^\s*(create_clock|create_generated_clock|set_clock_groups|set_clock_uncertainty|set_clock_latency|"
    r"set_input_delay|set_output_delay|set_false_path|set_multicycle_path|set_max_delay|set_min_delay|"
    r"set_property|set_package_pin|set_io|set_driving_cell|set_load|set_units|set_operating_conditions|"
    r"proc|set|source|read_sdc|foreach)\b"
)


def _attach_hash_doc_blank(lines: Sequence[str], idx: int, floor: int) -> int:
    cur = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if s.startswith("#"):
            cur = k
            k -= 1
            continue
        break
    return cur


def extract_sdc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Synopsys/Xilinx SDC/XDC (`.sdc`/`.xdc`): clock defs, timing exceptions, `set_property` groups, Tcl `proc`s."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    while i < n:
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        m = _SDC_CMD_RX.match(s)
        if m:
            cmd = m.group(1)
            st = _attach_hash_doc_blank(lines, i, floor)
            en = i
            if cmd == "proc":
                # Balance Tcl `{ ... }` braces for proc body
                depth = 0
                opened = False
                for j in range(i, n):
                    for ch in lines[j]:
                        if ch == "{":
                            depth += 1
                            opened = True
                        elif ch == "}":
                            depth -= 1
                    en = j
                    if opened and depth <= 0:
                        break
                parts = s.split()
                nm = parts[1] if len(parts) > 1 else "proc"
                events.append(_mk(lines, path, st, en, "function", unique(nm, i + 1), b, _sig_from_line(lines[i])))
            else:
                # Follow backslash continuations
                while en + 1 < n and lines[en].rstrip().endswith("\\"):
                    en += 1
                # Group consecutive same-command single-line constraints (e.g. runs of `set_property` / `set_false_path`)
                if cmd in ("set_property", "set_false_path", "set_input_delay", "set_output_delay", "set_multicycle_path", "set_package_pin", "set_io", "set"):
                    k = en + 1
                    while k < n:
                        ks = lines[k].strip()
                        if not ks:
                            break
                        if ks.startswith("#"):
                            break
                        mk = _SDC_CMD_RX.match(ks)
                        if mk and mk.group(1) == cmd:
                            en = k
                            while en + 1 < n and lines[en].rstrip().endswith("\\"):
                                en += 1
                            k = en + 1
                            continue
                        break
                kind = "imports" if cmd in ("source", "read_sdc", "set_units") else ("const" if cmd == "set" else "block")
                events.append(_mk(lines, path, st, en, kind, unique(cmd, i + 1), b, _sig_from_line(lines[i])))
            floor = en + 1
            i = en + 1
            continue
        i += 1

    if not events:
        events.append(_mk(lines, path, 0, n - 1, "block", unique("constraints", 1), b, _sig_from_line(lines[0])))
    return tuple(events)


# =============================================================================
# 5. RON — Rusty Object Notation (.ron)
# =============================================================================

_RON_FIELD_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:")
_RON_STRUCT_RX = re.compile(r"^\s*(?:#!\[[^\]]*\]\s*)*([A-Za-z_][A-Za-z0-9_:]*)\s*\(")


def extract_ron_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """RON — Rusty Object Notation (`.ron`): root struct/map container + top-level named field entries."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)
    events: list[SkeletonEvent] = []

    # Find root opener line (`Struct(` or `(` or `{` or `[`)
    root_i = None
    for idx in range(n):
        ms = masked[idx].strip()
        if not ms or ms.startswith("#!["):
            continue
        if any(ch in ms for ch in "({["):
            root_i = idx
            break

    if root_i is None:
        events.append(_mk(lines, path, 0, n - 1, "const", unique("ron_doc", 1), b, _sig_from_line(lines[0])))
        return tuple(events)

    # Scan depth to find direct depth-1 fields (`key: ...`) inside the root container
    depth = 0
    fields: list[tuple[int, int, str]] = []  # (start_idx, end_idx, key)
    cur_key: str | None = None
    cur_start = 0
    root_end = n - 1
    started = False
    for idx in range(root_i, n):
        ml = masked[idx]
        if started and depth == 1 and cur_key is None:
            mf = _RON_FIELD_RX.match(ml)
            if mf:
                cur_key = mf.group(1)
                cur_start = idx
        for ch in ml:
            if ch in "({[":
                depth += 1
                started = True
            elif ch in ")}]":
                depth -= 1
                if started and depth == 0:
                    root_end = idx
        if cur_key is not None and depth <= 1 and ("," in ml or depth == 0):
            end_f = idx - 1 if (depth == 0 and idx > cur_start and ml.strip() in (")", "}", "]")) else idx
            fields.append((cur_start, max(cur_start, end_f), cur_key))
            cur_key = None
        if started and depth <= 0:
            break

    if len(fields) >= 2:
        m_st = _RON_STRUCT_RX.match(lines[root_i])
        rname = m_st.group(1) if m_st else "root"
        first_f_st = _attach_c_doc_blank(lines, fields[0][0], root_i + 1)
        hdr_end = max(root_i, first_f_st - 1)
        events.append(_mk(lines, path, 0, hdr_end, "class", unique(rname, root_i + 1), b, _sig_from_line(lines[root_i]), container_end_line=root_end + 1))
        floor = hdr_end + 1
        for fs, fe, fkey in fields:
            st = max(floor, _attach_c_doc_blank(lines, fs, floor))
            if fe >= st:
                events.append(_mk(lines, path, st, fe, "const", unique(f"{rname}.{fkey}", fs + 1), b, _sig_from_line(lines[fs])))
                floor = fe + 1
    else:
        events.append(_mk(lines, path, 0, n - 1, "const", unique("ron_doc", 1), b, _sig_from_line(lines[root_i])))
    return tuple(events)
