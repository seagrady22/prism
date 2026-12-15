"""Skeleton extractors for Tier-69 universal OSS languages (stdlib only):
KiCad Footprint & Symbol Libraries (`.kicad_mod`, `.kicad_sym`),
Gerber / Excellon PCB Fabrication (`.gbr`, `.drl`),
Verilog Value Change Dump Waveforms (`.vcd`),
Flutter ARB Localization Bundles (`.arb`),
and xBase / Harbour / Clipper / FoxPro (`.prg`, `.ch`).

Expands Prism v11.6 to 331 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_kicad_lib_skeleton",
    "extract_gerber_skeleton",
    "extract_vcd_skeleton",
    "extract_arb_skeleton",
    "extract_xbase_skeleton",
]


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


def _fallback_doc_event(
    lines: Sequence[str], path: str, band: str, unique, kind: str = "doc"
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    events: list[SkeletonEvent] = []
    if n:
        sig = next((ln.strip() for ln in lines if ln.strip()), "")
        if sig:
            _emit_chunked(events, lines, path, 0, n - 1, kind, "file_doc", band, _sig_from_line(sig), unique)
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


# =============================================================================
# 1. KiCad Footprint / Symbol Libraries (.kicad_mod, .kicad_sym)
# =============================================================================

_KLIB_ROOT_RX = re.compile(r"^\s*\((footprint|module|kicad_symbol_lib)\b(?:\s+\"?([^\s\")]+)\"?)?")
_KLIB_FORM_RX = re.compile(r"^\s*\(([a-zA-Z_][a-zA-Z0-9_-]*)(?:\s+\"?([^\s\")]+)\"?)?")


def extract_kicad_lib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """KiCad Footprint / Symbol Library (`.kicad_mod`, `.kicad_sym`): root header + chunked depth-1 S-expression items."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    depth = 0
    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s:
            i += 1
            continue
        if depth == 0 and _KLIB_ROOT_RX.match(ln):
            mr = _KLIB_ROOT_RX.match(ln)
            lbl = f"{mr.group(1)}:{mr.group(2)[:28]}" if mr.group(2) else mr.group(1)
            events.append(_mk(lines, path, 0, i, "imports", unique(lbl, 1), b, _sig_from_line(ln)))
            floor = i + 1
            depth += ln.count("(") - ln.count(")")
            i += 1
            continue
        if depth == 1 and _KLIB_FORM_RX.match(ln):
            mf = _KLIB_FORM_RX.match(ln)
            kw, arg = mf.group(1), mf.group(2) or ""
            st = max(floor, i)
            d = 0
            en = i
            for k in range(i, n):
                d += lines[k].count("(") - lines[k].count(")")
                en = k
                if d <= 0:
                    break
            lbl = f"{kw}:{arg[:28]}" if arg else kw
            kind = "class" if kw in ("symbol", "footprint", "module", "model") else "const"
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        depth += ln.count("(") - ln.count(")")
        i += 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Gerber / Excellon PCB Fabrication (.gbr, .drl)
# =============================================================================

_GBR_PARAM_RX = re.compile(r"^(%[A-Z]{2}|M48|FMAT|METRIC|INCH)")
_GBR_TOOL_RX = re.compile(r"^(D[1-9][0-9]+\*|T[0-9]+|G04\b|%ADD[0-9]+)")


