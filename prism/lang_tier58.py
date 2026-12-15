"""Skeleton extractors for Tier-58 universal OSS languages (stdlib only):
Freedesktop Entry (`.desktop`), Windows Registry (`.reg`),
Bazel Build (`.bazel`), Haxe Build (`.hxml`),
and MSBuild XML Project (`.csproj`, `.props`, `.targets`).

Expands Prism v10.5 to 276 universal languages (100% Python stdlib, zero external deps).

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
    "extract_desktop_entry_skeleton",
    "extract_winreg_skeleton",
    "extract_bazel_skeleton",
    "extract_hxml_skeleton",
    "extract_msbuild_skeleton",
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
# 1. Freedesktop Entry (.desktop)
# =============================================================================

_DESK_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*$")


def extract_desktop_entry_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Freedesktop Entry (`.desktop`): `[Desktop Entry]`, `[Desktop Action ...]` group blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := _DESK_SEC_RX.match(ln))]
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, name) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "section"
        if (en - st) > 200:
            cur = st
            part = 1
            while cur <= en:
                cen = min(en, cur + 139)
                csig = _sig_from_line(lines[idx] if cur == st else next((lines[k] for k in range(cur, cen + 1) if lines[k].strip()), lines[idx]))
                events.append(_mk(lines, path, cur, cen, "class", unique(f"{clean[:40]}_p{part}", cur + 1), b, csig))
                cur = cen + 1
                part += 1
        else:
            events.append(_mk(lines, path, st, en, "class", unique(clean[:48], st + 1), b, _sig_from_line(lines[idx])))
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Windows Registry (.reg)
# =============================================================================

_REG_HDR_RX = re.compile(r"^\s*(?:Windows Registry Editor|REGEDIT\d)\b", re.I)
_REG_KEY_RX = re.compile(r"^\s*\[(-?HKEY_[^\]]+)\]\s*$")


def extract_winreg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Windows Registry (`.reg`): header banner and `[HKEY_...]` registry hive key blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := _REG_KEY_RX.match(ln))]
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    first_st = _attach_prefix_doc(lines, anchors[0][0], 0, (";",))
    if first_st > 0:
        sig_k = next((k for k in range(first_st) if lines[k].strip()), -1)
        if sig_k != -1:
            events.append(_mk(lines, path, 0, first_st - 1, "imports", unique("reg_header", 1), b, _sig_from_line(lines[sig_k])))
            floor = first_st
    for ai, (idx, keypath) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        tail = keypath.split("\\")[-1] if "\\" in keypath else keypath
        clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", tail).strip("_") or "reg_key"
        events.append(_mk(lines, path, st, en, "class", unique(clean[:48], st + 1), b, _sig_from_line(lines[idx])))
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Bazel Build (.bazel)
# =============================================================================

_BZL_LOAD_RX = re.compile(r"^load\s*\(")
_BZL_DEF_RX = re.compile(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_BZL_RULE_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*)\s*\(")
_BZL_ASSIGN_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=")
_BZL_NAME_RX = re.compile(r'\bname\s*=\s*["\']([^"\']+)["\']')


def _bzl_call_end(lines: Sequence[str], start: int, n: int) -> int:
    depth = 0
    seen = False
    for k in range(start, n):
        ln = lines[k]
        in_s = ""
        j = 0
        while j < len(ln):
            ch = ln[j]
            if in_s:
                if ch == "\\" and j + 1 < len(ln):
                    j += 2
                    continue
                if ch == in_s:
                    in_s = ""
                j += 1
                continue
            if ch == "#":
                break
            if ch in ('"', "'"):
                in_s = ch
            elif ch in "([{":
                depth += 1
                seen = True
            elif ch in ")]}" and depth > 0:
                depth -= 1
            j += 1
        if seen and depth == 0:
            return k
        if not seen and not ln.rstrip().endswith("\\"):
            return k
    return n - 1


def extract_bazel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Bazel Build (`.bazel`): `load(...)` blocks, `def` macros, top-level rule targets (`cc_library`, `py_binary`, ...), and assignments."""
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
        if _BZL_LOAD_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _bzl_call_end(lines, i, n)
            j = en + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("#"):
                    j += 1
                    continue
                if _BZL_LOAD_RX.match(lines[j]):
                    en = _bzl_call_end(lines, j, n)
                    j = en + 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("loads", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        md = _BZL_DEF_RX.match(ln)
        if md:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = i
            j = i + 1
            while j < n:
                if lines[j].strip() and not lines[j][0].isspace():
                    break
                if lines[j].strip():
                    en = j
                j += 1
            events.append(_mk(lines, path, st, en, "func", unique(md.group(1), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        mr = _BZL_RULE_RX.match(ln)
        if mr:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _bzl_call_end(lines, i, n)
            rkind = mr.group(1)
            tname = ""
            for k in range(i, min(en + 1, i + 8)):
                mn = _BZL_NAME_RX.search(lines[k])
                if mn:
                    tname = mn.group(1)
                    break
            sym = f"{rkind}:{tname[:32]}" if tname else rkind
            events.append(_mk(lines, path, st, en, "func", unique(sym, st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        ma = _BZL_ASSIGN_RX.match(ln)
        if ma:
            st = _attach_prefix_doc(lines, i, floor, ("#",))
            en = _bzl_call_end(lines, i, n)
            events.append(_mk(lines, path, st, en, "const", unique(ma.group(1), st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        i += 1
    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)


# =============================================================================
# 4. Haxe Build (.hxml)
# =============================================================================

_HXML_SPLIT_RX = re.compile(r"^\s*--(next|each)\b")


def extract_hxml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Haxe Build (`.hxml`): `--each` / `--next` target stanzas and compiler flag blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    splits = [i for i, ln in enumerate(lines) if _HXML_SPLIT_RX.match(ln)]
    if not splits:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    bounds = [0] + splits + [n]
    for bi in range(len(bounds) - 1):
        st, end_excl = bounds[bi], bounds[bi + 1]
        en = end_excl - 1
        while st <= en and not lines[st].strip():
            st += 1
        while en >= st and not lines[en].strip():
            en -= 1
        if st > en:
            continue
        sig_k = next((k for k in range(st, en + 1) if lines[k].strip() and not lines[k].strip().startswith("#")), st)
        lbl = f"target_{bi+1}" if bi > 0 else "hxml_base"
        events.append(_mk(lines, path, st, en, "func", unique(lbl, st + 1), b, _sig_from_line(lines[sig_k])))
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. MSBuild XML Project (.csproj, .props, .targets)
# =============================================================================

_MSB_TAG_RX = re.compile(
    r"^\s*<(PropertyGroup|ItemGroup|Target|Import|UsingTask|Choose|ProjectExtensions|ItemDefinitionGroup)\b([^>]*)"
)
_MSB_NAME_RX = re.compile(r'\b(?:Name|Project|TaskName)\s*=\s*"([^"]+)"')


def extract_msbuild_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """MSBuild XML (`.csproj`, `.props`, `.targets`): `<PropertyGroup>`, `<ItemGroup>`, `<Target>`, `<Import>`, `<UsingTask>`."""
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
        m = _MSB_TAG_RX.match(ln)
        if not m:
            i += 1
            continue
        tag, attrs = m.group(1), m.group(2)
        st = _attach_prefix_doc(lines, i, floor, ("<!--",))
        # Check self-closing `/>` or matching `</Tag>`
        if "/>" in ln[m.start():] or f"</{tag}>" in ln:
            en = i
        else:
            en = i
            j = i + 1
            while j < n:
                if f"</{tag}>" in lines[j]:
                    en = j
                    break
                j += 1
            else:
                en = n - 1
        # Coalesce consecutive self-closing `<Import ... />`
        if tag == "Import" and en == i:
            j = i + 1
            while j < n:
                js = lines[j].strip()
                if not js or js.startswith("<!--"):
                    j += 1
                    continue
                jm = _MSB_TAG_RX.match(lines[j])
                if jm and jm.group(1) == "Import" and "/>" in lines[j]:
                    en = j
                    j += 1
                    continue
                break
            events.append(_mk(lines, path, st, en, "imports", unique("Imports", st + 1), b, _sig_from_line(ln)))
            floor = en + 1
            i = en + 1
            continue
        mn = _MSB_NAME_RX.search(attrs)
        nm = re.sub(r"[^A-Za-z0-9_.-]+", "_", mn.group(1)).strip("_")[:32] if mn else ""
        sym = f"{tag}:{nm}" if nm else tag
        kind = "func" if tag in ("Target", "UsingTask") else ("class" if tag in ("PropertyGroup", "ItemGroup") else "const")
        events.append(_mk(lines, path, st, en, kind, unique(sym, st + 1), b, _sig_from_line(ln)))
        floor = en + 1
        i = en + 1

    if not events:
        return _fallback_doc_event(lines, path, b, unique)
    return tuple(events)
