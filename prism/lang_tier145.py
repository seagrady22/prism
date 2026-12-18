"""Prism Tier-145 polyglot skeleton extractors (707-711):
- #707: Power BI Tabular Model, DAX & PowerQuery M (.tmdl/.dax/.pq/.rdlc/.bim2)
- #708: Fine-Grained Authorization Policy DSLs (OpenFGA .fga/.openfga, AWS Cedar Schema .cedarschema, XACML .xacml, Zanzibar .zanzibar)
- #709: .NET MSBuild Publish Profiles & Visual Studio Settings XML (.pubxml/.settings/.xaml2)
- #710: Android/JVM ProGuard/R8 Rules & RenderScript (.proguard/.renderscript)
- #711: Electronic Structure DFT Inputs (ABINIT/SIESTA .abinit/.siesta/.fdf2/.psf2) & Game Scripting (.papyrus/.skript)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    apply_band as _apply_band,
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_powerbi_tmdl_dax_pq_skeleton",
    "extract_authz_openfga_cedarschema_xacml_skeleton",
    "extract_dotnet_pubxml_settings_xml_skeleton",
    "extract_android_proguard_renderscript_skeleton",
    "extract_dft_abinit_siesta_papyrus_skeleton",
]

TIER145_SUFFIXES = (
    ".tmdl", ".dax", ".pq", ".rdlc", ".bim2",
    ".fga", ".openfga", ".cedarschema", ".xacml", ".zanzibar",
    ".pubxml", ".settings", ".xaml2",
    ".proguard", ".renderscript",
    ".abinit", ".siesta", ".fdf2", ".psf2", ".papyrus", ".skript",
)


# ---------------------------------------------------------------------------
# #707: Power BI Tabular Model, DAX & PowerQuery M (.tmdl/.dax/.pq/.rdlc/.bim2)
# ---------------------------------------------------------------------------
_TMDL_DECL_RE = re.compile(
    r"^\s*(model|database|table|measure|column|hierarchy|level|partition|relationship|role|tablePermission|expression|perspective|cultureInfo|culture|calculationGroup|calculationItem|kpi|annotation)\s+['\"]?([^='\":\r\n]{1,56})",
)
_DAX_DECL_RE = re.compile(
    r"^\s*(DEFINE|EVALUATE|ORDER\s+BY|MEASURE|VAR|TABLE|COLUMN|CREATE\s+MEASURE)\b\s*([^=\r\n]{0,48})",
    re.IGNORECASE,
)
_PQ_DECL_RE = re.compile(r"^\s*(?:(section|shared)\s+([A-Za-z_][A-Za-z0-9_.]*)|([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:\([^)]*\)\s*=>|let\b))")
_RDLC_TAG_RE = re.compile(r"^\s*<(Report|DataSources|DataSource|DataSets|DataSet|ReportSections|Tablix|Chart|Code|ReportParameters)\b([^>]*)")


def extract_powerbi_tmdl_dax_pq_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    lo = path.lower()
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("//", "///", "--", "/*", "<!--")):
            continue
        if lo.endswith(".rdlc"):
            mr = _RDLC_TAG_RE.match(st)
            if mr:
                nm = re.search(r'\bName="([^"]{1,40})"', mr.group(2))
                lbl = f"rdlc:{mr.group(1)}_{_clean_ident(nm.group(1))}" if nm else f"rdlc:{mr.group(1)}_L{i}"
                anchors.append((i, "class", lbl, st))
            continue
        if lo.endswith(".pq"):
            mp = _PQ_DECL_RE.match(st)
            if mp:
                if mp.group(1):
                    anchors.append((i, "class", f"pq:{mp.group(1)}_{_clean_ident(mp.group(2))}", st))
                else:
                    anchors.append((i, "func", f"pq:{_clean_ident(mp.group(3))}", st))
            continue
        if lo.endswith(".dax"):
            md = _DAX_DECL_RE.match(st)
            if md:
                kw = _clean_ident(md.group(1).lower())
                nm = _clean_ident(md.group(2) or f"L{i}")
                anchors.append((i, "func" if kw in ("measure", "evaluate", "var") else "class", f"dax:{kw}_{nm}", st))
            continue
        mt = _TMDL_DECL_RE.match(st)
        if mt:
            kw, nm = mt.group(1), _clean_ident(mt.group(2))
            kind = "func" if kw in ("measure", "expression", "calculationItem") else "class"
            anchors.append((i, kind, f"tmdl:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "powerbi_tmdl"), band)


# ---------------------------------------------------------------------------
# #708: Fine-Grained Authorization Policy DSLs (.fga/.openfga/.cedarschema/.xacml/.zanzibar)
# ---------------------------------------------------------------------------
_FGA_IMP_RE = re.compile(r"^\s*(model|schema|module|extend|namespace)\b\s*([A-Za-z0-9_.:/\"]*)")
_FGA_DECL_RE = re.compile(r"^\s*(type|relations|define|condition|entity|action|commonTypes|type\s+[^\s]+)\s+([A-Za-z_][A-Za-z0-9_.:-]*)?")
_XACML_TAG_RE = re.compile(r"^\s*<(?:[A-Za-z0-9_-]+:)?(PolicySet|Policy|Rule|Target|Condition|ObligationExpressions)\b([^>]*)")


def extract_authz_openfga_cedarschema_xacml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", "/*", "<!--")):
            continue
        if path.lower().endswith(".xacml") or st.startswith("<"):
            mx = _XACML_TAG_RE.match(st)
            if mx:
                tag = mx.group(1)
                nm = re.search(r'\b(?:PolicyId|PolicySetId|RuleId)="([^"]{1,48})"', mx.group(2))
                lbl = f"xacml:{tag}_{_clean_ident(nm.group(1))}" if nm else f"xacml:{tag}_L{i}"
                anchors.append((i, "func" if tag == "Rule" else "class", lbl, st))
            continue
        mi = _FGA_IMP_RE.match(st)
        if mi:
            kw = mi.group(1)
            arg = _clean_ident(mi.group(2) or f"L{i}")
            anchors.append((i, "imports" if kw in ("model", "schema") else "class", f"authz:{kw}_{arg}", st))
            continue
        md = _FGA_DECL_RE.match(st)
        if md:
            kw = _clean_ident(md.group(1))
            nm = _clean_ident(md.group(2) or f"L{i}")
            kind = "func" if kw in ("define", "condition", "action") else "class"
            anchors.append((i, kind, f"authz:{kw}_{nm}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "authz_dsl"), band)


# ---------------------------------------------------------------------------
# #709: .NET MSBuild Publish Profiles & Visual Studio Settings XML (.pubxml/.settings/.xaml2)
# ---------------------------------------------------------------------------
_DOTNET_XML_RE = re.compile(
    r"^\s*<(Project|PropertyGroup|ItemGroup|Target|UsingTask|Import|SettingsFile|Settings|Setting|Profiles|Window|UserControl|ResourceDictionary|Style|DataTemplate)\b([^>]*)",
    re.IGNORECASE,
)


def extract_dotnet_pubxml_settings_xml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for i, ln in enumerate(lines, 1):
        st = ln.lstrip("\ufeff").strip()
        if not st or st.startswith(("<!--", "<?")):
            continue
        m = _DOTNET_XML_RE.match(st)
        if m:
            tag = m.group(1)
            nm = re.search(r'\b(?:Name|x:Key|x:Class|Project|Condition)="([^"]{1,44})"', m.group(2))
            lbl = f"msxml:{tag}_{_clean_ident(nm.group(1))}" if nm else f"msxml:{tag}_L{i}"
            kind = "imports" if tag.lower() == "import" else ("func" if tag.lower() == "target" else "class")
            anchors.append((i, kind, lbl, st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "dotnet_xml"), band)


# ---------------------------------------------------------------------------
# #710: Android/JVM ProGuard/R8 Rules & RenderScript (.proguard/.renderscript)
# ---------------------------------------------------------------------------
_PG_RULE_RE = re.compile(
    r"^\s*(-(?:include|injars|outjars|libraryjars|keep(?:classmembers|classeswithmembers|names|classmembernames|classeswithmembernames)?|dontwarn|dontnote|dontobfuscate|dontoptimize|dontshrink|assumenosideeffects|assumevalues|whyareyoukeeping|repackageclasses|optimizationpasses|allowaccessmodification|keepattributes|if))\b\s*([^\r\n]{0,60})"
)
_RS_FN_RE = re.compile(
    r"^\s*(?:static\s+)?(?:__attribute__\([^)]*\)\s+)?(?:void|int|uint|float|float[234]|uchar4|int32_t|uint32_t|bool)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
)


def extract_android_proguard_renderscript_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    is_rs = path.lower().endswith(".renderscript")
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", "/*")):
            continue
        if is_rs:
            if st.startswith("#pragma") or st.startswith("#include"):
                anchors.append((i, "imports", f"rs:dir_L{i}", st))
                continue
            mf = _RS_FN_RE.match(st)
            if mf:
                anchors.append((i, "func", f"rs:{_clean_ident(mf.group(1))}", st))
            continue
        mp = _PG_RULE_RE.match(st)
        if mp:
            rule = mp.group(1).lstrip("-")
            arg = _clean_ident(mp.group(2).split("{")[0][:36], f"L{i}")
            kind = "imports" if rule in ("include", "injars", "outjars", "libraryjars") else "func"
            anchors.append((i, kind, f"pg:{rule}_{arg}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "proguard_r8"), band)


# ---------------------------------------------------------------------------
# #711: Electronic Structure DFT Inputs (ABINIT/SIESTA) & Game Scripting (.papyrus/.skript)
# ---------------------------------------------------------------------------
_SIESTA_BLK_RE = re.compile(r"^\s*%block\s+([A-Za-z0-9_.-]+)", re.IGNORECASE)
_ABINIT_KEY_RE = re.compile(r"^\s*(ndtset|natom|ntypat|typat|znucl|acell|rprim|xred|xcart|ecut|ngkpt|kptopt|nstep|toldfe|optcell|ionmov|ixc|nsppol|occopt|tsmear)\b")
_PAPYRUS_RE = re.compile(
    r"^\s*(?:(?:Global|Native|Auto|Hidden|Conditional)\s+)*(Scriptname|Function|Event|State|Auto\s+State|Struct|Property|Import)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
_SKRIPT_RE = re.compile(r"^(options|variables|command|function|on|every)\s+([^:\r\n]{1,48}):", re.IGNORECASE)


def extract_dft_abinit_siesta_papyrus_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    lo = path.lower()
    for i, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "!", ";")):
            continue
        if lo.endswith(".papyrus"):
            mp = _PAPYRUS_RE.match(st)
            if mp:
                kw, nm = mp.group(1).lower(), _clean_ident(mp.group(2))
                kind = "imports" if kw == "import" else ("func" if kw in ("function", "event") else "class")
                anchors.append((i, kind, f"pap:{kw}_{nm}", st))
            continue
        if lo.endswith(".skript"):
            ms = _SKRIPT_RE.match(ln)
            if ms:
                kw, nm = ms.group(1).lower(), _clean_ident(ms.group(2))
                anchors.append((i, "func" if kw in ("command", "function", "on", "every") else "class", f"sk:{kw}_{nm}", st))
            continue
        mb = _SIESTA_BLK_RE.match(st)
        if mb:
            anchors.append((i, "class", f"dft:block_{_clean_ident(mb.group(1))}", st))
            continue
        ma = _ABINIT_KEY_RE.match(st)
        if ma:
            anchors.append((i, "const", f"dft:{_clean_ident(ma.group(1))}", st))
    return _apply_band(_build_from_anchors(lines, path, anchors, "dft_game"), band)
