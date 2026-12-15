"""Skeleton extractors for Tier-50 universal OSS languages (stdlib only):
Cadence / Flow Smart Contracts (`.cdc`), Ren'Py Visual Novel DSL (`.rpy`),
PDDL AI Planning (`.pddl`), bpftrace eBPF Tracing (`.bt`), and Sail ISA Spec (`.sail`).

Expands Prism v9.7 to 236 universal languages (100% Python stdlib, zero external deps).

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

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier9 import _mask_c_like_lines
from prism.lang_tier12 import _find_open_brace_or_semi, _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_cadence_skeleton",
    "extract_renpy_skeleton",
    "extract_pddl_skeleton",
    "extract_bpftrace_skeleton",
    "extract_sail_skeleton",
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


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


# =============================================================================
# 1. Cadence / Flow Smart Contracts (.cdc)
# =============================================================================

_CDC_IMP_RX = re.compile(r"^\s*import\b")
_CDC_ACCESS = r"(?:(?:access\s*\([^)]*\)|pub(?:\s*\([^)]*\))?|priv|view|entitlement|mapping|attachment)\s+)*"
_CDC_CONT_RX = re.compile(
    r"^\s*" + _CDC_ACCESS + r"(contract(?:\s+interface)?|resource(?:\s+interface)?|struct(?:\s+interface)?|enum|attachment|transaction)\b\s*([A-Za-z_][A-Za-z0-9_]*)?"
)
_CDC_MEM_RX = re.compile(
    r"^\s*" + _CDC_ACCESS + r"(fun|init|destroy|event|prepare|execute|pre|post|let|var|resource(?:\s+interface)?|struct(?:\s+interface)?|enum)\b\s*([A-Za-z_][A-Za-z0-9_]*)?"
)


def _extract_cdc_members(
    lines: Sequence[str],
    masked: Sequence[str],
    path: str,
    b: str,
    unique,
    parent_name: str,
    open_l: int,
    close_l: int,
) -> list[SkeletonEvent]:
    out: list[SkeletonEvent] = []
    floor = open_l + 1
    i = open_l + 1
    while i < close_l:
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue
        mm = _CDC_MEM_RX.match(ms)
        if mm:
            kw = mm.group(1).split()[0]
            mname = mm.group(2) or f"{kw}_L{i+1}"
            start_i = _attach_c_doc_blank(lines, i, floor)
            if kw in ("let", "var", "event"):
                # Might be single-line or balanced ()/{}
                ol, cl, has_b = _find_open_brace_or_semi(masked, i, close_l)
                if has_b and ol == i:
                    end_i = cl
                else:
                    end_i = i
                    # Check unbalanced parens (multi-line event)
                    pd = ms.count("(") - ms.count(")")
                    while pd > 0 and end_i + 1 < close_l:
                        end_i += 1
                        pd += masked[end_i].count("(") - masked[end_i].count(")")
                mkind = "const" if kw in ("let", "var") else "type"
            else:
                ol, cl, has_b = _find_open_brace_or_semi(masked, i, close_l)
                end_i = cl if has_b and ol >= i else i
                mkind = "class" if kw in ("resource", "struct", "enum") else "func"
            out.append(
                _mk(
                    lines, path, start_i, end_i, mkind,
                    unique(f"{parent_name}.{mname}", start_i + 1), b,
                    _sig_from_line(lines[i]),
                )
            )
            floor = end_i + 1
            i = max(i + 1, floor)
            continue
        i += 1
    return out


def extract_cadence_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Cadence / Flow (`.cdc`): `import`, `contract`/`resource`/`struct`/`transaction` containers, `fun`/`init`/`prepare`/`execute`/`event`."""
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
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _CDC_IMP_RX.match(ms):
            start_i = _attach_c_doc_blank(lines, i, floor)
            j = i + 1
            while j < n and (not masked[j].strip() or _CDC_IMP_RX.match(masked[j].strip())):
                j += 1
            end_i = j - 1
            while end_i > i and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("imports", start_i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = floor
            continue

        mc = _CDC_CONT_RX.match(ms)
        if mc:
            kw = mc.group(1).split()[0]
            cname = mc.group(2) or f"{kw}_L{i+1}"
            open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, n)
            start_i = _attach_c_doc_blank(lines, i, floor)
            if has_b and open_l >= i and close_l > open_l:
                uid = unique(cname, start_i + 1)
                members = _extract_cdc_members(lines, masked, path, b, unique, uid, open_l, close_l)
                if members:
                    hdr_end = max(open_l, members[0].start_line - 2)
                    events.append(
                        _mk(
                            lines, path, start_i, hdr_end, "class", uid, b,
                            _sig_from_line(lines[i]), container_end_line=close_l + 1,
                        )
                    )
                    events.extend(members)
                else:
                    events.append(_mk(lines, path, start_i, close_l, "class", uid, b, _sig_from_line(lines[i])))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

        mm = _CDC_MEM_RX.match(ms)
        if mm:
            kw = mm.group(1).split()[0]
            name = mm.group(2) or f"{kw}_L{i+1}"
            start_i = _attach_c_doc_blank(lines, i, floor)
            open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, n)
            end_i = close_l if has_b and open_l >= i else i
            kind = "func" if kw in ("fun", "init", "destroy", "prepare", "execute") else "const"
            events.append(_mk(lines, path, start_i, end_i, kind, unique(name, start_i + 1), b, _sig_from_line(lines[i])))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 2. Ren'Py Visual Novel DSL (.rpy)
