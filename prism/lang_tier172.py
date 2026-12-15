"""Prism Tier-172 zero-dependency skeleton extractors (#842-#846 -> 846 Universal Languages, Prism v21.9):
1. Racket Scribble Docs, Rhombus & S-Expression Data (.scrbl/.rhombus/.sxp, #842)
2. Spoofax Language Workbench & Rascal (.sdf3/.str2/.statix/.nabl2/.nabl/.spt/.esv/.rascal, #843)
3. Azure Bicep Params, Visual Studio VSCT/PkgDef & Delphi/C++Builder Projects (.bicepparam/.vsct/.pkgdef/.dproj/.cbproj/.groupproj/.bdsproj/.dsw, #844)
4. WebGPU WESL, Bluespec Haskell (BH) & Probabilistic Model Checking (.wesl/.bh/.modest/.pgcl/.pbes/.lps/.pnpro/.gspn, #845)
5. PMML ML Markup, Linguistics EXB/TRS/KAF, OGC WKT2 & Toolchain Specs (.pmml/.xrff/.exb/.trs/.kaf/.wkt2/.ecql/.rust-toolchain/.sdkmanrc/.resolved, #846)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "SCRIBBLE_RHOMBUS_SXP_SUFFIXES",
    "SPOOFAX_RASCAL_SUFFIXES",
    "BICEPPARAM_VSCT_DELPHI_SUFFIXES",
    "WESL_BH_MODEST_SUFFIXES",
    "PMML_WKT2_TOOLCHAIN_SUFFIXES",
    "extract_scribble_rhombus_sxp_skeleton",
    "extract_spoofax_rascal_skeleton",
    "extract_bicepparam_vsct_delphi_skeleton",
    "extract_wesl_bh_modest_skeleton",
    "extract_pmml_wkt2_toolchain_skeleton",
]

SCRIBBLE_RHOMBUS_SXP_SUFFIXES: frozenset[str] = frozenset({
    ".scrbl", ".rhombus", ".sxp",
})

SPOOFAX_RASCAL_SUFFIXES: frozenset[str] = frozenset({
    ".sdf3", ".str2", ".statix", ".nabl2", ".nabl", ".spt", ".esv", ".rascal",
})

BICEPPARAM_VSCT_DELPHI_SUFFIXES: frozenset[str] = frozenset({
    ".bicepparam", ".vsct", ".pkgdef", ".dproj", ".cbproj", ".groupproj", ".bdsproj", ".dsw",
})

WESL_BH_MODEST_SUFFIXES: frozenset[str] = frozenset({
    ".wesl", ".bh", ".modest", ".pgcl", ".pbes", ".lps", ".pnpro", ".gspn",
})

PMML_WKT2_TOOLCHAIN_SUFFIXES: frozenset[str] = frozenset({
    ".pmml", ".xrff", ".exb", ".trs", ".kaf", ".wkt2", ".ecql",
    ".rust-toolchain", ".sdkmanrc", ".resolved",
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


# ----------------------------------------------------------------------------- #842 Scribble, Rhombus, SXP
_SCRBL_RX = re.compile(
    r"^\s*@(title|section|subsection|subsubsection|defmodule|defproc|defform|defstruct|defclass|defmethod|defthing|defparam|define|require|include-section)\b\s*[\{\[\(]*([A-Za-z0-9_?!*+/:.-]+)"
)
_RHOMBUS_RX = re.compile(
    r"^\s*(?:(fun|class|interface|namespace|enum|def|macro|syntax_class|import|export|module)\s+([A-Za-z_][A-Za-z0-9_.-]*))"
)
_SXP_RX = re.compile(r"^\(\s*([A-Za-z_][A-Za-z0-9_.:/-]*)(?:\s+([A-Za-z0-9_.\"-]+))?")


def extract_scribble_rhombus_sxp_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Racket Scribble (.scrbl), Rhombus (.rhombus) & top-level S-expression (.sxp) (#842)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "scrbl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith(";") or s.startswith("//"):
            continue
        if ext == "scrbl":
            ms = _SCRBL_RX.match(raw)
            if ms:
                cmd = ms.group(1)
                arg = _slug(ms.group(2).lstrip("(").split()[0] if ms.group(2).strip() else cmd)
                kind = (
                    "imports" if cmd in ("require", "include-section")
                    else "func" if cmd in ("defproc", "defform", "defmethod", "define")
                    else "class" if cmd in ("defstruct", "defclass", "defmodule")
                    else "section"
                )
                anchors.append((i, kind, f"{cmd}_{arg}", s))
            continue
        if ext == "rhombus":
            mr = _RHOMBUS_RX.match(raw)
            if mr:
                kw, nm = mr.group(1), _slug(mr.group(2))
                kind = "imports" if kw == "import" else "class" if kw in ("class", "interface", "namespace", "enum", "module") else "func"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        mx = _SXP_RX.match(raw)
        if mx:
            head = _slug(mx.group(1))
            arg = _slug(mx.group(2).strip('"')) if mx.group(2) else str(i + 1)
            anchors.append((i, "block", f"{head}_{arg}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #843 Spoofax & Rascal
_SPOOFAX_RX = re.compile(
    r"^\s*(module|imports|context-free\s+syntax|lexical\s+syntax|syntax|sorts|signature|constructors|rules|strategies|test|language|menus|colorer|views|outline)\b\s*([A-Za-z0-9_./-]*)"
)
_SDF_RULE_RX = re.compile(r"^\s*([A-Z][A-Za-z0-9_-]*)\.(?:([A-Za-z0-9_-]+))\s*=")
_RASCAL_RX = re.compile(
    r"^\s*(?:(?:public|private|default|java)\s+)*(module|import|extend|data|alias|syntax|lexical|layout|keyword|anno|test)\s+([A-Za-z_][A-Za-z0-9_.:]*)|"
    r"^\s*(?:(?:public|private|default|java)\s+)*[A-Za-z0-9_\[\], <>]+\s+([a-z][A-Za-z0-9_]*)\s*\("
)


def extract_spoofax_rascal_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Spoofax Language Workbench (.sdf3/.str2/.statix/.nabl2/.spt/.esv) & Rascal (.rascal) (#843)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "sdf3"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("/*"):
            continue
        if ext == "rascal":
            mr = _RASCAL_RX.match(raw)
            if mr:
                if mr.group(1):
                    kw, nm = mr.group(1), _slug(mr.group(2))
                    kind = "imports" if kw in ("import", "extend") else "class" if kw in ("module", "data", "alias", "syntax") else "func"
                    anchors.append((i, kind, f"{kw}_{nm}", s))
                elif mr.group(3):
                    anchors.append((i, "func", _slug(mr.group(3)), s))
            continue
        ms = _SPOOFAX_RX.match(raw)
        if ms:
            kw = _slug(ms.group(1).replace(" ", "_"))
            arg = _slug(ms.group(2)) if ms.group(2) else ""
            kind = "imports" if kw == "imports" else "section"
            anchors.append((i, kind, f"{kw}_{arg}" if arg else kw, s))
            continue
        md = _SDF_RULE_RX.match(raw)
        if md:
            anchors.append((i, "func", f"{_slug(md.group(1))}_{_slug(md.group(2))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #844 BicepParam, VSCT, PkgDef, Delphi Projects
_BICEP_PARAM_RX = re.compile(r"^\s*(using|param|var|type|import|extends)\s+([A-Za-z_][A-Za-z0-9_]*|'[^']+')")
_VS_XML_RX = re.compile(
    r"^\s*<(CommandTable|Commands|Groups|Buttons|Menus|Combos|KeyBindings|Symbols|GuidSymbol|PropertyGroup|ItemGroup|Target|Projects|Build|Project)\b([^>]*)"
)
_XML_ATTR_RX = re.compile(r'\b(?:name|id|Name|ID|Condition|Include|Label)\s*=\s*["\']([^"\']+)["\']')
_PKGDEF_SEC_RX = re.compile(r"^\[([^\]]+)\]")
_DSW_PROJ_RX = re.compile(r'^Project:\s*"([^"]+)"')


def extract_bicepparam_vsct_delphi_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Azure .bicepparam, Visual Studio .vsct/.pkgdef & Delphi/C++Builder .dproj/.cbproj/.dsw (#844)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "bicepparam"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith(";"):
            continue
        if ext == "bicepparam":
            mb = _BICEP_PARAM_RX.match(raw)
            if mb:
                kw = mb.group(1)
                nm = _slug(mb.group(2).strip("'"))
                kind = "imports" if kw in ("using", "import", "extends") else "const"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        if ext == "pkgdef":
            mp = _PKGDEF_SEC_RX.match(s)
            if mp:
                anchors.append((i, "section", f"reg_{_slug(mp.group(1))}", s))
            continue
        if ext == "dsw":
            md = _DSW_PROJ_RX.match(s)
            if md:
                anchors.append((i, "class", f"proj_{_slug(md.group(1))}", s))
            continue
        mx = _VS_XML_RX.match(raw)
        if mx:
            tag = mx.group(1)
            ma = _XML_ATTR_RX.search(mx.group(2))
            nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
            anchors.append((i, "section", nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #845 WESL, Bluespec BH, Modest/Storm
_WESL_RX = re.compile(
    r"^\s*(?:@[^\n]+\s+)?(import|struct|fn|alias|const|override|var|enable|diagnostic)\b\s*([A-Za-z0-9_:<>]*)"
)
_BH_RX = re.compile(
    r"^\s*(package|import|interface|struct|data|type|class|instance|module|rules)\s+([A-Za-z_][A-Za-z0-9_']*)"
)
_MODEST_RX = re.compile(
    r"^\s*(process|property|action|function|datatype|const|int|real|bool|clock|par|pbes|eqn|act|proc|init)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_PNPRO_RX = re.compile(r"^\s*<(project|gspn|nodes|place|transition|edges|measures|measure)\b([^>]*)")


def extract_wesl_bh_modest_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """WebGPU WESL (.wesl), Bluespec Haskell (.bh) & Modest/Storm probabilistic models (#845)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wesl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("--") or s.startswith("%"):
            continue
        if ext == "wesl":
            mw = _WESL_RX.match(raw)
            if mw:
                kw = mw.group(1)
                nm = _slug(mw.group(2) or f"{kw}_{i + 1}")
                kind = "imports" if kw == "import" else "class" if kw == "struct" else "func" if kw == "fn" else "const"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        if ext == "bh":
            mb = _BH_RX.match(raw)
            if mb:
                kw, nm = mb.group(1), _slug(mb.group(2))
                kind = "imports" if kw == "import" else "class" if kw in ("package", "interface", "struct", "data", "class") else "func"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        if ext in ("pnpro", "gspn"):
            mp = _PNPRO_RX.match(raw)
            if mp:
                tag = mp.group(1)
                ma = _XML_ATTR_RX.search(mp.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag in ("project", "gspn") else "block", nm, s))
            continue
        mm = _MODEST_RX.match(raw)
        if mm:
            kw, nm = mm.group(1), _slug(mm.group(2))
            kind = "func" if kw in ("process", "function", "proc", "eqn") else "const" if kw in ("const", "property") else "section"
            anchors.append((i, kind, f"{kw}_{nm}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #846 PMML, EXB/TRS/KAF, WKT2, Toolchain
_PMML_RX = re.compile(
    r"^\s*<(PMML|Header|DataDictionary|DataField|TransformationDictionary|DerivedField|"
    r"TreeModel|RegressionModel|NeuralNetwork|MiningModel|ClusteringModel|SupportVectorMachineModel|NaiveBayesModel|Scorecard|GeneralRegressionModel|"
    r"Episode|Section|Turn|Tier|Event|KAF|text|terms|deps|entities|dataset|header|attributes|body)\b([^>]*)"
)
_WKT2_RX = re.compile(
    r"^\s*(PROJCRS|GEOGCRS|GEODCRS|VERTCRS|COMPOUNDCRS|ENGCRS|BOUNDCRS|CONVERSION|CS|DATUM|ELLIPSOID|METHOD|PARAMETER|AREA|BBOX|ID)\["
)
_KV_RX = re.compile(r"^\s*(?:\[([^\]]+)\]|([A-Za-z_][A-Za-z0-9_.-]*)\s*=)")
_JSON_PIN_RX = re.compile(r'^\s*"(?:identity|package|location|repositoryURL)"\s*:\s*"([^"]+)"')


def extract_pmml_wkt2_toolchain_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """PMML ML models (.pmml/.xrff), Linguistics (.exb/.trs/.kaf), OGC .wkt2 & toolchain pins (#846)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "pmml"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "wkt2":
            mw = _WKT2_RX.match(raw)
            if mw:
                mname = re.search(r'"([^"]+)"', raw)
                nm = f"{mw.group(1)}_{_slug(mname.group(1))}" if mname else f"{mw.group(1)}_{i + 1}"
                anchors.append((i, "section", nm, s))
            continue
        if ext == "resolved":
            mr = _JSON_PIN_RX.match(raw)
            if mr:
                anchors.append((i, "const", f"pin_{_slug(mr.group(1))}", s))
            continue
        if ext in ("rust-toolchain", "sdkmanrc"):
            mk = _KV_RX.match(raw)
            if mk:
                nm = _slug(mk.group(1) or mk.group(2))
                anchors.append((i, "section" if mk.group(1) else "const", nm, s))
            continue
        mp = _PMML_RX.match(raw)
        if mp:
            tag = mp.group(1)
            ma = _XML_ATTR_RX.search(mp.group(2))
            nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
            kind = "class" if tag.endswith("Model") or tag in ("PMML", "NeuralNetwork", "Scorecard") else "section"
            anchors.append((i, kind, nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)
