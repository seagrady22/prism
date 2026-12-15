"""Skeleton extractors for Tier-64 universal OSS languages (stdlib only):
Apache Velocity Templates (`.vm`, `.vtl`),
Synopsys Liberty Timing Library (`.lib`),
IEEE 1801 UPF Low-Power Intent (`.upf`),
TeX DocStrip Literary Packages (`.dtx`, `.ins`),
and Java Server Pages (`.jsp`).

Expands Prism v11.1 to 306 universal languages (100% Python stdlib, zero external deps).

Every extractor enforces the strict Prism `SkeletonEvent` contract:
  - 1-based inclusive `(start_line, end_line)`, strictly ordered & disjoint (`next.start_line > prev.end_line`)
  - Leading comments / docstrings attached to their declaration
  - Non-empty clipped `signature`
  - Chunked spans (`<= 140L`) for large data/markup blocks to prevent GIANT_CONST anomalies.
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_velocity_skeleton",
    "extract_liberty_skeleton",
    "extract_upf_skeleton",
    "extract_docstrip_skeleton",
    "extract_jsp_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n <= 180:
        for ln in lines:
            s = ln.strip()
            if s:
                return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
        return ()
    events: list[SkeletonEvent] = []
    cur, part = 0, 1
    while cur < n:
        ce = min(n - 1, cur + 139)
        sig = next((lines[k].strip() for k in range(cur, ce + 1) if lines[k].strip()), f"chunk_{part}")
        events.append(_mk(lines, path, cur, ce, kind, unique(f"file_doc_p{part}", cur + 1), band, _sig_from_line(sig)))
        cur = ce + 1
        part += 1
    return tuple(events)


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
    st = idx
    k = idx - 1
    while k >= floor:
        s = lines[k].strip()
        if not s:
            break
        if any(s.startswith(p) for p in prefixes):
            st = k
            k -= 1
            continue
        break
    return st


def _emit_chunked(
    events: list[SkeletonEvent],
    lines: Sequence[str],
    path: str,
    st: int,
    en: int,
    kind: str,
    base_lbl: str,
    band: str,
    sig: str,
    unique,
) -> None:
    if en - st + 1 <= 180:
        events.append(_mk(lines, path, st, en, kind, unique(base_lbl, st + 1), band, sig))
        return
    cur, part = st, 1
    while cur <= en:
        ce = min(en, cur + 139)
        csig = sig if part == 1 else _sig_from_line(lines[cur].strip() or base_lbl)
        events.append(_mk(lines, path, cur, ce, kind, unique(f"{base_lbl}_p{part}", cur + 1), band, csig))
        cur = ce + 1
        part += 1


# =============================================================================
# 1. Apache Velocity Templates (.vm, .vtl)
# =============================================================================

_VTL_IMP_RX = re.compile(r"^\s*#(?:\{)?(?:parse|include)(?:\})?\s*\(")
_VTL_MACRO_RX = re.compile(r"^\s*#(?:\{)?macro(?:\})?\s*\(\s*([A-Za-z_][A-Za-z0-9_-]*)")
_VTL_OPEN_RX = re.compile(r"#(?:\{)?(?:if|foreach|macro|define)(?:\})?\b")
_VTL_END_RX = re.compile(r"#(?:\{)?end(?:\})?\b")
_VTL_SET_RX = re.compile(r"^\s*#(?:\{)?set(?:\})?\s*\(\s*\$([A-Za-z_][A-Za-z0-9_]*)")


def extract_velocity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Apache Velocity (`.vm`, `.vtl`): `#parse`/`#include`, `#macro` blocks, `#set` groups, and chunked body."""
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
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("##"):
            i += 1
            continue
        if _VTL_IMP_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("##", "#*"))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _VTL_IMP_RX.match(lines[j])):
                if _VTL_IMP_RX.match(lines[j]):
                    en = j
                j += 1
            _emit_chunked(events, lines, path, st, en, "imports", "vtl_includes", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        m_mac = _VTL_MACRO_RX.match(ln)
        if m_mac:
            st = _attach_prefix_doc(lines, i, floor, ("##", "#*"))
            depth = 0
            en = i
            for k in range(i, n):
                depth += len(_VTL_OPEN_RX.findall(lines[k]))
                depth -= len(_VTL_END_RX.findall(lines[k]))
                en = k
                if depth <= 0 and k >= i:
                    break
            _emit_chunked(events, lines, path, st, en, "func", f"macro:{m_mac.group(1)}", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        m_set = _VTL_SET_RX.match(ln)
        if m_set:
            st = _attach_prefix_doc(lines, i, floor, ("##", "#*"))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _VTL_SET_RX.match(lines[j])):
                if _VTL_SET_RX.match(lines[j]):
                    en = j
                j += 1
            _emit_chunked(events, lines, path, st, en, "const", f"set:{m_set.group(1)}", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        st = _attach_prefix_doc(lines, i, floor, ("##", "#*"))
        j = i + 1
        while j < n and not (_VTL_IMP_RX.match(lines[j]) or _VTL_MACRO_RX.match(lines[j])):
            j += 1
        en = j - 1
        while en > i and not lines[en].strip():
            en -= 1
        _emit_chunked(events, lines, path, st, en, "const", "template", b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Synopsys Liberty Timing Library (.lib)
# =============================================================================

_LIB_GRP_RX = re.compile(
    r"^\s*(library|cell|pin|bus|bundle|pg_pin|lu_table_template|power_lut_template|wire_load|operating_conditions|type|define|define_group)\s*\(([^)]*)\)\s*\{"
)


def _lib_brace_end(lines: Sequence[str], start: int) -> int:
    depth = 0
    seen = False
    n = len(lines)
    for k in range(start, n):
        code = lines[k].split("//", 1)[0]
        for ch in code:
            if ch == "{":
                depth += 1
                seen = True
            elif ch == "}" and seen:
                depth -= 1
                if depth == 0:
                    return k
    return n - 1


def extract_liberty_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Synopsys Liberty Timing (`.lib`): `library`, `cell`, `lu_table_template`, `operating_conditions`, chunked."""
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
        ln = lines[i]
        m = _LIB_GRP_RX.match(ln)
        if not m:
            i += 1
            continue
        kw, arg = m.group(1), m.group(2).strip().strip('"').strip("'")
        lbl = f"{kw}:{arg[:32]}" if arg else kw
        st = _attach_prefix_doc(lines, i, floor, ("/*", "*", "//"))
        if kw == "library":
            # Container header: emit header up to first nested group
            j = i + 1
            while j < n and not _LIB_GRP_RX.match(lines[j]):
                j += 1
            en = j - 1
            while en > i and not lines[en].strip():
                en -= 1
            _emit_chunked(events, lines, path, st, en, "class", lbl, b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        en = _lib_brace_end(lines, i)
        kind = "class" if kw == "cell" else "const"
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 3. IEEE 1801 UPF Low-Power Intent (.upf)
# =============================================================================

_UPF_CMD_RX = re.compile(
    r"^\s*(create_power_domain|create_supply_net|create_supply_port|create_supply_set|connect_supply_net|set_domain_supply_net|set_isolation|set_isolation_control|map_isolation_cell|set_level_shifter|map_level_shifter_cell|set_retention|set_retention_control|map_retention_cell|add_power_state|add_port_state|create_pst|add_pst_state|create_power_switch|map_power_switch|set_related_supply_net|associate_supply_set|add_domain_elements|set_equivalent|load_upf|source|set_design_top|set_scope|upf_version|proc|set|foreach|if)\b(?:\s+([A-Za-z0-9_./:-]+))?"
)


def extract_upf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """IEEE 1801 UPF (`.upf`): power domains, supply nets/sets, PST, isolation/retention rules, multiline `{...}`, `proc`."""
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
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        m = _UPF_CMD_RX.match(ln)
        if not m:
            i += 1
            continue
        cmd, arg = m.group(1), m.group(2) or ""
        st = _attach_prefix_doc(lines, i, floor, ("#",))
        base_indent = len(ln) - len(ln.lstrip())
        if cmd in ("proc", "foreach", "if"):
            en = _lib_brace_end(lines, i)
            kind = "func"
        else:
            en = i
            depth = 0
            while True:
                code = lines[en].split("#", 1)[0]
                depth += code.count("{") - code.count("}")
                if depth > 0 and en + 1 < n:
                    en += 1
                    continue
                if lines[en].rstrip().endswith("\\") and en + 1 < n:
                    en += 1
                    continue
                if (
                    en + 1 < n
                    and lines[en + 1].strip()
                    and not lines[en + 1].lstrip().startswith("#")
                    and (len(lines[en + 1]) - len(lines[en + 1].lstrip())) > base_indent
                    and not _UPF_CMD_RX.match(lines[en + 1])
                ):
                    en += 1
                    continue
                break
            if cmd in ("load_upf", "source", "upf_version", "set_design_top", "set_scope"):
                kind = "imports"
            elif cmd in ("create_power_domain", "create_supply_set", "create_power_switch", "create_pst"):
                kind = "class"
            else:
                kind = "const"
        lbl = f"{cmd}:{arg[:28]}" if arg and not arg.startswith("-") else cmd
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 4. TeX DocStrip Literary Packages (.dtx, .ins)
# =============================================================================

_DTX_MACRO_RX = re.compile(r"^%+\s*\\begin\{(macro|environment)\}\{([^}]+)\}")
_DTX_SEC_RX = re.compile(r"^%+\s*\\(?:part|chapter|section|subsection|subsubsection)\*?\{([^}]+)\}")
_DTX_GEN_RX = re.compile(r"^\s*\\(generate|file|ProvidesFile|NeedsTeXFormat|input)\b")
_DTX_DEF_RX = re.compile(r"^\s*\\(?:(?:re)?newcommand|DeclareRobustCommand|NewDocumentCommand|def|edef|gdef|xdef|cs_new[a-z_]*)\*?\s*\{?(\\[A-Za-z@_:]+)")


def extract_docstrip_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """TeX DocStrip (`.dtx`, `.ins`): `\\begin{macro}`, `\\section`, `\\generate`, and macro definitions."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        m = _DTX_MACRO_RX.match(ln)
        if m:
            anchors.append((i, "func", f"{m.group(1)}:{m.group(2)[:36]}", _sig_from_line(ln)))
            continue
        m = _DTX_SEC_RX.match(ln)
        if m:
            anchors.append((i, "doc", f"sec:{m.group(1)[:36]}", _sig_from_line(ln)))
            continue
        m = _DTX_GEN_RX.match(ln)
        if m:
            anchors.append((i, "imports" if m.group(1) in ("input", "NeedsTeXFormat", "ProvidesFile") else "class", m.group(1), _sig_from_line(ln)))
            continue
        m = _DTX_DEF_RX.match(ln)
        if m:
            anchors.append((i, "func", m.group(1)[:40], _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        pre_en = anchors[0][0] - 1
        while pre_en >= 0 and not lines[pre_en].strip():
            pre_en -= 1
        if pre_en >= 0:
            _emit_chunked(events, lines, path, 0, pre_en, "doc", "dtx_header", b, _sig_from_line(lines[0]), unique)
            floor = pre_en + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Java Server Pages (.jsp)
# =============================================================================

_JSP_DIR_RX = re.compile(r"^\s*<%@\s*(page|taglib|include)\b")
_JSP_DECL_RX = re.compile(r"^\s*<%!")
_JSP_SCRIPT_RX = re.compile(r"^\s*<%(?![@!-=])")


def _jsp_close_end(lines: Sequence[str], start: int) -> int:
    n = len(lines)
    for k in range(start, n):
        if "%>" in lines[k]:
            return k
    return n - 1


def extract_jsp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Java Server Pages (`.jsp`): `<%@ ... %>` directives, `<%! ... %>` declarations, `<% ... %>` scriptlets, and markup."""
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
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("<%--") or s.startswith("<!--"):
            i += 1
            continue
        if _JSP_DIR_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
            en = _jsp_close_end(lines, i)
            j = en + 1
            while j < n and (not lines[j].strip() or _JSP_DIR_RX.match(lines[j])):
                if _JSP_DIR_RX.match(lines[j]):
                    en = _jsp_close_end(lines, j)
                    j = en + 1
                else:
                    j += 1
            _emit_chunked(events, lines, path, st, en, "imports", "jsp_directives", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        if _JSP_DECL_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
            en = _jsp_close_end(lines, i)
            _emit_chunked(events, lines, path, st, en, "class", "jsp_decl", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        if _JSP_SCRIPT_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
            en = _jsp_close_end(lines, i)
            _emit_chunked(events, lines, path, st, en, "func", "jsp_scriptlet", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
        j = i + 1
        while j < n and not (_JSP_DIR_RX.match(lines[j]) or _JSP_DECL_RX.match(lines[j]) or _JSP_SCRIPT_RX.match(lines[j])):
            j += 1
        en = j - 1
        while en > i and not lines[en].strip():
            en -= 1
        tag_m = re.match(r"^\s*<([A-Za-z][A-Za-z0-9_.:-]*)", ln)
        lbl = f"jsp:{tag_m.group(1)}" if tag_m else "jsp_markup"
        _emit_chunked(events, lines, path, st, en, "const", lbl, b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
