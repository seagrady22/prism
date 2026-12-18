"""Prism Tier-205 zero-dependency skeleton extractors (#1007-#1011 -> 1,011 Universal Languages, Prism v25.2):
1. Cron & Anacron Job Schedules (.cron/.anacron, #1007)
2. Haskell GHC Heap Profiles & HPC Coverage (.hp/.tix, #1008)
3. Bioinformatics GVF Variants & BLAST Tabular Reports (.gvf/.m8/.blast, #1009)
4. CIL/ILASM, Jasmin/KASM & Standalone LLVM Text IR (.ilasm/.kasm/.llvm, #1010)
5. Toolchain Version Pinning & Nix Narinfo Specs (.bazelversion/.rust-version/.version/.narinfo, #1011)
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
    "CRON_ANACRON_SUFFIXES",
    "GHC_PROFILE_HPC_SUFFIXES",
    "BIO_GVF_BLAST_SUFFIXES",
    "ILASM_KASM_LLVM_SUFFIXES",
    "TOOLCHAIN_VERSION_NARINFO_SUFFIXES",
    "extract_cron_anacron_skeleton",
    "extract_ghc_profile_hpc_skeleton",
    "extract_bio_gvf_blast_skeleton",
    "extract_ilasm_kasm_llvm_skeleton",
    "extract_toolchain_version_narinfo_skeleton",
]

CRON_ANACRON_SUFFIXES: frozenset[str] = frozenset({
    ".cron", ".anacron",
})

GHC_PROFILE_HPC_SUFFIXES: frozenset[str] = frozenset({
    ".hp", ".tix",
})

BIO_GVF_BLAST_SUFFIXES: frozenset[str] = frozenset({
    ".gvf", ".m8", ".blast",
})

ILASM_KASM_LLVM_SUFFIXES: frozenset[str] = frozenset({
    ".ilasm", ".kasm", ".llvm",
})

TOOLCHAIN_VERSION_NARINFO_SUFFIXES: frozenset[str] = frozenset({
    ".bazelversion", ".rust-version", ".version", ".narinfo",
})


_CRON_RX = re.compile(r"^\s*(?:([A-Z_][A-Z0-9_]*)\s*=|(@(?:reboot|yearly|annually|monthly|weekly|daily|midnight|hourly))|(?:[\d*/,-]+\s+){4}[\d*/,-]+\s+(\S+))")
_GHC_HP_RX = re.compile(r"^\s*(JOB|DATE|SAMPLE_UNIT|VALUE_UNIT|BEGIN_SAMPLE|END_SAMPLE|TixModule)\b\s*\"?([^\s\",]+)?")
_BIO_RX = re.compile(r"^\s*(?:##([A-Za-z0-9_-]+)|Query=\s*(\S+)|>(\S+))")
_IL_RX = re.compile(r"^\s*(?:\.(assembly|class|method|field|namespace|module)\s+([^\s{(]+)|(define|declare)\s+[^@]*@([A-Za-z0-9_.$]+)|([A-Za-z_][A-Za-z0-9_.]*):$)")
_VER_KV_RX = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_-]*)\s*[:=]\s*(.+)")


def extract_cron_anacron_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cron"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _CRON_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or m.group(3) or f"job_L{i}"
            anchors.append((i, "block", f"job_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_ghc_profile_hpc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "hp"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _GHC_HP_RX.match(ln)
        if m:
            nm = f"{m.group(1)}_{m.group(2)}" if m.group(2) else m.group(1)
            anchors.append((i, "block", f"prof_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_bio_gvf_blast_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gvf"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _BIO_RX.match(ln)
        if m:
            nm = m.group(1) or m.group(2) or m.group(3) or f"rec_L{i}"
            anchors.append((i, "block", f"bio_{_slug(nm)}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_ilasm_kasm_llvm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ilasm"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _IL_RX.match(ln)
        if m:
            if m.group(1):
                kind = "func" if m.group(1) == "method" else "class" if m.group(1) == "class" else "block"
                anchors.append((i, kind, f"{m.group(1)}_{_slug(m.group(2))}", ln))
            elif m.group(3):
                anchors.append((i, "func", f"ir_{_slug(m.group(4))}", ln))
            elif m.group(5):
                anchors.append((i, "block", f"lbl_{_slug(m.group(5))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_toolchain_version_narinfo_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "version"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        m = _VER_KV_RX.match(ln)
        if m:
            anchors.append((i, "const", f"kv_{_slug(m.group(1))}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
