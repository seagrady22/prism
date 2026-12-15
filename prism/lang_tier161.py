"""Prism Tier-161 polyglot skeleton extractors (787-791):
- #787: Visual Studio VSIX, Templates, Snippets, DGML & ASP.NET (.vsixmanifest/.vstemplate/.snippet/.dgml/.cd/.asax/.asa/.skin/.browser/.htc)
- #788: CalculiX/Nastran/Abaqus/OpenFOAM FEM & Parallel VTK (.fbd/.frd/.pvtu/.pvtp/.pvts/.smesh/.case/.nastran/.abaqus/.dyna/.pch/.blockmeshdict/.snappyhexmeshdict/.controldict/.fvschemes/.fvsolution)
- #789: InfluxDB TICKscript, Elasticsearch Painless, Kusto & BI Analytics (.tick/.kapacitor/.painless/.kusto/.xmla/.malloynb/.rel/.pbip/.pbir/.elastic/.solr)
- #790: SystemVerilog Assertions (SVA), FPGA Timing & CAB/DDF (.sva/.twr/.twx/.ddf/.cdf/.wsh/.rbt)
- #791: Music/Audio DSL Aliases & VB6 Text Designers (.chuck/.supercollider/.lilypond/.dsr/.dob/.pag/.dca/.vbe)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import os
import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_vsix_dgml_aspnet_xml_skeleton",
    "extract_fem_openfoam_pvtk_skeleton",
    "extract_tick_painless_bi_query_skeleton",
    "extract_sva_fpga_timing_ddf_skeleton",
    "extract_music_dsl_vb_designer_skeleton",
]

TIER161_SUFFIXES = (
    ".vsixmanifest", ".vstemplate", ".snippet", ".dgml", ".cd", ".asax", ".asa", ".skin", ".browser", ".htc",
    ".fbd", ".frd", ".pvtu", ".pvtp", ".pvts", ".smesh", ".case", ".nastran", ".abaqus", ".dyna", ".pch",
    ".blockmeshdict", ".snappyhexmeshdict", ".controldict", ".fvschemes", ".fvsolution",
    ".tick", ".kapacitor", ".painless", ".kusto", ".xmla", ".malloynb", ".rel", ".pbip", ".pbir", ".elastic", ".solr",
    ".sva", ".twr", ".twx", ".ddf", ".cdf", ".wsh", ".rbt",
    ".chuck", ".supercollider", ".lilypond", ".dsr", ".dob", ".pag", ".dca", ".vbe",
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
    if not n:
        return []
    seen: dict[str, int] = {}
    if not events:
        return _emit_chunks(lines, path, 1, n, "module", fallback, seen, band=band)
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    out: List[SkeletonEvent] = []
    prev_end = 0
    for ev in events:
        s = max(ev.start_line, prev_end + 1)
        e = min(ev.end_line, n)
        if s > e:
            continue
        if s > prev_end + 1:
            out.extend(_emit_chunks(lines, path, prev_end + 1, s - 1, "const", f"{fallback}_gap", seen))
        if s != ev.start_line or e != ev.end_line:
            ev = _make_ev(lines, path, ev.kind, ev.event_id, s, e, ev.signature)
        out.append(ev)
        prev_end = e
    if prev_end < n:
        out.extend(_emit_chunks(lines, path, prev_end + 1, n, "const", f"{fallback}_tail", seen))
    return out


def _clean_ident(raw: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]+", "_", raw.strip()).strip("_")
    return cleaned[:56] if cleaned else default


def _build_from_anchors(
    lines: List[str],
    path: str,
    anchors: List[Tuple[int, str, str, str]],
    fallback: str,
    max_chunk: int = 120,
    band: str | None = None,
) -> List[SkeletonEvent]:
    n = len(lines)
    if not anchors:
        return _finalize_disjoint(path, lines, [], fallback, band=band)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (ln, kind, label, sig) in enumerate(anchors):
        end = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        while end > ln and not lines[end - 1].strip():
            end -= 1
        if end - ln + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, end, sig, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(label, seen), ln, ln + max_chunk - 1, sig, band=band))
            events.extend(_emit_chunks(lines, path, ln + max_chunk, end, "const", f"{label}_cont", seen, max_chunk, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# ---------------------------------------------------------------------------
# #787: Visual Studio VSIX, Templates, Snippets, DGML & ASP.NET
# ---------------------------------------------------------------------------
_VS_XML_RE = re.compile(
    r"^\s*<(PackageManifest|Metadata|Identity|Installation|InstallationTarget|Dependencies|Dependency|"
    r"Assets|Asset|Prerequisites|VSTemplate|TemplateData|TemplateContent|Project|CodeSnippets|CodeSnippet|"
    r"Header|Snippet|Declarations|Code|DirectedGraph|Nodes|Links|Categories|Styles|ClassDiagram|Class|"
    r"Interface|Struct|Enum|browser|browsers|PUBLIC:COMPONENT|PUBLIC:ATTACH|PUBLIC:METHOD|PUBLIC:PROPERTY)\b([^>]*)",
    re.I,
)
_ASAX_RE = re.compile(r"^\s*<%@\s*(Application|Import|Assembly)\b([^%]*)|^\s*(?:public|protected|private|void|Sub|Function)\s+(?:void\s+)?([A-Za-z_]\w*)\s*\(", re.I)


def extract_vsix_dgml_aspnet_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".asax", ".asa"):
        for idx, line in enumerate(lines, 1):
            m = _ASAX_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "module", f"asax:{m.group(1)}_L{idx}", line.strip()))
                elif m.group(3):
                    anchors.append((idx, "func", f"asax:fn_{_clean_ident(m.group(3))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "asax"), band)
    for idx, line in enumerate(lines, 1):
        m = _VS_XML_RE.match(line)
        if m:
            tag, attrs = m.group(1), m.group(2) or ""
            nm = re.search(r'\b(?:Id|Name|Type|Shortcut|Language|Target)\s*=\s*"([^"]+)"', attrs, re.I)
            lbl = _clean_ident(nm.group(1) if nm else f"L{idx}")
            anchors.append((idx, "module" if tag.lower() in ("packagemanifest", "vstemplate", "codesnippet", "directedgraph", "classdiagram", "class", "interface") else "const", f"vs:{tag}_{lbl}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"vs_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #788: CalculiX/Nastran/Abaqus/OpenFOAM FEM & Parallel VTK
# ---------------------------------------------------------------------------
_PVTK_RE = re.compile(r"^\s*<(VTKFile|PUnstructuredGrid|PPolyData|PStructuredGrid|PPointData|PCellData|PPoints|Piece)\b([^>]*)")
_FBD_RE = re.compile(r"^\s*(PNT|LINE|GSUR|BODY|SETA|SETO|SETC|MESH|SEND|COMP|FLIP|ELTY|DIV|SWEP|MOVE|COPY|PLOT|PLUS|READ)\s+(\S+)", re.I)
_FEM_CARD_RE = re.compile(r"^\*([A-Z][A-Z0-9_ -]{1,28})|^(BEGIN BULK|SOL\s+\d+|CEND|SUBCASE\s+\d+|FORMAT|GEOMETRY|VARIABLE|TIME)\b")
_FOAM_BLK_RE = re.compile(r"^([A-Za-z_][\w.-]*)\s*$|^([A-Za-z_][\w.-]*)\s*\{")


def extract_fem_openfoam_pvtk_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".pvtu", ".pvtp", ".pvts"):
        for idx, line in enumerate(lines, 1):
            m = _PVTK_RE.match(line)
            if m and (m.group(1) != "Piece" or len(anchors) < 80):
                attrs = m.group(2) or ""
                src = re.search(r'\bSource\s*=\s*"([^"]+)"', attrs)
                lbl = _clean_ident(src.group(1) if src else f"L{idx}")
                anchors.append((idx, "module", f"pvtk:{m.group(1)}_{lbl}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "pvtk"), band)
    if ext == ".fbd":
        for idx, line in enumerate(lines, 1):
            m = _FBD_RE.match(line)
            if m and (not anchors or idx - anchors[-1][0] >= 12 or m.group(1).upper() in ("SETA", "SETO", "MESH", "SEND")):
                anchors.append((idx, "func", f"fbd:{m.group(1).upper()}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "fbd"), band)
    if ext in (".blockmeshdict", ".snappyhexmeshdict", ".controldict", ".fvschemes", ".fvsolution"):
        for idx, line in enumerate(lines, 1):
            st = line.strip()
            if not st or st.startswith(("//", "/*", "*", "}")):
                continue
            m = _FOAM_BLK_RE.match(line)
            if m and ("{" in line or (idx < len(lines) and lines[idx].strip().startswith(("{", "(")))):
                anchors.append((idx, "module", f"foam:{_clean_ident(m.group(1) or m.group(2))}", st))
        return _apply_band(_build_from_anchors(lines, path, anchors, "foam"), band)
    for idx, line in enumerate(lines, 1):
        m = _FEM_CARD_RE.match(line)
        if m:
            lbl = _clean_ident((m.group(1) or m.group(2)).split(",")[0])
            anchors.append((idx, "module", f"fem:{lbl}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, f"fem_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #789: InfluxDB TICKscript, Elasticsearch Painless, Kusto & BI Analytics
# ---------------------------------------------------------------------------
_TICK_RE = re.compile(r"^\s*(var|stream|batch|dbrp)\s+([A-Za-z_]\w*)|^\s*\|([A-Za-z_]\w*)\s*\(")
_KUSTO_RE = re.compile(r"^\s*(let|\.create(?:-or-alter)?\s+(?:table|function|materialized-view)|\.alter|\.set-or-append)\s+([A-Za-z_]\w*)")
_REL_RE = re.compile(r"^\s*(def|ic|module|entity|bound)\s+([A-Za-z_@][\w.:-]*)")
_PAINLESS_RE = re.compile(r"^\s*(?:def|void|int|long|double|boolean|String|List|Map)\s+([A-Za-z_]\w*)\s*\(")
_XMLA_RE = re.compile(r"^\s*<(Alter|Create|Batch|Discover|Execute|Database|Cube|Dimension|MeasureGroup|Command)\b([^>]*)")


def extract_tick_painless_bi_query_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".tick", ".kapacitor"):
        for idx, line in enumerate(lines, 1):
            m = _TICK_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "module", f"tick:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
                elif m.group(3):
                    anchors.append((idx, "func", f"tick:node_{_clean_ident(m.group(3))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "tick"), band)
    if ext == ".kusto":
        for idx, line in enumerate(lines, 1):
            m = _KUSTO_RE.match(line)
            if m:
                anchors.append((idx, "func", f"kql:{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "kql"), band)
    if ext == ".rel":
        for idx, line in enumerate(lines, 1):
            m = _REL_RE.match(line)
            if m:
                anchors.append((idx, "func" if m.group(1) == "def" else "module", f"rel:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "rel"), band)
    if ext == ".painless":
        for idx, line in enumerate(lines, 1):
            m = _PAINLESS_RE.match(line)
            if m:
                anchors.append((idx, "func", f"painless:{_clean_ident(m.group(1))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "painless"), band)
    if ext == ".xmla":
        for idx, line in enumerate(lines, 1):
            m = _XMLA_RE.match(line)
            if m:
                anchors.append((idx, "module", f"xmla:{m.group(1)}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "xmla"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"bi_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #790: SystemVerilog Assertions (SVA), FPGA Timing & CAB/DDF
# ---------------------------------------------------------------------------
_SVA_RE = re.compile(r"^\s*(module|interface|checker|package|property|sequence|covergroup|function|task|assert\s+property|assume\s+property|cover\s+property|bind)\s+([A-Za-z_]\w*)?")
_TWR_RE = re.compile(r"^(Timing constraint:|Slack \(|Data Sheet report:|Design statistics:|Timing summary:)")
_DDF_RE = re.compile(r"^\.(Set|Option|New|Define)\s+([A-Za-z_][\w=.-]*)", re.I)


def extract_sva_fpga_timing_ddf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".sva":
        for idx, line in enumerate(lines, 1):
            m = _SVA_RE.match(line)
            if m:
                kw = re.sub(r"\s+", "_", m.group(1))
                nm = _clean_ident(m.group(2) or f"L{idx}")
                anchors.append((idx, "class" if kw in ("module", "interface", "checker", "package") else "func", f"sva:{kw}_{nm}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "sva"), band)
    if ext == ".twr":
        for idx, line in enumerate(lines, 1):
            m = _TWR_RE.match(line)
            if m:
                anchors.append((idx, "module", f"twr:{_clean_ident(m.group(1))}_L{idx}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "twr"), band)
    if ext == ".ddf":
        for idx, line in enumerate(lines, 1):
            m = _DDF_RE.match(line)
            if m and (not anchors or idx - anchors[-1][0] >= 8):
                anchors.append((idx, "const", f"ddf:{m.group(1)}_{_clean_ident(m.group(2))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "ddf"), band)
    return _apply_band(_build_from_anchors(lines, path, anchors, f"hw_{ext[1:]}"), band)


# ---------------------------------------------------------------------------
# #791: Music/Audio DSL Aliases & VB6 Text Designers
# ---------------------------------------------------------------------------
_MUSIC_RE = re.compile(r"^\s*(?:(?:public|private|static)\s+)?(class|fun|function|SynthDef|Ndef|Pdef|\\\w+)\s+([A-Za-z_\"\\][\w.:-]*)?")
_VB6_RE = re.compile(r"^\s*(?:Begin\s+\S+\s+(\S+)|(?:Public|Private|Friend)?\s*(?:Static\s+)?(Sub|Function|Property\s+(?:Get|Let|Set))\s+([A-Za-z_]\w*))", re.I)


def extract_music_dsl_vb_designer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".dsr", ".dob", ".pag", ".dca", ".vbe"):
        for idx, line in enumerate(lines, 1):
            m = _VB6_RE.match(line)
            if m:
                if m.group(1):
                    anchors.append((idx, "class", f"vb:obj_{_clean_ident(m.group(1))}", line.strip()))
                elif m.group(3):
                    anchors.append((idx, "func", f"vb:fn_{_clean_ident(m.group(3))}", line.strip()))
        return _apply_band(_build_from_anchors(lines, path, anchors, "vb6"), band)
    for idx, line in enumerate(lines, 1):
        m = _MUSIC_RE.match(line)
        if m:
            kw = _clean_ident(m.group(1).lstrip("\\"))
            nm = _clean_ident((m.group(2) or f"L{idx}").strip('"'))
            anchors.append((idx, "func", f"{ext[1:]}:{kw}_{nm}", line.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, ext[1:]), band)
