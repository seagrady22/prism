"""Prism Tier-212 zero-dependency skeleton extractors (#1042-#1046 -> 1,046 Universal Languages, Prism v25.9):
1. VHDL Component Instantiation Templates (.vhi/.vha, #1042)
2. Pfam Protein-Family Seed Alignments (.pfam, #1043)
3. GOLD Parser & JFlex Lexical Grammar Specs (.gold/.jf, #1044)
4. GNU COBOL Full-Extension & Itk Megawidgets (.cobol/.itk, #1045)
5. AAFigure ASCII Diagrams, MetaPost TeX & Changelogs (.aafigure/.mpx/.changelog, #1046)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "VHDL_INST_TEMPLATE_SUFFIXES",
    "PFAM_ALIGNMENT_SUFFIXES",
    "GOLD_JFLEX_GRAMMAR_SUFFIXES",
    "COBOL_ITK_SUFFIXES",
    "AAFIG_MPX_CHANGELOG_SUFFIXES",
    "extract_vhdl_inst_template_skeleton",
    "extract_pfam_alignment_skeleton",
    "extract_gold_jflex_grammar_skeleton",
    "extract_cobol_itk_skeleton",
    "extract_aafig_mpx_changelog_skeleton",
]

VHDL_INST_TEMPLATE_SUFFIXES: frozenset[str] = frozenset({
    ".vhi", ".vha",
})

PFAM_ALIGNMENT_SUFFIXES: frozenset[str] = frozenset({
    ".pfam",
})

GOLD_JFLEX_GRAMMAR_SUFFIXES: frozenset[str] = frozenset({
    ".gold", ".jf",
})

COBOL_ITK_SUFFIXES: frozenset[str] = frozenset({
    ".cobol", ".itk",
})

AAFIG_MPX_CHANGELOG_SUFFIXES: frozenset[str] = frozenset({
    ".aafigure", ".mpx", ".changelog",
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


_VHI_RX = re.compile(
    r"^\s*(?:(COMPONENT|ENTITY|ARCHITECTURE|PACKAGE)\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*:\s*([A-Za-z_]\w*)\s+(?:PORT|GENERIC)\s+MAP\b)",
    re.I,
)
_PFAM_RX = re.compile(r"^\s*(?:#=GF\s+(ID|AC|DE|AU|SE)\s+(.+)|//\s*$)")
_GOLD_RX = re.compile(
    r"^\s*(?:<([A-Za-z0-9_ -]+)>\s*::=|"
    r"%(class|unicode|public|state|xstate|init|eofval)\b\s*([^\n]*)|"
    r"([A-Za-z_]\w*)\s*=\s*[^\s=])"
)
_COBITK_RX = re.compile(
    r"^\s*(?:([A-Z0-9-]+)\s+(DIVISION|SECTION)\.|"
    r"(?:itcl::|itk::)?(class|body|method|proc|constructor|destructor)\s+([A-Za-z0-9_:-]+))",
    re.I,
)
_CLOG_RX = re.compile(
    r"^\s*(?:(#{1,3}\s+.+)|([0-9]{4}-[0-9]{2}-[0-9]{2}\s+.+)|(\[?v?[0-9]+\.[0-9]+[^\]]*\]?.*)|beginfig\s*\(([0-9]+)\))"
)


def extract_vhdl_inst_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vhi"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VHI_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "class", f"{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"inst_{_slug(m.group(3))}_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_pfam_alignment_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _PFAM_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"gf_{m.group(1).lower()}_{_slug(m.group(2))}", ln))
            else:
                anchors.append((i, "block", f"rec_end_L{i}", ln))
    return _anchors_to_events(lines, path, "pfam", anchors, band)


def extract_gold_jflex_grammar_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gold"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GOLD_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "func", f"prod_{_slug(m.group(1))}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"dir_{m.group(2)}_L{i}", ln))
            else:
                anchors.append((i, "const", f"tok_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cobol_itk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cobol"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _COBITK_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"{m.group(2).lower()}_{_slug(m.group(1))}", ln))
            else:
                kind = "class" if m.group(3).lower() == "class" else "func"
                anchors.append((i, kind, f"{m.group(3).lower()}_{_slug(m.group(4))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_aafig_mpx_changelog_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "changelog"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CLOG_RX.match(ln)
        if m:
            if m.group(4):
                anchors.append((i, "block", f"fig_{m.group(4)}", ln))
            else:
                txt = m.group(1) or m.group(2) or m.group(3) or f"sec_L{i}"
                anchors.append((i, "block", f"rel_{_slug(txt[:32])}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