def extract_gerber_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Gerber / Excellon (`.gbr`, `.drl`): `%FS`/`%MO`/`%ADD` aperture headers and tool-selected plot runs (chunked <=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s:
            continue
        if _GBR_PARAM_RX.match(s) and (not anchors or anchors[-1][1] != "imports"):
            anchors.append((i, "imports", "gerber_header", _sig_from_line(s)))
            continue
        mt = _GBR_TOOL_RX.match(s)
        if mt and not s.startswith("G04"):
            tok = re.sub(r"[^A-Za-z0-9_]+", "", mt.group(1))[:20]
            anchors.append((i, "const", f"tool:{tok}", _sig_from_line(s)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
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
# 3. Verilog Value Change Dump Waveforms (.vcd)
# =============================================================================

_VCD_HDR_RX = re.compile(r"^\s*\$(date|version|timescale|comment|enddefinitions)\b")
_VCD_SCOPE_RX = re.compile(r"^\s*\$scope\s+\S+\s+(\S+)")
_VCD_DUMP_RX = re.compile(r"^\s*(#0|\$dumpvars|\$dumpall)\b")


def extract_vcd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Verilog VCD Waveform (`.vcd`): `$date`/`$timescale`, `$scope` signal hierarchies, and chunked value-change dumps."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _VCD_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "vcd_header", _sig_from_line(ln)))
            continue
        ms = _VCD_SCOPE_RX.match(ln)
        if ms:
            anchors.append((i, "class", f"scope:{ms.group(1)[:32]}", _sig_from_line(ln)))
            continue
        md = _VCD_DUMP_RX.match(ln)
        if md:
            anchors.append((i, "const", "vcd_waveform", _sig_from_line(ln)))
            break
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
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
# 4. Flutter ARB Localization Bundles (.arb)
# =============================================================================

_ARB_KEY_RX = re.compile(r'^\s*"(@@[A-Za-z0-9_.-]+|@[A-Za-z0-9_.-]+|[A-Za-z_][A-Za-z0-9_.-]*)"\s*:')


def extract_arb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Flutter ARB (`.arb`): `@@locale` metadata header and chunked message/placeholder entries (<=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    floor = 0
    meta_end = -1
    for i, ln in enumerate(lines[:30]):
        m = _ARB_KEY_RX.match(ln)
        if m and m.group(1).startswith("@@"):
            meta_end = i
    if meta_end >= 0:
        events.append(_mk(lines, path, 0, meta_end, "imports", unique("arb_meta", 1), b, _sig_from_line(lines[meta_end])))
        floor = meta_end + 1
    cur, part = floor, 1
    while cur < n:
        while cur < n and not lines[cur].strip():
            cur += 1
        if cur >= n:
            break
        ce = min(n - 1, cur + 119)
        first_k = next((m.group(1) for k in range(cur, ce + 1) if (m := _ARB_KEY_RX.match(lines[k]))), f"block_{part}")
        sig = next((lines[k].strip() for k in range(cur, ce + 1) if lines[k].strip()), "arb")
        events.append(_mk(lines, path, cur, ce, "const", unique(f"arb:{first_k[:28]}", cur + 1), b, _sig_from_line(sig)))
        cur = ce + 1
        part += 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. xBase / Harbour / Clipper / FoxPro (.prg, .ch)
# =============================================================================

_XB_IMP_RX = re.compile(r"^\s*#(include|define|command|xcommand|translate|xtranslate)\b", re.I)
_XB_CLS_RX = re.compile(r"^\s*(?:CREATE\s+)?CLASS\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_XB_FN_RX = re.compile(
    r"^\s*(?:(?:STATIC|INIT|EXIT|HB_FUNC)\s+)*(FUNCTION|PROCEDURE|METHOD|DEFINE\s+CLASS)\s+([A-Za-z_][A-Za-z0-9_:]*)",
    re.I,
)


def extract_xbase_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """xBase / Harbour / Clipper / FoxPro (`.prg`, `.ch`): `#include`/`#define`, `CLASS`, `FUNCTION`/`PROCEDURE`/`METHOD`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    i = 0
    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith(("//", "*", "/*", "&&")):
            i += 1
            continue
        if _XB_IMP_RX.match(ln):
            st = _attach_prefix_doc(lines, i, 0, ("//", "*", "/*"))
            en = i
            j = i + 1
            while j < n and (not lines[j].strip() or _XB_IMP_RX.match(lines[j])):
                if _XB_IMP_RX.match(lines[j]):
                    en = j
                j += 1
            anchors.append((st, "imports", "xbase_pp", _sig_from_line(ln)))
            i = en + 1
            continue
        mc = _XB_CLS_RX.match(ln)
        if mc:
            anchors.append((i, "class", f"CLASS:{mc.group(1)[:34]}", _sig_from_line(ln)))
            i += 1
            continue
        mf = _XB_FN_RX.match(ln)
        if mf:
            kw, nm = mf.group(1).upper(), mf.group(2)
            kind = "class" if "CLASS" in kw else ("method" if kw == "METHOD" else "func")
            anchors.append((i, kind, f"{kw}:{nm[:34]}", _sig_from_line(ln)))
            i += 1
            continue
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//", "*", "/*"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//", "*", "/*")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
