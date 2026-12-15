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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
