"""Skeleton extractors for Tier-72 universal OSS languages (stdlib only):
XLIFF 1.2 / TMX Translation Memory (`.xlf`, `.tmx`),
Nette Latte / RHTML Templates (`.latte`, `.rhtml`),
ASCII 3D Mesh Formats PLY / STL (`.ply`, `.stl`),
HLS / M3U / PLS Media Playlists (`.m3u`, `.m3u8`, `.pls`),
and DIMACS SAT / OpenSSL / MySQL CNF (`.cnf`).

Expands Prism v11.9 to 346 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_xlf_tmx_skeleton",
    "extract_latte_rhtml_skeleton",
    "extract_ply_stl_skeleton",
    "extract_m3u_pls_skeleton",
    "extract_cnf_skeleton",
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
# 1. XLIFF 1.2 / TMX Translation Memory (.xlf, .tmx)
# =============================================================================

_XLF_HDR_RX = re.compile(r"^\s*<\?xml|^\s*<(xliff|tmx|header)\b", re.I)
_XLF_UNIT_RX = re.compile(
    r'^\s*<(file|group|trans-unit|unit|tu)\b(?:\s+[^>]*?(?:id|tuid|original)="([^"]+)")?',
    re.I,
)


def extract_xlf_tmx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """XLIFF 1.2 / TMX (`.xlf`, `.tmx`): `<xliff>`/`<tmx>` header, `<file>`/`<group>` and `<trans-unit>`/`<tu>` blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _XLF_HDR_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "xlf_header", _sig_from_line(ln)))
            continue
        mu = _XLF_UNIT_RX.match(ln)
        if mu:
            tag, ident = mu.group(1).lower(), mu.group(2) or ""
            kind = "class" if tag in ("file", "group") else "const"
            lbl = f"{tag}:{ident[:26]}" if ident else tag
            anchors.append((i, kind, lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    # Coalesce dense tiny <trans-unit>/<tu> entries when > 60 units so skeleton stays compact
    if len(anchors) > 60:
        events: list[SkeletonEvent] = []
        hdr_en = anchors[1][0] - 1 if len(anchors) > 1 and anchors[0][1] == "imports" else -1
        floor = 0
        if hdr_en >= 0:
            _emit_chunked(events, lines, path, 0, hdr_en, "imports", "xlf_header", b, anchors[0][3], unique)
            floor = hdr_en + 1
        cur, part = floor, 1
        while cur < n:
            while cur < n and not lines[cur].strip():
                cur += 1
            if cur >= n:
                break
            ce = min(n - 1, cur + 119)
            sig = next((lines[k].strip() for k in range(cur, ce + 1) if lines[k].strip()), "xlf")
            events.append(_mk(lines, path, cur, ce, "const", unique(f"xlf_units_p{part}", cur + 1), b, _sig_from_line(sig)))
            cur = ce + 1
            part += 1
        return tuple(events)
    events = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("<!--",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<!--",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 2. Nette Latte / RHTML Templates (.latte, .rhtml)
# =============================================================================

_LATTE_IMP_RX = re.compile(r"^\s*\{(?:layout|extends|import|varType|templateType|parameters|var|default)\b|^\s*<%\s*(?:require|include)\b", re.I)
_LATTE_BLK_RX = re.compile(r"^\s*\{(block|define|snippet|snippetArea|form)\s+([#A-Za-z0-9_$-]+)", re.I)
_RHTML_SEC_RX = re.compile(r"^\s*(?:<%\s*(?:def\s+([A-Za-z_][A-Za-z0-9_]*)|content_for\s+:([A-Za-z_][A-Za-z0-9_]*))|<(section|main|header|footer|form|table|div)\b(?:[^>]*?(?:id|class)=\"([^\"]+)\"|\s*$))", re.I)


def extract_latte_rhtml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Nette Latte / RHTML (`.latte`, `.rhtml`): `{layout}`/`{varType}`, `{block}`/`{define}`/`{snippet}` & ERB/HTML sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _LATTE_IMP_RX.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((i, "imports", "tpl_header", _sig_from_line(ln)))
            continue
        mb = _LATTE_BLK_RX.match(ln)
        if mb:
            kw, nm = mb.group(1).lower(), mb.group(2).lstrip("#")[:28]
            kind = "func" if kw == "define" else "class"
            anchors.append((i, kind, f"{kw}:{nm}", _sig_from_line(ln)))
            continue
        mr = _RHTML_SEC_RX.match(ln)
        if mr:
            if mr.group(1):
                anchors.append((i, "func", f"def:{mr.group(1)[:28]}", _sig_from_line(ln)))
            elif mr.group(2):
                anchors.append((i, "class", f"content:{mr.group(2)[:26]}", _sig_from_line(ln)))
            else:
                tag = mr.group(3).lower()
                ident = re.sub(r"\s+", "_", (mr.group(4) or "").strip())[:24]
                lbl = f"{tag}:{ident}" if ident else tag
                anchors.append((i, "class", lbl, _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("{*", "<!--", "<%#"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("{*", "<!--", "<%#")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. ASCII 3D Mesh Formats PLY / STL (.ply, .stl)
# =============================================================================

_STL_SOLID_RX = re.compile(r"^\s*solid(?:\s+(\S+))?", re.I)
_PLY_ENDHDR_RX = re.compile(r"^\s*end_header\s*$", re.I)


def extract_ply_stl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """3D Mesh PLY / STL (`.ply`, `.stl`): PLY header/elements + chunked vertex/face data, or STL `solid` blocks (<=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    if path.lower().endswith(".ply") or lines[0].strip().lower() == "ply":
        hdr_en = -1
        for i, ln in enumerate(lines[:200]):
            if _PLY_ENDHDR_RX.match(ln):
                hdr_en = i
                break
        if hdr_en >= 0:
            _emit_chunked(events, lines, path, 0, hdr_en, "imports", "ply_header", b, _sig_from_line(lines[0]), unique)
            if hdr_en + 1 < n:
                _emit_chunked(events, lines, path, hdr_en + 1, n - 1, "const", "ply_mesh", b, _sig_from_line(lines[hdr_en + 1]), unique)
            return tuple(events)
        return _fallback_doc_event(lines, path, b, unique)
    # STL solid blocks
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        ms = _STL_SOLID_RX.match(ln)
        if ms:
            nm = (ms.group(1) or "mesh")[:28]
            anchors.append((i, "class", f"solid:{nm}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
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
# 4. HLS / M3U / PLS Media Playlists (.m3u, .m3u8, .pls)
# =============================================================================

_M3U_HDR_RX = re.compile(r"^\s*(#EXTM3U|#EXT-X-VERSION|#EXT-X-TARGETDURATION|#EXT-X-MEDIA-SEQUENCE|\[playlist\])", re.I)
_M3U_ITEM_RX = re.compile(r"^\s*(#EXT-X-STREAM-INF|#EXT-X-MEDIA|#EXTINF|#EXT-X-KEY)\s*:(.*)$", re.I)


def extract_m3u_pls_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """HLS / M3U / PLS Playlists (`.m3u`, `.m3u8`, `.pls`): `#EXTM3U`/`[playlist]` header + stream/segment groups (<=140L)."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    events: list[SkeletonEvent] = []
    hdr_en = -1
    for i, ln in enumerate(lines[:30]):
        s = ln.strip()
        if not s:
            continue
        if _M3U_HDR_RX.match(s):
            hdr_en = i
        elif s.startswith("#EXT-X-") and not _M3U_ITEM_RX.match(s):
            hdr_en = i
        else:
            break
    floor = 0
    if hdr_en >= 0:
        _emit_chunked(events, lines, path, 0, hdr_en, "imports", "playlist_header", b, _sig_from_line(lines[0]), unique)
        floor = hdr_en + 1
    if floor < n:
        # Find stream variant anchors for master playlists, otherwise chunk cleanly
        variants: list[tuple[int, str, str]] = []
        for i in range(floor, n):
            if lines[i].lstrip().upper().startswith(("#EXT-X-STREAM-INF:", "#EXT-X-MEDIA:")):
                variants.append((i, f"variant_{len(variants)+1}", _sig_from_line(lines[i])))
        if variants and len(variants) <= 40:
            for ai, (idx, lbl, sig) in enumerate(variants):
                st = max(floor, idx)
                nxt = variants[ai + 1][0] if ai + 1 < len(variants) else n
                en = nxt - 1
                while en > st and not lines[en].strip():
                    en -= 1
                if en >= st:
                    _emit_chunked(events, lines, path, st, en, "const", lbl, b, sig, unique)
                    floor = en + 1
        else:
            while floor < n and not lines[floor].strip():
                floor += 1
            if floor < n:
                _emit_chunked(events, lines, path, floor, n - 1, "const", "playlist_entries", b, _sig_from_line(lines[floor]), unique)
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 5. DIMACS SAT / OpenSSL / MySQL CNF (.cnf)
# =============================================================================

_CNF_DIMACS_RX = re.compile(r"^\s*p\s+(cnf|wcnf|sat)\s+(\d+)\s+(\d+)", re.I)
_CNF_SEC_RX = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]\s*(?:[#;].*)?$")


def extract_cnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """DIMACS CNF SAT / OpenSSL / MySQL (`.cnf`): `p cnf` problem header + chunked clauses OR `[section]` config blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    # Check for DIMACS SAT format first
    for i, ln in enumerate(lines[:100]):
        md = _CNF_DIMACS_RX.match(ln)
        if md:
            events: list[SkeletonEvent] = []
            _emit_chunked(events, lines, path, 0, i, "imports", f"dimacs:{md.group(2)}v_{md.group(3)}c", b, _sig_from_line(ln), unique)
            if i + 1 < n:
                _emit_chunked(events, lines, path, i + 1, n - 1, "const", "cnf_clauses", b, _sig_from_line(lines[i + 1]), unique)
            return tuple(events)
    # Otherwise INI-style OpenSSL / MySQL .cnf sections
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        ms = _CNF_SEC_RX.match(ln)
        if ms:
            sec = re.sub(r"\s+", "_", ms.group(1).strip())[:30]
            kind = "imports" if not anchors else "class"
            anchors.append((i, kind, f"cnf:{sec}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events = []
    floor = 0
    if anchors[0][0] > 0:
        first_c = next((k for k in range(anchors[0][0]) if lines[k].strip()), -1)
        if first_c >= 0:
            en_pre = anchors[0][0] - 1
            while en_pre > first_c and not lines[en_pre].strip():
                en_pre -= 1
            _emit_chunked(events, lines, path, first_c, en_pre, "imports", "cnf_header", b, _sig_from_line(lines[first_c]), unique)
            floor = en_pre + 1
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("#", ";"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("#", ";")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)
