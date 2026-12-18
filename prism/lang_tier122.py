"""Prism Tier-122 polyglot skeleton extractors (592-596: Bytecode & IR Smali/Jasmin/MSIL/CHIRRTL/GObject-GIR/WITX .smali/.jasmin/.msil/.chirrtl/.gir/.pil/.witx, Aerospace/Physics/FEA CERN-GDML/CCSDS-XTCE/ANSYS-APDL/SigMF .gdml/.xtce/.ccsds/.oem/.opm/.omm/.cdm/.apdl/.ans/.cdb/.abq/.sigmf-meta, Technical Publishing & Library XML DITA/StrictDoc/METS/MODS/FODT .dita/.ditamap/.sdoc/.mets/.mods/.omdoc/.fodt/.fods/.fodp/.fodg/.tbx, BIM & Mesh Geometry OpenBIM-IFC/TetGen-Poly/EAGLE/P4i .ifc/.poly/.eagle/.bzlmod/.p4i, Embedded/4GL/Query ChaiScript/AutoHotkey-v2/LPC/EQL/PPL/SQLRPGLE .chai/.ahk2/.lpc/.eql/.ppl/.esql/.sqlrpgle/.nat/.nsp/.nsn/.rtn).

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
