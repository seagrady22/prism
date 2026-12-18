"""Prism Tier-129 polyglot skeleton extractors (627-631: Threat-Intel/ClamAV/Osquery .sigma/.osquery/.ndb/.ldb/.hdb/.ioc/.stix/.misp/.openioc/.ftm/.attck, CFD/Chemkin/Geochemistry/Namelist .su2/.rea/.nek/.foam/.cti/.chem/.mech/.therm/.trans/.pqi/.phrq/.phreeqc/.mfix/.nml/.namelist, EAGLE-ULP/KiCad-DRU/Gerber-Job/Netlist .gbrjob/.ulp/.sym/.footprint/.netlist/.bxl/.ipc/.odb/.pnp/.kicad_wks/.kicad_dru, Declarative Diagrams Vega-Lite/Nomnoml/MSCGen/BlockDiag .vl/.vg/.vegalite/.graphviz/.nomnoml/.ditaa/.mscgen/.seqdiag/.blockdiag/.nwdiag/.actdiag, Statecharts & MDE W3C-SCXML/BehaviorTree/ArchiMate/ATL/QVT-O/Epsilon .scxml/.btproj/.archimate/.xpdl/.atl/.qvto/.eol/.etl/.evl).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_sigma_osquery_clamav_intel_skeleton",
    "extract_cfd_chemkin_nml_deck_skeleton",
    "extract_eagle_ulp_kicad_dru_eda_skeleton",
    "extract_vegalite_mscgen_blockdiag_viz_skeleton",
    "extract_scxml_btproj_mde_statechart_skeleton",
]

TIER129_SUFFIXES = (
    ".sigma", ".osquery", ".ndb", ".ldb", ".hdb", ".ioc", ".stix", ".misp", ".openioc", ".ftm", ".attck",
    ".su2", ".rea", ".nek", ".foam", ".cti", ".chem", ".mech", ".therm", ".trans", ".pqi", ".phrq", ".phreeqc", ".mfix", ".nml", ".namelist",
    ".gbrjob", ".ulp", ".sym", ".footprint", ".netlist", ".bxl", ".ipc", ".odb", ".pnp", ".kicad_wks", ".kicad_dru",
    ".vl", ".vg", ".vegalite", ".graphviz", ".nomnoml", ".ditaa", ".mscgen", ".seqdiag", ".blockdiag", ".nwdiag", ".actdiag",
    ".scxml", ".btproj", ".archimate", ".xpdl", ".atl", ".qvto", ".eol", ".etl", ".evl",
)


# 627: Threat-Intel, ClamAV Signatures & Osquery Packs (.sigma/.osquery/.ndb/.ldb/.hdb/.ioc/.stix/.misp/.openioc/.ftm/.attck)
_SEC_INTEL_RE = re.compile(
    r"^\s*(?:"
    r"(?:title|id|name|rule|logsource|detection|condition|schedule|packs|queries)\s*:\s*[\"']?([^\n\"'#]+)"
    r"|\"(queries|packs|objects|indicators|Event|Attribute|signature|name|id|type)\"\s*:"
    r"|<(?:ioc|Indicator|IndicatorItem|definition)\b[^>]*(?:id|name)=\"([^\"]+)\""
    r"|([A-Za-z0-9_.-]{3,64}):(?:[0-9*]+:|Engine:)"
    r")",
    re.IGNORECASE,
)


def extract_sigma_osquery_clamav_intel_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", "<!--")):
            continue
        m = _SEC_INTEL_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx}"
            kind = "class" if st.startswith(("<", '"')) else "function"
            anchors.append((idx, kind, f"sec:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "sec_intel", band=band))


# 628: CFD, Chemkin, Geochemistry & Fortran Namelist Decks (.su2/.rea/.nek/.foam/.cti/.chem/.mech/.therm/.trans/.pqi/.phrq/.phreeqc/.mfix/.nml/.namelist)
_CFD_NML_RE = re.compile(
    r"^\s*(?:"
    r"&([A-Za-z_][A-Za-z0-9_]*)"
    r"|(ELEMENTS|SPECIES|THERMO|REACTIONS|TRANSPORT|SOLUTION|EQUILIBRIUM_PHASES|KINETICS|RATES|SURFACE|SELECTED_OUTPUT|USER_PUNCH|END)\b(?:\s+([A-Za-z0-9_.-]+))?"
    r"|(?:ideal_gas|reaction|species|three_body_reaction|falloff_reaction|units|phase)\s*\(\s*name\s*=\s*['\"]([^'\"]+)['\"]"
    r"|([A-Z][A-Z0-9_]{3,40})\s*=\s*(\S.*)"
    r"|([A-Za-z_][A-Za-z0-9_.-]*)\s*\{\s*$"
    r")"
)


def extract_cfd_chemkin_nml_deck_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("!", "#", "%", "//", "/*")):
            continue
        m = _CFD_NML_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"nml:{_clean_ident(m.group(1))}", "class"
            elif m.group(2):
                sub = f"_{_clean_ident(m.group(3))}" if m.group(3) else ""
                label, kind = f"chem:{m.group(2).lower()}{sub}", "class"
            elif m.group(4):
                label, kind = f"cti:{_clean_ident(m.group(4))}", "function"
            elif m.group(5):
                if anchors and idx - anchors[-1][0] < 3:
                    continue
                label, kind = f"su2:{_clean_ident(m.group(5))}", "const"
            else:
                label, kind = f"foam:{_clean_ident(m.group(7) or f'L{idx}')}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "cfd_deck", band=band))


# 629: EAGLE ULP, KiCad Design Rules/Worksheet, Gerber Job & Netlist (.gbrjob/.ulp/.sym/.footprint/.netlist/.bxl/.ipc/.odb/.pnp/.kicad_wks/.kicad_dru)
_EDA_ULP_RE = re.compile(
    r"^\s*(?:"
    r"(?:void|int|real|string|char|UL_[A-Za-z0-9_]+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|\(\s*(rule|constraint|version|setup|tbtext|line|rect|polygon|pad|fp_text|symbol|net|comp|export)\b(?:\s+[\"']?([^\"'\s()]+))?"
    r"|\"(Header|GeneralSpecs|DesignRules|FilesAttributes|MaterialStackup)\"\s*:"
    r"|(?:PadStack|Pattern|Symbol|Component|SUBCKT|NET)\s+[\"']?([A-Za-z0-9_.-]+)"
    r")",
    re.IGNORECASE,
)


def extract_eagle_ulp_kicad_dru_eda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "#", ";", "/*")):
            continue
        m = _EDA_ULP_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"ulp:{_clean_ident(m.group(1))}", "function"
            elif m.group(2):
                name = m.group(3) or m.group(2)
                label, kind = f"dru:{_clean_ident(name)}", "class"
            elif m.group(4):
                label, kind = f"gbr:{_clean_ident(m.group(4))}", "class"
            else:
                label, kind = f"eda:{_clean_ident(m.group(5) or f'L{idx}')}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "eda_ulp", band=band))


# 630: Declarative Diagram & Visualization DSLs (.vl/.vg/.vegalite/.graphviz/.nomnoml/.ditaa/.mscgen/.seqdiag/.blockdiag/.nwdiag/.actdiag)
_VIZ_DSL_RE = re.compile(
    r"^\s*(?:"
    r"(blockdiag|seqdiag|nwdiag|actdiag|msc|digraph|graph|subgraph)\s*([A-Za-z0-9_\"'.-]*)\s*\{"
    r"|#([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(\S+)"
    r"|\[(?:<([A-Za-z_][A-Za-z0-9_-]*)>\s*)?([^\]|;\n]{1,50})"
    r"|\"(data|mark|encoding|layer|hconcat|vconcat|facet|repeat|transform|params|signals|scales|marks|axes)\"\s*:"
    r")",
    re.IGNORECASE,
)


def extract_vegalite_mscgen_blockdiag_viz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "<!--")):
            continue
        m = _VIZ_DSL_RE.match(ln)
        if m:
            if m.group(1):
                nm = _clean_ident(m.group(2) or m.group(1))
                label, kind = f"diag:{nm}", "class"
            elif m.group(3):
                label, kind = f"nom:{_clean_ident(m.group(3))}", "const"
            elif m.group(6):
                label, kind = f"node:{_clean_ident(m.group(6))}", "class"
            else:
                label, kind = f"vl:{_clean_ident(m.group(7) or f'L{idx}')}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "viz_dsl", band=band))


# 631: Statecharts, Behavior Trees & Model-Driven Engineering (.scxml/.btproj/.archimate/.xpdl/.atl/.qvto/.eol/.etl/.evl)
_SCXML_MDE_RE = re.compile(
    r"^\s*(?:"
    r"<(?:scxml|state|parallel|final|history|BehaviorTree|SubTree|TreeNodesModel|folder|element|WorkflowProcess|Activity)\b[^>]*(?:id|ID|name|Name)=\"([^\"]+)\""
    r"|(?:module|library|query|transformation|modeltype|mapping|helper|rule|lazy\s+rule|matched\s+rule|operation|context|pre|post)\s+(?:context\s+[A-Za-z0-9_!:]+\s+)?(?:def\s*:\s*)?([A-Za-z_][A-Za-z0-9_:]*)"
    r")",
    re.IGNORECASE,
)


def extract_scxml_btproj_mde_statechart_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "--", "//", "/*")):
            continue
        m = _SCXML_MDE_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"st:{_clean_ident(m.group(1))}", "class"
            else:
                label, kind = f"mde:{_clean_ident(m.group(2) or f'L{idx}')}", "function"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "scxml_mde", band=band))
