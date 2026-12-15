"""Prism Tier-188 zero-dependency skeleton extractors (#922-#926 -> 926 Universal Languages, Prism v23.5):
1. Esterel, Rebeca & NASA JPF Reactive Formal Verification (.strl/.esterel/.rebeca/.jpf/.ctlspec/.ltlspec/.nuv, #922)
2. EPICS State Notation Language (SNL), IOC Substitutions & Tango/ROS IDL (.snl/.substitutions/.stcmd/.pogo/.rosmsg/.rossrv/.rosaction, #923)
3. AMBER, VMD & ChimeraX Molecular Dynamics Scripts (.leaprc/.tleap/.cpptraj/.ptraj/.mdin/.vmd/.cxc/.xplor/.topol, #924)
4. QLC+ DMX Stage Lighting Fixtures & Workspaces (.qxf/.qxw/.qxm/.gdtf/.d4, #925)
5. Langium Grammar, Racket Pollen & Lout Document Workbenches (.langium/.pollen/.lout, #926)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ESTEREL_REBECA_JPF_SUFFIXES",
    "EPICS_SNL_IOC_SUFFIXES",
    "AMBER_VMD_CHIMERAX_SUFFIXES",
    "QLCPLUS_DMX_LIGHTING_SUFFIXES",
    "LANGIUM_POLLEN_LOUT_SUFFIXES",
    "extract_esterel_rebeca_jpf_skeleton",
    "extract_epics_snl_ioc_skeleton",
    "extract_amber_vmd_chimerax_skeleton",
    "extract_qlcplus_dmx_lighting_skeleton",
    "extract_langium_pollen_lout_skeleton",
]

ESTEREL_REBECA_JPF_SUFFIXES: frozenset[str] = frozenset({
    ".strl", ".esterel", ".rebeca", ".jpf", ".ctlspec", ".ltlspec", ".nuv",
})

EPICS_SNL_IOC_SUFFIXES: frozenset[str] = frozenset({
    ".snl", ".substitutions", ".stcmd", ".pogo", ".rosmsg", ".rossrv", ".rosaction",
})

AMBER_VMD_CHIMERAX_SUFFIXES: frozenset[str] = frozenset({
    ".leaprc", ".tleap", ".cpptraj", ".ptraj", ".mdin", ".vmd", ".cxc", ".xplor", ".topol",
})

QLCPLUS_DMX_LIGHTING_SUFFIXES: frozenset[str] = frozenset({
    ".qxf", ".qxw", ".qxm", ".gdtf", ".d4",
})

LANGIUM_POLLEN_LOUT_SUFFIXES: frozenset[str] = frozenset({
    ".langium", ".pollen", ".lout",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, pfx: str, band: str | None, max_chunk: int = 160) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    evs: list[SkeletonEvent] = []
    cur, idx = 1, 1
    while cur <= n:
        end = min(n, cur + max_chunk - 1)
        sig = next((lines[k - 1] for k in range(cur, end + 1) if lines[k - 1].strip()), f"{pfx} part {idx}")
        evs.append(_make_ev(lines, path, "block", f"{pfx}:part_{idx}", cur, end, sig, band))
        cur, idx = end + 1, idx + 1
    return tuple(evs)


def _emit_anchored(
    lines: list[str],
    path: str,
    pfx: str,
    band: str | None,
    anchors: list[tuple[int, str, str, str]],
) -> tuple[SkeletonEvent, ...]:
    if not anchors:
        return _chunk_fallback(lines, path, pfx, band)
    n = len(lines)
    evs: list[SkeletonEvent] = []
    seen: dict[str, int] = {}

    def _uniq(base: str) -> str:
        c = seen.get(base, 0) + 1
        seen[base] = c
        return base if c == 1 else f"{base}_{c}"

    if anchors[0][0] > 1:
        end_h = anchors[0][0] - 1
        while end_h > 1 and not lines[end_h - 1].strip():
            end_h -= 1
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sub, part = 1, 1
            while sub <= end_h:
                sub_e = min(end_h, sub + 240 - 1)
                sig = next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), f"{pfx} header")
                eid = _uniq(f"{pfx}:header" if part == 1 else f"{pfx}:header_p{part}")
                evs.append(_make_ev(lines, path, "imports" if part == 1 else "block", eid, sub, sub_e, sig, band))
                sub, part = sub_e + 1, part + 1

    for i, (start, kind, name, sig) in enumerate(anchors):
        end = (anchors[i + 1][0] - 1) if (i + 1 < len(anchors)) else n
        while end > start and not lines[end - 1].strip():
            end -= 1
        if end - start + 1 > 420:
            sub, part = start, 1
            while sub <= end:
                sub_e = min(end, sub + 240 - 1)
                eid = _uniq(f"{pfx}:{name}" if part == 1 else f"{pfx}:{name}_p{part}")
                ssig = sig if part == 1 else next((lines[k - 1] for k in range(sub, sub_e + 1) if lines[k - 1].strip()), sig)
                evs.append(_make_ev(lines, path, kind if part == 1 else "block", eid, sub, sub_e, ssig, band))
                sub, part = sub_e + 1, part + 1
        else:
            evs.append(_make_ev(lines, path, kind, _uniq(f"{pfx}:{name}"), start, end, sig, band))
    return tuple(evs)


# ---------------------------------------------------------------------------
# 1. Esterel, Rebeca & NASA JPF Reactive Formal Verification (#922)
# ---------------------------------------------------------------------------
_ESTEREL_DECL_RX = re.compile(
    r"^\s*(module|function|procedure|task|type|constant|relation|sensor|input|output|inputoutput|return|signal)\s+([A-Za-z_][A-Za-z0-9_]*)\b",
    re.IGNORECASE,
)
_REBECA_DECL_RX = re.compile(
    r"^\s*(reactiveclass|env|main|knownrebecs|statevars|msgsrv|featurevar|property|define|Assertion|LTL|CTL)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?"
)
_JPF_PROP_RX = re.compile(r"^\s*(@using|@include|target|classpath|listener|search\.class|vm\.storage\.class|symbolic\.method|[A-Za-z0-9_.-]+)\s*[+:]?=")
_NUV_SEC_RX = re.compile(r"^\s*(MODULE|VAR|IVAR|FROZENVAR|DEFINE|ASSIGN|INIT|TRANS|INVAR|FAIRNESS|CTLSPEC|LTLSPEC|INVARSPEC|COMPUTE)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?")


def extract_esterel_rebeca_jpf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "strl"
    anchors: list[tuple[int, str, str, str]] = []
    seen_jpf_groups: set[str] = set()
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("%", "//", "#", "/*", "--")):
            continue
        if ext == ".jpf":
            m = _JPF_PROP_RX.match(ln)
            if m:
                key = m.group(1)
                grp = key.split(".")[0]
                if key.startswith("@") or key in ("target", "classpath", "listener") or grp not in seen_jpf_groups:
                    seen_jpf_groups.add(grp)
                    kind = "imports" if key.startswith("@") or key == "classpath" else "config"
                    anchors.append((idx, kind, _slug(key), s))
            continue
        m_nuv = _NUV_SEC_RX.match(ln)
        if m_nuv and ext in (".nuv", ".ctlspec", ".ltlspec"):
            kw = m_nuv.group(1).upper()
            nm = m_nuv.group(2) or kw.lower()
            kind = "class" if kw == "MODULE" else ("test" if "SPEC" in kw else "block")
            anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
            continue
        m_reb = _REBECA_DECL_RX.match(ln)
        if m_reb and ext == ".rebeca":
            kw = m_reb.group(1)
            nm = m_reb.group(2) or kw
            kind = "class" if kw == "reactiveclass" else ("function" if kw in ("msgsrv", "main") else "block")
            anchors.append((idx, kind, f"{kw.lower()}_{_slug(nm)}", s))
            continue
        m_est = _ESTEREL_DECL_RX.match(ln)
        if m_est:
            kw = m_est.group(1).lower()
            nm = m_est.group(2)
            if kw in ("module", "function", "procedure", "task", "type"):
                kind = "class" if kw == "module" else ("function" if kw in ("function", "procedure", "task") else "type")
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            elif not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "config", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "STATE", anchors)


# ---------------------------------------------------------------------------
# 2. EPICS State Notation Language (SNL), IOC Substitutions & Tango/ROS (#923)
# ---------------------------------------------------------------------------
_SNL_DECL_RX = re.compile(
    r"^\s*(program|ss|state|entry|exit|when|option|assign|monitor|sync|evflag|int|short|long|char|float|double|string|void|%%)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_SUB_FILE_RX = re.compile(r'^\s*(file|pattern|global)\s+["\']?([^"\'\s{]+)')
_STCMD_CMD_RX = re.compile(
    r"^\s*(epicsEnvSet|dbLoadDatabase|dbLoadRecords|dbLoadTemplate|iocInit|seq|asynSetOption|drvAsyn\w+|cd|var)\b(.*)$"
)
_POGO_TAG_RX = re.compile(r"^\s*<(classes|commands|attributes|pipes|states|deviceProperties|classProperties|status)\b[^>]*?(?:name=\"([^\"]+)\")?")
_ROS_FIELD_RX = re.compile(r"^\s*(---|[A-Za-z0-9_/]+(?:\[\d*\])?\s+[A-Za-z_][A-Za-z0-9_]*)")


def extract_epics_snl_ioc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "snl"
    anchors: list[tuple[int, str, str, str]] = []
    sec_idx = 0
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "//", "/*")):
            continue
        if ext == ".substitutions":
            m = _SUB_FILE_RX.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)
                anchors.append((idx, "class" if kw == "file" else "config", f"{kw}_{_slug(nm)}", s))
            continue
        if ext == ".stcmd":
            m = _STCMD_CMD_RX.match(ln)
            if m:
                cmd = m.group(1)
                arg = _slug(m.group(2).strip().split()[0] if m.group(2).strip() else cmd)
                if cmd in ("dbLoadDatabase", "dbLoadRecords", "dbLoadTemplate", "iocInit", "seq") or not anchors or (idx - anchors[-1][0]) >= 5:
                    anchors.append((idx, "function" if cmd in ("iocInit", "seq") else "config", f"{_slug(cmd)}_{arg}", s))
            continue
        if ext == ".pogo":
            m = _POGO_TAG_RX.match(ln)
            if m:
                tag = m.group(1)
                nm = m.group(2) or tag
                anchors.append((idx, "class" if tag == "classes" else "function", f"{tag}_{_slug(nm)}", s))
            continue
        if ext in (".rosmsg", ".rossrv", ".rosaction"):
            if s == "---":
                sec_idx += 1
                anchors.append((idx, "type", f"section_{sec_idx}", f"--- section {sec_idx}"))
            elif not anchors or (idx - anchors[-1][0]) >= 8:
                m = _ROS_FIELD_RX.match(ln)
                if m:
                    toks = s.split()
                    nm = toks[1] if len(toks) >= 2 else toks[0]
                    anchors.append((idx, "type", f"field_{_slug(nm)}", s))
            continue
        m_snl = _SNL_DECL_RX.match(ln)
        if m_snl:
            kw, nm = m_snl.group(1), m_snl.group(2)
            if kw in ("program", "ss", "state"):
                kind = "class" if kw in ("program", "ss") else "function"
                anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            elif kw in ("entry", "exit", "when"):
                anchors.append((idx, "block", f"{kw}_{_slug(nm)}", s))
            elif kw in ("option", "assign", "monitor", "sync", "evflag") and (not anchors or (idx - anchors[-1][0]) >= 6):
                anchors.append((idx, "config", f"{kw}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "CONTROL", anchors)


# ---------------------------------------------------------------------------
# 3. AMBER, VMD & ChimeraX Molecular Dynamics Scripts (#924)
# ---------------------------------------------------------------------------
_AMBER_CMD_RX = re.compile(
    r"^\s*(parm|trajin|trajout|reference|strip|autoimage|rms|rmsd|atomicfluct|distance|angle|dihedral|hbond|radial|cluster|pca|matrix|diagmatrix|run|go|source|loadamberparams|loadoff|loadpdb|saveamberparm|savepdb|solvatebox|addions|proc|set|mol|atomselect|open|close|save|preset|color|surface|cartoon|lighting|movie|defattr|alias)\b(.*)$",
    re.IGNORECASE,
)
_MDIN_NAMELIST_RX = re.compile(r"^\s*&([A-Za-z_][A-Za-z0-9_]*)\b")
_TOPOL_SEC_RX = re.compile(r"^\s*\[\s*([A-Za-z0-9_.-]+)\s*\]")
_XPLOR_SEC_RX = re.compile(r"^\s*(remarks|segment|topology|parameter|coordinates|structure|dynamics|minimize|vector|eval|for|while)\b", re.IGNORECASE)


def extract_amber_vmd_chimerax_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "cpptraj"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "!", ";")):
            continue
        m_nl = _MDIN_NAMELIST_RX.match(ln)
        if m_nl:
            anchors.append((idx, "config", f"namelist_{_slug(m_nl.group(1))}", s))
            continue
        m_top = _TOPOL_SEC_RX.match(ln)
        if m_top:
            anchors.append((idx, "class", f"section_{_slug(m_top.group(1))}", s))
            continue
        if ext == ".xplor":
            m_xp = _XPLOR_SEC_RX.match(ln)
            if m_xp:
                kw = m_xp.group(1).lower()
                anchors.append((idx, "block", f"{kw}_L{idx}", s))
            continue
        m_cmd = _AMBER_CMD_RX.match(ln)
        if m_cmd:
            kw = m_cmd.group(1).lower()
            rest = m_cmd.group(2).strip()
            tok = _slug(rest.split()[0]) if rest else kw
            if kw in ("proc", "alias", "parm", "trajin", "trajout", "run", "go", "saveamberparm", "open", "movie") or not anchors or (idx - anchors[-1][0]) >= 6:
                kind = "function" if kw in ("proc", "alias", "run", "go") else ("imports" if kw in ("source", "parm", "trajin", "loadamberparams", "loadoff", "loadpdb", "open") else "block")
                anchors.append((idx, kind, f"{kw}_{tok}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 4. QLC+ DMX Stage Lighting Fixtures & Workspaces (#925)
# ---------------------------------------------------------------------------
_QLC_TAG_RX = re.compile(
    r"^\s*<(FixtureDefinition|Creator|Channel|Mode|Head|Physical|Engine|Fixture|Function|VirtualConsole|Frame|Button|Slider|SimpleDesk|FixtureType|DMXModes|DMXMode|Geometries|AttributeDefinitions)\b([^>]*)>"
)
_XML_NAME_ATTR_RX = re.compile(r'\b(?:Name|ID|Channel|Type)="([^"]+)"')
_D4_TAG_RX = re.compile(r"^\s*<(Fixture|Control|Attribute|Mode|Palette|Macro)\b([^>]*)>")


def extract_qlcplus_dmx_lighting_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "qxf"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("<!--"):
            continue
        m = _D4_TAG_RX.match(ln) if ext == ".d4" else _QLC_TAG_RX.match(ln)
        if m:
            tag, attrs = m.group(1), m.group(2)
            am = _XML_NAME_ATTR_RX.search(attrs)
            nm = am.group(1) if am else tag
            if tag in ("FixtureDefinition", "Engine", "VirtualConsole", "FixtureType", "Fixture", "Mode", "DMXMode", "Channel", "Function", "Attribute", "Macro"):
                kind = "class" if tag in ("FixtureDefinition", "Engine", "VirtualConsole", "FixtureType", "Fixture", "Mode", "DMXMode") else "function"
                anchors.append((idx, kind, f"{tag.lower()}_{_slug(nm)}", s))
            elif not anchors or (idx - anchors[-1][0]) >= 5:
                anchors.append((idx, "config", f"{tag.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "INTERFACE", anchors)


# ---------------------------------------------------------------------------
# 5. Langium Grammar, Racket Pollen & Lout Document Workbenches (#926)
# ---------------------------------------------------------------------------
_LANGIUM_DECL_RX = re.compile(
    r"^\s*(grammar|import|entry|hidden|terminal|fragment|interface|type|infix)\s+([A-Za-z_][A-Za-z0-9_]*|\"[^\"]+\"|'[^']+')"
)
_LANGIUM_RULE_RX = re.compile(r"^\s*([A-Z][A-Za-z0-9_]*)\s*(?:returns\s+[A-Za-z0-9_.]+\s*)?:")
_POLLEN_DEF_RX = re.compile(r"^\s*(?:◊|@|\()(define(?:-syntax|-tag-function)?|provide|require|module|section|chapter|heading|title)\b\s*[(]?([A-Za-z0-9_!?+*/<>=-]+)?")
_LOUT_DECL_RX = re.compile(r"^\s*(def|macro|import|export|extend|@SysInclude|@Include|@Document|@Chapter|@Section|@SubSection|@BeginSections)\b\s*([@A-Za-z0-9_.-]+)?")


def extract_langium_pollen_lout_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "langium"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", ";", "#")):
            continue
        if ext == ".pollen":
            m = _POLLEN_DEF_RX.match(ln)
            if m:
                kw = m.group(1)
                nm = m.group(2) or kw
                kind = "imports" if kw in ("require", "provide") else ("function" if kw.startswith("define") else "block")
                anchors.append((idx, kind, f"{_slug(kw)}_{_slug(nm)}", s))
            continue
        if ext == ".lout":
            m = _LOUT_DECL_RX.match(ln)
            if m:
                kw = m.group(1)
                nm = m.group(2) or kw
                kind = "imports" if kw in ("import", "export", "extend", "@SysInclude", "@Include") else ("function" if kw in ("def", "macro") else "block")
                anchors.append((idx, kind, f"{_slug(kw)}_{_slug(nm)}", s))
            continue
        m_ld = _LANGIUM_DECL_RX.match(ln)
        if m_ld:
            kw, nm = m_ld.group(1), m_ld.group(2)
            kind = "imports" if kw == "import" else ("class" if kw in ("grammar", "interface") else ("type" if kw == "type" else "function"))
            anchors.append((idx, kind, f"{kw}_{_slug(nm)}", s))
            continue
        m_lr = _LANGIUM_RULE_RX.match(ln)
        if m_lr:
            anchors.append((idx, "function", f"rule_{_slug(m_lr.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "SCHEMA", anchors)
