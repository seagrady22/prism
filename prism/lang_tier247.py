"""Prism HISTORIC Tier-247 zero-dependency skeleton extractors (#1217-#1221 -> 1,221 Universal Languages, Prism v29.4 · 24,000 OSS REPOS!!):
1. Foundry Nuke VFX Node-Graph & Premiere/DaVinci XML (.nuke/.prproj/.drp, #1217)
2. EnSight Case, Parallel VTK ImageData & VTK.js Scene Specs (.encas/.pvti/.vtkjs, #1218)
3. Polyglot Grammar & Parser-Combinator Specs (.textx/.javacc/.parsimonious/.pyparsing/.chumsky/.nom/.winnow, #1219)
4. Xilinx Vivado XCIX, Apple XCAssets & Snapcraft Metadata (.xcix/.xcassets/.snap, #1220)
5. NEURON Computational Neuroscience HOC, NeuroML2 & KEGG/TraML (.hoc/.nml2/.kegg/.traml, #1221)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_part as _anchors_to_events,
    append_anchor_dedup as _append_anchor,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "NUKE_VFX_NLE_SUFFIXES",
    "ENSIGHT_PVTI_VTKJS_SUFFIXES",
    "TEXTX_PARSER_COMB_SUFFIXES",
    "XCIX_XCASSETS_SNAP_SUFFIXES",
    "NEURON_HOC_NEUROML_SUFFIXES",
    "extract_nuke_vfx_nle_skeleton",
    "extract_ensight_pvti_vtkjs_skeleton",
    "extract_textx_parser_comb_skeleton",
    "extract_xcix_xcassets_snap_skeleton",
    "extract_neuron_hoc_neuroml_skeleton",
]

NUKE_VFX_NLE_SUFFIXES: frozenset[str] = frozenset({
    ".nuke", ".prproj", ".drp",
})

ENSIGHT_PVTI_VTKJS_SUFFIXES: frozenset[str] = frozenset({
    ".encas", ".pvti", ".vtkjs",
})

TEXTX_PARSER_COMB_SUFFIXES: frozenset[str] = frozenset({
    ".textx", ".javacc", ".parsimonious", ".pyparsing", ".chumsky", ".nom", ".winnow",
})

XCIX_XCASSETS_SNAP_SUFFIXES: frozenset[str] = frozenset({
    ".xcix", ".xcassets", ".snap",
})

NEURON_HOC_NEUROML_SUFFIXES: frozenset[str] = frozenset({
    ".hoc", ".nml2", ".kegg", ".traml",
})


_NUKE_RX = re.compile(
    r"^\s*(?:"
    r"([A-Z][A-Za-z0-9_]{1,40})\s*\{"
    r"|(set|push|add_layer|version|define_window_layout_xml)\s+([A-Za-z0-9_.$ -]{1,50})"
    r"|<(PremiereData|Project|Sequence|Track|ClipItem|VideoTrack|AudioTrack|Media|Timeline)\b([^>]{0,80})>"
    r")",
    re.I,
)


def extract_nuke_vfx_nle_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _NUKE_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(f"{m.group(1)}_{idx}", f"nd_{idx}")
        elif m.group(2):
            kind, nm = "const", _slug(f"{m.group(2)}_{m.group(3)[:24]}", f"tcl_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(4)}_{idx}", f"nle_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "vfx", anchors, band)


_ENSIGHT_RX = re.compile(
    r"^\s*(?:"
    r"(FORMAT|GEOMETRY|VARIABLE|TIME|SCRIPTS|MATERIAL)\s*$"
    r"|<(VTKFile|PImageData|PPointData|PCellData|PDataArray|Piece)\b([^>]{0,80})>"
    r"|\"(vtkClass|pointData|cellData|arrays|extent|origin|spacing|scene)\"\s*:"
    r")",
    re.I,
)


def extract_ensight_pvti_vtkjs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _ENSIGHT_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(m.group(1).lower(), f"en_{idx}")
        elif m.group(2):
            kind, nm = "class", _slug(f"{m.group(2)}_{idx}", f"vtk_{idx}")
        else:
            kind, nm = "section", _slug(m.group(4), f"vjs_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "vtk", anchors, band)


_TEXTX_RX = re.compile(
    r"^\s*(?:"
    r"([A-Za-z_][A-Za-z0-9_]*)\s*(?::|::=|=)\s*(.{0,70})"
    r"|(import|options|PARSER_BEGIN|PARSER_END|TOKEN|SKIP|MORE|SPECIAL_TOKEN)\b\s*([A-Za-z0-9_.-]*)"
    r"|(?:pub\s+)?(?:fn|def)\s+([A-Za-z_][A-Za-z0-9_]*)\s*[<(]"
    r")",
    re.I,
)


def extract_textx_parser_comb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#", "/*")):
            continue
        m = _TEXTX_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "func", _slug(m.group(1), f"rule_{idx}")
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "imports" if kw == "import" else "section"
            nm = _slug(f"{kw}_{m.group(4) or idx}", kw)
        else:
            kind, nm = "func", _slug(m.group(5), f"fn_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "grm", anchors, band)


_XCIX_RX = re.compile(
    r"^\s*(?:"
    r"<(core_containers|core_container|file|spirit:component|spirit:parameters|spirit:ports)\b([^>]{0,80})>"
    r"|\"(images|info|properties|appearances|colors|data)\"\s*:"
    r"|exports\[[`'\"]([^`'\"]{1,80})[`'\"]\]\s*="
    r"|\[([A-Za-z0-9_./: -]{2,72})\s*-\s*\d+\]\s*$"
    r"|(name|version|summary|description|grade|confinement|base|apps|parts|plugs|slots)\s*:\s*(.{0,60})"
    r")",
    re.I,
)


def extract_xcix_xcassets_snap_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _XCIX_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "section", _slug(f"{m.group(1)}_{idx}", f"xc_{idx}")
        elif m.group(3):
            kind, nm = "section", _slug(m.group(3), f"as_{idx}")
        elif m.group(4):
            kind, nm = "section", _slug(f"snap_{m.group(4)[:36]}", f"sn_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(f"snap_{m.group(5)[:36]}", f"sn_{idx}")
        else:
            k = m.group(6).lower()
            kind = "const" if k in ("name", "version", "grade", "confinement", "base") else "section"
            nm = _slug(f"{k}_{m.group(7)[:24]}", k)
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "xcs", anchors, band)


_NEURON_HOC_RX = re.compile(
    r"^\s*(?:"
    r"(begintemplate|endtemplate|proc|func|obfunc|iterator)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(load_file|xopen|create|access|strdef|objref|public|external)\s+([\"A-Za-z0-9_./,-]+)"
    r"|<(neuroml|cell|morphology|biophysicalProperties|ionChannel|network|pathway|entry|reaction|TraML|CompoundList|TransitionList)\b([^>]{0,80})>"
    r"|(ENTRY|NAME|DEFINITION|PATHWAY|ORTHOLOGY|ENZYME|REACTION)\s+(.{0,60})"
    r")",
    re.I,
)


def extract_neuron_hoc_neuroml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "#")):
            continue
        m = _NEURON_HOC_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).lower()
            kind = "class" if "template" in kw else "func"
            nm = _slug(m.group(2), f"hoc_{idx}")
        elif m.group(3):
            kw = m.group(3).lower()
            kind = "imports" if kw in ("load_file", "xopen") else "const"
            nm = _slug(f"{kw}_{m.group(4)[:28]}", f"h_{idx}")
        elif m.group(5):
            tag = m.group(5)
            kind = "class" if tag in ("neuroml", "cell", "network", "pathway", "TraML") else "section"
            nm = _slug(f"{tag}_{idx}", tag)
        else:
            kind, nm = "section", _slug(f"{m.group(7).lower()}_{m.group(8)[:24]}", f"kg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "hoc", anchors, band)
