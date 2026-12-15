"""Prism Tier-173 zero-dependency skeleton extractors (#847-#851 -> 851 UNIVERSAL LANGUAGES!! Prism v22.0):
1. SAP HANA CDS / ABAP RAP / XSJS & Calculation Views (.asddls/.asbdef/.acds/.hdbtable/.hdbview/.hdbprocedure/.hdbcalculationview/.xsjs/.xsjslib/.xsodata/.hdiconfig/.hdinamespace, #847)
2. LibreOffice XCU/XCS/XBA, Scribus SLA, AbiWord ABW, InCopy ICML & XLIFF 2 (.xcu/.xcs/.xcd/.xba/.xdl/.sla/.abw/.icml/.xliff2, #848)
3. Quantum Chemistry & Solid-State Physics (XCrySDen XSF/BXSF, DFTB+ HSD, Gaussian & mzIdentML/mzTab) (.xsf/.axsf/.bxsf/.hsd/.g09/.g16/.mzid/.mztab, #849)
4. EDA PCB IPC-2581, IPC-D-356 Netlists & SPICE Analysis (.ipc2581/.d356/.meas/.tran/.noise/.stat, #850)
5. Systemd/VPN/Policy Configs, Workflow XOML & OBO-JSON (.journald/.logind/.timesyncd/.coredump/.strongswan/.wireguard/.kyverno/.trivy/.checkov/.xoml/.obojson, #851)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "SAP_HANA_ABAP_RAP_SUFFIXES",
    "LIBREOFFICE_SCRIBUS_ICML_SUFFIXES",
    "QUANTUM_XSF_DFTB_MZID_SUFFIXES",
    "EDA_IPC2581_SPICE_SUFFIXES",
    "SYSTEMD_POLICY_XOML_SUFFIXES",
    "extract_sap_hana_abap_rap_skeleton",
    "extract_libreoffice_scribus_icml_skeleton",
    "extract_quantum_xsf_dftb_mzid_skeleton",
    "extract_eda_ipc2581_spice_skeleton",
    "extract_systemd_policy_xoml_skeleton",
]

SAP_HANA_ABAP_RAP_SUFFIXES: frozenset[str] = frozenset({
    ".asddls", ".asbdef", ".acds", ".hdbtable", ".hdbview", ".hdbprocedure",
    ".hdbcalculationview", ".xsjs", ".xsjslib", ".xsodata", ".hdiconfig", ".hdinamespace",
})

LIBREOFFICE_SCRIBUS_ICML_SUFFIXES: frozenset[str] = frozenset({
    ".xcu", ".xcs", ".xcd", ".xba", ".xdl", ".sla", ".abw", ".icml", ".xliff2",
})

QUANTUM_XSF_DFTB_MZID_SUFFIXES: frozenset[str] = frozenset({
    ".xsf", ".axsf", ".bxsf", ".hsd", ".g09", ".g16", ".mzid", ".mztab",
})

EDA_IPC2581_SPICE_SUFFIXES: frozenset[str] = frozenset({
    ".ipc2581", ".d356", ".meas", ".tran", ".noise", ".stat",
})

SYSTEMD_POLICY_XOML_SUFFIXES: frozenset[str] = frozenset({
    ".journald", ".logind", ".timesyncd", ".coredump", ".strongswan",
    ".wireguard", ".kyverno", ".trivy", ".checkov", ".xoml", ".obojson",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _emit_chunks(lines: list[str], path: str, prefix: str, band: str | None, *, chunk_size: int = 80) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    i = 0
    while i < n:
        if not lines[i].strip():
            i += 1
            continue
        start = i
        end = min(n - 1, i + chunk_size - 1)
        while end > start and not lines[end].strip():
            end -= 1
        out.append(_make_ev(lines, path, "block", f"{prefix}:block@L{start + 1}", start + 1, end + 1, lines[start].strip(), band))
        i = end + 1
    return tuple(out)


def _partition_by_anchors(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 120,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _emit_chunks(lines, path, prefix, band, chunk_size=80)
    anchors.sort(key=lambda a: a[0])
    dedup: list[tuple[int, str, str, str]] = []
    seen_lines: set[int] = set()
    for a in anchors:
        if a[0] not in seen_lines:
            seen_lines.add(a[0])
            dedup.append(a)

    out: list[SkeletonEvent] = []
    seen_ids: dict[str, int] = {}

    def _add(start_0: int, end_0: int, kind: str, name: str, sig: str) -> None:
        while start_0 <= end_0 and not lines[start_0].strip():
            start_0 += 1
        while end_0 >= start_0 and not lines[end_0].strip():
            end_0 -= 1
        if start_0 > end_0:
            return
        if end_0 - start_0 + 1 > max_span:
            cur = start_0
            part = 0
            while cur <= end_0:
                while cur <= end_0 and not lines[cur].strip():
                    cur += 1
                if cur > end_0:
                    break
                ce = min(end_0, cur + max_span - 1)
                while ce > cur and not lines[ce].strip():
                    ce -= 1
                sub_name = name if part == 0 else f"{name}_p{part + 1}"
                base_id = f"{prefix}:{sub_name}"
                cnt = seen_ids.get(base_id, 0)
                seen_ids[base_id] = cnt + 1
                eid = base_id if cnt == 0 else f"{base_id}@L{cur + 1}"
                out.append(_make_ev(lines, path, kind if part == 0 else "block", eid, cur + 1, ce + 1, sig if part == 0 else lines[cur].strip(), band))
                cur = ce + 1
                part += 1
            return
        base_id = f"{prefix}:{name}"
        cnt = seen_ids.get(base_id, 0)
        seen_ids[base_id] = cnt + 1
        eid = base_id if cnt == 0 else f"{base_id}@L{start_0 + 1}"
        out.append(_make_ev(lines, path, kind, eid, start_0 + 1, end_0 + 1, sig, band))

    if dedup[0][0] > 0:
        _add(0, dedup[0][0] - 1, "doc", "preamble", lines[0].strip() or prefix)
    for idx, (s0, kind, name, sig) in enumerate(dedup):
        e0 = (dedup[idx + 1][0] - 1) if idx + 1 < len(dedup) else (n - 1)
        _add(s0, e0, kind, name, sig)
    return tuple(out)


_XML_ATTR_RX = re.compile(r'\b(?:name|id|oor:name|Self|ID|Name|type|idref)\s*=\s*["\']([^"\']+)["\']')

# ----------------------------------------------------------------------------- #847 SAP HANA / ABAP RAP / XSJS
_SAP_CDS_RX = re.compile(
    r"^\s*(?:define\s+(?:root\s+)?(?:view\s+entity|view|abstract\s+entity|custom\s+entity|table\s+function|behavior\s+for)\s+([A-Za-z0-9_/$]+)"
    r"|(?:COLUMN\s+|ROW\s+)?TABLE\s+\"?([A-Za-z0-9_.$/]+)\"?"
    r"|VIEW\s+\"?([A-Za-z0-9_.$/]+)\"?"
    r"|PROCEDURE\s+\"?([A-Za-z0-9_.$/]+)\"?"
    r"|(?:action|determination|validation|association)\s+([A-Za-z0-9_]+)"
    r"|function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\("
    r"|service\s*\{)",
    re.I,
)
_SAP_CALC_XML_RX = re.compile(r"^\s*<(?:Calculation:)?(scenario|dataSources|DataSource|calculationViews|calculationView|logicalModel|attribute|measure)\b([^>]*)")


def extract_sap_hana_abap_rap_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """SAP HANA CDS/ABAP RAP (.asddls/.asbdef/.hdbtable/.hdbview/.hdbprocedure/.hdbcalculationview/.xsjs) (#847)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "asddls"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("--"):
            continue
        if ext == "hdbcalculationview":
            mx = _SAP_CALC_XML_RX.match(raw)
            if mx:
                tag = mx.group(1)
                ma = _XML_ATTR_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag in ("scenario", "calculationView") else "section", nm, s))
            continue
        if ext in ("hdiconfig", "hdinamespace"):
            mj = re.match(r'^\s*"([A-Za-z0-9_./-]+)"\s*:', raw)
            if mj:
                anchors.append((i, "const", f"cfg_{_slug(mj.group(1))}", s))
            continue
        ms = _SAP_CDS_RX.match(raw)
        if ms:
            nm = next((g for g in ms.groups() if g), f"service_{i + 1}")
            low = s.lower()
            kind = "func" if ("procedure" in low or low.startswith(("function", "action", "determination", "validation"))) else "class"
            anchors.append((i, kind, _slug(nm), s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #848 LibreOffice XCU/XCS/XBA, Scribus SLA, AbiWord, ICML, XLIFF2
_LO_XML_RX = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(component-data|component-schema|node|group|set|prop|templates|script:module|"
    r"DOCUMENT|PAGE|PAGEOBJECT|STYLE|COLOR|Story|ParagraphStyleRange|CharacterStyleRange|section|p|file|unit|segment)\b([^>]*)"
)
_XBA_SUB_RX = re.compile(r"^\s*(?:(?:Public|Private|Global)\s+)?(Sub|Function|Type|Enum)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_libreoffice_scribus_icml_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """LibreOffice .xcu/.xcs/.xba/.xdl, Scribus .sla, AbiWord .abw, InCopy .icml & .xliff2 (#848)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xcu"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        if ext == "xba":
            mb = _XBA_SUB_RX.match(raw)
            if mb:
                kw, nm = mb.group(1).lower(), _slug(mb.group(2))
                anchors.append((i, "func" if kw in ("sub", "function") else "class", f"{kw}_{nm}", s))
                continue
        mx = _LO_XML_RX.match(raw)
        if mx:
            tag = mx.group(1)
            ma = _XML_ATTR_RX.search(mx.group(2))
            nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
            kind = "class" if tag in ("component-data", "component-schema", "DOCUMENT", "Story", "file") else "section"
            anchors.append((i, kind, nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #849 Quantum XSF/BXSF, DFTB+ HSD, Gaussian, mzIdentML/mzTab
_XSF_SEC_RX = re.compile(
    r"^\s*(CRYSTAL|SLAB|POLYMER|MOLECULE|ATOMS|PRIMVEC|CONVVEC|PRIMCOORD|CONVCOORD|"
    r"BEGIN_BLOCK_DATAGRID_3D|BEGIN_DATAGRID_3D_\S+|BEGIN_BLOCK_BANDGRID_3D|BEGIN_INFO|ANIMSTEPS)\b"
)
_HSD_BLK_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*([A-Za-z_][A-Za-z0-9_-]*)?\s*\{")
_GAUSS_RX = re.compile(r"^(%[A-Za-z]+=\S+|#[PTN]?[\s/].+|--Link1--)")
_MZID_RX = re.compile(r"^\s*<(MzIdentML|SequenceCollection|DBSequence|Peptide|AnalysisProtocolCollection|SpectrumIdentificationProtocol|DataCollection|SpectrumIdentificationList)\b([^>]*)")
_MZTAB_RX = re.compile(r"^(MTD|PRH|PEH|PSH|SMH|COM)\t([^\t\n]+)")


def extract_quantum_xsf_dftb_mzid_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """XCrySDen .xsf/.axsf/.bxsf, DFTB+ .hsd, Gaussian .g09/.g16 & proteomics .mzid/.mztab (#849)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "xsf"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#") and ext not in ("g09", "g16"):
            continue
        if ext in ("xsf", "axsf", "bxsf"):
            mx = _XSF_SEC_RX.match(raw)
            if mx:
                anchors.append((i, "section", f"xsf_{_slug(mx.group(1))}", s))
            continue
        if ext == "hsd":
            mh = _HSD_BLK_RX.match(raw)
            if mh:
                nm = f"{_slug(mh.group(1))}_{_slug(mh.group(2))}" if mh.group(2) else _slug(mh.group(1))
                anchors.append((i, "section", nm, s))
            continue
        if ext in ("g09", "g16"):
            mg = _GAUSS_RX.match(s)
            if mg:
                anchors.append((i, "section", f"gauss_{_slug(mg.group(1)[:28])}_{i + 1}", s))
            continue
        if ext == "mzid":
            mm = _MZID_RX.match(raw)
            if mm:
                tag = mm.group(1)
                ma = _XML_ATTR_RX.search(mm.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag == "MzIdentML" else "section", nm, s))
            continue
        if ext == "mztab":
            mt = _MZTAB_RX.match(raw)
            if mt and mt.group(1) in ("PRH", "PEH", "PSH", "SMH"):
                anchors.append((i, "section", f"tbl_{mt.group(1)}_{i + 1}", s))
            elif mt and mt.group(1) == "MTD" and not anchors:
                anchors.append((i, "section", "mtd_header", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #850 EDA IPC-2581, IPC-D-356, SPICE .meas/.tran/.noise
_IPC_XML_RX = re.compile(
    r"^\s*<(IPC-2581|Content|LogisticHeader|HistoryRecord|Bom|Ecad|CadHeader|CadData|Layer|Stackup|Step|Package|Component|LogicalNet|LayerFeature)\b([^>]*)"
)
_SPICE_DOT_RX = re.compile(r"^\s*\.(meas(?:ure)?|tran|ac|dc|noise|param|subckt|model|func|include|lib|step|ic|control)\b\s*([^\n]*)", re.I)
_D356_SEC_RX = re.compile(r"^(P\s+\S+|C\s+\S+|317|327|367|999)")


def extract_eda_ipc2581_spice_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """IPC-2581 PCB XML, IPC-D-356 netlists & SPICE .meas/.tran/.noise/.stat files (#850)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ipc2581"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("*"):
            continue
        if ext == "ipc2581":
            mi = _IPC_XML_RX.match(raw)
            if mi:
                tag = mi.group(1)
                ma = _XML_ATTR_RX.search(mi.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag in ("IPC-2581", "Ecad", "Step") else "section", nm, s))
            continue
        if ext == "d356":
            md = _D356_SEC_RX.match(raw)
            if md and (raw.startswith("P ") or raw.startswith("999")):
                anchors.append((i, "section", f"d356_{_slug(md.group(1))}_{i + 1}", s))
            continue
        ms = _SPICE_DOT_RX.match(raw)
        if ms:
            kw = ms.group(1).lower()
            toks = ms.group(2).split()
            arg = _slug(toks[0]) if toks else str(i + 1)
            anchors.append((i, "func" if kw in ("subckt", "func", "meas", "measure") else "section", f"{kw}_{arg}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #851 Systemd/VPN/Policy/XOML/OBOJSON
_INI_HDR_RX = re.compile(r"^\s*\[([^\]]+)\]")
_YAML_TOP_RX = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*(.*)")
_XOML_RX = re.compile(r"^\s*<(?:[A-Za-z0-9_-]+:)?([A-Z][A-Za-z0-9_]*Workflow|[A-Z][A-Za-z0-9_]*Activity|SequenceActivity|IfElseActivity|StateActivity|EventDrivenActivity)\b([^>]*)")
_OBO_KEY_RX = re.compile(r'^\s*"(graphs|nodes|edges|id|lbl|meta|propertyChainAxioms)"\s*:')


def extract_systemd_policy_xoml_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Systemd/WireGuard/StrongSwan INI, Kyverno/Trivy/Checkov policy, .xoml & .obojson (#851)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wireguard"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            continue
        if ext == "xoml":
            mx = _XOML_RX.match(raw)
            if mx:
                tag = mx.group(1)
                ma = _XML_ATTR_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if "Workflow" in tag else "block", nm, s))
            continue
        if ext == "obojson":
            mo = _OBO_KEY_RX.match(raw)
            if mo:
                anchors.append((i, "section", f"obo_{mo.group(1)}_{i + 1}", s))
            continue
        mi = _INI_HDR_RX.match(raw)
        if mi:
            anchors.append((i, "section", f"sec_{_slug(mi.group(1))}", s))
            continue
        my = _YAML_TOP_RX.match(raw)
        if my and not raw.startswith((" ", "\t")):
            anchors.append((i, "section", f"key_{_slug(my.group(1))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)
