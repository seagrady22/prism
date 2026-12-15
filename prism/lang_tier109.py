"""Prism Tier-109 polyglot skeleton extractors (527-531: Bio GFA/PAF/GVCF/XVG .gfa/.gfa2/.paf/.gvcf/.bedpe/.xvg/.ndx, Query/Semantic Pig/AQL/Gremlin/SHACL/ShEx .pig/.aql/.gremlin/.shacl/.shex/.nt/.rdfs, Vulkan Mesh/Task/RT Shaders .mesh/.task/.rint/.rcall, Embedded Scatter/IAR/SREC .sct/.icf/.lkr/.s28/.s37/.ihx/.hex, MuseScore/EPD/Metafont .mscx/.epd/.ki2/.mf/.mom).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_bio_gfa_xvg_skeleton",
    "extract_pig_aql_shacl_skeleton",
    "extract_vk_mesh_task_shader_skeleton",
    "extract_embed_scatter_hex_skeleton",
    "extract_musescore_metafont_skeleton",
]

TIER109_SUFFIXES = (
    ".gfa", ".gfa2", ".paf", ".gvcf", ".bedpe", ".xvg", ".ndx",
    ".pig", ".aql", ".gremlin", ".shacl", ".shex", ".nt", ".rdfs",
    ".mesh", ".task", ".rint", ".rcall",
    ".sct", ".icf", ".lkr", ".s28", ".s37", ".ihx", ".hex",
    ".mscx", ".epd", ".ki2", ".mf", ".mom",
)


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    eff_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, eff_band, sig_clean)


def _dedup_id(base: str, seen: dict[str, int]) -> str:
    n = seen.get(base, 0) + 1
    seen[base] = n
    return base if n == 1 else f"{base}#{n}"


def _emit_chunks(lines: List[str], path: str, s: int, e: int, kind: str, prefix: str, seen: dict[str, int], max_chunk: int = 120, band: str | None = None) -> List[SkeletonEvent]:
    out: List[SkeletonEvent] = []
    cur = s
    while cur <= e:
        end = min(e, cur + max_chunk - 1)
        cs, ce = cur, end
        while cs <= ce and not lines[cs - 1].strip():
            cs += 1
        while ce >= cs and not lines[ce - 1].strip():
            ce -= 1
        if cs <= ce:
            out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cs}", seen), cs, ce, lines[cs - 1].strip(), band=band))
        cur = end + 1
    return out


def _finalize_disjoint(path: str, lines: List[str], events: List[SkeletonEvent], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


# 1. Bio GFA / PAF / GVCF / XVG / NDX (.gfa, .gfa2, .paf, .gvcf, .bedpe, .xvg, .ndx)
_GFA_RE = re.compile(r"^(?:([HSLCPW])\t([^\t]+)|\[\s*([^\]]+)\s*\]|@(title|xaxis|yaxis|s\d+)\b|##(fileformat|INFO|FORMAT|contig)=)")


def extract_bio_gfa_xvg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    last_rec = ""
    for idx, ln in enumerate(lines):
        m = _GFA_RE.match(ln)
        if m and len(anchors) < 100:
            if m.group(1):
                if m.group(1) == last_rec:
                    continue
                last_rec = m.group(1)
                anchors.append((idx + 1, "const", f"gfa:{m.group(1)}:{m.group(2)[:20]}", ln.strip()))
            else:
                nm = next(g for g in m.groups() if g)
                anchors.append((idx + 1, "const", f"bio:{nm[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "biogfa", band=band))


# 2. Query / Semantic Pig / AQL / Gremlin / SHACL / ShEx (.pig, .aql, .gremlin, .shacl, .shex, .nt, .rdfs)
_QSEM_RE = re.compile(
    r"^\s*(?:(REGISTER|DEFINE|IMPORT|PREFIX|@prefix|SET|%default)\s+(\S+)|([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:LOAD|FILTER|FOREACH|GROUP|COGROUP|JOIN|ORDER|UNION|DISTINCT|LIMIT|SAMPLE|SPLIT|CROSS|STREAM)\b|(STORE|DUMP|FOR|LET|RETURN|INSERT|UPDATE|UPSERT)\s+([^\s;]+)|([A-Za-z0-9_:-]+)\s+(?:a\s+sh:NodeShape|a\s+rdfs:Class|\{)|<(rdfs:Class|rdf:Property|owl:Class)\b)",
    re.IGNORECASE,
)


def extract_pig_aql_shacl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _QSEM_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                kw = m.group(1).lower().lstrip("%@")
                nm = m.group(2).strip("'\";")[:20]
                anchors.append((idx + 1, "imports", f"q:{kw}:{nm}", ln.strip()))
            elif m.group(3):
                anchors.append((idx + 1, "func", f"pig:{m.group(3)[:26]}", ln.strip()))
            elif m.group(4):
                kw = m.group(4).lower()
                nm = (m.group(5) or f"L{idx+1}").strip("'\";")[:20]
                anchors.append((idx + 1, "func", f"q:{kw}:{nm}", ln.strip()))
            else:
                nm = m.group(6) or m.group(7) or f"L{idx+1}"
                anchors.append((idx + 1, "class", f"sem:{nm[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "querysem", band=band))


# 3. Vulkan Mesh / Task / Intersection / Callable Shaders (.mesh, .task, .rint, .rcall)
_VKM_RE = re.compile(r"^\s*(?:#(version|extension|include|define)\b|layout\s*\([^)]*\)\s*(?:in|out|uniform|buffer|shared|taskPayloadSharedEXT)\b|struct\s+([A-Za-z_]\w*)|(?:void|bool|int|uint|float|vec\d|mat\d)\s+([A-Za-z_]\w*)\s*\()")


def extract_vk_mesh_task_shader_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _VKM_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "vk:directives", ln.strip()))
            elif m.group(2):
                anchors.append((idx + 1, "class", f"vk:{m.group(2)[:26]}", ln.strip()))
            elif m.group(3):
                anchors.append((idx + 1, "func", f"vk:{m.group(3)[:26]}", ln.strip()))
            else:
                anchors.append((idx + 1, "const", f"vk:layout:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "vkmesh", band=band))


# 4. Embedded Scatter / IAR / Microchip / SREC / HEX (.sct, .icf, .lkr, .s28, .s37, .ihx, .hex)
_EMB_RE = re.compile(r"^\s*(?:(define\s+(?:symbol|memory|region|block)|place\s+(?:at|in)|initialize\s+by|do\s+not\s+initialize|CODEPAGE|DATABANK|SECTION|STACK)\b|([A-Za-z_][A-Za-z0-9_]*)\s+0x[0-9A-Fa-f]+.*\{)")


def extract_embed_scatter_hex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _EMB_RE.match(ln)
        if m and len(anchors) < 100:
            nm = (m.group(1) or m.group(2)).split()[0]
            anchors.append((idx + 1, "class", f"ld:{nm[:24]}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "embld", band=band))


# 5. MuseScore / EPD / Metafont / Groff-mom (.mscx, .epd, .ki2, .mf, .mom)
_MF_RE = re.compile(r"^\s*(?:<(museScore|Score|Part|Staff|Measure|MetaTag)\b|(beginchar|def|vardef|primarydef|secondarydef|mode_def)\s+([^\s(;:=]+)|^\.(TITLE|AUTHOR|CHAPTER|HEADING|START|PP|DE)\b)")


def extract_musescore_metafont_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MF_RE.match(ln)
        if m and len(anchors) < 120:
            if m.group(1):
                anchors.append((idx + 1, "class", f"mscx:{m.group(1)}:L{idx+1}", ln.strip()))
            elif m.group(2):
                anchors.append((idx + 1, "func", f"mf:{m.group(3)[:26]}", ln.strip()))
            else:
                anchors.append((idx + 1, "doc", f"mom:{m.group(4)}:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "notation", band=band))
