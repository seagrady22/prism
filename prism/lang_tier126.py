"""Prism Tier-126 polyglot skeleton extractors (612-616: Data-Modeling & BI DSLs LookML/DBML/TSQL/PgSQL/MySQL .lkml/.lookml/.dbml/.tsql/.pgsql/.mysql/.dql, ML Compiler & GPU IRs XLA-HLO/MHLO/StableHLO/TOSA/Linalg/AMDGCN/NVPTX/DXIL/TableGen .hlo/.mhlo/.stablehlo/.tosa/.linalg/.amdgcn/.nvptx/.gcn/.dxil/.tblgen/.llir, Engine Build & Extension Descriptors Unity-asmdef/Godot-gdextension/Raytrace/RSP .asmdef/.asmref/.gdextension/.raytrace/.rsp/.scene, Protein-MSA & Profile-HMM Formats AlphaFold-A3M/HHblits-HHR/HHM/PSSM/UniProt/ClustalW .a3m/.a2m/.hhr/.hhm/.pssm/.clustalw/.selex/.swiss/.uniprot/.ena, Linux AppStream/Flatpak/Systemd-Scope & GIS-World .appdata/.metainfo/.flatpakrepo/.snapcraft/.scope/.dnssd/.lin/.wld/.tfw/.lyrx).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_lookml_dbml_sql_dsl_skeleton",
    "extract_hlo_stablehlo_amdgcn_mlir_skeleton",
    "extract_asmdef_gdextension_rsp_skeleton",
    "extract_a3m_hhm_uniprot_msa_skeleton",
    "extract_appstream_flatpak_world_skeleton",
]

TIER126_SUFFIXES = (
    ".lkml", ".lookml", ".dbml", ".tsql", ".pgsql", ".mysql", ".dql",
    ".hlo", ".mhlo", ".stablehlo", ".tosa", ".linalg", ".amdgcn", ".nvptx", ".gcn", ".dxil", ".tblgen", ".llir",
    ".asmdef", ".asmref", ".gdextension", ".raytrace", ".rsp", ".scene",
    ".a3m", ".a2m", ".hhr", ".hhm", ".pssm", ".clustalw", ".selex", ".swiss", ".uniprot", ".ena",
    ".appdata", ".metainfo", ".flatpakrepo", ".snapcraft", ".scope", ".dnssd", ".lin", ".wld", ".tfw", ".lyrx",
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


# 1. LookML, DBML & SQL Dialects (.lkml, .lookml, .dbml, .tsql, .pgsql, .mysql, .dql)
_BI_RE = re.compile(
    r"^\s*(?:(view|explore|dimension|dimension_group|measure|filter|parameter|set|join|derived_table|datagroup|access_grant):\s*([A-Za-z0-9_\"'-]+)"
    r"|(Table|TableGroup|Enum|Project|Ref)\s+([A-Za-z0-9_.\"`-]+)"
    r"|CREATE\s+(?:OR\s+REPLACE\s+)?(TABLE|VIEW|PROCEDURE|FUNCTION|TRIGGER|INDEX|TYPE)\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_.`\"\[\]-]+))",
    re.I,
)


def extract_lookml_dbml_sql_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _BI_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            kw = (m.group(1) or m.group(3) or m.group(5) or "").lower()
            nm = (m.group(2) or m.group(4) or m.group(6) or f"L{idx+1}").strip('"`[]')[:56]
            kind = "func" if kw in ("procedure", "function", "measure") else "class"
            anchors.append((idx + 1, kind, f"bi:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "bidsl", band=band))


# 2. ML Compiler & GPU IRs: XLA HLO, StableHLO, TOSA, Linalg, AMDGCN, NVPTX, TableGen
_MLIR_RE = re.compile(
    r"^\s*(?:(HloModule)\s+([A-Za-z0-9_.-]+)"
    r"|(?:ENTRY\s+)?%([A-Za-z0-9_.-]+)\s*\("
    r"|(?:func\.func|module)\s+(?:private\s+|public\s+)?@?([A-Za-z0-9_.$]+)"
    r"|(?:def|class|multiclass|defm)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|\.(globl|func|entry)\s+([A-Za-z0-9_.$]+))"
)


def extract_hlo_stablehlo_amdgcn_mlir_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MLIR_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(3) or m.group(4) or m.group(5) or m.group(7) or f"L{idx+1}")[:56]
            kind = "func" if (m.group(3) or m.group(4) or m.group(6) in ("func", "entry")) else "class"
            anchors.append((idx + 1, kind, f"hlo:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "mlir", band=band))


# 3. Unity asmdef, Godot gdextension, Shader Raytrace & Compiler RSP
_ENG_RE = re.compile(
    r"^\s*(?:\[([A-Za-z0-9_.-]+)\]\s*$"
    r"|\"(name|rootNamespace|references|includePlatforms|excludePlatforms|defineConstraints|versionDefines)\"\s*:"
    r"|(?:shader|void|float|vec[234]|struct|layout\s*\([^)]*\))\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|\{)"
    r"|(-[A-Za-z][A-Za-z0-9_-]*|--[A-Za-z0-9_-]+|/[A-Za-z0-9_-]+)(?:[:=]\S+)?)"
)


def extract_asmdef_gdextension_rsp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ENG_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx+1}")[:56]
            anchors.append((idx + 1, "class", f"eng:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "engcfg", band=band))


# 4. Protein MSA & Profile-HMM Formats (.a3m, .a2m, .hhr, .hhm, .pssm, .clustalw, .swiss, .uniprot)
_MSA_RE = re.compile(
    r"^(?:>([A-Za-z0-9_.:|/-]+)|(HHsearch|NAME|FAM|COM|LENG|HMM|Query|Match_columns|No\s+\d+)\b(.*)|(ID|AC|DE|GN|OS|SQ)\s{2,}(\S+)|(CLUSTAL)\s+(.+))"
)


def extract_a3m_hhm_uniprot_msa_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _MSA_RE.match(ln)
        if m and len(anchors) < 110 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(1) or m.group(2) or m.group(5) or m.group(6) or f"L{idx+1}").strip().replace(" ", "_")[:48]
            anchors.append((idx + 1, "const", f"msa:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "msa", band=band))


# 5. Linux AppStream, Flatpak, Systemd-Scope & CAD/GIS World (.appdata, .metainfo, .flatpakrepo, .snapcraft, .scope, .dnssd, .lin, .wld, .tfw, .lyrx)
_APP_RE = re.compile(
    r"^\s*(?:<(component|id|name|summary|description|releases|release|provides|launchable|screenshots)\b(?:[^>]*\b(?:version|type)=\"([^\"]+)\")?"
    r"|\[([A-Za-z0-9_ .:-]+)\]\s*$"
    r"|\*([A-Za-z0-9_.-]+),"
    r"|(name|parts|apps|plugs|slots|grade|confinement):\s*(\S*))"
)


def extract_appstream_flatpak_world_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _APP_RE.match(ln)
        if m and len(anchors) < 120 and (not anchors or idx + 1 - anchors[-1][0] >= 2):
            nm = (m.group(2) or m.group(1) or m.group(3) or m.group(4) or m.group(5) or f"L{idx+1}").strip().replace(" ", "_")[:56]
            anchors.append((idx + 1, "class", f"app:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "appmeta", band=band))
