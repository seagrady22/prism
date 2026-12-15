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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    dedup: list[tuple[int, str, str, str]] = []
    seen_ln: set[int] = set()
    for ln, kind, name, sig in sorted(anchors, key=lambda x: x[0]):
        if 1 <= ln <= n and ln not in seen_ln:
            seen_ln.add(ln)
            dedup.append((ln, kind, name, sig))
    if not dedup:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    used: set[str] = set()
    if dedup[0][0] > 1:
        end0 = dedup[0][0] - 1
        sig0 = next((lines[k - 1].strip() for k in range(1, end0 + 1) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header_L1", 1, end0, sig0, band))
    for idx, (ln, kind, name, sig) in enumerate(dedup):
        nxt = dedup[idx + 1][0] - 1 if idx + 1 < len(dedup) else n
        end = max(ln, nxt)
        cur = ln
        part = 0
        while cur <= end:
            ce = min(end, cur + max_span - 1)
            base_id = f"{prefix}:{name}" if part == 0 else f"{prefix}:{name}_p{part + 1}"
            eid = base_id if base_id not in used else f"{base_id}_L{cur}"
            used.add(eid)
            s_txt = sig if part == 0 else f"{sig} (part {part + 1})"
            out.append(_make_ev(lines, path, kind, eid, cur, ce, s_txt, band))
            cur = ce + 1
            part += 1
    return tuple(out)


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
