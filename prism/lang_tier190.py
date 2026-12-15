"""Prism Tier-190 zero-dependency skeleton extractors (#932-#936 -> 936 Universal Languages, Prism v23.7):
1. KLayout Silicon PDK DRC/LVS Rules, Macros & Layer Props (.lydrc/.lylvs/.lym/.lyp, #932)
2. Verilator Lint Config (.vlt) & Fritzing/QUCS/Altium EDA (.vlt/.fzp/.dpl/.prjpcb/.schdoc/.pcbdoc, #933)
3. Valgrind Suppression Files (.supp) & ModSecurity/Ftrace Rules (.supp/.secrules/.ftrace, #934)
4. NeuroMorpho SWC Neuron Morphology & Prover9/Mace4 FOL Specs (.swc/.p9/.mace4, #935)
5. Tracktion Engine DAW Edits & BespokeSynth/Renoise Patches (.tracktionedit/.bsk/.xrni, #936)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "KLAYOUT_DRC_LVS_SUFFIXES",
    "VERILATOR_VLT_EDA_SUFFIXES",
    "VALGRIND_SUPP_SECRULES_SUFFIXES",
    "NEUROMORPHO_SWC_PROVER9_SUFFIXES",
    "TRACKTION_DAW_PATCH_SUFFIXES",
    "extract_klayout_drc_lvs_skeleton",
    "extract_verilator_vlt_eda_skeleton",
    "extract_valgrind_supp_secrules_skeleton",
    "extract_neuromorpho_swc_prover9_skeleton",
    "extract_tracktion_daw_patch_skeleton",
]

KLAYOUT_DRC_LVS_SUFFIXES: frozenset[str] = frozenset({
    ".lydrc", ".lylvs", ".lym", ".lyp",
})

VERILATOR_VLT_EDA_SUFFIXES: frozenset[str] = frozenset({
    ".vlt", ".fzp", ".dpl", ".prjpcb", ".schdoc", ".pcbdoc",
})

VALGRIND_SUPP_SECRULES_SUFFIXES: frozenset[str] = frozenset({
    ".supp", ".secrules", ".ftrace",
})

NEUROMORPHO_SWC_PROVER9_SUFFIXES: frozenset[str] = frozenset({
    ".swc", ".p9", ".mace4",
})

TRACKTION_DAW_PATCH_SUFFIXES: frozenset[str] = frozenset({
    ".tracktionedit", ".bsk", ".xrni",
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
# 1. KLayout Silicon PDK DRC/LVS Rules, Macros & Layer Properties (#932)
# ---------------------------------------------------------------------------
_KLY_XML_RX = re.compile(r"^\s*<(klayout-macro|layer-properties|properties|group-members|description|interpreter|text)\b")
_KLY_RB_RX = re.compile(
    r"^\s*(?:(def|class|module)\s+([A-Za-z_][A-Za-z0-9_?!]*)|(report|source|schematic|deep|flat|tiles|threads|connect|extract_devices|compare|netlist)\b\s*\(?['\"]?([^'\"\)\s,]+)?)"
)
_KLY_LAYER_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:input|polygons|labels|extent)\s*\(")


def extract_klayout_drc_lvs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "lydrc"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("#", "<!--")):
            continue
        m_rb = _KLY_RB_RX.match(ln)
        if m_rb:
            if m_rb.group(1):
                kw, nm = m_rb.group(1), m_rb.group(2)
                anchors.append((idx, "class" if kw in ("class", "module") else "function", f"{kw}_{_slug(nm)}", s))
            else:
                kw, nm = m_rb.group(3), m_rb.group(4) or m_rb.group(3)
                anchors.append((idx, "function" if kw in ("extract_devices", "compare", "connect") else "config", f"{kw}_{_slug(nm)}", s))
            continue
        m_ly = _KLY_LAYER_RX.match(ln)
        if m_ly and (not anchors or (idx - anchors[-1][0]) >= 5):
            anchors.append((idx, "type", f"layer_{_slug(m_ly.group(1))}", s))
            continue
        m_xml = _KLY_XML_RX.match(ln)
        if m_xml:
            tag = m_xml.group(1)
            if tag in ("klayout-macro", "layer-properties", "properties", "text") or not anchors or (idx - anchors[-1][0]) >= 8:
                anchors.append((idx, "class" if tag in ("klayout-macro", "layer-properties") else "config", f"{_slug(tag)}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 2. Verilator Lint Config (.vlt) & Fritzing/QUCS/Altium EDA (#933)
# ---------------------------------------------------------------------------
_VLT_RULE_RX = re.compile(
    r"^\s*(`verilator_config|lint_off|lint_on|coverage_off|coverage_on|tracing_off|tracing_on|public_flat|public_module|inline|no_inline|clock_enable|isolate_assignments|split_var|full_case|parallel_case)\b(.*)$"
)
_VLT_RULE_TAG_RX = re.compile(r"-rule\s+([A-Z0-9_]+)|-file\s+\"([^\"]+)\"|-module\s+\"([^\"]+)\"")
_EDA_XML_RX = re.compile(r"^\s*<(module|views|connectors|connector|properties|buses|QucsSchematic|Diagrams|Paintings)\b([^>]*)>")
_EDA_NAME_RX = re.compile(r'\b(?:id|name|moduleId)="([^"]+)"')
_PRJ_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")


def extract_verilator_vlt_eda_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "vlt"
    anchors: list[tuple[int, str, str, str]] = []
    seen_vlt_rules: set[str] = set()
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(("//", "/*", "#", "<!--")):
            continue
        if ext == ".vlt":
            m = _VLT_RULE_RX.match(ln)
            if m:
                kw, rest = m.group(1).lstrip("`"), m.group(2)
                tm = _VLT_RULE_TAG_RX.search(rest)
                tag = (tm.group(1) or tm.group(2) or tm.group(3)) if tm else kw
                key = f"{kw}_{_slug(tag)}"
                if kw == "verilator_config" or key not in seen_vlt_rules or (idx - anchors[-1][0]) >= 8:
                    seen_vlt_rules.add(key)
                    anchors.append((idx, "class" if kw == "verilator_config" else "config", key, s))
            continue
        if ext in (".prjpcb", ".schdoc", ".pcbdoc"):
            m = _PRJ_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "config", f"sec_{_slug(m.group(1))}", s))
            continue
        m_x = _EDA_XML_RX.match(ln)
        if m_x:
            tag, attrs = m_x.group(1), m_x.group(2)
            am = _EDA_NAME_RX.search(attrs)
            nm = am.group(1) if am else tag
            if tag in ("module", "views", "connectors", "QucsSchematic", "Diagrams") or not anchors or (idx - anchors[-1][0]) >= 6:
                anchors.append((idx, "class" if tag in ("module", "QucsSchematic") else "config", f"{_slug(tag)}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "HARDWARE", anchors)


# ---------------------------------------------------------------------------
# 3. Valgrind Suppression Files (.supp) & ModSecurity/Ftrace (#934)
# ---------------------------------------------------------------------------
_SECRULE_RX = re.compile(r"^\s*(SecRule|SecAction|SecMarker|SecDefaultAction|SecRuleRemoveById|SecRuleUpdateTargetById)\b\s*(.*)$")
_SECRULE_ID_RX = re.compile(r"\bid:(\d+)")


def extract_valgrind_supp_secrules_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "supp"
    anchors: list[tuple[int, str, str, str]] = []
    if ext == ".supp":
        i, n = 0, len(lines)
        while i < n:
            if lines[i].strip() == "{":
                nm = f"supp_L{i + 1}"
                for k in range(i + 1, min(n, i + 4)):
                    t = lines[k].strip()
                    if t and not t.startswith("#"):
                        nm = _slug(t, nm)
                        break
                anchors.append((i + 1, "config", nm, f"{{{nm}}}"))
            i += 1
        return _emit_anchored(lines, path, pfx, band or "TEST", anchors)
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        m = _SECRULE_RX.match(ln)
        if m:
            kw, rest = m.group(1), m.group(2)
            im = _SECRULE_ID_RX.search(rest)
            nm = f"{kw}_{im.group(1)}" if im else f"{kw}_L{idx}"
            anchors.append((idx, "config", _slug(nm), s))
    return _emit_anchored(lines, path, pfx, band or "SECURITY", anchors)


# ---------------------------------------------------------------------------
# 4. NeuroMorpho SWC Neuron Morphology & Prover9/Mace4 FOL Specs (#935)
# ---------------------------------------------------------------------------
_P9_BLK_RX = re.compile(
    r"^\s*(formulas|list|set|clear|assign|op|redeclare|include|if|end_of_list)\s*(?:\(\s*([^)]+)\s*\))?",
    re.IGNORECASE,
)
_SWC_ROW_RX = re.compile(r"^\s*(\d+)\s+(\d+)\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+(-?\d+)")


def extract_neuromorpho_swc_prover9_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "swc"
    anchors: list[tuple[int, str, str, str]] = []
    if ext == ".swc":
        last_type = None
        for idx, ln in enumerate(lines, 1):
            m = _SWC_ROW_RX.match(ln)
            if m:
                nid, ntype, parent = m.group(1), m.group(2), m.group(3)
                if parent == "-1" or ntype != last_type or (anchors and idx - anchors[-1][0] >= 120):
                    last_type = ntype
                    label = {"1": "soma", "2": "axon", "3": "basal", "4": "apical"}.get(ntype, f"type{ntype}")
                    anchors.append((idx, "type" if parent == "-1" else "block", f"{label}_{nid}", ln.strip()))
        return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("%"):
            continue
        m = _P9_BLK_RX.match(ln)
        if m:
            kw = m.group(1).lower()
            if kw == "end_of_list":
                continue
            arg = m.group(2) or kw
            if kw in ("formulas", "list", "include") or not anchors or (idx - anchors[-1][0]) >= 6:
                kind = "class" if kw in ("formulas", "list") else ("imports" if kw == "include" else "config")
                anchors.append((idx, kind, f"{kw}_{_slug(arg)}", s))
    return _emit_anchored(lines, path, pfx, band or "MATH", anchors)


# ---------------------------------------------------------------------------
# 5. Tracktion Engine DAW Edits & BespokeSynth/Renoise Patches (#936)
# ---------------------------------------------------------------------------
_TRK_TAG_RX = re.compile(
    r"^\s*<(EDIT|TEMPOSEQUENCE|MASTERPLUGINS|RACKTYPES|TRACK|FOLDERTRACK|AUDIOCLIP|MIDICLIP|PLUGIN|AUTOMATIONCURVE|RenoiseInstrument|SampleGenerator|ModulationSet)\b([^>]*)>"
)
_TRK_ATTR_RX = re.compile(r'\b(?:name|type|id|mediaId)="([^"]+)"')


def extract_tracktion_daw_patch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "tracktionedit"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("<!--"):
            continue
        m = _TRK_TAG_RX.match(ln)
        if m:
            tag, attrs = m.group(1), m.group(2)
            am = _TRK_ATTR_RX.search(attrs)
            nm = am.group(1) if am else tag
            if tag in ("EDIT", "TRACK", "FOLDERTRACK", "MASTERPLUGINS", "RACKTYPES", "RenoiseInstrument") or not anchors or (idx - anchors[-1][0]) >= 6:
                kind = "class" if tag in ("EDIT", "TRACK", "FOLDERTRACK", "RenoiseInstrument") else "function"
                anchors.append((idx, kind, f"{tag.lower()}_{_slug(nm)}", s))
    return _emit_anchored(lines, path, pfx, band or "MEDIA", anchors)
