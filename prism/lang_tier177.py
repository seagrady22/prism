"""Prism Tier-177 zero-dependency skeleton extractors (#867-#871 -> 871 Universal Languages, Prism v22.4):
1. WeChat / Alipay / Baidu Mini-Program Markup & Style (.wxml/.wxss/.axml/.acss/.swan, #867)
2. PowerBuilder / SAP ABAP Objects / Informix 4FD / Easytrieve (.sru/.srw/.srd/.srf/.srm/.sra/.4fd/.axclass/.easytrieve/.ezt/.fob/.fugr/.clas/.prog/.skl, #868)
3. BioWare NWScript / LSL+ / TADS Adv3 / RGSS / Arma BISurf (.nss/.nwscript/.lslp/.adv3/.rgss/.bisurf, #869)
4. Akoma Ntoso Legal XML / RuleML / SWRL / DOORS DXL / iXBRL (.akn/.akomantoso/.legalxml/.ruleml/.swrl/.rif/.dxl/.doors/.eastadl/.ixbrl/.txf, #870)
5. FANUC KAREL / PLCopen TC6 / Siemens UDT-FB / ROS vcstool / Velocity (.kl/.tc6/.udt/.fb/.sfc/.vcstool/.eco/.ect/.etajs/.velocity, #871)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "MINIPROGRAM_WXML_WXSS_SUFFIXES",
    "POWERBUILDER_ABAP_EASYTRIEVE_SUFFIXES",
    "NWSCRIPT_LSLP_ADV3_RGSS_SUFFIXES",
    "AKOMA_RULEML_DXL_IXBRL_SUFFIXES",
    "KAREL_PLCOPEN_VELOCITY_SUFFIXES",
    "extract_miniprogram_wxml_wxss_skeleton",
    "extract_powerbuilder_abap_easytrieve_skeleton",
    "extract_nwscript_lslp_adv3_rgss_skeleton",
    "extract_akoma_ruleml_dxl_ixbrl_skeleton",
    "extract_karel_plcopen_velocity_skeleton",
]

MINIPROGRAM_WXML_WXSS_SUFFIXES: frozenset[str] = frozenset({
    ".wxml", ".wxss", ".axml", ".acss", ".swan",
})

POWERBUILDER_ABAP_EASYTRIEVE_SUFFIXES: frozenset[str] = frozenset({
    ".sru", ".srw", ".srd", ".srf", ".srm", ".sra", ".4fd",
    ".axclass", ".easytrieve", ".ezt", ".fob", ".fugr", ".clas", ".prog", ".skl",
})

NWSCRIPT_LSLP_ADV3_RGSS_SUFFIXES: frozenset[str] = frozenset({
    ".nss", ".nwscript", ".lslp", ".adv3", ".rgss", ".bisurf",
})

AKOMA_RULEML_DXL_IXBRL_SUFFIXES: frozenset[str] = frozenset({
    ".akn", ".akomantoso", ".legalxml", ".ruleml", ".swrl", ".rif",
    ".dxl", ".doors", ".eastadl", ".ixbrl", ".txf",
})

KAREL_PLCOPEN_VELOCITY_SUFFIXES: frozenset[str] = frozenset({
    ".kl", ".tc6", ".udt", ".fb", ".sfc", ".vcstool", ".eco", ".ect", ".etajs", ".velocity",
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
        if any(lines[k - 1].strip() for k in range(1, end_h + 1)):
            sig = next((lines[k - 1] for k in range(1, end_h + 1) if lines[k - 1].strip()), f"{pfx} header")
            evs.append(_make_ev(lines, path, "imports", _uniq(f"{pfx}:header"), 1, end_h, sig, band))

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
# 1. WeChat / Alipay / Baidu Mini-Program Markup & Style (#867)
# ---------------------------------------------------------------------------
_WXML_TAG_RX = re.compile(
    r"^\s*<(template|wxs|import|include|import-sjs|sjs|block|view|scroll-view|swiper|form|page-meta|navigation-bar|slot)\b([^>]*)",
    re.IGNORECASE,
)
_XML_ID_ATTR_RX = re.compile(r'\b(?:name|id|module|class|src|wx:for|a:for|s-for)\s*=\s*["\']([^"\']+)["\']')
_WXSS_RULE_RX = re.compile(r"^(@import|@media|@keyframes|@font-face|[.#][A-Za-z0-9_-][^{,;]*|page\b[^{,;]*)\s*(?:\{|\"|')")


def extract_miniprogram_wxml_wxss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wxml"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    if ext in {"wxss", "acss"}:
        in_cmt = False
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s:
                continue
            if in_cmt:
                if "*/" in s:
                    in_cmt = False
                continue
            if s.startswith("/*"):
                if "*/" not in s:
                    in_cmt = True
                continue
            m = _WXSS_RULE_RX.match(line)
            if m:
                sel = m.group(1).strip()
                kind = "imports" if sel == "@import" else ("block" if sel.startswith("@") else "class")
                anchors.append((idx, kind, f"css_{_slug(sel)}", line))
        return _emit_anchored(lines, path, ext, b, anchors)

    for idx, line in enumerate(lines, 1):
        ind = len(line) - len(line.lstrip())
        m = _WXML_TAG_RX.match(line)
        if not m:
            continue
        tag = m.group(1).lower()
        attrs = m.group(2)
        if tag in {"view", "block", "slot"} and ind > 4:
            continue
        ma = _XML_ID_ATTR_RX.search(attrs)
        nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_L{idx}"
        kind = "imports" if tag in {"import", "include", "import-sjs"} else ("func" if tag in {"template", "wxs", "sjs"} else "block")
        anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 2. PowerBuilder / SAP ABAP / Informix 4FD / Easytrieve (#868)
# ---------------------------------------------------------------------------
_PB_DECL_RX = re.compile(
    r"^\s*(?:(?:global|public|private|protected|forward)\s+)*"
    r"(type|event|function|subroutine|on|variables|prototypes)\s+([A-Za-z0-9_$-]+(?:\s+[A-Za-z0-9_$-]+)?)",
    re.IGNORECASE,
)
_ABAP_DECL_RX = re.compile(
    r"^\s*(REPORT|PROGRAM|CLASS|INTERFACE|METHOD|FORM|FUNCTION|MODULE|DATA|TYPES|CONSTANTS|INCLUDE)\s+([A-Za-z0-9_/~-]+)",
    re.IGNORECASE,
)
_EZT_DECL_RX = re.compile(r"^\s*(FILE|JOB|SORT|REPORT|PROC|MACRO|DEFINE)\s+([A-Za-z0-9_$-]+)", re.IGNORECASE)


def extract_powerbuilder_abap_easytrieve_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sru"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "*", '"')):
            continue
        if ext in {"clas", "prog", "fugr"}:
            ma = _ABAP_DECL_RX.match(line)
            if ma:
                kw = ma.group(1).lower()
                kind = "imports" if kw == "include" else ("class" if kw in {"class", "interface", "report", "program"} else "func")
                anchors.append((idx, kind, f"{kw}_{_slug(ma.group(2))}", line))
            continue
        if ext in {"easytrieve", "ezt"}:
            me = _EZT_DECL_RX.match(line)
            if me:
                kw = me.group(1).lower()
                anchors.append((idx, "func" if kw in {"proc", "job", "macro"} else "class", f"{kw}_{_slug(me.group(2))}", line))
            continue
        mp = _PB_DECL_RX.match(line)
        if mp:
            kw = mp.group(1).lower()
            kind = "class" if kw in {"type", "variables", "prototypes"} else "func"
            anchors.append((idx, kind, f"{kw}_{_slug(mp.group(2))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 3. BioWare NWScript / LSL+ / TADS Adv3 / RGSS / Arma BISurf (#869)
# ---------------------------------------------------------------------------
_NWS_INC_RX = re.compile(r'^\s*#include\s+"([^"]+)"')
_NWS_FN_RX = re.compile(
    r"^\s*(?:(?:const|static|inline)\s+)?(?:void|int|float|string|object|vector|location|effect|event|talent|itemproperty|json|struct\s+\w+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_NWS_STRUCT_RX = re.compile(r"^\s*struct\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{?")
_LSLP_STATE_RX = re.compile(r"^\s*(?:default\b|state\s+([A-Za-z_][A-Za-z0-9_]*))\s*\{?")
_ADV3_OBJ_RX = re.compile(r"^\s*(?:(\+{1,4})\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z_][A-Za-z0-9_,\s]*)")
_RGSS_DEF_RX = re.compile(r"^\s*(class|module|def)\s+([A-Za-z_][A-Za-z0-9_.:?!]*)")


def extract_nwscript_lslp_adv3_rgss_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "nss"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith(("//", "# ", "/*")):
            continue
        if ext in {"nss", "nwscript"}:
            mi = _NWS_INC_RX.match(line)
            if mi:
                anchors.append((idx, "imports", f"inc_{_slug(mi.group(1))}", line))
                continue
            ms = _NWS_STRUCT_RX.match(line)
            if ms and not line.rstrip().endswith(";"):
                anchors.append((idx, "class", f"struct_{_slug(ms.group(1))}", line))
                continue
            mf = _NWS_FN_RX.match(line)
            if mf and not line.rstrip().endswith(";"):
                anchors.append((idx, "func", _slug(mf.group(1)), line))
            continue
        if ext == "lslp":
            ms = _LSLP_STATE_RX.match(line)
            if ms:
                anchors.append((idx, "class", f"state_{_slug(ms.group(1) or 'default')}", line))
                continue
            mf = _NWS_FN_RX.match(line)
            if mf:
                anchors.append((idx, "func", _slug(mf.group(1)), line))
            continue
        if ext == "adv3":
            ma = _ADV3_OBJ_RX.match(line)
            if ma and len(line) - len(line.lstrip()) == 0:
                anchors.append((idx, "class", f"obj_{_slug(ma.group(2))}", line))
            continue
        if ext == "rgss":
            mr = _RGSS_DEF_RX.match(line)
            if mr:
                kw = mr.group(1)
                anchors.append((idx, "class" if kw in {"class", "module"} else "func", f"{kw}_{_slug(mr.group(2))}", line))
            continue
        if ext == "bisurf" and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k:
                anchors.append((idx, "const", f"prop_{_slug(k)}", line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 4. Akoma Ntoso Legal XML / RuleML / SWRL / DOORS DXL / iXBRL (#870)
# ---------------------------------------------------------------------------
_AKN_XML_RX = re.compile(
    r"^\s*<(?:[A-Za-z_][\w-]*:)?("
    r"akomaNtoso|act|bill|debate|judgment|meta|identification|preamble|body|title|part|chapter|section|article|clause|schedule|annex|"
    r"RuleML|Assert|Retract|Query|Implies|Rule|Atom|Forall|Exists|swrl|imp|var|"
    r"html|head|body|ix:header|ix:resources|nonFraction|nonNumeric|context|unit|EAST-ADL|AR-PACKAGE|ELEMENTS"
    r")\b([^>]*)",
    re.IGNORECASE,
)
_AKN_ATTR_RX = re.compile(r'\b(?:eId|wId|name|id|contextRef|uri)\s*=\s*["\']([^"\']+)["\']')
_DXL_FN_RX = re.compile(r"^\s*(?:void|int|real|bool|string|Object|Module|Buffer|Skip|Array|DB|DBE)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_akoma_ruleml_dxl_ixbrl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "akn"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext in {"dxl", "doors"}:
            if s.startswith("//"):
                continue
            if s.startswith("#include"):
                anchors.append((idx, "imports", f"inc_L{idx}", line))
                continue
            mf = _DXL_FN_RX.match(line)
            if mf:
                anchors.append((idx, "func", _slug(mf.group(1)), line))
            continue
        m = _AKN_XML_RX.match(line)
        if m:
            tag = m.group(1).lower()
            ma = _AKN_ATTR_RX.search(m.group(2))
            nm = f"{_slug(tag)}_{_slug(ma.group(1))}" if ma else f"{_slug(tag)}_L{idx}"
            kind = "func" if tag in {"rule", "implies", "query", "article"} else "class"
            anchors.append((idx, kind, nm, line))
    return _emit_anchored(lines, path, ext, b, anchors)


# ---------------------------------------------------------------------------
# 5. FANUC KAREL / PLCopen TC6 / Siemens UDT-FB / ROS vcstool / Velocity (#871)
# ---------------------------------------------------------------------------
_KAREL_RX = re.compile(r"^\s*(PROGRAM|ROUTINE|TYPE|VAR|CONST|%INCLUDE)\s+([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)
_SIEMENS_RX = re.compile(r"^\s*(TYPE|FUNCTION_BLOCK|FUNCTION|ORGANIZATION_BLOCK|DATA_BLOCK|VAR_INPUT|VAR_OUTPUT|VAR)\b(?:\s+[\"']?([^\"'\s:;]+)[\"']?)?", re.IGNORECASE)
_TC6_XML_RX = re.compile(r"^\s*<(project|fileHeader|contentHeader|types|dataTypes|pous|pou|interface|body|ST|FBD|LD|SFC|instances|configuration|resource|task)\b([^>]*)")
_VCS_REPO_RX = re.compile(r"^\s{2}([A-Za-z0-9_./-]+)\s*:\s*$")
_VEL_MACRO_RX = re.compile(r"^\s*#(macro|parse|include|define|foreach|if)\s*\(\s*([A-Za-z0-9_$.\"'-]+)")


def extract_karel_plcopen_velocity_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    if not lines:
        return ()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "kl"
    b = band or infer_se_band(path)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if ext == "kl":
            if s.startswith("--"):
                continue
            mk = _KAREL_RX.match(line)
            if mk:
                kw = mk.group(1).lower().lstrip("%")
                kind = "imports" if kw == "include" else ("func" if kw == "routine" else "class")
                anchors.append((idx, kind, f"{kw}_{_slug(mk.group(2))}", line))
            continue
        if ext in {"udt", "fb", "sfc"}:
            if s.startswith("//"):
                continue
            ms = _SIEMENS_RX.match(line)
            if ms:
                kw = ms.group(1).lower()
                nm = _slug(ms.group(2)) if ms.group(2) else f"L{idx}"
                kind = "func" if "function" in kw else "class"
                anchors.append((idx, kind, f"{kw}_{nm}", line))
            continue
        if ext == "tc6":
            mt = _TC6_XML_RX.match(line)
            if mt:
                ma = _AKN_ATTR_RX.search(mt.group(2))
                nm = f"{mt.group(1)}_{_slug(ma.group(1))}" if ma else mt.group(1)
                anchors.append((idx, "func" if mt.group(1) == "pou" else "class", nm, line))
            continue
        if ext == "vcstool":
            mv = _VCS_REPO_RX.match(line)
            if mv:
                anchors.append((idx, "class", f"repo_{_slug(mv.group(1))}", line))
            continue
        if ext in {"velocity", "eco", "ect", "etajs"}:
            mv = _VEL_MACRO_RX.match(line)
            if mv:
                kw = mv.group(1)
                kind = "imports" if kw in {"parse", "include"} else "func"
                anchors.append((idx, kind, f"{kw}_{_slug(mv.group(2))}", line))
    return _emit_anchored(lines, path, ext, b, anchors)
