"""Prism Tier-118 polyglot skeleton extractors (572-576: Threat Detection & Compliance YARA/Snort/Suricata/OVAL/XCCDF .yar/.yara/.snort/.suricata/.oval/.xccdf/.iptables, Bio Sequence Motifs HMMER/MEME/JASPAR/PHYLIP/Chain .hmm/.meme/.jaspar/.pfm/.pwm/.phylip/.axt/.chain, CartoCSS/GDAL-VRT/FEA-Nastran-DYNA .mss/.vrt/.qlr/.mapfile/.nas/.fem/.dyn/.unv, VFX MaterialX/RenderMan-SL/Valve-FGD/MoCap .mtlx/.sl/.fgd/.asf/.amc, Interactive Fiction Inform7/TADS/TJS & IBM-i DDS .i7x/.ni/.t3m/.tjs/.dds/.dspf/.prtf/.clist).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_yara_snort_oval_sec_skeleton",
    "extract_hmmer_meme_chain_bio_skeleton",
    "extract_cartocss_vrt_nastran_skeleton",
    "extract_materialx_renderman_fgd_skeleton",
    "extract_inform7_tjs_ibmi_dds_skeleton",
]

TIER118_SUFFIXES = (
    ".yar", ".yara", ".snort", ".suricata", ".oval", ".xccdf", ".iptables",
    ".hmm", ".meme", ".jaspar", ".pfm", ".pwm", ".phylip", ".axt", ".chain",
    ".mss", ".vrt", ".qlr", ".mapfile", ".nas", ".fem", ".dyn", ".unv",
    ".mtlx", ".sl", ".fgd", ".asf", ".amc",
    ".i7x", ".ni", ".t3m", ".tjs", ".dds", ".dspf", ".prtf", ".clist",
)


# 1. YARA / Snort / Suricata / OVAL / XCCDF / iptables (.yar, .yara, .snort, .suricata, .oval, .xccdf, .iptables)
_YARA_RE = re.compile(
    r"^\s*(?:(import|include)\s+\"([^\"]+)\"|(?:private\s+|global\s+)?rule\s+([A-Za-z_]\w*)|(alert|drop|reject|pass|log)\s+(\S+)|<(Rule|Group|Profile|Benchmark|definition|test|object|state)\b|\*([a-z]+)$|:([A-Z0-9_-]+)\s+)"
)


def extract_yara_snort_oval_sec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _YARA_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "imports", f"yar:{m.group(2)[:24]}", ln.strip()))
            elif m.group(3):
                anchors.append((idx + 1, "func", f"yar:{m.group(3)[:28]}", ln.strip()))
            elif m.group(4):
                if not anchors or idx + 1 - anchors[-1][0] >= 3:
                    anchors.append((idx + 1, "func", f"ids:{m.group(4)}:L{idx+1}", ln.strip()))
            else:
                nm = (m.group(6) or m.group(7) or m.group(8) or f"L{idx+1}")[:26]
                anchors.append((idx + 1, "class", f"sec:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "secrule", band=band))


# 2. HMMER / MEME / JASPAR / PHYLIP / UCSC Chain (.hmm, .meme, .jaspar, .pfm, .pwm, .phylip, .axt, .chain)
_BIO_RE = re.compile(
    r"^\s*(?:(HMMER3/\S+|NAME|MOTIF|chain)\s+(\S+)|>([A-Za-z0-9_.:-]+)|(HMM|letter-probability matrix|BACKGROUND)\b)"
)


def extract_hmmer_meme_chain_bio_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BIO_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}")[:26]
            anchors.append((idx + 1, "const", f"bio:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bioprof", band=band))


# 3. CartoCSS / GDAL VRT / MapServer / Nastran / LS-DYNA (.mss, .vrt, .qlr, .mapfile, .nas, .fem, .dyn, .unv)
_GIS_RE = re.compile(
    r"^\s*(?:([#.][A-Za-z0-9_-]+(?:\[[^\]]+\])?)\s*(?:,|\{)|<(VRTDataset|VRTRasterBand|OGRVRTLayer|OGRVRTDataSource|maplayer|layer-tree-group)\b|(MAP|LAYER|CLASS|STYLE|WEB|PROJECTION|BEGIN BULK|SUBCASE)\b|\*([A-Z][A-Z0-9_]{2,}))"
)


def extract_cartocss_vrt_nastran_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _GIS_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(2) or m.group(4)):
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}").lstrip("#.*")[:26]
            anchors.append((idx + 1, "class", f"gis:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "gisfea", band=band))


# 4. VFX MaterialX / RenderMan SL / Valve FGD / Acclaim MoCap (.mtlx, .sl, .fgd, .asf, .amc)
_VFX_RE = re.compile(
    r"^\s*(?:<(materialx|nodedef|nodegraph|implementation|surfacematerial|standard_surface|look|collection)\b|(?:surface|displacement|volume|light|imager|void|float|color|point|vector|normal)\s+([A-Za-z_]\w*)\s*\(|@(PointClass|SolidClass|BaseClass|NPCClass|FilterClass|KeyFrameClass|MoveClass|include)\b|:([a-z]+)$)"
)


def extract_materialx_renderman_fgd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _VFX_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}")[:26]
            kind = "func" if m.group(2) else "class"
            anchors.append((idx + 1, kind, f"vfx:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "vfx", band=band))


# 5. Interactive Fiction Inform 7 / TADS / KiriKiri TJS & IBM i DDS (.i7x, .ni, .t3m, .tjs, .dds, .dspf, .prtf, .clist)
_IF_RE = re.compile(
    r"^\s*(?:(Volume|Book|Part|Chapter|Section)\s+(.+)|(class|function|property)\s+([A-Za-z_]\w*)|(To\s+[^:]{2,50}):|A\s{9,14}R\s*([A-Za-z0-9_@#$-]+)|PROC\s+\d+)"
)


def extract_inform7_tjs_ibmi_dds_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _IF_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "doc", f"if:{m.group(1)}:{m.group(2).strip()[:20]}", ln.strip()))
            elif m.group(3):
                kind = "class" if m.group(3) == "class" else "func"
                anchors.append((idx + 1, kind, f"tjs:{m.group(4)[:26]}", ln.strip()))
            elif m.group(5):
                anchors.append((idx + 1, "func", f"if:{m.group(5)[:26]}", ln.strip()))
            else:
                nm = (m.group(6) or f"L{idx+1}")[:24]
                anchors.append((idx + 1, "class", f"dds:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ifdds", band=band))
