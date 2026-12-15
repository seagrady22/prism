"""Skeleton extractors for Tier-59 universal OSS languages (stdlib only):
SVG Vector Graphics (`.svg`), Unified Diff / Patch (`.patch`, `.diff`),
Visual Studio Solution (`.sln`), C-Shell / KornShell (`.csh`, `.tcsh`, `.ksh`),
and Qt QMake Project Include (`.pri`, `.qmake`).

Expands Prism v10.6 to 281 universal languages (100% Python stdlib, zero external deps).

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
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_svg_skeleton",
    "extract_diff_patch_skeleton",
    "extract_vs_sln_skeleton",
    "extract_csh_ksh_skeleton",
    "extract_qmake_skeleton",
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
    while k >= floor:
        s = lines[k].strip()
        if not s:
            k -= 1
            continue
        if any(s.startswith(p) for p in prefixes):
            cur = k
            k -= 1
            continue
        break
    return cur


# =============================================================================
# 1. SVG Vector Graphics (.svg)
# =============================================================================

_SVG_BLK_RX = re.compile(r"^\s*<(defs|style|script|symbol|g|clipPath|mask|filter|linearGradient|radialGradient|pattern)\b([^>]*)")
_SVG_ID_RX = re.compile(r'\bid\s*=\s*["\']([^"\']+)["\']')


def extract_svg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """SVG Vector Graphics (`.svg`): `<defs>`, `<style>`, `<script>`, `<symbol>`, `<g id=...>` blocks or chunked paths."""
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
        m = _SVG_BLK_RX.match(ln)
        if not m:
            i += 1
            continue
        tag, attrs = m.group(1), m.group(2)
        st = _attach_prefix_doc(lines, i, floor, ("<!--",))
        if m.group(0).rstrip().endswith("/>") or f"</{tag}>" in ln:
            en = i
        else:
            depth = 1
            en = i
            j = i + 1
            open_pat = f"<{tag}"
            close_pat = f"</{tag}>"
            while j < n:
                # Count same-tag nesting
                lj = lines[j]
                if open_pat in lj and "/>" not in lj and close_pat not in lj:
                    depth += lj.count(open_pat)
                if close_pat in lj:
                    depth -= lj.count(close_pat)
                    if depth <= 0:
                        en = j
                        break
                j += 1
            else:
                en = n - 1
        mid = _SVG_ID_RX.search(attrs)
        nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mid.group(1)).strip("_")[:32] if mid else ""
        sym = f"{tag}:{nm}" if nm else tag
        kind = "func" if tag == "script" else ("class" if tag in ("defs", "symbol", "g") else "const")
        if (en - st) > 200:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[i] if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[i]))
                events.append(_mk(lines, path, cur, cen, kind, unique(f"{sym}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, kind, unique(sym, st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    if not events:
        # Flat `<svg><path .../></svg>` files: chunk cleanly
        cur = 0
        while cur < n:
            cen = min(n - 1, cur + 119)
            sig_k = next((k for k in range(cur, cen + 1) if lines[k].strip()), -1)
            if sig_k != -1:
                events.append(_mk(lines, path, cur, cen, "const", unique(f"svg_body_{cur+1}", cur + 1), b, _sig_from_line(lines[sig_k])))
            cur = cen + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Unified Diff / Patch (.patch, .diff)
# =============================================================================

_DIFF_HDR_RX = re.compile(r"^(?:diff\s+--git\s+a/(\S+)\s+b/(\S+)|Index:\s+(\S+)|---\s+(\S+))")


def extract_diff_patch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Unified Diff / Patch (`.patch`, `.diff`): commit header plus per-file diff sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str]] = []
    i = 0
    while i < n:
        ln = lines[i]
        m = _DIFF_HDR_RX.match(ln)
        if m:
            if ln.startswith("--- ") and anchors and (i - anchors[-1][0]) <= 4:
                i += 1
                continue
            fname = m.group(2) or m.group(1) or m.group(3) or m.group(4) or f"file_{i+1}"
            for pfx in ("a/", "b/"):
                if fname.startswith(pfx):
                    fname = fname[len(pfx):]
            fname = re.sub(r"[^A-Za-z0-9_./-]+", "_", fname).strip("_")[-40:] or "patch"
            anchors.append((i, fname, _sig_from_line(ln)))
        i += 1

    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)

    events: list[SkeletonEvent] = []
    if anchors[0][0] > 0:
        sig_k = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if sig_k != -1:
            events.append(_mk(lines, path, 0, anchors[0][0] - 1, "doc", unique("patch_header", 1), b, _sig_from_line(lines[sig_k])))

    for ai, (st, fname, sig) in enumerate(anchors):
        en = (anchors[ai + 1][0] - 1) if ai + 1 < len(anchors) else (n - 1)
        while en > st and not lines[en].strip():
            en -= 1
        if (en - st) > 220:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = sig if cur == st else _sig_from_line(next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), sig))
                events.append(_mk(lines, path, cur, cen, "func", unique(f"diff:{fname}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, "func", unique(f"diff:{fname}", st + 1), b, sig))

    return tuple(events)


# =============================================================================
# 3. Visual Studio Solution (.sln)
# =============================================================================

_SLN_PROJ_RX = re.compile(r'^\s*Project\("[^"]+"\)\s*=\s*"([^"]+)"')
_SLN_ENDPROJ_RX = re.compile(r"^\s*EndProject\b")
_SLN_GSEC_RX = re.compile(r"^\s*GlobalSection\(([^)]+)\)")
_SLN_ENDGSEC_RX = re.compile(r"^\s*EndGlobalSection\b")


def extract_vs_sln_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Visual Studio Solution (`.sln`): header, `Project(...) ... EndProject`, and `GlobalSection(...) ... EndGlobalSection`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    i = 0

    first_blk = next((k for k, ln in enumerate(lines) if _SLN_PROJ_RX.match(ln) or _SLN_GSEC_RX.match(ln)), -1)
    if first_blk > 0:
        sig_k = next((k for k in range(first_blk) if lines[k].strip()), -1)
        if sig_k != -1:
            events.append(_mk(lines, path, 0, first_blk - 1, "imports", unique("sln_header", 1), b, _sig_from_line(lines[sig_k])))
        i = first_blk

    while i < n:
        mp = _SLN_PROJ_RX.match(lines[i])
        if mp:
            en = i
            j = i + 1
            while j < n:
                if _SLN_ENDPROJ_RX.match(lines[j]):
                    en = j
                    break
                j += 1
            else:
                en = n - 1
            pname = re.sub(r"[^A-Za-z0-9_.-]+", "_", mp.group(1)).strip("_")[:40] or "Project"
            events.append(_mk(lines, path, i, en, "class", unique(f"Project:{pname}", i + 1), b, _sig_from_line(lines[i])))
            i = en + 1
            continue

        mg = _SLN_GSEC_RX.match(lines[i])
        if mg:
            en = i
            j = i + 1
            while j < n:
                if _SLN_ENDGSEC_RX.match(lines[j]):
                    en = j
                    break
                j += 1
            else:
                en = n - 1
            gname = re.sub(r"[^A-Za-z0-9_.-]+", "_", mg.group(1)).strip("_")[:40] or "GlobalSection"
            if (en - i) > 200:
                cur = i
                part = 1
                while cur <= en:
                    cen = min(en, cur + 139)
                    csig = _sig_from_line(lines[i] if cur == i else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[i]))
                    events.append(_mk(lines, path, cur, cen, "const", unique(f"{gname}_p{part}", cur + 1), b, csig))
                    cur = cen + 1
                    part += 1
            else:
                events.append(_mk(lines, path, i, en, "const", unique(gname, i + 1), b, _sig_from_line(lines[i])))
            i = en + 1
            continue

        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 4. C-Shell / KornShell (.csh, .tcsh, .ksh)
# =============================================================================

_CKSH_FUNC_RX = re.compile(r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:\(\s*\))?|([A-Za-z_][A-Za-z0-9_.-]*)\s*\(\s*\))\s*\{?")
_CKSH_ALIAS_RX = re.compile(r"^\s*alias\s+([A-Za-z0-9_.-]+)")
_CKSH_SET_RX = re.compile(r"^\s*(?:setenv|set|export|typeset)\s+([A-Za-z_][A-Za-z0-9_]*)")
_CKSH_SRC_RX = re.compile(r"^\s*(?:source|\.)\s+")


def extract_csh_ksh_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """C-Shell / KornShell (`.csh`, `.tcsh`, `.ksh`): `source`, `function`, `alias`, `set`/`setenv`, and imperative blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def flush_misc(st_i: int, en_i: int) -> None:
        nonlocal floor
        cur = st_i
        while cur <= en_i:
            first_c = next((k for k in range(cur, en_i + 1) if lines[k].strip() and not lines[k].strip().startswith("#")), -1)
            if first_c == -1:
                break
            cen = min(en_i, cur + 119)
            while cen > first_c and not lines[cen].strip():
                cen -= 1
            ms = _CKSH_SET_RX.match(lines[first_c])
            sym = unique(ms.group(1) if ms else "csh_body", cur + 1)
            events.append(_mk(lines, path, cur, cen, "const", sym, b, _sig_from_line(lines[first_c])))
            floor = cen + 1
            cur = cen + 1

    misc_st = -1
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue

        if _CKSH_SRC_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            if misc_st != -1 and misc_st < st:
                flush_misc(misc_st, st - 1)
                misc_st = -1
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _CKSH_SRC_RX.match(lines[j])):
                if _CKSH_SRC_RX.match(lines[j]):
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("sources", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        mf = _CKSH_FUNC_RX.match(ln)
        if mf and ("{" in ln or (i + 1 < n and lines[i + 1].lstrip().startswith("{"))):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            if misc_st != -1 and misc_st < st:
                flush_misc(misc_st, st - 1)
                misc_st = -1
            depth = 0
            seen = False
            en = i
            for k in range(i, n):
                for ch in lines[k]:
                    if ch == "{":
                        depth += 1
                        seen = True
                    elif ch == "}" and seen:
                        depth -= 1
                        if depth == 0:
                            en = k
                            break
                if seen and depth == 0:
                    break
            else:
                en = n - 1
            fname = mf.group(1) or mf.group(2) or "func"
            events.append(_mk(lines, path, st, en, "func", unique(fname, st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        ma = _CKSH_ALIAS_RX.match(ln)
        if ma:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            if misc_st != -1 and misc_st < st:
                flush_misc(misc_st, st - 1)
                misc_st = -1
            en = i
            while en + 1 < n and lines[en].rstrip().endswith("\\"):
                en += 1
            events.append(_mk(lines, path, st, en, "func", unique(f"alias_{ma.group(1)}", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        if misc_st == -1:
            misc_st = _attach_prefix_doc(lines, i, floor, ("#",))
        i += 1

    if misc_st != -1 and misc_st < n:
        flush_misc(misc_st, n - 1)
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. Qt QMake Project Include (.pri, .qmake)
# =============================================================================

_QM_INC_RX = re.compile(r"^\s*(?:include|load)\s*\(")
_QM_DEF_RX = re.compile(r"^\s*(defineTest|defineReplace)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)")
_QM_ASSIGN_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*(?:\+|-|\*|~)?=")
_QM_SCOPE_RX = re.compile(r"^\s*([!A-Za-z0-9_.:|()*-][^{#]*)\{")


def extract_qmake_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Qt QMake (`.pri`, `.qmake`): `include`/`load`, `defineTest`/`defineReplace`, variable lists, and scope blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    i = 0

    def brace_end(start: int) -> int:
        depth = 0
        seen = False
        for k in range(start, n):
            ln_c = lines[k].split("#", 1)[0]
            for ch in ln_c:
                if ch == "{":
                    depth += 1
                    seen = True
                elif ch == "}" and seen:
                    depth -= 1
                    if depth == 0:
                        return k
        return n - 1

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("#"):
            i += 1
            continue

        if _QM_INC_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _QM_INC_RX.match(lines[j])):
                if _QM_INC_RX.match(lines[j]):
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "imports", unique("qmake_includes", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        md = _QM_DEF_RX.match(ln)
        if md:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = brace_end(i)
            events.append(_mk(lines, path, st, en, "func", unique(md.group(2), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        ms = _QM_SCOPE_RX.match(ln)
        if ms and not _QM_ASSIGN_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = brace_end(i)
            sname = re.sub(r"[^A-Za-z0-9_]+", "_", ms.group(1).strip()).strip("_")[:36] or "scope"
            events.append(_mk(lines, path, st, en, "class", unique(f"scope_{sname}", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        ma = _QM_ASSIGN_RX.match(ln)
        if ma:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            while en + 1 < n and lines[en].rstrip().endswith("\\"):
                en += 1
            events.append(_mk(lines, path, st, en, "const", unique(ma.group(1), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue

        i += 1

    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)
