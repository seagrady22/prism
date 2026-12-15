"""Skeleton extractors for Tier-54 universal OSS languages (stdlib only):
SaltStack SLS (`.sls`), KiCad Schematic/PCB EDA (`.kicad_sch`, `.kicad_pcb`),
Xcode Build Config (`.xcconfig`), Zig Object Notation (`.zon`),
and B-Method Formal Specification (`.mch`, `.ref`, `.imp`).

Expands Prism v10.1 to 256 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_salt_sls_skeleton",
    "extract_kicad_skeleton",
    "extract_xcconfig_skeleton",
    "extract_zon_skeleton",
    "extract_bmethod_skeleton",
]


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    for ln in lines:
        s = ln.strip()
        if s:
            return (_mk(lines, path, 0, n - 1, kind, unique("file_doc", 1), band, _sig_from_line(s)),)
    return ()


def _attach_prefix_doc(lines: Sequence[str], idx: int, floor: int, prefixes: tuple[str, ...]) -> int:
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
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        if "/*" in prefixes and s.endswith("*/"):
            cur = k
            if "/*" not in s:
                in_blk = True
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. SaltStack SLS (.sls)
# =============================================================================

_SLS_JINJA_RX = re.compile(r"^\s*\{%-?\s*(import|from|macro|set|if)\b\s*([^\s%]+)?")
_SLS_KEY_RX = re.compile(r"^([A-Za-z0-9_./:@${}-][^\n:]{0,64}):(?:\s|$)")


def extract_salt_sls_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SaltStack SLS (`.sls`): Jinja `{% import/from/macro %}` headers, `include:` lists, and col-0 state ID blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    anchors: list[tuple[int, str, str]] = []
    i = 0
    while i < n:
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("{#"):
            i += 1
            continue
        if not raw[0].isspace():
            mj = _SLS_JINJA_RX.match(raw)
            if mj:
                kw = mj.group(1)
                arg = (mj.group(2) or "").strip('"\'()')
                if kw in ("import", "from"):
                    anchors.append((i, "imports", "jinja_imports"))
                elif kw == "macro":
                    anchors.append((i, "func", f"macro:{arg or f'L{i+1}'}"))
                elif kw == "set":
                    anchors.append((i, "const", f"set:{arg or f'L{i+1}'}"))
                i += 1
                continue
            mk = _SLS_KEY_RX.match(raw)
            if mk:
                key = mk.group(1).strip()
                kind = "imports" if key in ("include", "extend") else "func"
                anchors.append((i, kind, key[:48]))
        i += 1

    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    floor = 0
    ai = 0
    while ai < len(anchors):
        idx, kind, name = anchors[ai]
        if idx < floor:
            ai += 1
            continue
        st = _attach_prefix_doc(lines, idx, floor, ("#", "{#"))
        if kind == "imports" and name == "jinja_imports":
            end_a = ai
            while end_a + 1 < len(anchors) and anchors[end_a + 1][2] == "jinja_imports":
                end_a += 1
            nxt = anchors[end_a + 1][0] if end_a + 1 < len(anchors) else n
            en = max(anchors[end_a][0], _attach_prefix_doc(lines, nxt, anchors[end_a][0] + 1, ("#", "{#")) - 1) if nxt < n else n - 1
            while en > idx and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("jinja_imports", st + 1), b, _sig_from_line(lines[idx])))
            floor = en + 1
            ai = end_a + 1
            continue
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = max(idx, _attach_prefix_doc(lines, nxt, idx + 1, ("#", "{#")) - 1) if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        events.append(_mk(lines, path, st, en, kind, unique(name, st + 1), b, _sig_from_line(lines[idx])))
        floor = en + 1
        ai += 1

    return tuple(events)


# =============================================================================
# 2. KiCad Schematic & PCB S-Expressions (.kicad_sch, .kicad_pcb)
# =============================================================================

_KICAD_ROOT_RX = re.compile(r"^\s*\(\s*(kicad_sch|kicad_pcb)\b")
_KICAD_ANY_FORM_RX = re.compile(
    r"^\s*\(\s*([A-Za-z_][A-Za-z0-9_-]*)\b(?:\s+\"([^\"]+)\"|\s+([A-Za-z0-9_.:/-]+))?"
)
_KICAD_COALESCE_KW = frozenset({
    "net", "segment", "via", "wire", "bus", "bus_entry", "junction", "no_connect",
    "gr_line", "gr_arc", "gr_curve", "gr_circle", "gr_poly", "gr_rect", "gr_text", "gr_bbox",
    "text", "polyline", "rectangle", "arc", "circle", "bezier", "label", "global_label",
    "hierarchical_label", "version", "generator", "generator_version", "uuid", "paper",
})
_KICAD_CLASS_KW = frozenset({
    "lib_symbols", "symbol", "footprint", "module", "sheet", "zone", "layers", "setup", "title_block", "group",
})


def extract_kicad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """KiCad EDA (`.kicad_sch`, `.kicad_pcb`): top-level `kicad_sch`/`kicad_pcb` container with all depth-1 S-expr children."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)

    def _paren_end(start: int, lim: int) -> int:
        depth = 0
        seen = False
        in_s = False
        for k in range(start, lim):
            ln = lines[k]
            j = 0
            while j < len(ln):
                ch = ln[j]
                if in_s:
                    if ch == "\\" and j + 1 < len(ln):
                        j += 2
                        continue
                    if ch == '"':
                        in_s = False
                    j += 1
                    continue
                if ch == '"':
                    in_s = True
                elif ch == "(":
                    depth += 1
                    seen = True
                elif ch == ")":
                    depth -= 1
                    if seen and depth <= 0:
                        return k
                j += 1
        return lim - 1

    # Find root `(kicad_sch ...` or `(kicad_pcb ...`
    root_i = -1
    root_kw = ""
    for i, ln in enumerate(lines):
        m = _KICAD_ROOT_RX.match(ln)
        if m:
            root_i = i
            root_kw = m.group(1)
            break
    if root_i < 0:
        return _fallback_doc_event(lines, path, b, unique)

    root_end = _paren_end(root_i, n)
    # Scan direct children at depth 1 inside root
    children: list[tuple[int, int, str, str]] = []
    k = root_i + 1
    while k <= root_end:
        s = lines[k].strip()
        if not s or s == ")":
            k += 1
            continue
        m = _KICAD_ANY_FORM_RX.match(lines[k])
        if m:
            kw = m.group(1)
            arg = (m.group(2) or m.group(3) or "").strip()
            en = min(root_end, _paren_end(k, root_end + 1))
            # Coalesce consecutive short routing / graphics / text / metadata forms (capped <= 140L to avoid GIANT_CONST)
            if kw in _KICAD_COALESCE_KW and en - k <= 24:
                j = en + 1
                while j <= root_end and (en - k) < 120:
                    js = lines[j].strip()
                    if not js:
                        j += 1
                        continue
                    jm = _KICAD_ANY_FORM_RX.match(lines[j])
                    if jm and jm.group(1) in _KICAD_COALESCE_KW:
                        j_en = min(root_end, _paren_end(j, root_end + 1))
                        if j_en - j <= 24 and (j_en - k) <= 140:
                            en = j_en
                            j = en + 1
                            continue
                    break
                children.append((k, en, "const", f"{kw}_group"))
            else:
                lbl = f"{kw}:{arg[:32]}" if arg else kw
                ckind = "class" if kw in _KICAD_CLASS_KW else "const"
                children.append((k, en, ckind, lbl))
            k = max(k + 1, en + 1)
            continue
        k += 1

    events: list[SkeletonEvent] = []
    if children:
        hdr_end = max(root_i, children[0][0] - 1)
        events.append(_mk(lines, path, root_i, hdr_end, "class", unique(root_kw, root_i + 1), b, _sig_from_line(lines[root_i]), container_end_line=root_end + 1))
        for st, en, ckind, lbl in children:
            events.append(_mk(lines, path, st, en, ckind, unique(f"{root_kw}.{lbl}", st + 1), b, _sig_from_line(lines[st])))
    else:
        events.append(_mk(lines, path, root_i, root_end, "class", unique(root_kw, root_i + 1), b, _sig_from_line(lines[root_i])))
    return tuple(events)


