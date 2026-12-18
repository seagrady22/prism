"""Prism Tier-204 zero-dependency skeleton extractors (#1002-#1006 -> 1,006 Universal Languages, Prism v25.1):
1. Netpbm ASCII Image Headers & Raster Blocks (.ppm/.pgm/.pbm/.pnm, #1002)
2. GNU Patch Rejects & Diff Hunks (.rej/.orig, #1003)
3. GNU Linker Version Scripts, Symbol Maps & libabigail Ignores (.ver/.abignore/.expsym/.syms, #1004)
4. ARM Scatter-Loading Linker Scripts & Embedded CMSIS/Xtensa Specs (.scat/.cmsis/.xtensa, #1005)
5. VASP / Quantum ESPRESSO Electronic Structure Data (.outcar/.chgcar/.bands/.kpts/.dos, #1006)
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
    "NETPBM_IMAGE_SUFFIXES",
    "PATCH_REJECT_SUFFIXES",
    "LINKER_VER_ABI_SUFFIXES",
    "ARM_SCATTER_EMBEDDED_SUFFIXES",
    "VASP_QE_ELECTRONIC_SUFFIXES",
    "extract_netpbm_image_skeleton",
    "extract_patch_reject_skeleton",
    "extract_linker_ver_abi_skeleton",
    "extract_arm_scatter_embedded_skeleton",
    "extract_vasp_qe_electronic_skeleton",
]

NETPBM_IMAGE_SUFFIXES: frozenset[str] = frozenset({
    ".ppm", ".pgm", ".pbm", ".pnm",
})

PATCH_REJECT_SUFFIXES: frozenset[str] = frozenset({
    ".rej", ".orig",
})

LINKER_VER_ABI_SUFFIXES: frozenset[str] = frozenset({
    ".ver", ".abignore", ".expsym", ".syms",
})

ARM_SCATTER_EMBEDDED_SUFFIXES: frozenset[str] = frozenset({
    ".scat", ".cmsis", ".xtensa",
})

VASP_QE_ELECTRONIC_SUFFIXES: frozenset[str] = frozenset({
    ".outcar", ".chgcar", ".bands", ".kpts", ".dos",
})


_NETPBM_MAGIC_RX = re.compile(r"^\s*(P[1-7])\b")
_REJ_HDR_RX = re.compile(r"^(?:---\s+(\S+)|\+\+\+\s+(\S+)|@@\s+([^@]+)\s+@@|\*{15}|diff\s+--git\s+(.+))")
_VER_BLK_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_.*+-]*)\s*\{|(global|local)\s*:|([A-Za-z_][A-Za-z0-9_.*+-]+)\s*=)")
_SCAT_REG_RX = re.compile(r"^\s*(LR_[A-Za-z0-9_]+|ER_[A-Za-z0-9_]+|[A-Z_][A-Z0-9_]{2,}\s+(?:0x[0-9A-Fa-f]+|\+[0-9A-Fa-f]+)|#define\s+([A-Za-z_]\w*)|SECTIONS\b|MEMORY\b)")
_VASP_SEC_RX = re.compile(r"^\s*(?:([A-Z][A-Za-z0-9_ /\-]{3,48})\s*[:=]|(k-point\s+\d+|band\s+\d+|Iteration\s+\d+|FREE ENERGIE|DIRECT|Cartesian|Reciprocal|Monkhorst|Gamma)\b|&([A-Za-z_]\w*))", re.I)


def extract_netpbm_image_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pnm"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _NETPBM_MAGIC_RX.match(ln)
        if m:
            anchors.append((i, "block", f"magic_{m.group(1)}", ln))
        elif ln.strip().startswith("ENDHDR"):
            anchors.append((i, "block", f"raster_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_patch_reject_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "rej"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _REJ_HDR_RX.match(ln)
        if m:
            lbl = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"hunk_L{i}"
            anchors.append((i, "block", f"hunk_{_slug(lbl)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_linker_ver_abi_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ver"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VER_BLK_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"sec_L{i}"
            anchors.append((i, "block", f"sym_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_arm_scatter_embedded_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "scat"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _SCAT_REG_RX.match(ln)
        if m:
            nm = m.group(2) or m.group(1).split()[0]
            anchors.append((i, "block", f"region_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_vasp_qe_electronic_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "bands"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VASP_SEC_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or m.group(3) or f"sec_L{i}"
            anchors.append((i, "block", f"sec_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
