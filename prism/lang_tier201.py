"""Prism Tier-201 zero-dependency skeleton extractors (#987-#991 -> 991 Universal Languages, Prism v24.8):
1. Rust Tera / Askama & Django HTML Templates (.tera/.askama/.djhtml, #987)
2. Autoconf/CMake/PkgConfig .in Templates & .make Makefiles (.in/.make, #988)
3. gEDA PCB Layouts & Silicon DRC/LVS/PEX Rule Decks (.pcb/.drc/.lvs/.pex/.rcx, #989)
4. R Standalone Scripts & RStudio Presentations (.rscript/.rpres, #990)
5. XBEL XML Bookmarks & SAMI Subtitles (.xbel/.sami, #991)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "TERA_ASKAMA_DJHTML_SUFFIXES",
    "AUTOCONF_IN_MAKE_SUFFIXES",
    "GEDA_PCB_DRC_LVS_SUFFIXES",
    "RSCRIPT_RPRES_SUFFIXES",
    "XBEL_SAMI_SUFFIXES",
    "extract_tera_askama_djhtml_skeleton",
    "extract_autoconf_in_make_skeleton",
    "extract_geda_pcb_drc_lvs_skeleton",
    "extract_rscript_rpres_skeleton",
    "extract_xbel_sami_skeleton",
]

TERA_ASKAMA_DJHTML_SUFFIXES: frozenset[str] = frozenset({
    ".tera", ".askama", ".djhtml",
})

AUTOCONF_IN_MAKE_SUFFIXES: frozenset[str] = frozenset({
    ".in", ".make",
})

GEDA_PCB_DRC_LVS_SUFFIXES: frozenset[str] = frozenset({
    ".pcb", ".drc", ".lvs", ".pex", ".rcx",
})

RSCRIPT_RPRES_SUFFIXES: frozenset[str] = frozenset({
    ".rscript", ".rpres",
})

XBEL_SAMI_SUFFIXES: frozenset[str] = frozenset({
    ".xbel", ".sami",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. Rust Tera / Askama & Django HTML Templates (.tera/.askama/.djhtml, #987)
# ---------------------------------------------------------------------------
_TERA_TAG_RX = re.compile(r"^\s*\{%-?\s*(extends|import|include|load|block|macro|set|for|if)\b([^%]*)%\}?")


def extract_tera_askama_djhtml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "tera"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("{#", "<!--")):
            continue
        m = _TERA_TAG_RX.match(ln)
        if m:
            kw, rest = m.group(1), m.group(2).strip()
            major = kw in ("extends", "import", "load", "block", "macro")
            if major or not anchors or (idx - anchors[-1][0]) >= 8:
                tok = _slug(rest.split("(")[0].split()[0].strip("\"'")) if rest else str(idx)
                kind = "imports" if kw in ("extends", "import", "include", "load") else ("function" if kw == "macro" else "block")
                anchors.append((idx, kind, f"{kw}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "WEB", anchors)


# ---------------------------------------------------------------------------
# 2. Autoconf/CMake/PkgConfig .in Templates & .make Makefiles (.in/.make, #988)
# ---------------------------------------------------------------------------
_MAKE_TGT_RX = re.compile(r"^([A-Za-z0-9_.$/%-]+)\s*:(?!=)")
_IN_SEC_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|#cmakedefine\w*\s+([A-Za-z0-9_]+)|(AC_[A-Z0-9_]+|AM_[A-Z0-9_]+)\s*\(|(def|function|class|subroutine|module)\s+([A-Za-z_][A-Za-z0-9_]*))")


def extract_autoconf_in_make_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "in"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("# ", "##", "/*", "//", "dnl ")):
            continue
        m_s = _IN_SEC_RX.match(ln)
        if m_s:
            if m_s.group(1):
                anchors.append((idx, "config", f"sec_{_slug(m_s.group(1))}", s))
            elif m_s.group(2):
                if not anchors or (idx - anchors[-1][0]) >= 8:
                    anchors.append((idx, "config", f"def_{_slug(m_s.group(2))}", s))
            elif m_s.group(3):
                anchors.append((idx, "function", f"ac_{_slug(m_s.group(3))}", s))
            elif m_s.group(4):
                anchors.append((idx, "class" if m_s.group(4) in ("class", "module") else "function", f"{m_s.group(4)}_{_slug(m_s.group(5))}", s))
            continue
        m_t = _MAKE_TGT_RX.match(ln)
        if m_t and not m_t.group(1).startswith(("http", "https")):
            anchors.append((idx, "function", f"tgt_{_slug(m_t.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "BUILD", anchors)


# ---------------------------------------------------------------------------
# 3. gEDA PCB Layouts & Silicon DRC/LVS/PEX Rule Decks (.pcb/.drc/.lvs/.pex/.rcx, #989)
# ---------------------------------------------------------------------------
_PCB_BLK_RX = re.compile(r"^\s*(PCB|Grid|Cursor|Thermal|DRC|Flags|Groups|Styles|Symbol|Via|Element|Layer|NetList|Net)\s*[\[\(]")
_DRC_RULE_RX = re.compile(r"^\s*(?:(LAYER|CONNECT|DEVICE|INCLUDE|LAYOUT|DRC|LVS)\b\s*([^\s{]*)|([A-Za-z_][A-Za-z0-9_.-]*)\s*\{)")


def extract_geda_pcb_drc_lvs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "pcb"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "//", "/*", ";")):
            continue
        if ext == ".pcb":
            m = _PCB_BLK_RX.match(ln)
            if m and (m.group(1) in ("PCB", "Element", "Layer", "NetList") or not anchors or (idx - anchors[-1][0]) >= 10):
                anchors.append((idx, "class" if m.group(1) in ("PCB", "Layer", "NetList") else "block", f"{m.group(1).lower()}_L{idx}", s))
            continue
        m_d = _DRC_RULE_RX.match(ln)
        if m_d:
            if m_d.group(3):
                anchors.append((idx, "function", f"rule_{_slug(m_d.group(3))}", s))
            else:
                kw, arg = m_d.group(1), m_d.group(2)
                if kw in ("INCLUDE", "DEVICE", "CONNECT") or not anchors or (idx - anchors[-1][0]) >= 8:
                    anchors.append((idx, "imports" if kw == "INCLUDE" else "config", f"{kw.lower()}_{_slug(arg or str(idx))}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 4. R Standalone Scripts & RStudio Presentations (.rscript/.rpres, #990)
# ---------------------------------------------------------------------------
_RS_FN_RX = re.compile(r"^\s*([A-Za-z.][A-Za-z0-9_.]*)\s*(?:<-|=)\s*function\s*\(")
_RS_LIB_RX = re.compile(r"^\s*(library|require|source)\s*\(([^)]+)\)")
_RPRES_HDR_RX = re.compile(r"^={3,}\s*$")


def extract_rscript_rpres_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "rscript"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".rpres" and idx >= 2 and _RPRES_HDR_RX.match(ln):
            title = lines[idx - 2].strip()
            if title:
                anchors.append((idx - 1, "class", f"slide_{_slug(title)}", title))
            continue
        m_l = _RS_LIB_RX.match(ln)
        if m_l and (not anchors or (idx - anchors[-1][0]) >= 10):
            anchors.append((idx, "imports", f"{m_l.group(1)}_{_slug(m_l.group(2))}", s))
            continue
        m_f = _RS_FN_RX.match(ln)
        if m_f:
            anchors.append((idx, "function", f"fn_{_slug(m_f.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 5. XBEL XML Bookmarks & SAMI Subtitles (.xbel/.sami, #991)
# ---------------------------------------------------------------------------
_XBEL_TAG_RX = re.compile(r"^\s*<(xbel|folder|bookmark|separator)\b([^>]*)>", re.IGNORECASE)
_SAMI_SYNC_RX = re.compile(r"^\s*<(HEAD|BODY|STYLE|SYNC)\b([^>]*)", re.IGNORECASE)


def extract_xbel_sami_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "xbel"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("<!--"):
            continue
        if ext == ".sami":
            m = _SAMI_SYNC_RX.match(ln)
            if m:
                tag = m.group(1).upper()
                if tag in ("HEAD", "BODY", "STYLE") or not anchors or (idx - anchors[-1][0]) >= 25:
                    anchors.append((idx, "class" if tag in ("HEAD", "BODY") else "block", f"{tag.lower()}_L{idx}", s))
            continue
        m_x = _XBEL_TAG_RX.match(ln)
        if m_x:
            tag = m_x.group(1).lower()
            if tag in ("xbel", "folder") or not anchors or (idx - anchors[-1][0]) >= 10:
                anchors.append((idx, "class" if tag in ("xbel", "folder") else "block", f"{tag}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "DATA", anchors)
