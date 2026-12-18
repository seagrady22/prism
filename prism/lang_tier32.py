"""Skeleton extractors for Tier-32 universal OSS languages (stdlib only):
Slang (`.slang`), Nickel (`.ncl`), Smithy (`.smithy`), Flix (`.flix`), and Astro (`.astro`).

Expands Prism v7.9 to 146 universal languages (100% Python stdlib, zero external deps).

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
from prism.skeleton_types import SkeletonEvent, get_core_extractor, infer_se_band, split_source_lines
from prism._lang_common import (
    make_unique as _make_unique,
    mk as _mk,
    sig_from_line as _sig_from_line,
)

__all__ = [
    "extract_slang_skeleton",
    "extract_nickel_skeleton",
    "extract_smithy_skeleton",
    "extract_flix_skeleton",
    "extract_astro_skeleton",
]


def _extract_brace_members(
    lines: Sequence[str],
    masked: Sequence[str],
    path: str,
    b: str,
    unique,
    prefix: str,
    start_line: int,
    end_line: int,
    fn_rx: re.Pattern[str],
    attr_rx: re.Pattern[str] | None = None,
    type_rx: re.Pattern[str] | None = None,
) -> list[SkeletonEvent]:
    """Generic disjoint member extractor for brace-delimited containers."""
    members: list[SkeletonEvent] = []
    floor = start_line
    j = start_line
    while j < end_line:
        ms = masked[j].strip()
        if not ms or ms in ("{", "}", "};", ";"):
            j += 1
            continue
        if attr_rx is not None and attr_rx.match(ms):
            j += 1
            continue
        if type_rx is not None:
            mt = type_rx.match(ms)
            if mt:
                st = _attach_c_doc_ml(lines, j, floor)
                if attr_rx is not None:
                    while st > floor and attr_rx.match(masked[st - 1].strip()):
                        st -= 1
                    st = _attach_c_doc_ml(lines, st, floor)
                _, me, _ = _find_open_brace_or_semi(masked, j, end_line)
                me = min(me, end_line - 1)
                nm = mt.group(1)
                members.append(
                    _mk(lines, path, st, me, "type", unique(f"{prefix}.{nm}", j + 1), b, _sig_from_line(lines[j]))
                )
                floor = me + 1
                j = floor
                continue
        mf = fn_rx.match(ms)
        if mf:
            nm = mf.group(1)
            if nm not in ("if", "for", "while", "switch", "catch", "return", "sizeof", "else"):
                st = _attach_c_doc_ml(lines, j, floor)
                if attr_rx is not None:
                    while st > floor and attr_rx.match(masked[st - 1].strip()):
                        st -= 1
                    st = _attach_c_doc_ml(lines, st, floor)
                _, me, _ = _find_open_brace_or_semi(masked, j, end_line)
                me = min(me, end_line - 1)
                members.append(
                    _mk(lines, path, st, me, "method", unique(f"{prefix}.{nm}", j + 1), b, _sig_from_line(lines[j]))
                )
                floor = me + 1
                j = floor
                continue
        if "{" in ms:
            _, me = _find_matching_brace(masked, j, end_line)
            j = min(me, end_line - 1) + 1
        else:
            j += 1
    return members


# =============================================================================
# 1. Slang (.slang — NVIDIA / Khronos Shader Language)
# =============================================================================

_SL_IMP_RX = re.compile(r"^\s*(?:#include|#define|#pragma|module\s+|implementing\s+|import\s+|__exported\s+import\s+|using\s+)")
_SL_ATTR_RX = re.compile(r"^\s*\[[^\]]+\]\s*$")
_SL_NS_RX = re.compile(r"^\s*(?:public\s+|internal\s+|private\s+)?namespace\s+([A-Za-z_][A-Za-z0-9_:]*)")
_SL_CTR_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|__exported|extern|static|groupshared|uniform)\s+)*"
    r"(?:(?:struct|interface|class|extension|cbuffer|tbuffer|ParameterBlock|enum)\s+)"
    r"(?:<[^>]*>\s*)?([A-Za-z_][A-Za-z0-9_.:]*)"
)
_SL_FN_RX = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)*"
    r"(?:(?:public|internal|private|extern|static|inline|mutating|nonmutating|differentiable|__generic|"
    r"__target_intrinsic|__intrinsic_op|override|virtual|constexpr|const|no_diff|in|out|inout)\s+)*"
    r"(?:(?:[A-Za-z_][A-Za-z0-9_:.<>, \t*\[\]]*?)\s+)?"
    r"(?:func\s+|__init\b|__subscript\b|operator\s*[^\s(]+|([A-Za-z_][A-Za-z0-9_]*))\s*(?:<[^>]*>\s*)?\("
)
_SL_MEMBER_FN_RX = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)*"
    r"(?:(?:public|internal|private|static|inline|mutating|nonmutating|differentiable|override|virtual|const|no_diff)\s+)*"
    r"(?:(?:[A-Za-z_][A-Za-z0-9_:.<>, \t*\[\]]*?)\s+)?"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>\s*)?\("
)
_SL_TYPEDEF_RX = re.compile(r"^\s*(?:(?:public|internal|private|__exported)\s+)*(?:typealias|associatedtype|typedef)\s+([A-Za-z_][A-Za-z0-9_]*)")
_SL_VAR_RX = re.compile(
    r"^\s*(?:(?:public|internal|private|static|extern|uniform|groupshared|constexpr|const|SamplerState|"
    r"RWStructuredBuffer|StructuredBuffer|Texture[A-Za-z0-9]*|RWTexture[A-Za-z0-9]*|ConstantBuffer|"
    r"ParameterBlock|RaytracingAccelerationStructure|ByteAddressBuffer|RWByteAddressBuffer)\b)"
)


def extract_slang_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Slang (`.slang`): `module`/`import`/`#include`, `namespace`, `struct`/`interface`/`extension`/`cbuffer`, functions & shader entrypoints."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_sl(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl:
            prev = masked[st - 1].strip()
            if _SL_ATTR_RX.match(prev) or prev.startswith("["):
                st -= 1
                continue
            break
        return _attach_c_doc_ml(lines, st, fl)

    def _walk(lo: int, hi: int, ns_pfx: str) -> None:
        floor = lo
        i = lo
        while i < hi:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}", "};", ";") or _SL_ATTR_RX.match(ms):
                i += 1
                continue

            if ms.startswith("#") and not _SL_IMP_RX.match(ms):
                i += 1
                continue

            if _SL_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                while lines[end_i].rstrip().endswith("\\") and end_i + 1 < hi:
                    end_i += 1
                j = end_i + 1
                while j < hi:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _SL_IMP_RX.match(jm):
                        end_i = j
                        while lines[end_i].rstrip().endswith("\\") and end_i + 1 < hi:
                            end_i += 1
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mns = _SL_NS_RX.match(ms)
            if mns:
                st = _attach_sl(i, floor)
                open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, hi)
                if has_b and open_l >= 0:
                    nm = f"{ns_pfx}.{mns.group(1)}" if ns_pfx else mns.group(1)
                    events.append(_mk(lines, path, st, open_l, "class", unique(nm, i + 1), b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    _walk(open_l + 1, end_i, nm)
                    floor = end_i + 1
                    i = floor
                    continue

            mtd = _SL_TYPEDEF_RX.match(ms)
            if mtd:
                st = _attach_sl(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                nm = f"{ns_pfx}.{mtd.group(1)}" if ns_pfx else mtd.group(1)
                events.append(_mk(lines, path, st, end_i, "type", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mct = _SL_CTR_RX.match(ms)
            if mct:
                st = _attach_sl(i, floor)
                open_l, end_i, has_b = _find_open_brace_or_semi(masked, i, hi)
                nm = f"{ns_pfx}.{mct.group(1)}" if ns_pfx else mct.group(1)
                if has_b and open_l >= 0:
                    sym = unique(nm, i + 1)
                    members = _extract_brace_members(
                        lines, masked, path, b, unique, nm, open_l + 1, end_i, _SL_MEMBER_FN_RX, _SL_ATTR_RX, _SL_TYPEDEF_RX
                    )
                    if members:
                        hdr_end = max(open_l, members[0].start_line - 2)
                        hdr_end = min(hdr_end, end_i)
                        events.append(_mk(lines, path, st, hdr_end, "class", sym, b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                        events.extend(members)
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", sym, b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    floor = end_i + 1
                    i = floor
                    continue
                events.append(_mk(lines, path, st, end_i, "type", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _SL_FN_RX.match(ms)
            if mf and not ms.startswith(("if ", "if(", "for ", "for(", "while ", "while(", "switch ", "return ")):
                nm_raw = mf.group(1) or ("__init" if "__init" in ms else "__subscript" if "__subscript" in ms else f"fn_L{i + 1}")
                if nm_raw not in ("if", "for", "while", "switch", "return", "sizeof", "else", "static_assert"):
                    st = _attach_sl(i, floor)
                    _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                    nm = f"{ns_pfx}.{nm_raw}" if ns_pfx else nm_raw
                    events.append(_mk(lines, path, st, end_i, "func", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue

            if _SL_VAR_RX.match(ms) or ";" in ms:
                st = _attach_sl(i, floor)
                _, end_i, _ = _find_open_brace_or_semi(masked, i, hi)
                m_id = re.search(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:=|;|\[|:)", ms)
                nm_raw = m_id.group(1) if m_id else f"decl_L{i + 1}"
                nm = f"{ns_pfx}.{nm_raw}" if ns_pfx else nm_raw
                kind = "block" if (end_i - st >= 30) else "const"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 2. Nickel (.ncl — Gradual-Typed Programmable Configuration Language)
# =============================================================================

_NCL_LET_RX = re.compile(r"^\s*let\s+(?:rec\s+)?([A-Za-z_][A-Za-z0-9_'-]*)\b")
_NCL_FIELD_RX = re.compile(r'^\s*(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z_][A-Za-z0-9_.-]*))\s*(?:\|[^=]*?)?(?:=|:\s*[^=]+?=)')
_NCL_META_FIELD_RX = re.compile(r'^\s*(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z_][A-Za-z0-9_.-]*))\s*(?:\||:)')
_NCL_BARE_FIELD_RX = re.compile(r'^\s*(?:"([^"]+)"|\'([^\']+)\'|([A-Za-z_][A-Za-z0-9_.-]*))\s*$')


def _mask_nickel_lines(lines: Sequence[str]) -> list[str]:
    """Mask `#` comments, double-quoted strings, and `m%" ... "%` multiline strings in Nickel."""
    out: list[str] = []
    ml_end = ""
    for line in lines:
        buf: list[str] = []
        i, n = 0, len(line)
        while i < n:
            if ml_end:
                if line.startswith(ml_end, i):
                    buf.append(" " * len(ml_end))
                    i += len(ml_end)
                    ml_end = ""
                else:
                    buf.append(" "); i += 1
                continue
            ch = line[i]
            if ch == "#":
                buf.append(" " * (n - i))
                break
            if ch == "m" and i + 2 < n and line[i + 1] == "%":
                k = i + 1
                while k < n and line[k] == "%":
                    k += 1
                if k < n and line[k] == '"':
                    pcts = k - (i + 1)
                    ml_end = '"' + ("%" * pcts)
                    buf.append(" " * (k + 1 - i))
                    i = k + 1
                    continue
            if ch == '"':
                buf.append(" "); i += 1
                while i < n:
                    if line[i] == "\\" and i + 1 < n:
                        buf.append("  "); i += 2
                    elif line[i] == '"':
                        buf.append(" "); i += 1; break
                    else:
                        buf.append(" "); i += 1
                continue
            buf.append(ch); i += 1
        out.append("".join(buf))
    return out


def extract_nickel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Nickel (`.ncl`): top-level `let` bindings/imports and top-level record fields & contracts."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_nickel_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    floor = 0
    i = 0

    def _find_ncl_let_end(start_i: int) -> int:
        d_cu = d_br = d_pa = 0
        for j in range(start_i, n):
            m = masked[j]
            k = 0
            ln_len = len(m)
            while k < ln_len:
                c = m[k]
                if c == "{": d_cu += 1
                elif c == "}" and d_cu > 0: d_cu -= 1
                elif c == "[": d_br += 1
                elif c == "]" and d_br > 0: d_br -= 1
                elif c == "(": d_pa += 1
                elif c == ")" and d_pa > 0: d_pa -= 1
                elif d_cu == 0 and d_br == 0 and d_pa == 0:
                    if m[k:k + 2] == "in" and (k == 0 or not (m[k - 1].isalnum() or m[k - 1] == "_")) and (k + 2 == ln_len or not (m[k + 2].isalnum() or m[k + 2] == "_")):
                        return j
                k += 1
        return n - 1

    def _extract_record_fields(rec_open: int, rec_close: int) -> list[SkeletonEvent]:
        f_events: list[SkeletonEvent] = []
        f_floor = rec_open + 1
        j = rec_open + 1
        while j < rec_close:
            ms = masked[j].strip()
            if not ms or ms in (",", "}", ".."):
                j += 1
                continue
            mf = _NCL_FIELD_RX.match(lines[j]) or _NCL_META_FIELD_RX.match(lines[j])
            if not mf:
                mb = _NCL_BARE_FIELD_RX.match(lines[j])
                if mb:
                    nxt = j + 1
                    while nxt < rec_close and not masked[nxt].strip():
                        nxt += 1
                    if nxt < rec_close and masked[nxt].lstrip().startswith(("|", ":", "=")):
                        mf = mb
            if mf:
                nm = mf.group(1) or mf.group(2) or mf.group(3)
                st = _attach_leading_comments(lines, j, f_floor, ("#",))
                d_cu = d_br = d_pa = 0
                end_j = j
                found = False
                for k in range(j, rec_close):
                    for ch in masked[k]:
                        if ch == "{": d_cu += 1
                        elif ch == "}" and d_cu > 0: d_cu -= 1
                        elif ch == "[": d_br += 1
                        elif ch == "]" and d_br > 0: d_br -= 1
                        elif ch == "(": d_pa += 1
                        elif ch == ")" and d_pa > 0: d_pa -= 1
                        elif ch == "," and d_cu == 0 and d_br == 0 and d_pa == 0:
                            end_j = k
                            found = True
                            break
                    if found:
                        break
                    end_j = k
                while end_j > j and not lines[end_j].strip():
                    end_j -= 1
                body_snip = " ".join(masked[j:min(end_j + 1, j + 10)])
                kind = "func" if ("fun " in body_snip or "=>" in body_snip) else ("block" if (end_j - st >= 25) else "const")
                f_events.append(_mk(lines, path, st, end_j, kind, unique(nm, j + 1), b, _sig_from_line(lines[j])))
                f_floor = end_j + 1
                j = f_floor
                continue
            j += 1
        return f_events

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        ml = _NCL_LET_RX.match(ms)
        if ml:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            end_i = _find_ncl_let_end(i)
            is_imp = "import " in lines[i]
            if is_imp:
                j = end_i + 1
                while j < n:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _NCL_LET_RX.match(jm) and "import " in lines[j]:
                        end_i = _find_ncl_let_end(j)
                        j = end_i + 1
                        continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            else:
                nm = ml.group(1)
                body_snip = " ".join(masked[i:min(end_i + 1, i + 4)])
                kind = "func" if ("fun " in body_snip or "=>" in body_snip) else ("block" if (end_i - st >= 25) else "const")
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        if "{" in ms:
            st = _attach_leading_comments(lines, i, floor, ("#",))
            open_l, end_i = _find_matching_brace(masked, i, n)
            fields = _extract_record_fields(open_l if open_l >= 0 else i, end_i)
            if fields:
                hdr_end = max(i, fields[0].start_line - 2)
                hdr_end = min(hdr_end, end_i)
                events.append(_mk(lines, path, st, hdr_end, "class", unique("record", i + 1), b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                events.extend(fields)
            else:
                events.append(_mk(lines, path, st, end_i, "block", unique("record", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        st = _attach_leading_comments(lines, i, floor, ("#",))
        end_i = n - 1
        while end_i > i and not lines[end_i].strip():
            end_i -= 1
        events.append(_mk(lines, path, st, end_i, "block", unique("expr", i + 1), b, _sig_from_line(lines[i])))
        break

    return tuple(events)


# =============================================================================
# 3. Smithy (.smithy — AWS / Cloud Protocol-Agnostic IDL)
# =============================================================================

_SM_IMP_RX = re.compile(r"^\s*(?:\$[A-Za-z_][A-Za-z0-9_]*\s*:|namespace\s+|use\s+)")
_SM_TRAIT_RX = re.compile(r"^\s*@[A-Za-z0-9_#.$-]+")
_SM_SHAPE_RX = re.compile(
    r"^\s*(service|resource|operation|structure|union|list|set|map|enum|intEnum|"
    r"string|boolean|byte|short|integer|long|float|double|bigInteger|bigDecimal|"
    r"blob|timestamp|document|apply)\s+([A-Za-z0-9_#.$-]+)"
)
_SM_META_RX = re.compile(r"^\s*metadata\s+([A-Za-z0-9_.\"'$-]+)\s*=")


def extract_smithy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Smithy (`.smithy`): `$version`/`namespace`/`use`, `metadata`, and `@trait`-annotated shapes (`service`, `operation`, `structure`, `enum`, `apply`)."""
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

    def _attach_sm(idx: int, fl: int) -> int:
        st = _attach_leading_comments(lines, idx, fl, ("///", "//"))
        cur = st
        while cur > fl:
            prev = masked[cur - 1].strip()
            if not prev:
                break
            if prev.startswith("@"):
                cur -= 1
                continue
            if prev.endswith((")", "}", "]")):
                k = cur - 1
                bal_p = bal_c = bal_b = 0
                found_at = -1
                while k >= fl:
                    for ch in reversed(masked[k]):
                        if ch == ")": bal_p += 1
                        elif ch == "(": bal_p -= 1
                        elif ch == "}": bal_c += 1
                        elif ch == "{": bal_c -= 1
                        elif ch == "]": bal_b += 1
                        elif ch == "[": bal_b -= 1
                    if bal_p <= 0 and bal_c <= 0 and bal_b <= 0:
                        if masked[k].lstrip().startswith("@"):
                            found_at = k
                        break
                    k -= 1
                if found_at >= 0:
                    cur = found_at
                    continue
            if lines[cur - 1].lstrip().startswith("//"):
                cur -= 1
                continue
            break
        return cur

    def _skip_trait(idx: int) -> int:
        if "(" not in masked[idx] and "{" not in masked[idx]:
            return idx
        d_pa = d_cu = d_br = 0
        for j in range(idx, n):
            for ch in masked[j]:
                if ch == "(": d_pa += 1
                elif ch == ")" and d_pa > 0: d_pa -= 1
                elif ch == "{": d_cu += 1
                elif ch == "}" and d_cu > 0: d_cu -= 1
                elif ch == "[": d_br += 1
                elif ch == "]" and d_br > 0: d_br -= 1
            if d_pa == 0 and d_cu == 0 and d_br == 0:
                return j
        return idx

    while i < n:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _SM_TRAIT_RX.match(ms):
            i = _skip_trait(i) + 1
            continue

        if _SM_IMP_RX.match(ms):
            st = _attach_leading_comments(lines, i, floor, ("///", "//"))
            end_i = i
            j = i + 1
            while j < n:
                jm = masked[j].strip()
                if not jm:
                    j += 1; continue
                if _SM_IMP_RX.match(jm):
                    end_i = j; j += 1; continue
                break
            events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mm = _SM_META_RX.match(ms)
        if mm:
            st = _attach_leading_comments(lines, i, floor, ("///", "//"))
            if "{" in ms or "[" in ms:
                d_cu = d_br = 0
                end_i = i
                for k in range(i, n):
                    for ch in masked[k]:
                        if ch == "{": d_cu += 1
                        elif ch == "}" and d_cu > 0: d_cu -= 1
                        elif ch == "[": d_br += 1
                        elif ch == "]" and d_br > 0: d_br -= 1
                    end_i = k
                    if d_cu == 0 and d_br == 0:
                        break
            else:
                end_i = i
            nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mm.group(1)).strip("_") or f"meta_L{i + 1}"
            events.append(_mk(lines, path, st, end_i, "const", unique(f"metadata.{nm}", i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        msh = _SM_SHAPE_RX.match(ms)
        if msh:
            kw, nm = msh.group(1), msh.group(2)
            st = _attach_sm(i, floor)
            if kw == "apply":
                if "{" in ms:
                    _, end_i = _find_matching_brace(masked, i, n)
                else:
                    end_i = _skip_trait(i)
                events.append(_mk(lines, path, st, end_i, "block", unique(f"apply.{nm}", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue
            if "{" in ms:
                _, end_i = _find_matching_brace(masked, i, n)
            else:
                end_i = i
                if i + 1 < n and masked[i + 1].lstrip().startswith("{"):
                    _, end_i = _find_matching_brace(masked, i + 1, n)
            kind = "func" if kw == "operation" else ("class" if kw in ("service", "resource", "structure", "union", "enum", "intEnum") else "type")
            events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        i += 1

    return tuple(events)


# =============================================================================
# 4. Flix (.flix — Algebraic Effects & First-Class Datalog Language)
# =============================================================================

_FX_IMP_RX = re.compile(r"^\s*(?:use|import)\s+")
_FX_MOD_RX = re.compile(r"^\s*(?:pub\s+)?mod\s+([A-Za-z0-9_.]+)")
_FX_CTR_RX = re.compile(
    r"^\s*(?:(?:pub|sealed|lawless|lawful)\s+)*"
    r"(trait|class|instance|enum|struct|eff)\s+([A-Za-z_][A-Za-z0-9_.\[\]]*)"
)
_FX_FN_RX = re.compile(
    r"^\s*(?:(?:pub|redef|override|lawful|law|sealed)\s+)*"
    r"(?:def|law)\s+([A-Za-z_][A-Za-z0-9_'!$?]*)"
)
_FX_TYPE_RX = re.compile(r"^\s*(?:pub\s+)?type\s+alias\s+([A-Za-z_][A-Za-z0-9_]*)")
_FX_ATTR_RX = re.compile(r"^\s*@[A-Za-z_][A-Za-z0-9_]*")


def extract_flix_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Flix (`.flix`): `mod`, `use`, `trait`/`instance`/`enum`/`struct`/`eff`, `def`/`law`, `type alias`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    masked = _mask_c_like_lines(lines)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)

    def _attach_fx(idx: int, fl: int) -> int:
        st = _attach_c_doc_ml(lines, idx, fl)
        while st > fl and _FX_ATTR_RX.match(masked[st - 1].strip()):
            st -= 1
        return _attach_c_doc_ml(lines, st, fl)

    def _find_flix_decl_end(start_i: int, hi: int, *, wait_eq: bool = False) -> int:
        base_ind = len(lines[start_i]) - len(lines[start_i].lstrip(" \t"))
        d_cu = d_pa = d_br = 0
        seen_brace = False
        seen_eq = not wait_eq
        for j in range(start_i, hi):
            ms = masked[j].strip()
            if j > start_i and d_cu == 0 and d_pa == 0 and d_br == 0 and ms:
                ind = len(lines[j]) - len(lines[j].lstrip(" \t"))
                if ind <= base_ind and (
                    _FX_FN_RX.match(ms)
                    or _FX_CTR_RX.match(ms)
                    or _FX_MOD_RX.match(ms)
                    or _FX_TYPE_RX.match(ms)
                    or _FX_IMP_RX.match(ms)
                    or _FX_ATTR_RX.match(ms)
                    or lines[j].lstrip().startswith(("///", "//", "/*"))
                    or ms == "}"
                ):
                    k = j - 1
                    while k > start_i and not lines[k].strip():
                        k -= 1
                    return k
            m_line = masked[j]
            for idx_c, ch in enumerate(m_line):
                if ch == "{":
                    d_cu += 1
                    if seen_eq:
                        seen_brace = True
                elif ch == "}" and d_cu > 0:
                    d_cu -= 1
                elif ch == "(": d_pa += 1
                elif ch == ")" and d_pa > 0: d_pa -= 1
                elif ch == "[": d_br += 1
                elif ch == "]" and d_br > 0: d_br -= 1
                elif ch == "=" and d_cu == 0 and d_pa == 0 and d_br == 0:
                    # Distinguish `=` binding from `==`, `!=`, `<=`, `>=`, `=>`
                    prev_c = m_line[idx_c - 1] if idx_c > 0 else ""
                    next_c = m_line[idx_c + 1] if idx_c + 1 < len(m_line) else ""
                    if prev_c not in ("=", "!", "<", ">") and next_c not in ("=", ">"):
                        seen_eq = True
            if seen_brace and d_cu == 0 and d_pa == 0 and d_br == 0:
                return j
        k = hi - 1
        while k > start_i and not lines[k].strip():
            k -= 1
        return k

    def _walk(lo: int, hi: int, pfx: str) -> None:
        floor = lo
        i = lo
        while i < hi:
            ms = masked[i].strip()
            if not ms or ms in ("{", "}") or _FX_ATTR_RX.match(ms):
                i += 1
                continue

            if _FX_IMP_RX.match(ms):
                st = _attach_c_doc_ml(lines, i, floor)
                end_i = i
                j = i + 1
                while j < hi:
                    jm = masked[j].strip()
                    if not jm:
                        j += 1; continue
                    if _FX_IMP_RX.match(jm):
                        end_i = j; j += 1; continue
                    break
                events.append(_mk(lines, path, st, end_i, "imports", unique("imports", i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mmod = _FX_MOD_RX.match(ms)
            if mmod:
                st = _attach_fx(i, floor)
                open_l, end_i = _find_matching_brace(masked, i, hi)
                nm = f"{pfx}.{mmod.group(1)}" if pfx else mmod.group(1)
                if open_l >= 0 and open_l <= i + 2:
                    events.append(_mk(lines, path, st, open_l, "class", unique(nm, i + 1), b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                    _walk(open_l + 1, end_i, nm)
                    floor = end_i + 1
                    i = floor
                    continue
                events.append(_mk(lines, path, st, i, "imports", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = i + 1
                i = floor
                continue

            mt = _FX_TYPE_RX.match(ms)
            if mt:
                st = _attach_fx(i, floor)
                end_i = _find_flix_decl_end(i, hi)
                nm = f"{pfx}.{mt.group(1)}" if pfx else mt.group(1)
                events.append(_mk(lines, path, st, end_i, "type", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mc = _FX_CTR_RX.match(ms)
            if mc:
                kw, raw_nm = mc.group(1), mc.group(2).split("[", 1)[0]
                st = _attach_fx(i, floor)
                nm = f"{pfx}.{raw_nm}" if pfx else raw_nm
                open_l, end_i = _find_matching_brace(masked, i, hi)
                if open_l >= 0 and open_l <= i + 4:
                    if kw in ("trait", "class", "instance", "eff"):
                        events.append(_mk(lines, path, st, open_l, "class", unique(nm, i + 1), b, _sig_from_line(lines[i]), container_end_line=end_i + 1))
                        _walk(open_l + 1, end_i, nm)
                    else:
                        events.append(_mk(lines, path, st, end_i, "class", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                    floor = end_i + 1
                    i = floor
                    continue
                end_i = _find_flix_decl_end(i, hi)
                events.append(_mk(lines, path, st, end_i, "type", unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            mf = _FX_FN_RX.match(ms)
            if mf:
                st = _attach_fx(i, floor)
                end_i = _find_flix_decl_end(i, hi, wait_eq=True)
                nm = f"{pfx}.{mf.group(1)}" if pfx else mf.group(1)
                kind = "method" if pfx else "func"
                events.append(_mk(lines, path, st, end_i, kind, unique(nm, i + 1), b, _sig_from_line(lines[i])))
                floor = end_i + 1
                i = floor
                continue

            i += 1

    _walk(0, n, "")
    return tuple(events)


# =============================================================================
# 5. Astro (.astro — Islands Architecture Web Component Language)
# =============================================================================

_ASTRO_SCRIPT_OPEN_RX = re.compile(r"^\s*<script\b[^>]*>", re.I)
_ASTRO_STYLE_OPEN_RX = re.compile(r"^\s*<style\b[^>]*>", re.I)


def extract_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Astro (`.astro`): `--- ... ---` TypeScript frontmatter, HTML template, `<script>` & `<style>` blocks."""
    extract_ts_skeleton = get_core_extractor("ts")

    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    events: list[SkeletonEvent] = []
    n = len(lines)
    i = 0

    while i < n and not lines[i].strip():
        i += 1

    if i < n and lines[i].strip() == "---":
        fm_start = i
        fm_end = -1
        for j in range(i + 1, n):
            if lines[j].strip() == "---":
                fm_end = j
                break
        if fm_end > fm_start:
            inner_src = "\n".join(lines[fm_start + 1 : fm_end])
            if inner_src.strip():
                ts_evs = extract_ts_skeleton(inner_src, path + ".ts", band=b) if extract_ts_skeleton is not None else ()
                if ts_evs:
                    for idx, ev in enumerate(ts_evs):
                        s_ln = ev.start_line + fm_start + 1
                        e_ln = ev.end_line + fm_start + 1
                        if idx == 0:
                            s_ln = min(s_ln, fm_start + 1)
                        if idx == len(ts_evs) - 1:
                            e_ln = max(e_ln, fm_end + 1)
                        sym = ev.event_id.split("::", 1)[-1]
                        ce = (ev.container_end_line + fm_start + 1) if ev.container_end_line else 0
                        events.append(
                            _mk(lines, path, s_ln - 1, e_ln - 1, ev.kind, unique(sym, s_ln), b, ev.signature, container_end_line=ce)
                        )
                else:
                    events.append(_mk(lines, path, fm_start, fm_end, "block", unique("frontmatter", fm_start + 1), b, _sig_from_line(lines[fm_start + 1])))
            else:
                events.append(_mk(lines, path, fm_start, fm_end, "block", unique("frontmatter", fm_start + 1), b, "---"))
            i = fm_end + 1

    tpl_start = -1
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        is_script = bool(_ASTRO_SCRIPT_OPEN_RX.match(s))
        is_style = bool(_ASTRO_STYLE_OPEN_RX.match(s))
        if is_script or is_style:
            if tpl_start >= 0:
                tpl_end = i - 1
                while tpl_end > tpl_start and not lines[tpl_end].strip():
                    tpl_end -= 1
                events.append(_mk(lines, path, tpl_start, tpl_end, "block", unique("template", tpl_start + 1), b, _sig_from_line(lines[tpl_start])))
                tpl_start = -1
            close_tag = "</script>" if is_script else "</style>"
            end_i = i
            if close_tag not in s.lower():
                for j in range(i + 1, n):
                    if close_tag in lines[j].lower():
                        end_i = j
                        break
                else:
                    end_i = n - 1
            tag_name = "script" if is_script else "style"
            events.append(_mk(lines, path, i, end_i, "block", unique(tag_name, i + 1), b, _sig_from_line(lines[i])))
            i = end_i + 1
            continue
        if tpl_start < 0:
            tpl_start = i
        i += 1

    if tpl_start >= 0:
        tpl_end = n - 1
        while tpl_end > tpl_start and not lines[tpl_end].strip():
            tpl_end -= 1
        events.append(_mk(lines, path, tpl_start, tpl_end, "block", unique("template", tpl_start + 1), b, _sig_from_line(lines[tpl_start])))

    return tuple(events)
