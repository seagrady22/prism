"""Skeleton extractors for Tier-79 universal OSS languages (stdlib only):
Eagle / Legacy KiCad Schematics & Boards (`.sch`, `.brd`),
iCE40 FPGA PCF & Vivado Waveform Config (`.pcf`, `.wcfg`),
IEEE 1481 SPEF Parasitic Extraction (`.spef`),
Glyphs Font Design Sources (`.glyphs`),
and Radare2 Reverse-Engineering Scripts (`.r2`).

Expands Prism v12.6 to 381 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_eda_sch_brd_skeleton",
    "extract_pcf_wcfg_skeleton",
    "extract_spef_skeleton",
    "extract_glyphs_skeleton",
    "extract_radare2_skeleton",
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
# 1. Eagle / Legacy KiCad Schematics & Boards (.sch, .brd)
# =============================================================================

_EAGLE_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<eagle\b|^\s*EESchema\s+Schematic", re.I)
_EAGLE_SEC_RX = re.compile(
    r'^\s*<(libraries|library|parts|sheets|sheet|nets|signals|plain|elements|classes|designrules|autorouter)\b(?:\s+[^>]*?name="([^"]+)")?',
    re.I,
)
_KICAD_OLD_RX = re.compile(r"^\$(Descr|Comp|Sheet|Bitmap|EndSCHEMATC)\b")


def extract_eda_sch_brd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Eagle XML / Legacy KiCad (`.sch`, `.brd`): `<eagle>` libraries/parts/sheets/signals or `$Descr`/`$Comp`/`$Sheet`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _EAGLE_HDR_RX.match(ln):
            if not anchors:
                anchors.append((i, "imports", "eda_header", _sig_from_line(ln)))
            continue
        me = _EAGLE_SEC_RX.match(ln)
        if me:
            tag, nm = me.group(1), me.group(2) or ""
            anchors.append((i, "class", f"{tag}:{nm[:24]}" if nm else tag, _sig_from_line(ln)))
            continue
        mk = _KICAD_OLD_RX.match(ln)
        if mk and mk.group(1) != "EndSCHEMATC":
            anchors.append((i, "imports" if mk.group(1) == "Descr" else "class", f"sch:{mk.group(1)}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    # Coalesce if >80 tiny $Comp blocks
    if len(anchors) > 80:
        events: list[SkeletonEvent] = []
        hdr_en = anchors[1][0] - 1 if anchors[0][1] == "imports" else -1
        floor = 0
        if hdr_en >= 0:
            _emit_chunked(events, lines, path, 0, hdr_en, "imports", "eda_header", b, anchors[0][3], unique)
            floor = hdr_en + 1
        _emit_chunked(events, lines, path, floor, n - 1, "const", "eda_blocks", b, _sig_from_line(lines[floor]), unique)
        return tuple(events)
    events = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", "<!--"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", "<!--")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. iCE40 FPGA PCF & Vivado Waveform Config (.pcf, .wcfg)
# =============================================================================

_WCFG_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<wave_config\b|^\s*<db_ref_list\b", re.I)
_WCFG_OBJ_RX = re.compile(r'^\s*<(wvobject|wvobject_group|top_modules)\b(?:\s+[^>]*?type="([^"]+)")?')
_PCF_SEC_RX = re.compile(r"^\s*(set_io|set_frequency|set_io_ff|set_location)\b")


def extract_pcf_wcfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """FPGA PCF & Vivado WCFG (`.pcf`, `.wcfg`): `set_io`/`set_frequency` pin groups or `<wave_config>`/`<wvobject>`."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    if path.lower().endswith(".wcfg"):
        anchors: list[tuple[int, str, str, str]] = []
        for i, ln in enumerate(lines):
            if _WCFG_HDR_RX.match(ln):
                if not anchors:
                    anchors.append((i, "imports", "wcfg_header", _sig_from_line(ln)))
                continue
            mo = _WCFG_OBJ_RX.match(ln)
            if mo:
                tag, tp = mo.group(1), mo.group(2) or ""
                anchors.append((i, "class", f"{tag}:{tp[:20]}" if tp else tag, _sig_from_line(ln)))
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
            if en >= st:
                _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
                floor = en + 1
        return tuple(events)
    # .pcf pinout constraints: group by comment sections
    anchors = []
    i = 0
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith("#") and (i == 0 or not lines[i - 1].strip()):
            lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", s.lstrip("#").strip()).strip("_")[:28] or "pins"
            anchors.append((i, "imports" if not anchors else "const", f"pcf:{lbl}", _sig_from_line(s)))
            while i < n and lines[i].strip().startswith("#"):
                i += 1
            continue
        if not anchors and _PCF_SEC_RX.match(ln := lines[i]):
            anchors.append((i, "const", "pcf_pins", _sig_from_line(ln)))
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en >= st:
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
            floor = en + 1
    return tuple(events)


