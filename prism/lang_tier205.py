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
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
