"""Prism Tier-228 zero-dependency skeleton extractors (#1122-#1126 -> 1,126 Universal Languages, Prism v27.5):
1. ASIC STA Timing & Magic VLSI Tech Specs (.aocv/.pocv/.lvf/.tech/.rsim/.tmax/.atpg/.fdo/.udo, #1122)
2. Seismology IRIS RESP, PoleZero & Hypocenter Specs (.resp/.pz/.pha/.hypo/.bln/.vel, #1123)
3. HSPICE Measurement & Circuit Sim Tables (.mt0/.ms0/.tr0/.ac0/.dc0/.sw0/.ic0/.pa0/.st0/.lis, #1124)
4. DokuWiki, Trac, Weave.jl & Typst Alt-Ext Docs (.doku/.trac/.jlmd/.texw/.typst, #1125)
5. JMeter JTL, Adobe F4M & Karaoke KRC Specs (.jtl/.f4m/.krc/.vermap/.abidiff, #1126)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ASIC_STA_MAGIC_SUFFIXES",
    "SEISMO_IRIS_RESP_SUFFIXES",
    "HSPICE_MEAS_TBL_SUFFIXES",
    "DOKU_TRAC_WEAVE_SUFFIXES",
    "JTL_F4M_ABIDIFF_SUFFIXES",
    "extract_asic_sta_magic_skeleton",
    "extract_seismo_iris_resp_skeleton",
    "extract_hspice_meas_tbl_skeleton",
    "extract_doku_trac_weave_skeleton",
    "extract_jtl_f4m_abidiff_skeleton",
]

ASIC_STA_MAGIC_SUFFIXES: frozenset[str] = frozenset({
    ".aocv", ".pocv", ".lvf", ".tech", ".rsim", ".tmax", ".atpg", ".fdo", ".udo",
})

SEISMO_IRIS_RESP_SUFFIXES: frozenset[str] = frozenset({
    ".resp", ".pz", ".pha", ".hypo", ".bln", ".vel",
})

HSPICE_MEAS_TBL_SUFFIXES: frozenset[str] = frozenset({
    ".mt0", ".ms0", ".tr0", ".ac0", ".dc0", ".sw0", ".ic0", ".pa0", ".st0", ".lis",
})

DOKU_TRAC_WEAVE_SUFFIXES: frozenset[str] = frozenset({
    ".doku", ".trac", ".jlmd", ".texw", ".typst",
})

JTL_F4M_ABIDIFF_SUFFIXES: frozenset[str] = frozenset({
    ".jtl", ".f4m", ".krc", ".vermap", ".abidiff",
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


_STA_RX = re.compile(r"^\s*(?:(tech|planes|types|contact|styles|compose|connect|cifoutput|cifinput|mzrouter|drc|extract|wiring|router|plot|end)\s*$|(object_spec|derate_type|rf_type|delay_type|path_type|depth|table)\s*:\s*(.+)|(vcom|vlog|vsim|run|add\s+wave)\b)")
_SEI_RX = re.compile(r"^\s*(?:(B050F\d+|B052F\d+|B053F\d+|B058F\d+)\s+|(ZEROS|POLES|CONSTANT)\b|#\s+(\d{4}\s+\d+\s+\d+))")
_HSP_RX = re.compile(r"^\s*(?:(\$DATA1|TITLE|alter#|\*{4,}\s+([A-Za-z0-9_ -]+))|^\.TITLE\s+(.+))", re.I)
_DOC_RX = re.compile(r"^\s*(?:(={2,6})\s*([^=]+?)\s*\1|(#{1,4})\s+(.+)|#let\s+([A-Za-z_][A-Za-z0-9_-]*)|\\(?:section|subsection|chapter)\{([^}]+)\})")
_JTL_RX = re.compile(r"^\s*(?:<(manifest|media|bootstrapInfo|httpSample|sample)\b|([A-Za-z_][A-Za-z0-9_.-]*)\s*\{\s*$|(?:Functions|Variables|Types)\s+changes\s+summary:|(timeStamp,elapsed))")


def extract_asic_sta_magic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "tech"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _STA_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{m.group(1).lower()}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "const", f"{m.group(2)}_{_slug(m.group(3)[:20])}", ln))
            else:
                anchors.append((i, "func", f"sim_{_slug(m.group(4))}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_seismo_iris_resp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "resp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _SEI_RX.match(ln)
        if m:
            tok = m.group(1) or m.group(2) or f"ev_{_slug(m.group(3))}"
            anchors.append((i, "block", f"sei_{tok.lower()}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_hspice_meas_tbl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mt0"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 40 and (i - anchors[-1][0]) < 120:
            continue
        m = _HSP_RX.match(ln)
        if m:
            tok = m.group(2) or m.group(3) or m.group(1) or "sec"
            anchors.append((i, "block", f"sp_{_slug(tok[:28].lower())}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_doku_trac_weave_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "doku"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 50 and (i - anchors[-1][0]) < 120:
            continue
        m = _DOC_RX.match(ln)
        if m:
            if m.group(2):
                anchors.append((i, "block", f"h_{_slug(m.group(2)[:32])}", ln))
            elif m.group(4):
                anchors.append((i, "block", f"h_{_slug(m.group(4)[:32])}", ln))
            elif m.group(5):
                anchors.append((i, "func", f"let_{_slug(m.group(5))}", ln))
            else:
                anchors.append((i, "block", f"sec_{_slug(m.group(6)[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_jtl_f4m_abidiff_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jtl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _JTL_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"xml_{m.group(1).lower()}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"ver_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"hdr_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
