"""Prism Tier-144 polyglot skeleton extractors (702-706 — MILESTONE WAVE 150!):
- #702: OMNeT++ Network Description Language (.ned/.omnet/.ini2)
- #703: FriCAS / Axiom / Aldor Computer Algebra (.spad/.aldor/.axiom/.fri)
- #704: W3C VoiceXML / Call Control / Speech Grammar & SSML (.vxml/.ccxml/.grxml/.srgs/.ssml)
- #705: Eclipse RCP / OSGi Extension Schema & Product Specs (.exsd/.product/.classpath/.epf/.p2f)
- #706: OASIS DITAVal / W3C XSL-FO / ISO NVDL XML Publishing (.xslfo/.nvdl/.ditaval/.pdp11/.hc11/.tms)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_omnetpp_ned_network_skeleton",
    "extract_fricas_spad_aldor_cas_skeleton",
    "extract_w3c_vxml_grxml_ssml_skeleton",
    "extract_eclipse_exsd_product_rcp_skeleton",
    "extract_xml_xslfo_nvdl_ditaval_skeleton",
]

TIER144_SUFFIXES = (
    ".ned", ".omnet", ".ini2",
    ".spad", ".aldor", ".axiom", ".fri",
    ".vxml", ".ccxml", ".grxml", ".srgs", ".ssml",
    ".exsd", ".product", ".classpath", ".epf", ".p2f",
    ".xslfo", ".nvdl", ".ditaval", ".pdp11", ".hc11", ".tms",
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
# #702: OMNeT++ Network Description Language (.ned/.omnet/.ini2)
# ---------------------------------------------------------------------------
_NED_IMP_RE = re.compile(r"^\s*(package|import|property)\s+([A-Za-z0-9_.*]+)")
_NED_TYPE_RE = re.compile(
    r"^\s*(?:(simple|module|network|channel|moduleinterface|channelinterface)\s+)([A-Za-z_][A-Za-z0-9_]*)"
)
_NED_SEC_RE = re.compile(r"^\s*(parameters|gates|types|submodules|connections(?:\s+allowunconnected)?)\s*:")
_INI_SEC_RE = re.compile(r"^\s*\[([^\]]{1,64})\]")


def extract_omnetpp_ned_network_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "/*", "*", "#")):
            continue
        m = _NED_IMP_RE.match(st)
        if m:
            anchors.append((i, "imports", f"ned:{m.group(1)}_{_clean_ident(m.group(2))}", st))
            continue
        m2 = _NED_TYPE_RE.match(st)
        if m2:
            anchors.append((i, "class", f"ned:{m2.group(1)}_{_clean_ident(m2.group(2))}", st))
            continue
        m3 = _NED_SEC_RE.match(st)
        if m3:
            anchors.append((i, "method", f"ned:sec_{_clean_ident(m3.group(1))}", st))
            continue
        m4 = _INI_SEC_RE.match(st)
        if m4:
            anchors.append((i, "class", f"ned:cfg_{_clean_ident(m4.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "omnet_ned"), band)


# ---------------------------------------------------------------------------
# #703: FriCAS / Axiom / Aldor Computer Algebra (.spad/.aldor/.axiom/.fri)
# ---------------------------------------------------------------------------
_SPAD_ABBREV_RE = re.compile(r"^\s*\)abbrev\s+(category|domain|package)\s+([A-Za-z0-9_]+)\s+([A-Za-z0-9_]+)")
_SPAD_IMP_RE = re.compile(r"^\s*(?:#include|#library|import|export|extend|define)\b")
_SPAD_DECL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_?!]*)\s*(?:\([^)]*\))?\s*(?::|==|:=)")
_ALDOR_DEF_RE = re.compile(r"^\s*(?:local\s+|default\s+|export\s+)?([A-Za-z_][A-Za-z0-9_?!]*)\s*(?:\([^)]*\))?\s*:\s*[^=]+==|^\s*([A-Za-z_][A-Za-z0-9_?!]*)\s*\([^)]*\)\s*==")


def extract_fricas_spad_aldor_cas_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("--", "++")):
            continue
        m = _SPAD_ABBREV_RE.match(st)
        if m:
            anchors.append((i, "class", f"spad:{m.group(1)}_{_clean_ident(m.group(3))}", st))
            continue
        if _SPAD_IMP_RE.match(st):
            anchors.append((i, "imports", f"spad:imp_L{i}", st))
            continue
        m2 = _SPAD_DECL_RE.match(ln)
        if m2 and m2.group(1) not in ("if", "then", "else", "for", "while", "repeat", "return", "where", "add", "with"):
            anchors.append((i, "func", f"spad:{_clean_ident(m2.group(1))}", st))
            continue
        if len(ln) - len(ln.lstrip(" ")) <= 4:
            m3 = _ALDOR_DEF_RE.match(ln)
            if m3:
                nm = m3.group(1) or m3.group(2)
                if nm and nm not in ("if", "for", "while", "local", "default"):
                    anchors.append((i, "method", f"spad:fn_{_clean_ident(nm)}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "spad_cas"), band)


# ---------------------------------------------------------------------------
# #704: W3C VoiceXML / Call Control / Speech Grammar & SSML (.vxml/.ccxml/.grxml/.srgs/.ssml)
# ---------------------------------------------------------------------------
_VXML_TAG_RE = re.compile(
    r"^\s*<(vxml|ccxml|grammar|speak|form|menu|field|subdialog|block|catch|error|nomatch|noinput|rule|eventprocessor|transition|voice|prosody|audio|script|var)\b([^>]*)",
    re.IGNORECASE,
)


def extract_w3c_vxml_grxml_ssml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _VXML_TAG_RE.match(st)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2)
            nm = re.search(r'\b(?:id|name|event|root|state)="([^"]{1,40})"', attrs)
            lbl = f"vxml:{tag}_{_clean_ident(nm.group(1))}" if nm else f"vxml:{tag}_L{i}"
            kind = "func" if tag in ("rule", "transition", "catch", "script") else "class"
            anchors.append((i, kind, lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "w3c_vxml"), band)


# ---------------------------------------------------------------------------
# #705: Eclipse RCP / OSGi Extension Schema & Product Specs (.exsd/.product/.classpath/.epf/.p2f)
# ---------------------------------------------------------------------------
_ECL_XML_RE = re.compile(
    r"^\s*<(?:(?:xs|xsd):)?(schema|element|attribute|complexType|product|launcherArgs|plugins|features|configurations|classpath|classpathentry|p2f|ius|iu)\b([^>]*)",
    re.IGNORECASE,
)
_EPF_KEY_RE = re.compile(r"^(/instance/[^=]{1,48}|/configuration/[^=]{1,48})=")


def extract_eclipse_exsd_product_rcp_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?", "#")):
            continue
        m = _ECL_XML_RE.match(st)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2)
            nm = re.search(r'\b(?:name|id|uid|path|kind)="([^"]{1,40})"', attrs)
            lbl = f"ecl:{tag}_{_clean_ident(nm.group(1))}" if nm else f"ecl:{tag}_L{i}"
            kind = "imports" if tag in ("classpathentry", "plugins", "features") else "class"
            anchors.append((i, kind, lbl, st))
            continue
        m2 = _EPF_KEY_RE.match(st)
        if m2:
            sec = _clean_ident(m2.group(1).split("/")[2] if len(m2.group(1).split("/")) > 2 else m2.group(1))
            if not anchors or anchors[-1][2] != f"epf:{sec}":
                anchors.append((i, "const", f"epf:{sec}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "eclipse_rcp"), band)


# ---------------------------------------------------------------------------
# #706: OASIS DITAVal / W3C XSL-FO / ISO NVDL & Retro PDP11/HC11/TMS ASM (.xslfo/.nvdl/.ditaval/.pdp11/.hc11/.tms)
# ---------------------------------------------------------------------------
_XSLFO_TAG_RE = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(root|layout-master-set|simple-page-master|page-sequence|flow|static-content|rules|namespace|mode|validate|val|prop|revprop|style-conflict|template)\b([^>]*)",
    re.IGNORECASE,
)
_RETRO_LBL_RE = re.compile(r"^([A-Za-z_.][A-Za-z0-9_.$]*):|^\s*\.(TITLE|MACRO|CSECT|PSECT|SECT|GLOBAL|GLOBL|TEXT|DATA|ORG)\b\s*([A-Za-z0-9_.$]*)", re.IGNORECASE)


def extract_xml_xslfo_nvdl_ditaval_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_asm = path.lower().endswith((".pdp11", ".hc11", ".tms"))
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("<!--", "<?", ";", "*")):
            continue
        if is_asm:
            ma = _RETRO_LBL_RE.match(ln)
            if ma:
                if ma.group(1):
                    anchors.append((i, "func", f"asm:{_clean_ident(ma.group(1))}", st))
                else:
                    dir_kw = ma.group(2).lower()
                    arg = _clean_ident(ma.group(3) or f"L{i}")
                    anchors.append((i, "imports" if dir_kw in ("title", "global", "globl") else "class", f"asm:{dir_kw}_{arg}", st))
            continue
        m = _XSLFO_TAG_RE.match(st)
        if m:
            tag = m.group(1).lower()
            attrs = m.group(2)
            nm = re.search(r'\b(?:master-name|master-reference|name|ns|att|val|match)="([^"]{1,40})"', attrs)
            lbl = f"pub:{tag}_{_clean_ident(nm.group(1))}" if nm else f"pub:{tag}_L{i}"
            anchors.append((i, "class", lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "xml_pub"), band)
