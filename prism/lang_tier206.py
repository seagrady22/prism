"""Prism Tier-206 zero-dependency skeleton extractors (#1012-#1016 -> 1,016 Universal Languages, Prism v25.3):
1. QBF / MaxSAT / AIGER Formal Verification Formats (.dqdimacs/.maxsat/.aiger, #1012)
2. GIS Georeferencing World Files (.jgw/.pgw, #1013)
3. Source Extractor Astronomical Convolution Kernels (.conv, #1014)
4. Gaussian 98/03 Quantum Chemistry Inputs (.g98/.g03, #1015)
5. Terragrunt / Paket / Spago / Vagrant Infrastructure Manifests (.terragrunt/.paket/.spago/.vagrant, #1016)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_sorted as _anchors_to_events,
    chunk_fallback_line as _chunk_fallback,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "QBF_MAXSAT_AIGER_SUFFIXES",
    "GIS_WORLDFILE_SUFFIXES",
    "SEXTRACTOR_CONV_SUFFIXES",
    "GAUSSIAN_G98_G03_SUFFIXES",
    "INFRA_TERRAGRUNT_PAKET_SUFFIXES",
    "extract_qbf_maxsat_aiger_skeleton",
    "extract_gis_worldfile_skeleton",
    "extract_sextractor_conv_skeleton",
    "extract_gaussian_g98_g03_skeleton",
    "extract_infra_terragrunt_paket_skeleton",
]

QBF_MAXSAT_AIGER_SUFFIXES: frozenset[str] = frozenset({
    ".dqdimacs", ".maxsat", ".aiger",
})

GIS_WORLDFILE_SUFFIXES: frozenset[str] = frozenset({
    ".jgw", ".pgw",
})

SEXTRACTOR_CONV_SUFFIXES: frozenset[str] = frozenset({
    ".conv",
})

GAUSSIAN_G98_G03_SUFFIXES: frozenset[str] = frozenset({
    ".g98", ".g03",
})

INFRA_TERRAGRUNT_PAKET_SUFFIXES: frozenset[str] = frozenset({
    ".terragrunt", ".paket", ".spago", ".vagrant",
})


_QBF_RX = re.compile(r"^\s*(?:(p)\s+(cnf|wcnf|qcnf)\b|(aag|aig)\s+\d+|([aed])\s+\d+|(i\d+|o\d+|l\d+)\s+)")
_CONV_RX = re.compile(r"^\s*(CONV\s+\S+|#\s*\d+x\d+\b)")
_GAUSS_RX = re.compile(r"^\s*(%[A-Za-z0-9_]+=.*|#[A-Za-z0-9/()=\s+-]+|--Link1--)")
_INFRA_RX = re.compile(r"^\s*(?:(include|terraform|dependency|locals|inputs|remote_state|generate|source|nuget|github|group|Vagrant\.configure)\b(?:\s+[\":]?([A-Za-z0-9_./-]+))?|([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*\{)")


def extract_qbf_maxsat_aiger_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "aiger"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _QBF_RX.match(ln)
        if m:
            lbl = m.group(2) or m.group(3) or m.group(4) or m.group(5) or f"sec_L{i}"
            anchors.append((i, "block", f"qbf_{_slug(lbl)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_gis_worldfile_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jgw"
    labels = ("pixel_size_x", "rot_y", "rot_x", "pixel_size_y", "origin_x", "origin_y")
    anchors: list[tuple[int, str, str, str]] = []
    k = 0
    for i, ln in enumerate(lines, 1):
        if ln.strip():
            lbl = labels[k] if k < len(labels) else f"param_{k + 1}"
            anchors.append((i, "const", lbl, ln))
            k += 1
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_sextractor_conv_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "conv"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if _CONV_RX.match(ln):
            anchors.append((i, "block", f"kernel_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_gaussian_g98_g03_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "g03"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GAUSS_RX.match(ln)
        if m:
            anchors.append((i, "block", f"route_{_slug(m.group(1)[:24])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_infra_terragrunt_paket_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "terragrunt"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _INFRA_RX.match(ln)
        if m:
            nm = f"{m.group(1)}_{m.group(2)}" if m.group(1) and m.group(2) else (m.group(1) or m.group(3) or f"blk_L{i}")
            anchors.append((i, "block", f"cfg_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
