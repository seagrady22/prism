"""Prism Tier-227 zero-dependency skeleton extractors (#1117-#1121 -> 1,121 Universal Languages, Prism v27.4):
1. Knuth WEB & CWEB Literate Programming (.w/.web/.cweb, #1117)
2. Cubical & Homotopy Type Theory Provers (.redtt/.cooltt/.ctt/.yacctt/.arend/.cedille, #1118)
3. Linux Kbuild, FreeBSD Pkg-Plist & Debian Quilt (.kbuild/.pkg-plist/.distinfo/.dpatch/.quilt/.series/.debhelper, #1119)
4. AMBER & NAMD Molecular Dynamics Text Specs (.parm7/.inpcrd/.rst7/.prepi/.prepc/.mdout/.mden/.mdinfo/.xsc/.xst, #1120)
5. Crystallography, XRD & SHELXL/FullProf Specs (.vasprun/.hkl/.pcr/.shelx/.uxd/.gsas/.chi, #1121)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "KNUTH_CWEB_SUFFIXES",
    "CUBICAL_HOTT_SUFFIXES",
    "KBUILD_PLIST_QUILT_SUFFIXES",
    "AMBER_NAMD_MD_SUFFIXES",
    "CRYSTAL_XRD_SHELX_SUFFIXES",
    "extract_knuth_cweb_skeleton",
    "extract_cubical_hott_skeleton",
    "extract_kbuild_plist_quilt_skeleton",
    "extract_amber_namd_md_skeleton",
    "extract_crystal_xrd_shelx_skeleton",
]

KNUTH_CWEB_SUFFIXES: frozenset[str] = frozenset({
    ".w", ".web", ".cweb",
})

CUBICAL_HOTT_SUFFIXES: frozenset[str] = frozenset({
    ".redtt", ".cooltt", ".ctt", ".yacctt", ".arend", ".cedille",
})

KBUILD_PLIST_QUILT_SUFFIXES: frozenset[str] = frozenset({
    ".kbuild", ".pkg-plist", ".distinfo", ".dpatch", ".quilt", ".series", ".debhelper",
})

AMBER_NAMD_MD_SUFFIXES: frozenset[str] = frozenset({
    ".parm7", ".inpcrd", ".rst7", ".prepi", ".prepc", ".mdout", ".mden", ".mdinfo", ".xsc", ".xst",
})

CRYSTAL_XRD_SHELX_SUFFIXES: frozenset[str] = frozenset({
    ".vasprun", ".hkl", ".pcr", ".shelx", ".uxd", ".gsas", ".chi",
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


_WEB_RX = re.compile(r"^\s*(?:@\*+\s*([^.@]+)|@<\s*([^@>]+?)\s*@>=|@d\s+([A-Za-z_]\w*)|@i\s+(\S+))")
_HOTT_RX = re.compile(r"^\s*(?:(def|data|module|import|open|public|private|opaque|record|class|func|lemma|theorem|axiom)\s+([A-Za-z_][A-Za-z0-9_'.-]*)|\\(func|data|class|record|module|instance|lemma)\s+([A-Za-z_][A-Za-z0-9_'-]*))")
_KBD_RX = re.compile(r"^\s*(?:(obj-[ymn]|lib-y|hostprogs|targets|ccflags-y|subdir-y|SHA256|SIZE)\s*[:+?=(]|(@[a-z]+)\s+(\S+)|([A-Za-z0-9_.-]+\.(?:patch|diff|dpatch))\b)")
_AMB_RX = re.compile(r"^\s*(?:%FLAG\s+([A-Za-z0-9_]+)|(\d+\.\s+[A-Z][A-Z\s]{3,})|^\s*NSTEP\s*=)")
_XRD_RX = re.compile(r"^\s*(?:(TITL|CELL|ZERR|LATT|SYMM|SFAC|UNIT|FVAR|HKLF|END|COMM|JOB|NPAT|BANK)\b|<(modeling|parameters|atominfo|calculation|structure)\b)")


def extract_knuth_cweb_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "w"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 60 and (i - anchors[-1][0]) < 120:
            continue
        m = _WEB_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"sec_{_slug(m.group(1)[:32])}", ln))
            elif m.group(2):
                anchors.append((i, "func", f"mod_{_slug(m.group(2)[:32])}", ln))
            elif m.group(3):
                anchors.append((i, "const", f"def_{_slug(m.group(3))}", ln))
            else:
                anchors.append((i, "imports", f"inc_{_slug(m.group(4)[:28])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_cubical_hott_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "redtt"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 50 and (i - anchors[-1][0]) < 120:
            continue
        m = _HOTT_RX.match(ln)
        if m:
            kw = (m.group(1) or m.group(3) or "def").lower()
            nm = m.group(2) or m.group(4) or f"L{i}"
            kind = "imports" if kw in ("import", "open") else ("class" if kw in ("data", "record", "class", "module") else "func")
            anchors.append((i, kind, f"{kw}_{_slug(nm[:32])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_kbuild_plist_quilt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "kbuild"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _KBD_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "const", f"k_{_slug(m.group(1))}_L{i}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"dir_{_slug(m.group(2))}_{_slug(m.group(3)[:20])}", ln))
            else:
                anchors.append((i, "const", f"patch_{_slug(m.group(4)[:28])}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_amber_namd_md_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "parm7"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _AMB_RX.match(ln)
        if m:
            if m.group(1):
                anchors.append((i, "block", f"flag_{_slug(m.group(1).lower())}", ln))
            elif m.group(2):
                anchors.append((i, "block", f"sec_{_slug(m.group(2)[:28].lower())}", ln))
            else:
                anchors.append((i, "const", f"step_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)


def extract_crystal_xrd_shelx_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pcr"
    anchors: list[tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        if len(anchors) >= 45 and (i - anchors[-1][0]) < 120:
            continue
        m = _XRD_RX.match(ln)
        if m:
            tok = (m.group(1) or m.group(2) or "sec").lower()
            anchors.append((i, "block", f"xrd_{tok}_L{i}", ln))
    return _anchors_to_events(lines, path, ext, anchors, band)
