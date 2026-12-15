"""Skeleton extractors for Tier-68 universal OSS languages (stdlib only):
ASP.NET WebForms / Classic ASP (`.aspx`, `.asp`),
Groovy Server Pages (`.gsp`),
Ruby Slim Templates (`.slim`),
Windows INF Driver Setup (`.inf`),
and FontForge SFD / BDF Font Definitions (`.sfd`, `.bdf`).

Expands Prism v11.5 to 326 universal languages (100% Python stdlib, zero external deps).
"""
from __future__ import annotations

import re
from typing import Sequence

from prism.lang_script_sci import _make_unique, _sig_from_line
from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_aspx_skeleton",
    "extract_gsp_skeleton",
    "extract_slim_skeleton",
    "extract_win_inf_skeleton",
    "extract_sfd_bdf_skeleton",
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
# 1. ASP.NET WebForms / Classic ASP (.aspx, .asp)
# =============================================================================

_ASPX_DIR_RX = re.compile(r"^\s*<%@\s*(Page|Control|Master|Import|Register|Assembly|OutputCache|Reference|WebHandler)\b", re.I)
_ASPX_CTRL_RX = re.compile(r"^\s*<(asp:[A-Za-z0-9_]+|script\b[^>]*runat=[\"']server[\"'])", re.I)
_ASPX_ID_RX = re.compile(r'\bID\s*=\s*"([^"]+)"', re.I)


def extract_aspx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """ASP.NET WebForms / ASP (`.aspx`, `.asp`): `<%@ Page/Register %>` directives, `<script runat=server>`, and server controls."""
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
        if _ASPX_DIR_RX.match(ln):
            st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
            en = i
            while en < n and "%>" not in lines[en]:
                en += 1
            en = min(en, n - 1)
            j = en + 1
            while j < n and (not lines[j].strip() or _ASPX_DIR_RX.match(lines[j])):
                if _ASPX_DIR_RX.match(lines[j]):
                    k = j
                    while k < n and "%>" not in lines[k]:
                        k += 1
                    en = min(k, n - 1)
                    j = en + 1
                else:
                    j += 1
            _emit_chunked(events, lines, path, st, en, "imports", "aspx_directives", b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        mc = _ASPX_CTRL_RX.match(ln)
        if mc:
            st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
            tag = mc.group(1).split()[0]
            close_t = f"</{tag}>"
            en = i
            if "/>" not in ln and close_t.lower() not in ln.lower():
                for k in range(i + 1, n):
                    if close_t.lower() in lines[k].lower():
                        en = k
                        break
                else:
                    en = n - 1
            idm = _ASPX_ID_RX.search(ln)
            lbl = f"{tag}:{idm.group(1)[:28]}" if idm else tag
            kind = "class" if tag.lower().startswith("script") else "const"
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, _sig_from_line(ln), unique)
            floor = en + 1
            i = en + 1
            continue
        st = _attach_prefix_doc(lines, i, floor, ("<%--", "<!--"))
        j = i + 1
        while j < n and not (_ASPX_DIR_RX.match(lines[j]) or _ASPX_CTRL_RX.match(lines[j])):
            j += 1
        en = j - 1
        while en > i and not lines[en].strip():
            en -= 1
        _emit_chunked(events, lines, path, st, en, "const", "aspx_markup", b, _sig_from_line(ln), unique)
        floor = en + 1
        i = en + 1
    return tuple(events) if events else _fallback_doc_event(lines, path, b, unique)


# =============================================================================
# 2. Groovy Server Pages (.gsp)
# =============================================================================

_GSP_DIR_RX = re.compile(r"^\s*<%@\s*(page|taglib|include)\b")
_GSP_TAG_RX = re.compile(r"^\s*<(g:[A-Za-z0-9_]+|asset:[A-Za-z0-9_]+|html|head|body|form)\b")


