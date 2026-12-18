"""Prism Tier-119 polyglot skeleton extractors (577-581: Automotive/Fieldbus AUTOSAR/ASAM-A2L/CANopen/EtherCAT/PROFINET .arxml/.a2l/.kcd/.ldf/.eds/.xdd/.esi/.gsd/.gsdml/.odx/.dcm, Font/Print FontTools-TTX/DesignSpace/PPD/CMap .ttx/.designspace/.ppd/.cmap/.enc/.pfa, Telecom TTCN-3/YIN/SDL/MSC/SIPp .ttcn/.ttcn3/.yin/.sdl/.msc/.sipp/.radius, Astronomy/Sci ECSV/DS9/SPICE-Kernels/MatrixMarket .ecsv/.ipac/.ds9/.wcs/.tls/.tpc/.fk/.ik/.mtx/.phyloxml/.nxs, Source2/GSC/HTCondor-DAG/DVC .vmat/.vmdl/.dmx/.gsc/.csc/.acf/.submit/.dag/.lsf/.dvc/.bpipe).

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
    "extract_autosar_a2l_fieldbus_skeleton",
    "extract_ttx_designspace_ppd_skeleton",
    "extract_ttcn3_yin_sdl_telecom_skeleton",
    "extract_ecsv_spice_mtx_astro_skeleton",
    "extract_source2_gsc_condor_dvc_skeleton",
]

TIER119_SUFFIXES = (
    ".arxml", ".a2l", ".kcd", ".ldf", ".eds", ".xdd", ".esi", ".gsd", ".gsdml", ".odx", ".dcm",
    ".ttx", ".designspace", ".ppd", ".cmap", ".enc", ".pfa",
    ".ttcn", ".ttcn3", ".yin", ".sdl", ".msc", ".sipp", ".radius",
    ".ecsv", ".ipac", ".ds9", ".wcs", ".tls", ".tpc", ".fk", ".ik", ".mtx", ".phyloxml", ".nxs",
    ".vmat", ".vmdl", ".dmx", ".gsc", ".csc", ".acf", ".submit", ".dag", ".lsf", ".dvc", ".bpipe",
)


# 1. Automotive & Industrial Fieldbus (.arxml, .a2l, .kcd, .ldf, .eds, .xdd, .esi, .gsd, .gsdml, .odx, .dcm)
_AUTO_RE = re.compile(
    r"^\s*(?:/begin\s+([A-Z0-9_]+)(?:\s+(\S+))?|<(AUTOSAR|AR-PACKAGE|ELEMENTS|SW-COMPONENT-TYPE|ECU-INSTANCE|NetworkDefinition|Bus|Message|EtherCATInfo|Device|ISO15745Profile|ODX|DIAG-LAYER)\b|\[([A-Za-z0-9_ .-]+)\]|(FESTWERT|KENNLINIE|KENNFELD|GRUPPENKENNLINIE|Nodes|Signals|Frames|Schedule_tables)\b)"
)


def extract_autosar_a2l_fieldbus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AUTO_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}").strip('"')[:56]
            anchors.append((idx + 1, "class", f"bus:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "fieldbus", band=band))


# 2. FontTools TTX / DesignSpace / PPD / CMap / PostScript (.ttx, .designspace, .ppd, .cmap, .enc, .pfa)
_FNT_RE = re.compile(
    r"^\s*(?:<(ttFont|GlyphOrder|head|hhea|maxp|OS_2|hmtx|cmap|name|post|CFF|glyf|GSUB|GPOS|designspace|axes|sources|instances|rules)\b|\*(OpenUI|OpenGroup|PageSize|InputSlot|Default[A-Za-z0-9]+|Font|NickName)\b|(begincmap|begincodespacerange|beginbfchar|beginbfrange|/[A-Za-z0-9_.-]+\s+\[))"
)


def extract_ttx_designspace_ppd_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _FNT_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(3) or f"L{idx+1}").strip("/ [")[:56]
            anchors.append((idx + 1, "class", f"fnt:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "fontcfg", band=band))


# 3. Telecom TTCN-3 / YANG-YIN / SDL / MSC / SIPp (.ttcn, .ttcn3, .yin, .sdl, .msc, .sipp, .radius)
_TEL_RE = re.compile(
    r"^\s*(?:(import\s+from)\s+([A-Za-z_]\w*)|(module|type|template|function|testcase|altstep|control|component|port|group|system|block|process|procedure|msc)\s+([A-Za-z_]\w*)|<(module|container|list|leaf|rpc|grouping|scenario|send|recv|pause)\b)"
)


def extract_ttcn3_yin_sdl_telecom_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _TEL_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "imports", f"tel:{m.group(2)[:56]}", ln.strip()))
            elif m.group(3):
                kw, nm = m.group(3), m.group(4)[:56]
                kind = "func" if kw in ("function", "testcase", "altstep", "procedure", "control") else "class"
                anchors.append((idx + 1, kind, f"tel:{nm}", ln.strip()))
            else:
                anchors.append((idx + 1, "class", f"tel:{m.group(5)[:56]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "telecom", band=band))


# 4. Astronomy ECSV / DS9 / NASA SPICE Kernels & MatrixMarket (.ecsv, .ipac, .ds9, .wcs, .tls, .tpc, .fk, .ik, .mtx, .phyloxml, .nxs)
_AST_RE = re.compile(
    r"^\s*(?:%%(MatrixMarket)\s+(.+)|#\s*%(ECSV)\s+|\\begindata|\\begintext|(BEGIN\s+[A-Z]+);|<(phyloxml|phylogeny|clade)\b|(global|fk5|icrs|image|physical)\b)"
)


def extract_ecsv_spice_mtx_astro_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AST_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(3) or m.group(4) or m.group(5) or m.group(6) or ln.strip().lstrip("\\"))[:56]
            anchors.append((idx + 1, "const", f"sci:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "astrosci", band=band))


# 5. Source2 / Call of Duty GSC / HTCondor DAG / DVC / Bpipe (.vmat, .vmdl, .dmx, .gsc, .csc, .acf, .submit, .dag, .lsf, .dvc, .bpipe)
_SRC2_RE = re.compile(
    r"^\s*(?:([A-Za-z_]\w*)\s*\([^)]*\)\s*\{?|\"([A-Za-z0-9_ -]{2,30})\"\s*$|^(JOB|VARS|PARENT|SCRIPT|RETRY|SUBDAG|executable|universe|queue|outs|deps|stages|Layer0|m_sShader)\b|#BSUB\s+-(\w+))"
)


def extract_source2_gsc_condor_dvc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SRC2_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}").strip()[:56]
            kind = "func" if m.group(1) else "class"
            anchors.append((idx + 1, kind, f"s2:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "src2dag", band=band))