# =============================================================================

_RPY_TOP_RX = re.compile(
    r"^(label|screen|transform|style|image|define|default|layeredimage|translate)\s+([A-Za-z0-9_.\"-]+)"
)
_RPY_INIT_RX = re.compile(r"^(init(?:\s+-?\d+)?\s+python(?:\s+early)?(?:\s+in\s+[A-Za-z_][A-Za-z0-9_]*)?|init(?:\s+-?\d+)?|python(?:\s+early)?(?:\s+in\s+[A-Za-z_][A-Za-z0-9_]*)?)\s*:")
_RPY_PY_DEF_RX = re.compile(r"^([ \t]+)(?:async\s+)?(def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_renpy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ren'Py (`.rpy`): `label`, `screen`, `transform`, `style`, `image`, `define`/`default`, `init python` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    anchors: list[tuple[int, str, str, bool]] = []  # (idx, kind, name, is_python_blk)
    for i, ln in enumerate(lines):
        if not ln.strip() or ln[0] in (" ", "\t") or ln.startswith("#"):
            continue
        mi = _RPY_INIT_RX.match(ln)
        if mi:
            hdr = mi.group(1).strip()
            nm = re.sub(r"\s+", "_", hdr)
            anchors.append((i, "class" if "python" in hdr else "func", nm, "python" in hdr))
            continue
        mt = _RPY_TOP_RX.match(ln)
        if mt:
            kw, nm = mt.group(1), mt.group(2).strip('"')
            kind = "const" if kw in ("define", "default", "image", "style") else "func"
            anchors.append((i, kind, f"{kw}:{nm}", False))
            continue

    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    floor = 0
    for idx_a, (idx, kind, name, is_py) in enumerate(anchors):
        if idx < floor:
            continue
        start_i = _attach_hash_doc_blank(lines, idx, floor)
        next_idx = anchors[idx_a + 1][0] if idx_a + 1 < len(anchors) else n
        if next_idx < n:
            nxt_doc = _attach_hash_doc_blank(lines, next_idx, idx + 1)
            end_i = max(idx, nxt_doc - 1)
        else:
            end_i = n - 1
        while end_i > idx and not lines[end_i].strip():
            end_i -= 1

        if is_py and end_i > idx + 1:
            # Extract top-level def/class inside `init python:` block as disjoint members!
            py_mems: list[tuple[int, str, str]] = []
            min_ind: int | None = None
            for k in range(idx + 1, end_i + 1):
                mp = _RPY_PY_DEF_RX.match(lines[k])
                if mp:
                    ind = len(mp.group(1).expandtabs(4))
                    if min_ind is None or ind <= min_ind:
                        min_ind = ind
                        py_mems.append((k, "class" if mp.group(2) == "class" else "func", mp.group(3)))
            if py_mems:
                first_st = _attach_hash_doc_blank(lines, py_mems[0][0], idx + 1)
                hdr_end = max(idx, first_st - 1)
                cname = unique(name, start_i + 1)
                events.append(
                    _mk(
                        lines, path, start_i, hdr_end, "class", cname, b,
                        _sig_from_line(lines[idx]), container_end_line=end_i + 1,
                    )
                )
                m_floor = hdr_end + 1
                for mi_idx, (m_i, m_k, m_n) in enumerate(py_mems):
                    if m_i < m_floor:
                        continue
                    m_st = _attach_hash_doc_blank(lines, m_i, m_floor)
                    if mi_idx + 1 < len(py_mems):
                        nxt_m = _attach_hash_doc_blank(lines, py_mems[mi_idx + 1][0], m_i + 1)
                        m_en = max(m_i, nxt_m - 1)
                    else:
                        m_en = end_i
                    while m_en > m_i and not lines[m_en].strip():
                        m_en -= 1
                    events.append(
                        _mk(
                            lines, path, m_st, m_en, m_k,
                            unique(f"{cname}.{m_n}", m_st + 1), b,
                            _sig_from_line(lines[m_i]),
                        )
                    )
                    m_floor = m_en + 1
                floor = end_i + 1
                continue

        events.append(_mk(lines, path, start_i, end_i, kind, unique(name, start_i + 1), b, _sig_from_line(lines[idx])))
        floor = end_i + 1

    return tuple(events)


# =============================================================================
# 3. PDDL AI Planning (.pddl)
# =============================================================================

_PDDL_SEC_RX = re.compile(
    r"^\s*\(\s*(:action|:durative-action|:derived|:event|:process|:predicates|:functions|:types|:constants|:requirements|:objects|:init|:goal|:metric)\b\s*([A-Za-z_?][A-Za-z0-9_?-]*)?",
    re.I,
)
_PDDL_DEF_RX = re.compile(r"^\s*\(\s*define\s*\(\s*(domain|problem)\s+([A-Za-z0-9_-]+)", re.I)


def _pddl_strip_comment(ln: str) -> str:
    idx = ln.find(";")
    return ln[:idx] if idx >= 0 else ln


def _pddl_paren_end(lines: Sequence[str], start: int, n: int) -> int:
    depth = 0
    seen = False
    for k in range(start, n):
        code = _pddl_strip_comment(lines[k])
        for ch in code:
            if ch == "(":
                depth += 1
                seen = True
            elif ch == ")":
                depth -= 1
                if seen and depth <= 0:
                    return k
    return n - 1


def extract_pddl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """PDDL (`.pddl`): `(define (domain|problem ...))`, `(:requirements)`, `(:types)`, `(:predicates)`, `(:action ...)`, `(:init)`, `(:goal)`."""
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
        code = _pddl_strip_comment(lines[i]).strip()
        if not code:
            i += 1
            continue
        md = _PDDL_DEF_RX.match(code)
        if md:
            start_i = _attach_semi_doc_blank(lines, i, floor)
            dom_end = _pddl_paren_end(lines, i, n)
            cname = unique(f"{md.group(1).lower()}:{md.group(2)}", start_i + 1)
            # Find inner `(:...)` forms directly inside define
            inner: list[tuple[int, int, str, str]] = []
            k = i + 1
            in_floor = i + 1
            while k <= dom_end:
                kc = _pddl_strip_comment(lines[k]).strip()
                ms = _PDDL_SEC_RX.match(kc)
                if ms:
                    kw = ms.group(1).lower()
                    nm = ms.group(2) or kw.lstrip(":")
                    st_k = _attach_semi_doc_blank(lines, k, in_floor)
                    en_k = min(dom_end, _pddl_paren_end(lines, k, dom_end + 1))
                    kkind = "func" if kw in (":action", ":durative-action", ":derived", ":event", ":process") else "const"
                    inner.append((st_k, en_k, kkind, f"{kw.lstrip(':')}:{nm}" if ms.group(2) else nm))
                    in_floor = en_k + 1
                    k = max(k + 1, in_floor)
                    continue
                k += 1
            if inner:
                hdr_end = max(i, inner[0][0] - 1)
                events.append(
                    _mk(
                        lines, path, start_i, hdr_end, "class", cname, b,
                        _sig_from_line(lines[i]), container_end_line=dom_end + 1,
                    )
                )
                for st_k, en_k, kkind, nm in inner:
                    events.append(_mk(lines, path, st_k, en_k, kkind, unique(f"{cname}.{nm}", st_k + 1), b, _sig_from_line(lines[st_k])))
            else:
                events.append(_mk(lines, path, start_i, dom_end, "class", cname, b, _sig_from_line(lines[i])))
            floor = dom_end + 1
            i = max(i + 1, floor)
            continue
        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. bpftrace eBPF Tracing (.bt)
# =============================================================================

_BT_INC_RX = re.compile(r"^\s*#\s*(include|define)\b")
_BT_PROBE_RX = re.compile(
    r"^\s*(BEGIN|END|config|macro|kprobe|kretprobe|uprobe|uretprobe|tracepoint|rawtracepoint|usdt|profile|interval|software|hardware|watchpoint|fentry|fexit|kfunc|kretfunc|iter|t|k|kr|u|ur|i|p|s|h|f|fr)\b"
)


def extract_bpftrace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """bpftrace (`.bt`): `#include`/`#define`, `config { ... }`, `BEGIN`/`END`, and `kprobe`/`tracepoint`/`profile` probe blocks."""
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
        raw = lines[i]
        ms = masked[i].strip()
        if not ms or ms.startswith("#!"):
            i += 1
            continue

        if _BT_INC_RX.match(raw):
            start_i = _attach_c_doc_blank(lines, i, floor)
            j = i + 1
            while j < n and (not masked[j].strip() or _BT_INC_RX.match(lines[j])):
                j += 1
            end_i = j - 1
            while end_i > i and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("includes", start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        if _BT_PROBE_RX.match(ms) or (":" in ms and "{" in ms):
            open_l, close_l, has_b = _find_open_brace_or_semi(masked, i, n)
            if has_b and open_l >= i and close_l >= open_l:
                start_i = _attach_c_doc_blank(lines, i, floor)
                head = re.split(r"[\s/{]", raw.strip(), maxsplit=1)[0].strip(",")
                nm = re.sub(r"[^A-Za-z0-9_:.-]+", "_", head)[:48] or f"probe_L{i+1}"
                kind = "const" if head == "config" else "func"
                events.append(_mk(lines, path, start_i, close_l, kind, unique(nm, start_i + 1), b, _sig_from_line(raw)))
                floor = close_l + 1
                i = max(i + 1, floor)
                continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 5. Sail ISA Specification Language (.sail)
# =============================================================================

_SAIL_IMP_RX = re.compile(r"^\s*(\$include|\$define|\$ifdef|\$ifndef|\$else|\$endif|default\s+Order)\b")
_SAIL_DECL_RX = re.compile(
    r"^(?:(?:private|scattered)\s+)*(function|val|mapping|union|struct|enum|bitfield|type|newtype|register|let|overload|clause|end|outcome|instantiation)\s+(?:clause\s+)?([A-Za-z_][A-Za-z0-9_']*|\([^)]+\))"
)


def extract_sail_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Sail ISA Spec (`.sail`): `$include`/`default Order`, `type`/`enum`/`struct`/`union`/`bitfield`/`register`, `val`/`function`/`mapping`/`overload`."""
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
        raw = lines[i]
        ms = masked[i].strip()
        if not ms:
            i += 1
            continue

        if _SAIL_IMP_RX.match(raw):
            start_i = _attach_c_doc_blank(lines, i, floor)
            j = i + 1
            while j < n and (not masked[j].strip() or _SAIL_IMP_RX.match(lines[j])):
                j += 1
            end_i = j - 1
            while end_i > i and not lines[end_i].strip():
                end_i -= 1
            events.append(_mk(lines, path, start_i, end_i, "imports", unique("directives", start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = floor
            continue

        md = _SAIL_DECL_RX.match(masked[i]) if not raw[0].isspace() else None
        if md:
            kw, name = md.group(1), md.group(2).strip("()")
            start_i = _attach_c_doc_blank(lines, i, floor)
            # Determine end: brace-delimited block if `{` appears before next col-0 decl, else scan until next col-0 decl
            brace_open = -1
            for k in range(i, min(n, i + 8)):
                if k > i and not lines[k][:1].isspace() and (_SAIL_DECL_RX.match(masked[k]) or _SAIL_IMP_RX.match(lines[k])):
                    break
                if "{" in masked[k]:
                    brace_open = k
                    break
            if brace_open >= 0:
                _, close_l, _ = _find_open_brace_or_semi(masked, brace_open, n)
                end_i = max(i, close_l)
            else:
                j = i + 1
                while j < n:
                    mj = masked[j].strip()
                    if mj and not lines[j][0].isspace() and (_SAIL_DECL_RX.match(masked[j]) or _SAIL_IMP_RX.match(lines[j])):
                        break
                    j += 1
                end_i = j - 1
                while end_i > i and not lines[end_i].strip():
                    end_i -= 1
                # Don't swallow doc comment belonging to next decl
                if j < n:
                    nxt_st = _attach_c_doc_blank(lines, j, i + 1)
                    end_i = max(i, min(end_i, nxt_st - 1))
                    while end_i > i and not lines[end_i].strip():
                        end_i -= 1

            kind = (
                "type" if kw in ("type", "newtype", "enum", "struct", "union", "bitfield")
                else "func" if kw in ("function", "val", "mapping", "clause", "overload")
                else "const"
            )
            events.append(_mk(lines, path, start_i, end_i, kind, unique(name, start_i + 1), b, _sig_from_line(raw)))
            floor = end_i + 1
            i = max(i + 1, floor)
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
