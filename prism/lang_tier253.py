"""Prism HISTORIC Tier-253 zero-dependency skeleton extractors (#1247-#1251 -> 1,251 Universal Languages — CROSSING 1,250+ LANGUAGES!!, Prism v30.0 · 24,600 OSS REPOS):
1. WebAssembly Interface WAI & WASI Specs (.wai/.wasi, #1247)
2. Perl XS C-Bridge Typemaps & Darcs Patches (.typemap/.darcspatch, #1248)
3. Genomics Picard/GATK Interval Lists & Samtools FAI (.interval_list/.fai, #1249)
4. Medical Imaging NRRD Detached Headers & HEC-RAS Hydraulics (.nhdr/.p01/.g01/.u01/.f01/.b01/.c01, #1250)
5. SWIFT MT103/MT950 Wire Specs, Citeproc & Eleventy/Now Ignore (.mt103/.mt950/.citeproc/.eleventyignore/.nowignore, #1251)
"""
from __future__ import annotations

import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "WAI_WASI_SPEC_SUFFIXES",
    "PERL_TYPEMAP_DARCS_SUFFIXES",
    "PICARD_INTERVAL_FAI_SUFFIXES",
    "NRRD_NHDR_HECRAS_SUFFIXES",
    "SWIFT_MT103_ELEVENTY_SUFFIXES",
    "extract_wai_wasi_spec_skeleton",
    "extract_perl_typemap_darcs_skeleton",
    "extract_picard_interval_fai_skeleton",
    "extract_nrrd_nhdr_hecras_skeleton",
    "extract_swift_mt103_eleventy_skeleton",
]

WAI_WASI_SPEC_SUFFIXES: frozenset[str] = frozenset({
    ".wai", ".wasi",
})

PERL_TYPEMAP_DARCS_SUFFIXES: frozenset[str] = frozenset({
    ".typemap", ".darcspatch",
})

PICARD_INTERVAL_FAI_SUFFIXES: frozenset[str] = frozenset({
    ".interval_list", ".fai",
})

NRRD_NHDR_HECRAS_SUFFIXES: frozenset[str] = frozenset({
    ".nhdr", ".p01", ".g01", ".u01", ".f01", ".b01", ".c01",
})

SWIFT_MT103_ELEVENTY_SUFFIXES: frozenset[str] = frozenset({
    ".mt103", ".mt950", ".citeproc", ".eleventyignore", ".nowignore",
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
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_WAI_RX = re.compile(
    r"^\s*(?:"
    r"(use)\s+(.{1,60})"
    r"|(resource|record|variant|enum|flags|union|type|interface|world)\s+([a-zA-Z_][a-zA-Z0-9_-]*)"
    r"|(?:static\s+)?([a-z][a-z0-9-]*)\s*:\s*func\s*\("
    r")",
)


def extract_wai_wasi_spec_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(("//", "/*")):
            continue
        m = _WAI_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "imports", _slug(f"use_{m.group(2)[:24]}", f"use_{idx}")
        elif m.group(3):
            kw = m.group(3)
            kind = "class" if kw in {"resource", "record", "variant", "enum", "flags", "union", "interface", "world"} else "const"
            nm = _slug(f"{kw}_{m.group(4)}", f"ty_{idx}")
        else:
            kind, nm = "func", _slug(m.group(5), f"fn_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "wai", anchors, band)


_TYPEMAP_RX = re.compile(
    r"^\s*(?:"
    r"(TYPEMAP|INPUT|OUTPUT)\s*$"
    r"|(T_[A-Z0-9_]+|O_[A-Z0-9_]+)\s*$"
    r"|(mojom|public_headers|traits_headers|sources|public_deps|deps|type_mappings)\s*="
    r"|(hunk|addfile|rmfile|adddir|rmdir|move|replace)\s+([^\s]{1,48})"
    r")",
)


def extract_perl_typemap_darcs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _TYPEMAP_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(m.group(1).lower(), f"sec_{idx}")
        elif m.group(2):
            kind, nm = "func", _slug(m.group(2).lower(), f"tm_{idx}")
        elif m.group(3):
            kind, nm = "const", _slug(f"mojo_{m.group(3)}", f"mj_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(4)}_{m.group(5)}", f"dp_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "tpm", anchors, band)


_INTERVAL_RX = re.compile(
    r"^\s*(?:"
    r"@(HD|SQ|RG|PG|CO)\t(.*)"
    r"|([A-Za-z0-9_.-]{1,32})\t(\d+)\t(\d+)\t([+-]?[^\t\n]*)"
    r")",
)


def extract_picard_interval_fai_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _INTERVAL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1)
            sn_m = re.search(r"SN:([^\t\s]+)", m.group(2) or "")
            kind = "const" if tag in {"HD", "PG", "RG"} else "section"
            nm = _slug(f"{tag.lower()}_{sn_m.group(1)}" if sn_m else f"{tag.lower()}_{idx}", f"hd_{idx}")
        else:
            kind, nm = "section", _slug(f"chr_{m.group(3)}_{m.group(4)}", f"iv_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "gen", anchors, band)


_NHDR_RX = re.compile(
    r"^\s*(?:"
    r"(NRRD\d{4})"
    r"|([a-z][a-z0-9 _-]{1,28})\s*(?::=|:\s)(.{0,60})"
    r"|(Plan Title|Program Version|Short Identifier|Geom Title|Flow Title|River Reach|Type RM Length L Ch R|Storage Area|BC Line Name)\s*=\s*(.{0,60})"
    r")",
    re.I,
)


def extract_nrrd_nhdr_hecras_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _NHDR_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(m.group(1).lower(), f"nrrd_{idx}")
        elif m.group(2):
            k = m.group(2).strip().lower()
            kind = "const" if k in {"type", "dimension", "space", "sizes", "encoding", "endian", "data file", "datafile"} else "section"
            nm = _slug(k, f"nh_{idx}")
        else:
            kind, nm = "section", _slug(f"{m.group(4).lower()}_{m.group(5)[:20]}", f"hec_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "img", anchors, band)


_SWIFT_IGN_RX = re.compile(
    r"^\s*(?:"
    r"(\{[1-5]:[^\n]{0,60})"
    r"|:(\d{2}[A-Z]?):(.{0,60})"
    r"|\"(id|type|title|author|issued|DOI|ISSN|ISBN)\"\s*:\s*([^,\n]{0,50})"
    r"|([!*A-Za-z0-9_./-]{2,64})\s*$"
    r")",
)


def extract_swift_mt103_eleventy_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        m = _SWIFT_IGN_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(f"blk_{m.group(1)[1]}_{idx}", f"sw_{idx}")
        elif m.group(2):
            kind, nm = "section", _slug(f"f{m.group(2)}_{m.group(3)[:20]}", f"mt_{idx}")
        elif m.group(4):
            kind, nm = "const", _slug(f"{m.group(4)}_{idx}", f"cp_{idx}")
        else:
            kind, nm = "const", _slug(f"ign_{m.group(6)}", f"ig_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "swi", anchors, band)
