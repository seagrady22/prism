"""Prism Tier-116 polyglot skeleton extractors (562-566: Build/Workspace Configs .bazelrc/.buckconfig/.dune/.brewfile/.work/.esy/.pants/.stack, EDA Netlists & SAT/LP .spice/.edf/.pla/.qdimacs/.wcnf/.mps/.opb, Enterprise Modeling BPMN/DMN/UML/Ecore/XSL-FO .bpmn/.dmn/.cmmn/.uml/.xmi/.ecore/.genmodel/.emf/.fo, NetCDF CDL & GNSS Geodesy .cdl/.rinex/.rnx/.ionex/.antex/.sinex/.snx/.votable, Modern Research/Parallel Langs Bend/HVM/Mojo-fire/Koka/Unison .bend/.hvm/.koka/.unison/.austral/.grain/.fennel/.coconut/.🔥).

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
    "extract_bazelrc_dune_work_skeleton",
    "extract_spice_mps_wcnf_skeleton",
    "extract_bpmn_ecore_xmi_skeleton",
    "extract_cdl_rinex_sinex_skeleton",
    "extract_bend_hvm_koka_skeleton",
]

TIER116_SUFFIXES = (
    ".bazelrc", ".buckconfig", ".dune", ".brewfile", ".work", ".esy", ".pants", ".stack",
    ".spice", ".edf", ".pla", ".qdimacs", ".wcnf", ".mps", ".opb",
    ".bpmn", ".dmn", ".cmmn", ".uml", ".xmi", ".ecore", ".genmodel", ".emf", ".fo",
    ".cdl", ".rinex", ".rnx", ".ionex", ".antex", ".sinex", ".snx", ".votable",
    ".bend", ".hvm", ".koka", ".unison", ".austral", ".grain", ".fennel", ".coconut", ".\U0001f525",
)


# 1. Build & Workspace Configs (.bazelrc, .buckconfig, .dune, .brewfile, .work, .esy, .pants, .stack)
_BLD_RE = re.compile(
    r"^\s*(?:(import|try-import|use|replace|tap|brew|cask)\s+(\S+)|(build|test|run|common|startup|fetch|query)(?::([A-Za-z0-9_-]+))?\s+|\(\s*(library|executable|executables|test|tests|rule|env|subdir|include|alias|install)\b|\[([^\]]+)\])"
)


def extract_bazelrc_dune_work_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BLD_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(5) or m.group(6)):
            if m.group(1):
                nm = m.group(2).strip('"')[:22]
                anchors.append((idx + 1, "imports", f"ws:{m.group(1)}:{nm}", ln.strip()))
            elif m.group(3):
                tag = m.group(4) or m.group(3)
                anchors.append((idx + 1, "const", f"ws:{tag[:24]}", ln.strip()))
            else:
                nm = (m.group(5) or m.group(6) or f"L{idx+1}")[:26]
                anchors.append((idx + 1, "class", f"ws:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "wsbuild", band=band))


# 2. EDA Netlists & SAT/LP (.spice, .edf, .pla, .qdimacs, .wcnf, .mps, .opb)
_SAT_RE = re.compile(
    r"^\s*(?:\.(subckt|model|include|lib|param|control|tran|ac|dc|i|o|p|ilb|ob|type|e)\b|(NAME|ROWS|COLUMNS|RHS|BOUNDS|RANGES|ENDATA)\b|p\s+(cnf|wcnf)\s+|([ae])\s+\d+|\(\s*(edif|library|cell|view|contents)\s+([^\s()]+))",
    re.IGNORECASE,
)


def extract_spice_mps_wcnf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _SAT_RE.match(ln)
        if m and len(anchors) < 100 and (not anchors or idx + 1 - anchors[-1][0] >= 3 or m.group(2) or m.group(5)):
            nm = (m.group(6) or m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "class", f"eda:{nm}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "edanet", band=band))


# 3. Enterprise Modeling BPMN / DMN / UML / XMI / Ecore / XSL-FO (.bpmn, .dmn, .cmmn, .uml, .xmi, .ecore, .genmodel, .emf, .fo)
_MOD_RE = re.compile(
    r"^\s*<(?:[a-zA-Z0-9_-]+:)?(definitions|process|decision|case|collaboration|participant|subProcess|EPackage|eClassifiers|Model|packagedElement|root|page-sequence|flow|layout-master-set)\b"
)


def extract_bpmn_ecore_xmi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MOD_RE.match(ln)
        if m and len(anchors) < 120:
            anchors.append((idx + 1, "class", f"mod:{m.group(1)}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "modelxml", band=band))


# 4. NetCDF CDL & GNSS Geodesy (.cdl, .rinex, .rnx, .ionex, .antex, .sinex, .snx, .votable)
_CDL_RE = re.compile(
    r"^\s*(?:(netcdf|group:)\s+([A-Za-z0-9_.-]+)|(dimensions|variables|data|types):\s*$|\+([A-Z0-9_/]+)|<(VOTABLE|RESOURCE|TABLE|FIELD)\b|>\s+\d{4}\s+\d{2}\s+\d{2})"
)


def extract_cdl_rinex_sinex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _CDL_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2 or m.group(1) or m.group(3) or m.group(4)):
            nm = (m.group(2) or m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}")[:24]
            anchors.append((idx + 1, "class", f"geo:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "geocdl", band=band))


# 5. Modern Research / Parallel Langs Bend / HVM / Mojo-🔥 / Koka / Unison (.bend, .hvm, .koka, .unison, .austral, .grain, .fennel, .coconut, .🔥)
_RES_RE = re.compile(
    r"^\s*(?:(from|import|module|use|open)\s+(\S+)|(?:pub\s+|export\s+|generic\s+|@?[A-Za-z_]*\s*)?(def|fn|fun|function|type|object|struct|enum|effect|ability|record|data|interface|class)\s+([A-Za-z_][A-Za-z0-9_./'-]*)|@([A-Za-z_][A-Za-z0-9_.-]*)\s*=)"
)


def extract_bend_hvm_koka_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _RES_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "imports", f"ml:{m.group(2)[:24]}", ln.strip()))
            elif m.group(3):
                kw, nm = m.group(3), m.group(4)[:28]
                kind = "class" if kw in ("type", "object", "struct", "enum", "effect", "ability", "record", "data", "interface", "class") else "func"
                anchors.append((idx + 1, kind, f"ml:{nm}", ln.strip()))
            else:
                anchors.append((idx + 1, "func", f"hvm:{m.group(5)[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "modlang", band=band))
