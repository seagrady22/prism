"""Prism Tier-215 zero-dependency skeleton extractors (#1057-#1061 -> 1,061 Universal Languages, Prism v26.2):
1. Unix Manpages Sections 4/6/9 (Devices, Games, Kernel) (.4/.6/.9, #1057)
2. RakuDoc/Pod6 & Doxygen/YARD/JSDoc Specs (.pod6/.rakudoc/.doxy/.yard/.jsdoc, #1058)
3. FlameGraph Folded Stacks, objdump/readelf & Perf (.folded/.flamegraph/.objdump/.readelf/.perf, #1059)
4. HTML Help Project/TOC/Index Specs (.hhp/.hhc/.hhk, #1060)
5. I18n/L10n Bundles, BIO NLP Tagging & PSV Tables (.i18n/.l10n/.bio/.psv, #1061)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "MAN_SEC469_SUFFIXES",
    "RAKUDOC_DOXY_YARD_SUFFIXES",
    "FLAMEGRAPH_OBJDUMP_PERF_SUFFIXES",
    "HTMLHELP_HHP_HHC_SUFFIXES",
    "I18N_BIO_PSV_SUFFIXES",
    "extract_man_sec469_skeleton",
    "extract_rakudoc_doxy_yard_skeleton",
    "extract_flamegraph_objdump_perf_skeleton",
    "extract_htmlhelp_hhp_hhc_skeleton",
    "extract_i18n_bio_psv_skeleton",
]

MAN_SEC469_SUFFIXES: frozenset[str] = frozenset({
    ".4", ".6", ".9",
})

RAKUDOC_DOXY_YARD_SUFFIXES: frozenset[str] = frozenset({
    ".pod6", ".rakudoc", ".doxy", ".yard", ".jsdoc",
})

FLAMEGRAPH_OBJDUMP_PERF_SUFFIXES: frozenset[str] = frozenset({
    ".folded", ".flamegraph", ".objdump", ".readelf", ".perf",
})

HTMLHELP_HHP_HHC_SUFFIXES: frozenset[str] = frozenset({
    ".hhp", ".hhc", ".hhk",
})

I18N_BIO_PSV_SUFFIXES: frozenset[str] = frozenset({
    ".i18n", ".l10n", ".bio", ".psv",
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


_MAN_RX = re.compile(r"^\.(TH|Dt|SH|Sh|SS|Ss|Fn|Fo)\s+(.+)")
_POD6_RX = re.compile(r"^\s*(?:=(head[1-4]|begin|defn|TITLE|SUBTITLE)\s+(.+)|([A-Z][A-Z0-9_]{2,})\s*=|\*\s*@(param|return|class|function|module)\b)")
_PERF_RX = re.compile(r"^\s*(?:Disassembly of section\s+([^\s:]+):|[0-9a-fA-F]+\s+<([^>]+)>:|(ELF Header|Section Headers|Program Headers|Symbol table|Relocation section)\b)")
_HHP_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|<param\s+name=\"Name\"\s+value=\"([^\"]+)\")", re.I)
_I18N_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z0-9_.-]+)\s*[:=]\s*|\#\s*sent_id\s*=\s*(.+))")


def extract_man_sec469_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "man" + (os.path.splitext(path)[1].lower().lstrip(".") or "9")
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _MAN_RX.match(ln)
        if m:
            kw = m.group(1).lower()
            kind = "func" if kw in ("fn", "fo") else "block"
            anchors.append((i, kind, f"{kw}_{_slug(m.group(2)[:36])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_rakudoc_doxy_yard_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pod6"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _POD6_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(1).lower()}_{_slug(m.group(2)[:36])}", ln))
            elif m.group(3):
                anchors.append((i, "const", f"opt_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "doc", f"tag_{m.group(4)}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_flamegraph_objdump_perf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "perf"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PERF_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"sym_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"elf_{_slug(m.group(3))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_htmlhelp_hhp_hhc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "hhp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _HHP_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or f"sec_L{i}"
            anchors.append((i, "block", f"hh_{_slug(nm[:36])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_i18n_bio_psv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "i18n"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if ext in ("bio", "psv") and i == 1 and "|" in ln:
            anchors.append((1, "block", "header_cols", ln))
            continue
        m = _I18N_RX.match(ln)
        if m and ext in ("i18n", "l10n"):
            nm = m.group(1) or m.group(2) or m.group(3)
            if nm and (i == 1 or m.group(1) or len(anchors) < 40):
                anchors.append((i, "block" if m.group(1) else "const", f"k_{_slug(nm[:36])}", ln))
        elif m and m.group(3):
            anchors.append((i, "block", f"sent_{_slug(m.group(3)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