# =============================================================================
# 3. IEEE 1481 SPEF Parasitic Extraction (.spef)
# =============================================================================

_SPEF_HDR_RX = re.compile(r"^\s*\*(SPEF|DESIGN|DATE|VENDOR|PROGRAM|VERSION|DESIGN_FLOW|DIVIDER|DELIMITER|BUS_DELIMITER|T_UNIT|C_UNIT|R_UNIT|L_UNIT)\b")
_SPEF_SEC_RX = re.compile(r"^\s*\*(NAME_MAP|PORTS|DEFINE|D_NET|R_NET)\b(?:\s+(\S+))?")


def extract_spef_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """IEEE 1481 SPEF (`.spef`): `*SPEF`/`*DESIGN` header, `*NAME_MAP`, `*PORTS`, and `*D_NET`/`*R_NET` blocks (<=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _SPEF_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "spef_header", _sig_from_line(ln)))
            continue
        ms = _SPEF_SEC_RX.match(ln)
        if ms:
            kw, nm = ms.group(1), (ms.group(2) or "")[:24]
            kind = "class" if kw in ("NAME_MAP", "PORTS") else "const"
            anchors.append((i, kind, f"{kw.lower()}:{nm}" if nm else kw.lower(), _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    if len(anchors) > 80:
        events: list[SkeletonEvent] = []
        hdr_en = next((a[0] - 1 for a in anchors if a[2].startswith("d_net")), anchors[1][0] - 1 if len(anchors) > 1 else n - 1)
        _emit_chunked(events, lines, path, 0, max(0, hdr_en), "imports", "spef_header", b, anchors[0][3], unique)
        if hdr_en + 1 < n:
            _emit_chunked(events, lines, path, hdr_en + 1, n - 1, "const", "spef_nets", b, _sig_from_line(lines[hdr_en + 1]), unique)
        return tuple(events)
    events = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("//",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("//",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en >= st:
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
            floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Glyphs Font Design Sources (.glyphs)
# =============================================================================

_GLYPH_TOP_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=")
_GLYPH_NAME_RX = re.compile(r'^\s*glyphname\s*=\s*"?([^";]+)"?\s*;')


def extract_glyphs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Glyphs Font Source (`.glyphs`): top-level font metadata (`familyName`, `axes`, `fontMaster`, `classes`, `features`, `glyphs`)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        mt = _GLYPH_TOP_RX.match(ln)
        if mt:
            k = mt.group(1)
            if k in (".appVersion", "date", "familyName", "unitsPerEm", "versionMajor", "versionMinor"):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((i, "imports", "font_meta", _sig_from_line(ln)))
            else:
                anchors.append((i, "class", f"glyphs:{k[:26]}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    if anchors[0][0] > 0:
        _emit_chunked(events, lines, path, 0, anchors[0][0] - 1, "imports", "glyphs_open", b, _sig_from_line(lines[0]), unique)
        floor = anchors[0][0]
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en >= st:
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
            floor = en + 1
    return tuple(events)


# =============================================================================
# 5. Radare2 Reverse-Engineering Scripts (.r2)
# =============================================================================

_R2_MACRO_RX = re.compile(r"^\s*\(([A-Za-z0-9_.-]+)\b")
_R2_CMD_RX = re.compile(r"^\s*(e\s+[a-z0-9_.]+|f\s+\S+|af\+?\s+\S+|s\s+\S+|cc\s+|t[do]\s+)")


def extract_radare2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Radare2 Scripts (`.r2`): `(macro ...)` definitions, `#` section headers, and grouped `e`/`f`/`af`/`s` command blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    i = 0
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith("#") and (i == 0 or not lines[i - 1].strip()):
            lbl = re.sub(r"[^A-Za-z0-9_.-]+", "_", s.lstrip("#").strip()).strip("_")[:28] or "r2"
            anchors.append((i, "imports" if not anchors else "const", f"sec:{lbl}", _sig_from_line(s)))
            while i < n and lines[i].strip().startswith("#"):
                i += 1
            continue
        mm = _R2_MACRO_RX.match(lines[i])
        if mm:
            anchors.append((i, "func", f"macro:{mm.group(1)[:26]}", _sig_from_line(s)))
            i += 1
            continue
        if not anchors:
            anchors.append((i, "const", "r2_cmds", _sig_from_line(s)))
        i += 1
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique, kind="const")
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = max(floor, idx)
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en >= st:
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
            floor = en + 1
    return tuple(events)
