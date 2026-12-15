"""Prism Tier-216 zero-dependency skeleton extractors (#1062-#1066 -> 1,066 Universal Languages, Prism v26.3):
1. Desktop Icon & UI Theme Config Specs (.theme/.cursor, #1062)
2. wxWidgets XRC/Alt & Altium/OrCAD/Allegro EDA (.wx/.altium/.orcad/.allegro, #1063)
3. OAI-PMH / MARC Bibliographic & TeX Acronym Files (.oai/.marc/.acn/.acr, #1064)
4. Fixed-Width Data & Interactive Fiction Advent Specs (.fwf/.adv/.sbx, #1065)
5. Prolog Alt, GNU At & Simulink/Acausal Models (.plg/.at/.acausal/.simulink, #1066)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "THEME_CURSOR_CFG_SUFFIXES",
    "WX_EDA_ALTIUM_SUFFIXES",
    "OAI_MARC_ACRONYM_SUFFIXES",
    "FWF_ADV_SBX_SUFFIXES",
    "PLG_AT_SIMULINK_SUFFIXES",
    "extract_theme_cursor_cfg_skeleton",
    "extract_wx_eda_altium_skeleton",
    "extract_oai_marc_acronym_skeleton",
    "extract_fwf_adv_sbx_skeleton",
    "extract_plg_at_simulink_skeleton",
]

THEME_CURSOR_CFG_SUFFIXES: frozenset[str] = frozenset({
    ".theme", ".cursor",
})

WX_EDA_ALTIUM_SUFFIXES: frozenset[str] = frozenset({
    ".wx", ".altium", ".orcad", ".allegro",
})

OAI_MARC_ACRONYM_SUFFIXES: frozenset[str] = frozenset({
    ".oai", ".marc", ".acn", ".acr",
})

FWF_ADV_SBX_SUFFIXES: frozenset[str] = frozenset({
    ".fwf", ".adv", ".sbx",
})

PLG_AT_SIMULINK_SUFFIXES: frozenset[str] = frozenset({
    ".plg", ".at", ".acausal", ".simulink",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


_THM_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_.-]*)\s*\{\s*$)")
_EDA_RX = re.compile(r"^\s*(?:<object\s+class=\"([^\"]+)\"(?:\s+name=\"([^\"]+)\")?|\|RECORD=([0-9]+)\||\(NET\s+([^\s)]+)|^(?:PACKAGE|NET|PART)\s+([A-Za-z0-9_.-]+))", re.I)
_OAI_RX = re.compile(r"^\s*(?:<(record|header|metadata|ListRecords|Identify)\b|\\glossaryentry\{([^}]*)\}|=LDR\s+(.+)|=([0-9]{3})\s+)")
_ADV_RX = re.compile(r"^\s*(?:(ROOM|ITEM|VERB|SCENE|ACT)\s+([A-Za-z0-9_.-]+)|([A-Za-z_]\w*)\s*:\s*\{)", re.I)
_PLG_RX = re.compile(r"^\s*(?:([a-z][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*:-|AT_SETUP\(\[([^\]]+)\]\)|(?:Model|System|Block)\s*\{)")


def extract_theme_cursor_cfg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "theme"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _THM_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or f"sec_L{i}"
            anchors.append((i, "block", f"sec_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_wx_eda_altium_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wx"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _EDA_RX.match(ln)
        if m:
            if m.group(1):
                nm = f"{_slug(m.group(1))}_{_slug(m.group(2))}" if m.group(2) else _slug(m.group(1))
                anchors.append((i, "class", nm, ln))
            elif m.group(3):
                anchors.append((i, "block", f"rec_{m.group(3)}_L{i}", ln))
            else:
                nm = m.group(4) or m.group(5) or f"item_L{i}"
                anchors.append((i, "block", f"eda_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_oai_marc_acronym_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "oai"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _OAI_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"oai_{m.group(1)}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"gloss_{_slug(m.group(2)[:32])}", ln))
            elif m.group(3):
                anchors.append((i, "block", f"marc_ldr_L{i}", ln))
            elif m.group(4) in ("001", "100", "245"):
                anchors.append((i, "block", f"marc_{m.group(4)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_fwf_adv_sbx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "adv"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _ADV_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"blk_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_plg_at_simulink_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "at"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PLG_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"pred_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"test_{_slug(m.group(2)[:36])}", ln))
            else:
                anchors.append((i, "class", f"mdl_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
