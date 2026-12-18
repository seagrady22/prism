"""Prism Tier-101 polyglot skeleton extractors (487-491: Debian Control/Changes .control/.changes, Firmware Intel-HEX/SREC/Map .ihex/.s19/.map, Bio FASTA/MOL2/SMILES .fa/.faa/.fna/.mol2/.smi/.smiles, PureData/MaxMSP/RenderMan .pd/.maxpat/.rib, GraphQLS/MDX/Mermaid/WSD .graphqls/.mdx/.mermaid/.wsd).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_debian_pkg_skeleton",
    "extract_firmware_hex_map_skeleton",
    "extract_bio_fa_mol2_skeleton",
    "extract_pd_maxpat_rib_skeleton",
    "extract_graphqls_mdx_mermaid_skeleton",
]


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
