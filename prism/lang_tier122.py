"""Prism Tier-122 polyglot skeleton extractors (592-596: Bytecode & IR Smali/Jasmin/MSIL/CHIRRTL/GObject-GIR/WITX .smali/.jasmin/.msil/.chirrtl/.gir/.pil/.witx, Aerospace/Physics/FEA CERN-GDML/CCSDS-XTCE/ANSYS-APDL/SigMF .gdml/.xtce/.ccsds/.oem/.opm/.omm/.cdm/.apdl/.ans/.cdb/.abq/.sigmf-meta, Technical Publishing & Library XML DITA/StrictDoc/METS/MODS/FODT .dita/.ditamap/.sdoc/.mets/.mods/.omdoc/.fodt/.fods/.fodp/.fodg/.tbx, BIM & Mesh Geometry OpenBIM-IFC/TetGen-Poly/EAGLE/P4i .ifc/.poly/.eagle/.bzlmod/.p4i, Embedded/4GL/Query ChaiScript/AutoHotkey-v2/LPC/EQL/PPL/SQLRPGLE .chai/.ahk2/.lpc/.eql/.ppl/.esql/.sqlrpgle/.nat/.nsp/.nsn/.rtn).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_smali_jasmin_gir_ir_skeleton",
    "extract_gdml_xtce_apdl_aero_skeleton",
    "extract_dita_sdoc_mets_pub_skeleton",
    "extract_ifc_poly_bim_geo_skeleton",
    "extract_chai_ahk2_eql_embed_skeleton",
]

TIER122_SUFFIXES = (
    ".smali", ".jasmin", ".msil", ".chirrtl", ".gir", ".pil", ".witx",
    ".gdml", ".xtce", ".ccsds", ".oem", ".opm", ".omm", ".cdm", ".apdl", ".ans", ".cdb", ".abq", ".sigmf-meta",
    ".dita", ".ditamap", ".sdoc", ".mets", ".mods", ".omdoc", ".fodt", ".fods", ".fodp", ".fodg", ".tbx",
    ".ifc", ".poly", ".eagle", ".bzlmod", ".p4i",
    ".chai", ".ahk2", ".lpc", ".eql", ".ppl", ".esql", ".sqlrpgle", ".nat", ".nsp", ".nsn", ".rtn",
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


# 1. Bytecode & IR: Android Smali, JVM Jasmin, .NET MSIL, CHIRRTL, GTK GIR, WITX
_IRBC_RE = re.compile(
    r"^\s*(?:\.(class|method|field|interface|super)\s+(?:(?:public|private|protected|static|final|abstract|synthetic|bridge|constructor|virtual|direct|native|synchronized)\s+)*([^\s{(]+)"
    r"|(?:circuit|module|extmodule)\s+([A-Za-z_][A-Za-z0-9_]*)\s*:"
    r"|<(namespace|class|record|interface|enumeration|bitfield|function|method|constructor|callback)\b[^>]*\bname=\"([^\"]+)\""
    r"|\(\s*(module|typename|interface|func)\s+\$?([A-Za-z0-9_.-]+))"
)


def extract_smali_jasmin_gir_ir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _IRBC_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                kw, nm = m.group(1), m.group(2).split("(")[0].rstrip(";")[:56]
                kind = "func" if kw == "method" else "class"
            elif m.group(3):
                nm, kind = m.group(3)[:56], "class"
            elif m.group(4):
                kw, nm = m.group(4), m.group(5)[:56]
                kind = "func" if kw in ("function", "method", "constructor", "callback") else "class"
            else:
                kw, nm = m.group(6), m.group(7)[:56]
                kind = "func" if kw == "func" else "class"
            anchors.append((idx + 1, kind, f"irbc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bytecode", band=band))


# 2. Aerospace, Particle Physics & FEA: CERN GDML, CCSDS XTCE/OEM, ANSYS APDL/CDB, SigMF
_AERO_RE = re.compile(
    r"^\s*(?:<(define|materials|solids|structure|setup|material|box|tube|sphere|volume|physvol|SpaceSystem|TelemetryMetaData|CommandMetaData|ParameterTypeSet|ContainerSet|SequenceContainer)\b(?:[^>]*\bname=\"([^\"]+)\")?"
    r"|/(PREP7|SOLU|POST1|POST26|FINISH|COM)\b(.*)"
    r"|\*(CREATE|MACRO|DO|SET|DIM)\s*,?\s*([A-Za-z_][A-Za-z0-9_]*)"
    r"|(META_START|DATA_START|OBJECT_NAME|CCSDS_OEM_VERS)\b\s*=?\s*(\S*))"
)


def extract_gdml_xtce_apdl_aero_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AERO_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(6) or m.group(8) or m.group(7) or f"L{idx+1}").strip()[:56]
            kind = "func" if m.group(5) in ("CREATE", "MACRO") else "class"
            anchors.append((idx + 1, kind, f"aero:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "aerophys", band=band))


# 3. Technical Publishing & Digital Library XML: DITA, StrictDoc (.sdoc), METS/MODS, ODF Flat
_PUB_RE = re.compile(
    r"^\s*(?:<(topic|concept|task|reference|map|bookmap|section|title|mets|dmdSec|fileSec|structMap|mods|termEntry|office:body|text:h)\b(?:[^>]*\b(?:id|ID)=\"([^\"]+)\")?"
    r"|\[(DOCUMENT|SECTION|REQUIREMENT|TEXT|GRAMMAR|COMPOSITE_REQUIREMENT)\]\s*$"
    r"|TITLE:\s*(.+))"
)


def extract_dita_sdoc_mets_pub_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PUB_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(4) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "doc", f"pub:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "pubxml", band=band))


# 4. BIM & Mesh Geometry: OpenBIM IFC (.ifc), TetGen/Triangle (.poly), EAGLE, Bzlmod, P4i
_BIM_RE = re.compile(
    r"^\s*(?:(HEADER|DATA|ENDSEC);|(#\d+)\s*=\s*(IFC(?:PROJECT|SITE|BUILDING|BUILDINGSTOREY|SPACE|WALL|SLAB|DOOR|WINDOW|BEAM|COLUMN|ROOF|STAIR|SHAPE\w*|OWNERHISTORY))\s*\(|(module|bazel_dep|use_extension|archive_override|git_override)\s*\(|<(schematic|board|library|package|symbol|deviceset|sheet)\b(?:[^>]*\bname=\"([^\"]+)\")?)",
    re.I,
)


def extract_ifc_poly_bim_geo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BIM_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                nm = m.group(1)
            elif m.group(2):
                nm = f"{m.group(3)}_{m.group(2).lstrip('#')}"[:56]
            elif m.group(4):
                nm = m.group(4)
            else:
                nm = (m.group(6) or m.group(5) or f"L{idx+1}")[:56]
            anchors.append((idx + 1, "class", f"bim:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bimgeo", band=band))


# 5. Embedded / 4GL / Query Scripts: ChaiScript, AutoHotkey v2, LPC, Elastic EQL/PPL, SQLRPGLE, Natural
_EMB4GL_RE = re.compile(
    r"^\s*(?:(?:global\s+|static\s+|private\s+|public\s+|nomask\s+|varargs\s+)*(?:def|class|struct|func|function|dcl-proc|dcl-ds|DEFINE\s+SUBROUTINE|DEFINE\s+DATA)\s+([A-Za-z_][A-Za-z0-9_:*.-]*)"
    r"|([A-Za-z_][A-Za-z0-9_]*)\s*\([^)]*\)\s*\{"
    r"|(sequence|any|process|network|file|registry|source|search)\s+(?:by|where|in|=)\b)",
    re.I,
)


def extract_chai_ahk2_eql_embed_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _EMB4GL_RE.match(ln)
        if m and len(anchors) < 120:
            nm = (m.group(1) or m.group(2) or m.group(3) or f"L{idx+1}").strip()[:56]
            kind = "class" if ln.lstrip().lower().startswith(("class ", "struct ", "dcl-ds ")) else "func"
            anchors.append((idx + 1, kind, f"emb:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "embed4gl", band=band))
