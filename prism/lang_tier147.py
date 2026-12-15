"""Prism Tier-147 polyglot skeleton extractors (717-721 — MILESTONE 14,000 OSS REPOS!!):
- #717: Google Closure Templates (Soy) & DustJS (.soy/.dust)
- #718: Modern .NET XML Solutions, SQL Projects & VSTest Configs (.slnx/.sqlproj/.runsettings/.shfbproj/.vdproj)
- #719: NASA Planetary PVL & IVOA Astronomy ADQL/IRAF (.pvl/.adql/.ncdump/.iraf/.ucd)
- #720: Eclipse Sirius & OMG BPMN2 / DMN2 Modeling XML (.bpmn2/.dmn2/.aird)
- #721: SWIG C/C++ Multi-Language Bridge Interface (.i) & Esoteric DSLs (.rock/.lolcode/.befunge/.intercal)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_closure_soy_dust_template_skeleton",
    "extract_dotnet_slnx_sqlproj_runsettings_skeleton",
    "extract_nasa_pvl_ivoa_adql_sci_skeleton",
    "extract_omg_bpmn2_dmn2_sirius_xml_skeleton",
    "extract_swig_iface_rockstar_dsl_skeleton",
]

TIER147_SUFFIXES = (
    ".soy", ".dust",
    ".slnx", ".sqlproj", ".runsettings", ".shfbproj", ".vdproj",
    ".pvl", ".adql", ".ncdump", ".iraf", ".ucd",
    ".bpmn2", ".dmn2", ".aird",
    ".i", ".rock", ".lolcode", ".befunge", ".intercal",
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
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw.strip()).strip("_")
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
# #717: Google Closure Templates (Soy) & DustJS (.soy/.dust)
# ---------------------------------------------------------------------------
_SOY_DECL_RE = re.compile(
    r"^\s*\{(namespace|delpackage|alias|import|template|deltemplate|element|extern|const)\b([^}]*)\}"
)
_DUST_BLK_RE = re.compile(r"^\s*\{([#<>+@:])([A-Za-z0-9_./-]+)")


def extract_closure_soy_dust_template_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "*", "{!")):
            continue
        ms = _SOY_DECL_RE.match(st)
        if ms:
            kw, body = ms.group(1), ms.group(2).strip()
            nm = _clean_ident(body.split()[0].lstrip(".") if body else f"L{i}")
            kind = "imports" if kw in ("namespace", "delpackage", "alias", "import") else ("func" if kw in ("template", "deltemplate", "element", "extern") else "const")
            anchors.append((i, kind, f"soy:{kw}_{nm}", st))
            continue
        if path.lower().endswith(".dust"):
            md = _DUST_BLK_RE.match(st)
            if md:
                op, nm = md.group(1), _clean_ident(md.group(2))
                kind = "imports" if op == ">" else ("func" if op in ("<", "+") else "class")
                anchors.append((i, kind, f"dust:{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "soy_tmpl"), band)


# ---------------------------------------------------------------------------
# #718: Modern .NET XML Solutions, SQL Projects & VSTest Configs (.slnx/.sqlproj/.runsettings/.shfbproj/.vdproj)
# ---------------------------------------------------------------------------
_SLNX_TAG_RE = re.compile(
    r"^\s*<(Solution|Folder|Project|Configurations|Platform|BuildType|PropertyGroup|ItemGroup|Target|Import|RunSettings|RunConfiguration|DataCollectionRunSettings|DataCollectors|TestRunParameters|MSTest|NUnit|LoggerRunSettings)(?![A-Za-z0-9_-])([^>]*)",
    re.IGNORECASE,
)


def extract_dotnet_slnx_sqlproj_runsettings_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _SLNX_TAG_RE.match(st)
        if m:
            tag, attrs = m.group(1), m.group(2)
            nm = re.search(r'\b(?:Name|Path|Include|Condition|Project)="([^"]{1,48})"', attrs)
            lbl = f"sln:{tag}_{_clean_ident(nm.group(1))}" if nm else f"sln:{tag}_L{i}"
            kind = "imports" if tag.lower() == "import" else ("func" if tag.lower() == "target" else "class")
            anchors.append((i, kind, lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "dotnet_proj"), band)


# ---------------------------------------------------------------------------
# #719: NASA Planetary PVL & IVOA Astronomy ADQL/IRAF (.pvl/.adql/.ncdump/.iraf/.ucd)
# ---------------------------------------------------------------------------
_PVL_BLK_RE = re.compile(r"^\s*(OBJECT|GROUP|PDS_VERSION_ID|RECORD_TYPE|FILE_RECORDS|SPACECRAFT_NAME|INSTRUMENT_NAME)\s*=\s*([^\r\n;]{1,56})", re.IGNORECASE)
_ADQL_SEC_RE = re.compile(r"^\s*(SELECT|FROM|WHERE|JOIN|GROUP\s+BY|ORDER\s+BY|WITH|dimensions|variables|data|procedure|task|netcdf)\b\s*([^\r\n{;]{0,48})", re.IGNORECASE)


def extract_nasa_pvl_ivoa_adql_sci_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("/*", "#", "--", "//")):
            continue
        mp = _PVL_BLK_RE.match(st)
        if mp:
            kw, val = mp.group(1).upper(), _clean_ident(mp.group(2))
            kind = "class" if kw in ("OBJECT", "GROUP") else "imports"
            anchors.append((i, kind, f"pvl:{kw.lower()}_{val}", st))
            continue
        ma = _ADQL_SEC_RE.match(st)
        if ma:
            kw = _clean_ident(ma.group(1).lower())
            arg = _clean_ident(ma.group(2).split(",")[0] or f"L{i}")
            anchors.append((i, "func" if kw in ("select", "procedure", "task") else "class", f"astro:{kw}_{arg}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "nasa_pvl"), band)


# ---------------------------------------------------------------------------
# #720: Eclipse Sirius & OMG BPMN2 / DMN2 Modeling XML (.bpmn2/.dmn2/.aird)
# ---------------------------------------------------------------------------
_BPMN_TAG_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(definitions|process|subProcess|startEvent|endEvent|userTask|serviceTask|scriptTask|task|exclusiveGateway|parallelGateway|sequenceFlow|decision|decisionTable|inputData|businessKnowledgeModel|DAnalysis|ownedViews|ownedRepresentationDescriptors)(?![A-Za-z0-9_-])([^>]*)",
    re.IGNORECASE,
)


def extract_omg_bpmn2_dmn2_sirius_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _BPMN_TAG_RE.match(st)
        if m:
            tag, attrs = m.group(1), m.group(2)
            nm = re.search(r'\bname="([^"]{1,44})"', attrs) or re.search(r'\bid="([^"]{1,44})"', attrs)
            lbl = f"bpmn:{tag}_{_clean_ident(nm.group(1))}" if nm else f"bpmn:{tag}_L{i}"
            kind = "func" if "task" in tag.lower() or "decision" in tag.lower() else "class"
            anchors.append((i, kind, lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "bpmn2_xml"), band)


# ---------------------------------------------------------------------------
# #721: SWIG C/C++ Multi-Language Bridge Interface (.i) & Esoteric DSLs (.rock/.lolcode/.befunge/.intercal)
# ---------------------------------------------------------------------------
_SWIG_DIR_RE = re.compile(
    r"^\s*%(module|include|import|typemap|apply|clear|extend|template|rename|ignore|feature|inline|init|header|wrapper|pythoncode|javacode|csbody|fragment|define|constant|exception|newobject|delobject|contract|director|naturalvar|array_class|pointer_functions)\b([^\r\n{;]{0,60})"
)
_SWIG_C_DECL_RE = re.compile(
    r"^\s*(?:(?:template\s*<[^>]+>\s*)?(?:class|struct|enum(?:\s+class)?|namespace|union)\s+([A-Za-z_][A-Za-z0-9_:]*)|(?:extern\s+\"C\"\s+)?(?:static\s+|inline\s+|virtual\s+|const\s+)*[A-Za-z_][A-Za-z0-9_:*&<>, ]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:const)?\s*\{?)"
)
_ROCK_FN_RE = re.compile(r"^([A-Z][A-Za-z0-9 ]{1,36})\s+takes\s+|^\s*(HAI|HOW\s+IZ\s+I|KTHXBYE)\b\s*([A-Za-z0-9_]*)")


def extract_swig_iface_rockstar_dsl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_swig = path.lower().endswith(".i")
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "*", "BTW")):
            continue
        if is_swig:
            if st.startswith("#include"):
                anchors.append((i, "imports", f"swig:inc_L{i}", st))
                continue
            ms = _SWIG_DIR_RE.match(st)
            if ms:
                kw, arg = ms.group(1), ms.group(2).strip()
                if kw == "template":
                    mt = re.search(r"\(([^)]{1,40})\)", arg)
                    nm = _clean_ident(mt.group(1) if mt else arg[:40], f"L{i}")
                else:
                    nm = _clean_ident(re.sub(r"\([^)]*\)", "", arg).strip(' "<>()')[:40] or f"L{i}")
                kind = "imports" if kw in ("module", "include", "import") else ("func" if kw in ("typemap", "extend", "inline", "init", "pythoncode", "exception", "define") else "class")
                anchors.append((i, kind, f"swig:{kw}_{nm}", st))
                continue
            if st.startswith("%{"):
                anchors.append((i, "imports", f"swig:verbatim_L{i}", st))
                continue
            if len(ln) - len(ln.lstrip(" \t")) <= 4:
                mc = _SWIG_C_DECL_RE.match(ln)
                if mc:
                    nm = mc.group(1) or mc.group(2)
                    if nm and nm not in ("if", "for", "while", "switch", "return", "else"):
                        anchors.append((i, "class" if mc.group(1) else "func", f"swig:{_clean_ident(nm)}", st))
            continue
        mr = _ROCK_FN_RE.match(ln)
        if mr:
            nm = _clean_ident(mr.group(1) or mr.group(3) or mr.group(2) or f"L{i}")
            anchors.append((i, "func", f"eso:{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "swig_iface"), band)
