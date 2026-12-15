"""Prism Tier-129 polyglot skeleton extractors (627-631: Threat-Intel/ClamAV/Osquery .sigma/.osquery/.ndb/.ldb/.hdb/.ioc/.stix/.misp/.openioc/.ftm/.attck, CFD/Chemkin/Geochemistry/Namelist .su2/.rea/.nek/.foam/.cti/.chem/.mech/.therm/.trans/.pqi/.phrq/.phreeqc/.mfix/.nml/.namelist, EAGLE-ULP/KiCad-DRU/Gerber-Job/Netlist .gbrjob/.ulp/.sym/.footprint/.netlist/.bxl/.ipc/.odb/.pnp/.kicad_wks/.kicad_dru, Declarative Diagrams Vega-Lite/Nomnoml/MSCGen/BlockDiag .vl/.vg/.vegalite/.graphviz/.nomnoml/.ditaa/.mscgen/.seqdiag/.blockdiag/.nwdiag/.actdiag, Statecharts & MDE W3C-SCXML/BehaviorTree/ArchiMate/ATL/QVT-O/Epsilon .scxml/.btproj/.archimate/.xpdl/.atl/.qvto/.eol/.etl/.evl).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
