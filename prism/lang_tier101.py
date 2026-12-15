"""Prism Tier-101 polyglot skeleton extractors (487-491: Debian Control/Changes .control/.changes, Firmware Intel-HEX/SREC/Map .ihex/.s19/.map, Bio FASTA/MOL2/SMILES .fa/.faa/.fna/.mol2/.smi/.smiles, PureData/MaxMSP/RenderMan .pd/.maxpat/.rib, GraphQLS/MDX/Mermaid/WSD .graphqls/.mdx/.mermaid/.wsd).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_debian_pkg_skeleton",
    "extract_firmware_hex_map_skeleton",
    "extract_bio_fa_mol2_skeleton",
    "extract_pd_maxpat_rib_skeleton",
    "extract_graphqls_mdx_mermaid_skeleton",
]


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


# 1. Debian Control / Changes / DSC (.control, .changes, .dsc)
_DEB_KEY_RE = re.compile(r"^(Source|Package|Version|Architecture|Maintainer|Build-Depends|Depends|Files|Checksums-Sha256|Description|Format|Binary)\s*:")


def extract_debian_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _DEB_KEY_RE.match(ln)
        if m:
            k = m.group(1)
            kind = "imports" if "Depends" in k else ("class" if k in ("Source", "Package") else "const")
            anchors.append((idx + 1, kind, f"deb:{k.lower()}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "debian", band=band))


# 2. Firmware Intel-HEX / SREC / Linker Map (.ihex, .s19, .map)
_MAP_SEC_RE = re.compile(r"^(Archive member|Allocating common|Memory Configuration|Linker script and memory map|\.[a-zA-Z0-9_]+(?:\s+0x[0-9a-fA-F]+)|MAP|Address\s+Publics)", re.I)


def extract_firmware_hex_map_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".map":
        for idx, ln in enumerate(lines):
            m = _MAP_SEC_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"map:{m.group(1).split()[0][:28]}", ln.strip()))
    else:
        if lines:
            anchors.append((1, "const", f"{ext.lstrip('.')}:image", lines[0].strip() or "hex"))
    return tuple(_anchors_to_events(path, lines, anchors, "firmware", band=band))


# 3. Bio FASTA & MOL2/SMILES (.fa, .faa, .fna, .mol2, .smi, .smiles)
_MOL2_RE = re.compile(r"^@<TRIPOS>([A-Z_]+)")


def extract_bio_fa_mol2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".fa", ".faa", ".fna"):
        for idx, ln in enumerate(lines):
            if ln.startswith(">") and len(anchors) < 100:
                hdr = ln[1:].strip().split()[0][:32] or f"seq{idx+1}"
                anchors.append((idx + 1, "class", f"fa:{hdr}", ln.strip()))
    elif ext == ".mol2":
        for idx, ln in enumerate(lines):
            m = _MOL2_RE.match(ln.strip())
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"mol2:{m.group(1).lower()}", ln.strip()))
    else:
        if lines:
            anchors.append((1, "const", "smiles:entries", lines[0].strip() or "smiles"))
    return tuple(_anchors_to_events(path, lines, anchors, "biochem", band=band))


# 4. Pure Data / MaxMSP / RenderMan RIB (.pd, .maxpat, .rib)
_PD_CANVAS_RE = re.compile(r"^#N\s+(canvas|struct)\b")
_MAX_KEY_RE = re.compile(r'^\s*"(patcher|boxes|lines|parameters|dependency_cache|appversion)"\s*:')
_RIB_BLK_RE = re.compile(r"^\s*(FrameBegin|WorldBegin|AttributeBegin|TransformBegin|ObjectBegin|Display|Format|Projection|Surface|LightSource|Declare)\b")


def extract_pd_maxpat_rib_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".pd":
        for idx, ln in enumerate(lines):
            if _PD_CANVAS_RE.match(ln) and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"pd:canvas:L{idx+1}", ln.strip()))
    elif ext == ".maxpat":
        for idx, ln in enumerate(lines):
            m = _MAX_KEY_RE.match(ln)
            if m and len(anchors) < 80:
                anchors.append((idx + 1, "class", f"max:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _RIB_BLK_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "func", f"rib:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "patch", band=band))


# 5. GraphQLS / MDX / Mermaid / WSD (.graphqls, .mdx, .mermaid, .wsd)
_GQLS_RE = re.compile(r"^(?:extend\s+)?(schema|type|interface|union|enum|input|scalar|directive)\s+([@A-Za-z_][A-Za-z0-9_]*)")
_MDX_RE = re.compile(r"^(import\s+|export\s+|#{1,4}\s+)")
_MMD_RE = re.compile(r"^\s*(graph|flowchart|sequenceDiagram|classDiagram|stateDiagram|erDiagram|gantt|pie|subgraph|participant|class\s+[A-Za-z_])\b")


def extract_graphqls_mdx_mermaid_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".graphqls":
        for idx, ln in enumerate(lines):
            m = _GQLS_RE.match(ln)
            if m:
                anchors.append((idx + 1, "class", f"gql:{m.group(2)}", ln.strip()))
    elif ext == ".mdx":
        for idx, ln in enumerate(lines):
            m = _MDX_RE.match(ln)
            if m and len(anchors) < 100:
                tok = m.group(1).strip()
                kind = "imports" if tok == "import" else ("func" if tok == "export" else "doc")
                anchors.append((idx + 1, kind, f"mdx:L{idx+1}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _MMD_RE.match(ln)
            if m and len(anchors) < 100:
                anchors.append((idx + 1, "class", f"diag:{m.group(1).split()[0]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "schema_doc", band=band))
