"""Prism Tier-133 polyglot skeleton extractors (647-651: GameBoy-RGBDS/NESASM/65816/ARM Retro Assemblers .rgbasm/.rgbinc/.gbz80/.nesasm/.asm6/.65c02/.65816/.armasm, Beancount Plain-Text Accounting & Financial FpML/BAI2/NACHA .bean/.fpml/.bai2/.nacha/.ach, FPGA SoC Hardware Handoff Xilinx-HWH/Intel-Qsys/Lattice-LDC/Gowin-GAO .hwh/.qsys/.sopcinfo/.ipx/.ldc/.prf/.gao, Atomistic Extended-XYZ & GROMACS Force-Field Residue Topology .extxyz/.rtp/.ff/.hdb_gmx, Archival & Publishing XML EAD/ONIX/NewsML/NITF/UBL .ead/.onix/.nitf/.newsml/.ubl/.sitemap).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_rgbds_65816_retro_asm_skeleton",
    "extract_beancount_fpml_finance_skeleton",
    "extract_fpga_hwh_qsys_soc_skeleton",
    "extract_extxyz_gromacs_rtp_chem_skeleton",
    "extract_ead_onix_ubl_archive_xml_skeleton",
]

TIER133_SUFFIXES = (
    ".rgbasm", ".rgbinc", ".gbz80", ".nesasm", ".asm6", ".65c02", ".65816", ".armasm",
    ".bean", ".fpml", ".bai2", ".nacha", ".ach",
    ".hwh", ".qsys", ".sopcinfo", ".ipx", ".ldc", ".prf", ".gao",
    ".extxyz", ".rtp", ".ff", ".hdb_gmx",
    ".ead", ".onix", ".nitf", ".newsml", ".ubl", ".sitemap",
)


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 647: Game Boy RGBDS, NESASM, 65816 & ARM Retro Assemblers (.rgbasm/.rgbinc/.gbz80/.nesasm/.asm6/.65c02/.65816/.armasm)
_RETRO_ASM_RE = re.compile(
    r"^(?:"
    r"\s*(?:SECTION|MACRO|EXPORT|GLOBAL|PROC|AREA|STRUCT|RSRESET)\s+[\"']?([A-Za-z0-9_ .:-]+?)[\"']?(?:,|$|\s*;)"
    r"|([A-Za-z_][A-Za-z0-9_.]*):{1,2}\s*(?:;.*)?$"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s+(?:MACRO|EQU|PROC|SET)\b"
    r")",
    re.IGNORECASE,
)


def extract_rgbds_65816_retro_asm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "//", "*", "#")):
            continue
        m = _RETRO_ASM_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(3) or f"L{idx}"
            kind = "class" if st.upper().startswith(("SECTION", "AREA", "STRUCT")) else "function"
            anchors.append((idx, kind, f"asm:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "retro_asm", band=band))


# 648: Beancount Plain-Text Accounting & Financial FpML/BAI2/NACHA (.bean/.fpml/.bai2/.nacha/.ach)
_FIN_BEAN_RE = re.compile(
    r"^(?:"
    r"(\d{4}-\d{2}-\d{2})\s+(open|close|commodity|balance|pad|event|price|note|document|query|custom|\*|!)\s+([^\n;]*)"
    r"|(option|plugin|include|pushtag|poptag)\s+\"([^\"]+)\""
    r"|\s*<(?:FpML|trade|tradeHeader|swap|fxSingleLeg|party|valuationDocument)\b(?:[^>]*(?:id|href)=\"([^\"]+)\")?"
    r")",
    re.IGNORECASE,
)


def extract_beancount_fpml_finance_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "#", "*", "<!--")):
            continue
        m = _FIN_BEAN_RE.match(ln)
        if m:
            if m.group(1):
                if anchors and idx - anchors[-1][0] < 3 and m.group(2) in ("*", "!", "price"):
                    continue
                tag = f"{m.group(1)}_{m.group(2)}"
                anchors.append((idx, "function", f"bean:{_clean_ident(tag)}", st))
            elif m.group(4):
                anchors.append((idx, "const", f"opt:{_clean_ident(m.group(5) or m.group(4))}", st))
            else:
                nm = m.group(6) or st.lstrip("<").split()[0].rstrip(">/")
                anchors.append((idx, "class", f"fpml:{_clean_ident(nm)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "fin_bean", band=band))


# 649: FPGA SoC Hardware Handoff Xilinx-HWH/Intel-Qsys/Lattice-LDC/Gowin-GAO (.hwh/.qsys/.sopcinfo/.ipx/.ldc/.prf/.gao)
_FPGA_SOC_RE = re.compile(
    r"^\s*(?:"
    r"<(?:SYSTEMINFO|MODULE|MEMRANGE|MEMORYMAP|PORT|BUSINTERFACE|COMPONENT|module|connection|interface|GAO_CONFIG|Core)\b[^>]*?(?:INSTANCE|NAME|name|MODTYPE|kind|start)=\"([^\"]+)\""
    r"|(?:create_clock|create_generated_clock|set_clock_groups|ldc_set_location|LOCATE\s+COMP|FREQUENCY\s+PORT)\s+([^\n;#]+)"
    r")"
)


def extract_fpga_hwh_qsys_soc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "#", "//")):
            continue
        m = _FPGA_SOC_RE.match(ln)
        if m:
            if anchors and idx - anchors[-1][0] < 4:
                continue
            raw = m.group(1) or m.group(2) or f"L{idx}"
            anchors.append((idx, "class", f"soc:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "fpga_soc", band=band))


# 650: Atomistic Extended-XYZ & GROMACS Force-Field Residue Topology (.extxyz/.rtp/.ff/.hdb_gmx)
_CHEM_XYZ_RE = re.compile(
    r"^\s*(?:"
    r"\[\s*([A-Za-z0-9_+-]{1,40})\s*\]"
    r"|Lattice=\"([^\"]+)\""
    r"|(\d+)\s*$"
    r")"
)


def extract_extxyz_gromacs_rtp_chem_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith((";", "#")):
            continue
        m = _CHEM_XYZ_RE.match(ln)
        if m:
            if m.group(1):
                anchors.append((idx, "class", f"rtp:{_clean_ident(m.group(1))}", st))
            elif m.group(2):
                anchors.append((idx, "class", f"xyz:frame_L{idx}", st))
            elif m.group(3) and idx < len(lines) and "Lattice=" in lines[idx]:
                anchors.append((idx, "class", f"xyz:atoms_{m.group(3)}_L{idx}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "chem_topo", band=band))


# 651: Archival & Publishing XML Standards EAD/ONIX/NewsML/NITF/UBL (.ead/.onix/.nitf/.newsml/.ubl/.sitemap)
_ARCH_XML_RE = re.compile(
    r"^\s*<(?:ead|archdesc|dsc|c0[1-6]|did|ONIXMessage|Product|DescriptiveDetail|newsMessage|newsItem|nitf|body|Invoice|Order|urlset|sitemapindex|url)\b(?:[^>]*(?:id|ID|level|guid)=\"([^\"]+)\")?"
)


def extract_ead_onix_ubl_archive_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _ARCH_XML_RE.match(ln)
        if m:
            if anchors and idx - anchors[-1][0] < 3:
                continue
            tag = st.lstrip("<").split()[0].rstrip(">/")
            nm = m.group(1) or f"{tag}_L{idx}"
            anchors.append((idx, "class", f"xml:{_clean_ident(nm)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "arch_xml", band=band))