# =============================================================================
# 3. Xcode Build Settings (.xcconfig)
# =============================================================================

_XC_INC_RX = re.compile(r"^\s*#\s*include\??\b")
_XC_VAR_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)(?:\[[^\]]*\])*\s*=")


def extract_xcconfig_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Xcode `.xcconfig`: `#include` directives and grouped build setting key sections."""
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
        raw = lines[i]
        s = raw.strip()
        if not s or s.startswith("//"):
            i += 1
            continue

        if _XC_INC_RX.match(s):
            st = _attach_prefix_doc(lines, i, floor, ("//",))
            j = i + 1
            while j < n and (not lines[j].strip() or _XC_INC_RX.match(lines[j].strip())):
                j += 1
            en = j - 1
            while en > i and not lines[en].strip():
                en -= 1
            events.append(_mk(lines, path, st, en, "imports", unique("includes", st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        mv = _XC_VAR_RX.match(s)
        if mv:
            st = _attach_prefix_doc(lines, i, floor, ("//",))
            en = i
            # Group contiguous assignments (stopping at blank line + comment banner or #include)
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js:
                    break
                if _XC_VAR_RX.match(js):
                    en = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "const", unique(mv.group(1), st + 1), b, _sig_from_line(raw)))
            floor = en + 1
            i = floor
            continue

        i += 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. Zig Object Notation (.zon)
# =============================================================================

_ZON_FIELD_RX = re.compile(r"^([ \t]+)\.([A-Za-z_@\"][A-Za-z0-9_.\"@-]*)\s*=")


def extract_zon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Zig `.zon`: root `.{ ... }` container with top-level `.field = ...` entries (`.name`, `.dependencies`, `.paths`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)

    root_i = -1
    for i in range(n):
        if "{" in masked[i]:
            root_i = i
            break
    if root_i < 0:
        return _fallback_doc_event(lines, path, b, unique)

    # Find root closing brace and top-level `.field` entries at brace depth == 1
    depth = 0
    fields: list[tuple[int, int, str]] = []
    root_end = n - 1
    k = root_i
    while k < n:
        m = _ZON_FIELD_RX.match(lines[k]) if depth == 1 else None
        if m:
            fname = m.group(2).strip('"')
            # Track depth from this line until returning to depth 1 and ending with `,` or closing `}`
            st_k = _attach_prefix_doc(lines, k, root_i + 1 if not fields else fields[-1][1] + 1, ("//",))
            sub_d = depth
            en_k = k
            for j in range(k, n):
                for ch in masked[j]:
                    if ch == "{":
                        sub_d += 1
                    elif ch == "}":
                        sub_d -= 1
                if sub_d <= 1:
                    en_k = j
                    break
            fields.append((st_k, en_k, fname))
            # If sub_d dropped to 0 on en_k, root closed on en_k!
            if sub_d <= 0:
                root_end = en_k
                break
            k = en_k + 1
            continue
        for ch in masked[k]:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth <= 0:
                    root_end = k
                    break
        if depth <= 0:
            break
        k += 1

    events: list[SkeletonEvent] = []
    st0 = _attach_prefix_doc(lines, root_i, 0, ("//",))
    if fields:
        hdr_end = max(root_i, fields[0][0] - 1)
        events.append(_mk(lines, path, st0, hdr_end, "class", unique("zon_root", st0 + 1), b, _sig_from_line(lines[root_i]), container_end_line=root_end + 1))
        for st_f, en_f, fname in fields:
            events.append(_mk(lines, path, st_f, en_f, "const", unique(f"zon_root.{fname}", st_f + 1), b, _sig_from_line(lines[st_f])))
    else:
        events.append(_mk(lines, path, st0, root_end, "class", unique("zon_root", st0 + 1), b, _sig_from_line(lines[root_i])))
    return tuple(events)


# =============================================================================
# 5. B-Method Formal Specification (.mch, .ref, .imp)
# =============================================================================

_BM_HDR_RX = re.compile(r"^\s*(MACHINE|REFINEMENT|IMPLEMENTATION)\s+([A-Za-z_][A-Za-z0-9_]*)")
_BM_SEC_RX = re.compile(
    r"^\s*(REFINES|SEES|INCLUDES|IMPORTS|USES|EXTENDS|PROMOTES|SETS|CONCRETE_CONSTANTS|ABSTRACT_CONSTANTS|CONSTANTS|PROPERTIES|CONCRETE_VARIABLES|ABSTRACT_VARIABLES|VARIABLES|INVARIANT|ASSERTIONS|DEFINITIONS|VALUES|INITIALISATION|OPERATIONS|LOCAL_OPERATIONS)\b"
)


def extract_bmethod_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """B-Method (`.mch`, `.ref`, `.imp`): `MACHINE`/`REFINEMENT`/`IMPLEMENTATION` container with clause sections (`SETS`, `VARIABLES`, `INVARIANT`, `OPERATIONS`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    masked = _mask_c_like_lines(lines)
    n = len(lines)

    hdr_i = -1
    mname = "machine"
    for i in range(n):
        m = _BM_HDR_RX.match(masked[i])
        if m:
            hdr_i = i
            mname = m.group(2)
            break
    if hdr_i < 0:
        return _fallback_doc_event(lines, path, b, unique)

    secs: list[tuple[int, str]] = []
    for k in range(hdr_i + 1, n):
        ms = _BM_SEC_RX.match(masked[k])
        if ms:
            secs.append((k, ms.group(1)))

    st0 = _attach_prefix_doc(lines, hdr_i, 0, ("//", "/*"))
    events: list[SkeletonEvent] = []
    if secs:
        first_st = _attach_prefix_doc(lines, secs[0][0], hdr_i + 1, ("//", "/*"))
        hdr_end = max(hdr_i, first_st - 1)
        cname = unique(mname, st0 + 1)
        events.append(_mk(lines, path, st0, hdr_end, "class", cname, b, _sig_from_line(lines[hdr_i]), container_end_line=n))
        floor = hdr_end + 1
        for si, (s_idx, skw) in enumerate(secs):
            if s_idx < floor:
                continue
            s_st = _attach_prefix_doc(lines, s_idx, floor, ("//", "/*"))
            if si + 1 < len(secs):
                nxt_st = _attach_prefix_doc(lines, secs[si + 1][0], s_idx + 1, ("//", "/*"))
                s_en = max(s_idx, nxt_st - 1)
            else:
                s_en = n - 1
            while s_en > s_idx and not lines[s_en].strip():
                s_en -= 1
            skind = (
                "imports" if skw in ("REFINES", "SEES", "INCLUDES", "IMPORTS", "USES", "EXTENDS", "PROMOTES")
                else "func" if skw in ("INITIALISATION", "OPERATIONS", "LOCAL_OPERATIONS", "DEFINITIONS")
                else "const"
            )
            events.append(_mk(lines, path, s_st, s_en, skind, unique(f"{cname}.{skw}", s_st + 1), b, _sig_from_line(lines[s_idx])))
            floor = s_en + 1
    else:
        events.append(_mk(lines, path, st0, n - 1, "class", unique(mname, st0 + 1), b, _sig_from_line(lines[hdr_i])))
    return tuple(events)
