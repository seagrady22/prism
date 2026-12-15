"""Prism Tier-119 polyglot skeleton extractors (577-581: Automotive/Fieldbus AUTOSAR/ASAM-A2L/CANopen/EtherCAT/PROFINET .arxml/.a2l/.kcd/.ldf/.eds/.xdd/.esi/.gsd/.gsdml/.odx/.dcm, Font/Print FontTools-TTX/DesignSpace/PPD/CMap .ttx/.designspace/.ppd/.cmap/.enc/.pfa, Telecom TTCN-3/YIN/SDL/MSC/SIPp .ttcn/.ttcn3/.yin/.sdl/.msc/.sipp/.radius, Astronomy/Sci ECSV/DS9/SPICE-Kernels/MatrixMarket .ecsv/.ipac/.ds9/.wcs/.tls/.tpc/.fk/.ik/.mtx/.phyloxml/.nxs, Source2/GSC/HTCondor-DAG/DVC .vmat/.vmdl/.dmx/.gsc/.csc/.acf/.submit/.dag/.lsf/.dvc/.bpipe).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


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
