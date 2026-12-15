"""Prism Tier-169 polyglot skeleton extractors (827-831 -> 831 UNIVERSAL LANGUAGES!!):
- #827: Petri Net Formal Verification Standards (ISO PNML, LoLA, TINA, EPML) (.pnml/.lola/.tpn/.ndr/.tina/.epml)
- #828: Eclipse BIRT Reports, Apache FOP, JDO ORM & Talend (.rptdesign/.rptlibrary/.fop/.jdo/.item)
- #829: AngelCode BMFont .fnt, GIMP Palette .gpl, LibreOffice .soc & Autodesk .ctf (.fnt/.bmfont/.gpl/.soc/.ctf/.kpl)
- #830: FPGA BRAM Memory Map (.bmm/.mmi), SEGGER .jlink, STM32 .mxproject & Kconfig .fragment (.bmm/.mmi/.jlink/.jflash/.mxproject/.fragment/.ti-txt)
- #831: Static Analysis, Linter, Test-Runner & CI/Policy Configs (.nycrc/.mocharc/.jestrc/.phpcs/.checkstyle/.pmd/.spotbugs/.findbugs/.sonar-project/.cirrus/.bitrise/.codemagic/.renovate/.dependabot/.codecov/.url/.mfl/.adm)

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
    "extract_petri_pnml_lola_tina_epml_skeleton",
    "extract_birt_fop_jdo_talend_xml_skeleton",
    "extract_bmfont_gimp_palette_ctf_skeleton",
    "extract_fpga_bmm_mmi_jlink_mxproject_skeleton",
    "extract_ci_linter_nycrc_url_adm_skeleton",
]

TIER169_SUFFIXES = (
    ".pnml", ".lola", ".tpn", ".ndr", ".tina", ".epml",
    ".rptdesign", ".rptlibrary", ".fop", ".jdo", ".item",
    ".fnt", ".bmfont", ".gpl", ".soc", ".ctf", ".kpl",
    ".bmm", ".mmi", ".jlink", ".jflash", ".mxproject", ".fragment", ".ti-txt",
    ".nycrc", ".mocharc", ".jestrc", ".phpcs", ".checkstyle", ".pmd", ".spotbugs", ".findbugs",
    ".sonar-project", ".cirrus", ".bitrise", ".codemagic", ".renovate", ".dependabot", ".codecov",
    ".url", ".mfl", ".adm",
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
    anchors.sort(key=lambda a: a[0])
    dedup_a: List[Tuple[int, str, str, str]] = []
    for a in anchors:
        if not dedup_a or a[0] != dedup_a[-1][0]:
            dedup_a.append(a)
    seen: dict[str, int] = {}
    events: List[SkeletonEvent] = []
    for idx, (s, kind, eid, sig) in enumerate(dedup_a):
        e = (dedup_a[idx + 1][0] - 1) if idx + 1 < len(dedup_a) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        e = max(s, e)
        if e - s + 1 <= max_chunk:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, e, sig))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(eid, seen), s, s + max_chunk - 1, sig))
            events.extend(_emit_chunks(lines, path, s + max_chunk, e, "const", f"{eid}_cont", seen, max_chunk))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


def _apply_band(events: List[SkeletonEvent], band: str | None) -> tuple[SkeletonEvent, ...]:
    if not band:
        return tuple(events)
    return tuple(ev for ev in events if ev.band == band)


# --- #827: Petri Net Formal Verification Standards ---
_PNML_TAG_RE = re.compile(r"^\s*<(pnml|net|page|place|transition|arc|epml|epc|event|function|xor|and|or)\b([^>]*)")
_LOLA_SEC_RE = re.compile(r"^(PLACE|MARKING|TRANSITION|CONSUME|PRODUCE|SORT|FUNCTION)\b(.*)$")
_TPN_RE = re.compile(r"^(place|trans|tr|pl|net)\s+([^\s~;]+)")


def extract_petri_pnml_lola_tina_epml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext in (".pnml", ".epml"):
        for idx, raw in enumerate(lines, 1):
            m = _PNML_TAG_RE.match(raw)
            if not m:
                continue
            tag, attrs = m.group(1), m.group(2) or ""
            if len(anchors) >= 120 and tag in ("arc", "place", "transition"):
                continue
            nm = re.search(r'\b(?:id|epcId|name)\s*=\s*"([^"]+)"', attrs)
            lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
            anchors.append((idx, "type" if tag in ("pnml", "net", "page", "epml", "epc") else "block", f"petri:{lbl}", raw.strip()))
    elif ext == ".lola":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("{"):
                continue
            m = _LOLA_SEC_RE.match(st)
            if m and len(anchors) < 120:
                kw = m.group(1)
                arg = _clean_ident(m.group(2).strip().split()[0]) if m.group(2).strip() else str(idx)
                anchors.append((idx, "func" if kw == "TRANSITION" else "block", f"lola:{kw}_{arg}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith(("#", "--")):
                continue
            m = _TPN_RE.match(st)
            if m and len(anchors) < 120:
                anchors.append((idx, "func" if m.group(1) in ("trans", "tr") else "block", f"petri:{m.group(1)}_{_clean_ident(m.group(2))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "petri_net"), band)


# --- #828: Eclipse BIRT Reports, Apache FOP, JDO ORM & Talend ---
_BIRT_XML_RE = re.compile(
    r"^\s*<(report|library|parameters|data-sources|data-sets|styles|page-setup|body|grid|table|oda-data-source|oda-data-set|scalar-parameter|fop|renderers|renderer|fonts|jdo|package|class|field|processType|node|connection)\b([^>]*)"
)


def extract_birt_fop_jdo_talend_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, raw in enumerate(lines, 1):
        m = _BIRT_XML_RE.match(raw)
        if not m:
            continue
        tag, attrs = m.group(1), m.group(2) or ""
        if len(anchors) >= 120 and tag in ("field", "connection", "node"):
            continue
        nm = re.search(r'\b(?:name|id|componentName|mime|uniqueName)\s*=\s*"([^"]+)"', attrs)
        lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
        anchors.append((idx, "type" if tag in ("report", "library", "fop", "jdo", "class", "processType", "table") else "block", f"rpt:{lbl}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "birt_rpt"), band)


# --- #829: AngelCode BMFont .fnt, GIMP Palette .gpl, LibreOffice .soc & Autodesk .ctf ---
_FNT_SEC_RE = re.compile(r"^(info|common|page|chars|kernings)\b(.*)$")
_FNT_XML_RE = re.compile(r"^\s*<(font|info|common|pages|page|chars|kernings|ProcessList|Matrix|LUT1D|LUT3D|Range|color-table|color)\b([^>]*)")
_GPL_HDR_RE = re.compile(r"^(GIMP Palette|Name:|Columns:)\s*(.*)$")


def extract_bmfont_gimp_palette_ctf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".gpl":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st:
                continue
            mg = _GPL_HDR_RE.match(st)
            if mg:
                anchors.append((idx, "const", f"gpl:{_clean_ident(mg.group(1))}", st))
            elif st.startswith("#") and len(st) > 2 and len(anchors) < 40:
                anchors.append((idx, "doc", f"gpl:sec_{_clean_ident(st.lstrip('# '))}", st))
    elif ext in (".soc", ".ctf", ".kpl") or (lines and lines[0].lstrip().startswith("<")):
        for idx, raw in enumerate(lines, 1):
            mx = _FNT_XML_RE.match(raw)
            if mx and len(anchors) < 100:
                tag, attrs = mx.group(1), mx.group(2) or ""
                nm = re.search(r'\b(?:id|name|draw:name|face)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("font", "ProcessList", "color-table") else "block", f"gfx:{lbl}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            m = _FNT_SEC_RE.match(st)
            if m:
                anchors.append((idx, "block", f"bmfont:{m.group(1)}_L{idx}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "font_pal"), band)


# --- #830: FPGA BRAM Memory Map (.bmm/.mmi), SEGGER .jlink, STM32 .mxproject & Kconfig .fragment ---
_BMM_BLK_RE = re.compile(r"^\s*(ADDRESS_SPACE|ADDRESS_MAP|ADDRESS_BLOCK|BUS_BLOCK|END_ADDRESS_SPACE|END_ADDRESS_MAP)\s+([A-Za-z0-9_]+)?")
_MMI_XML_RE = re.compile(r"^\s*<(MemInfo|Processor|AddressSpace|BusBlock|BitLane|Config)\b([^>]*)")
_JLINK_CMD_RE = re.compile(r"^(device|si|speed|connect|r|h|g|q|erase|loadbin|loadfile|savebin|verifybin|w[124]|mem\d*|SetPC|rx|sleep)\b(.*)$", re.I)
_INI_SEC_RE = re.compile(r"^\[([^\]]+)\]\s*$")
_KCFG_SYM_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)\s*=")


def extract_fpga_bmm_mmi_jlink_mxproject_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".bmm":
        for idx, raw in enumerate(lines, 1):
            mb = _BMM_BLK_RE.match(raw)
            if mb and not mb.group(1).startswith("END_"):
                nm = _clean_ident(mb.group(2) or f"L{idx}")
                anchors.append((idx, "type" if "MAP" in mb.group(1) or "SPACE" in mb.group(1) else "block", f"bmm:{mb.group(1)}_{nm}", raw.strip()))
    elif ext == ".mmi":
        for idx, raw in enumerate(lines, 1):
            mm = _MMI_XML_RE.match(raw)
            if mm and len(anchors) < 120:
                tag, attrs = mm.group(1), mm.group(2) or ""
                nm = re.search(r'\b(?:Name|InstPath|MemType)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("MemInfo", "Processor", "AddressSpace") else "block", f"mmi:{lbl}", raw.strip()))
    elif ext in (".jlink", ".jflash"):
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith(("//", "#")):
                continue
            mj = _JLINK_CMD_RE.match(st)
            if mj and len(anchors) < 100:
                anchors.append((idx, "func", f"jlink:{mj.group(1).lower()}_L{idx}", st))
    elif ext == ".mxproject":
        for idx, raw in enumerate(lines, 1):
            mi = _INI_SEC_RE.match(raw.strip())
            if mi:
                anchors.append((idx, "block", f"stm32:{_clean_ident(mi.group(1))}", raw.strip()))
    elif ext == ".fragment":
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if st.startswith("# ") and len(st) > 3 and "is not set" not in st:
                anchors.append((idx, "doc", f"kfrag:{_clean_ident(st[2:])}", st))
            else:
                mk = _KCFG_SYM_RE.match(st)
                if mk and len(anchors) < 100:
                    anchors.append((idx, "const", f"kfrag:{mk.group(1)}", st))
    else:
        for idx, raw in enumerate(lines, 1):
            if raw.startswith("@"):
                anchors.append((idx, "block", f"titxt:{_clean_ident(raw[1:])}", raw.strip()))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mcu_fpga"), band)


# --- #831: Static Analysis, Linter, Test-Runner & CI/Policy Configs ---
_JSON_KEY_RE = re.compile(r'^\s{1,4}"([^"]{1,60})"\s*:\s*[\[{"]')
_YAML_TOP_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:\s*(.*)$")
_ADM_BLK_RE = re.compile(r"^(CLASS|CATEGORY|POLICY|PART|STRINGS)\s+([^\r\n]+)?", re.I)
_LINT_XML_RE = re.compile(r"^\s*<(ruleset|rule|module|FindBugsFilter|Match|Bug)\b([^>]*)")


def extract_ci_linter_nycrc_url_adm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".adm":
        for idx, raw in enumerate(lines, 1):
            ma = _ADM_BLK_RE.match(raw.strip())
            if ma and len(anchors) < 120:
                kw = ma.group(1).upper()
                arg = _clean_ident((ma.group(2) or "").strip('"') or str(idx))
                anchors.append((idx, "type" if kw in ("CLASS", "CATEGORY", "POLICY") else "block", f"adm:{kw}_{arg}", raw.strip()))
    elif ext == ".url":
        for idx, raw in enumerate(lines, 1):
            mi = _INI_SEC_RE.match(raw.strip())
            if mi:
                anchors.append((idx, "block", f"url:{_clean_ident(mi.group(1))}", raw.strip()))
    elif ext == ".mfl":
        for idx, raw in enumerate(lines, 1):
            m = re.match(r"^(?:class|instance of)\s+([A-Za-z0-9_]+)", raw.strip(), re.I)
            if m:
                anchors.append((idx, "type", f"mfl:{m.group(1)}", raw.strip()))
    elif lines and lines[0].lstrip().startswith("<"):
        for idx, raw in enumerate(lines, 1):
            mx = _LINT_XML_RE.match(raw)
            if mx and len(anchors) < 120:
                tag, attrs = mx.group(1), mx.group(2) or ""
                nm = re.search(r'\b(?:name|ref|pattern)\s*=\s*"([^"]+)"', attrs)
                lbl = f"{tag}_{_clean_ident(nm.group(1))}" if nm and nm.group(1) else tag
                anchors.append((idx, "type" if tag in ("ruleset", "module", "FindBugsFilter") else "block", f"lint:{lbl}", raw.strip()))
    elif lines and lines[0].lstrip().startswith("{"):
        for idx, raw in enumerate(lines, 1):
            mj = _JSON_KEY_RE.match(raw)
            if mj:
                anchors.append((idx, "block", f"cfg:{_clean_ident(mj.group(1))}", raw.strip()))
    else:
        for idx, raw in enumerate(lines, 1):
            st = raw.strip()
            if not st or st.startswith("#"):
                continue
            my = _YAML_TOP_RE.match(raw)
            if my:
                anchors.append((idx, "block", f"ci:{_clean_ident(my.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ci_lint"), band)