def extract_gsp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Groovy Server Pages (`.gsp`): `<%@ page/taglib %>` directives, `<g:*>` Grails tags, and chunked markup."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if _GSP_DIR_RX.match(ln):
            anchors.append((i, "imports", "gsp_directive", _sig_from_line(ln)))
            continue
        mt = _GSP_TAG_RX.match(ln)
        if mt and (len(ln) - len(ln.lstrip())) <= 4:
            anchors.append((i, "class" if mt.group(1).startswith("g:") else "const", f"gsp:{mt.group(1)}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("<%--", "<!--"))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("<%--", "<!--")) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 3. Ruby Slim Templates (.slim)
# =============================================================================

_SLIM_TOP_RX = re.compile(r"^([a-zA-Z#.=-][^\s]*|doctype\b)")


def extract_slim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Ruby Slim Templates (`.slim`): indentation-scoped root elements, Ruby control lines (`-`), and partials."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        if not ln or ln[0].isspace() or ln.startswith("/"):
            continue
        m = _SLIM_TOP_RX.match(ln)
        if m:
            tok = m.group(1)
            kind = "imports" if tok == "doctype" else ("func" if tok.startswith(("-", "=")) else "const")
            clean = re.sub(r"[^A-Za-z0-9_#.-]+", "_", tok).strip("_")[:36] or "node"
            anchors.append((i, kind, f"slim:{clean}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, kind, lbl, sig) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, ("/",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, ("/",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 4. Windows INF Driver Setup (.inf)
# =============================================================================

_INF_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]\s*(?:;.*)?$")


def extract_win_inf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """Windows INF Driver Setup (`.inf`): `[Version]`, `[Manufacturer]`, `[DDInstall]`, `[Strings]` sections."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors = [(i, m.group(1).strip()) for i, ln in enumerate(lines) if (m := _INF_SEC_RX.match(ln))]
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    for ai, (idx, sec) in enumerate(anchors):
        st = _attach_prefix_doc(lines, idx, floor, (";",))
        nxt = anchors[ai + 1][0] if ai + 1 < len(anchors) else n
        en = _attach_prefix_doc(lines, nxt, idx + 1, (";",)) - 1 if nxt < n else n - 1
        while en > idx and not lines[en].strip():
            en -= 1
        if en < st:
            continue
        kind = "imports" if sec.lower() in ("version", "sourcedisksnames", "sourcedisksfiles", "destinationdirs") else "class"
        clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", sec).strip("_")[:42] or "section"
        _emit_chunked(events, lines, path, st, en, kind, f"inf:{clean}", b, _sig_from_line(lines[idx]), unique)
        floor = en + 1
    return tuple(events)


# =============================================================================
# 5. FontForge SFD / BDF Font Definitions (.sfd, .bdf)
# =============================================================================

_FONT_HDR_RX = re.compile(r"^(SplineFontDB|STARTFONT|STARTPROPERTIES|BeginChars)\b")
_FONT_CHAR_RX = re.compile(r"^(StartChar|STARTCHAR)\s+(.+)")


def extract_sfd_bdf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    """FontForge SFD / BDF (`.sfd`, `.bdf`): font metadata header and chunked `StartChar`/`STARTCHAR` glyph blocks."""
    lines = split_source_lines(source)
    if not lines:
        return ()
    b = band or infer_se_band(path)
    unique = _make_unique()
    n = len(lines)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines):
        mh = _FONT_HDR_RX.match(ln)
        if mh:
            anchors.append((i, "imports", f"font:{mh.group(1)}", _sig_from_line(ln)))
            continue
        mc = _FONT_CHAR_RX.match(ln)
        if mc:
            g = re.sub(r"[^A-Za-z0-9_.-]+", "_", mc.group(2).strip()).strip("_")[:28] or "glyph"
            anchors.append((i, "const", f"glyph:{g}", _sig_from_line(ln)))
    if not anchors:
        return _fallback_doc_event(lines, path, b, unique)
    events: list[SkeletonEvent] = []
    floor = 0
    # Coalesce consecutive glyph blocks into <= 120-line chunks so huge fonts stay compact
    ai = 0
    while ai < len(anchors):
        idx, kind, lbl, sig = anchors[ai]
        st = max(floor, idx)
        aj = ai
        if kind == "const":
            while aj + 1 < len(anchors) and anchors[aj + 1][1] == "const" and (anchors[aj + 1][0] - st) < 110:
                aj += 1
        nxt = anchors[aj + 1][0] if aj + 1 < len(anchors) else n
        en = nxt - 1
        while en > st and not lines[en].strip():
            en -= 1
        if en >= st:
            _emit_chunked(events, lines, path, st, en, kind, lbl, b, sig, unique)
            floor = en + 1
        ai = aj + 1
    return tuple(events)
