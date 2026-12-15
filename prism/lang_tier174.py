"""Prism Tier-174 zero-dependency skeleton extractors (#852-#856 -> 856 Universal Languages, Prism v22.1):
1. Erlang Leex/Yecc Lexer/Parser Specs & ErlyDTL Templates (.xrl/.yrl/.dtl, #852)
2. ATS2, Clean, Oberon, Modula-2 Interface, Fortress & Curry (.ats/.cats/.clean/.ob/.i2/.lcurry/.fcurry/.alp/.fss/.sa, #853)
3. LuxRender/Octane Scene DSL & Interactive Geometry (.lxs/.lxm/.lxo/.lux/.ocs/.kig/.drgeo/.fgeo/.cdy, #854)
4. Phylogenetics & HMMER Bio-Models (MrBayes/PAML/Bio++/BEAST) (.mrbayes/.paml/.bpp/.beast/.iqtree/.hmmer/.tblout/.domtblout/.nbrf, #855)
5. JetBrains Schemes, Sublime Menus/Themes, jBPM jPDL & WMLScript (.icls/.sublime-menu/.sublime-commands/.sublime-theme/.sublime-macro/.sublime-mousemap/.jpdl/.jbpm/.emma/.imsc/.wmls, #856)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "ERLANG_LEEX_YECC_DTL_SUFFIXES",
    "ATS_CLEAN_OBERON_CURRY_SUFFIXES",
    "LUXRENDER_GEOMETRY_DSL_SUFFIXES",
    "PHYLO_MRBAYES_HMMER_SUFFIXES",
    "JETBRAINS_SUBLIME_JPDL_SUFFIXES",
    "extract_erlang_leex_yecc_dtl_skeleton",
    "extract_ats_clean_oberon_curry_skeleton",
    "extract_luxrender_geometry_dsl_skeleton",
    "extract_phylo_mrbayes_hmmer_skeleton",
    "extract_jetbrains_sublime_jpdl_skeleton",
]

ERLANG_LEEX_YECC_DTL_SUFFIXES: frozenset[str] = frozenset({
    ".xrl", ".yrl", ".dtl",
})

ATS_CLEAN_OBERON_CURRY_SUFFIXES: frozenset[str] = frozenset({
    ".ats", ".cats", ".clean", ".ob", ".i2", ".lcurry", ".fcurry", ".alp", ".fss", ".sa",
})

LUXRENDER_GEOMETRY_DSL_SUFFIXES: frozenset[str] = frozenset({
    ".lxs", ".lxm", ".lxo", ".lux", ".ocs", ".kig", ".drgeo", ".fgeo", ".cdy",
})

PHYLO_MRBAYES_HMMER_SUFFIXES: frozenset[str] = frozenset({
    ".mrbayes", ".paml", ".bpp", ".beast", ".iqtree", ".hmmer", ".tblout", ".domtblout", ".nbrf",
})

JETBRAINS_SUBLIME_JPDL_SUFFIXES: frozenset[str] = frozenset({
    ".icls", ".sublime-menu", ".sublime-commands", ".sublime-theme",
    ".sublime-macro", ".sublime-mousemap", ".jpdl", ".jbpm", ".emma", ".imsc", ".wmls",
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


_XML_ATTR_RX = re.compile(r'\b(?:name|id|type|caption|command|class)\s*=\s*["\']([^"\']+)["\']')

# ----------------------------------------------------------------------------- #852 Erlang Leex/Yecc & ErlyDTL
_LEEX_YECC_SEC_RX = re.compile(
    r"^(Definitions|Rules|Erlang\s+code|Nonterminals|Terminals|Rootsymbol|Endsymbol|Expect|States|Left|Right|Unary|Header)\b\.?"
)
_YECC_RULE_RX = re.compile(r"^([a-z][A-Za-z0-9_]*)\s*(?:->|\()")
_DTL_TAG_RX = re.compile(r"\{%\s*(block|extends|include|macro|for|if|with|load)\s+([^%]+?)%\}")


def extract_erlang_leex_yecc_dtl_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Erlang Leex (.xrl), Yecc (.yrl) lexer/parser grammars & ErlyDTL (.dtl) templates (#852)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "yrl"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("%"):
            continue
        if ext == "dtl":
            md = _DTL_TAG_RX.search(raw)
            if md:
                kw = md.group(1)
                arg = _slug(md.group(2).strip().strip("'\""))
                kind = "imports" if kw in ("extends", "include", "load") else "section" if kw in ("block", "macro") else "block"
                anchors.append((i, kind, f"{kw}_{arg}", s))
            continue
        ms = _LEEX_YECC_SEC_RX.match(raw)
        if ms:
            anchors.append((i, "section", _slug(ms.group(1).replace(" ", "_")), s))
            continue
        mr = _YECC_RULE_RX.match(raw)
        if mr:
            anchors.append((i, "func", _slug(mr.group(1)), s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #853 ATS2, Clean, Oberon, Modula-2, Fortress, Curry
_ATS_RX = re.compile(
    r"^\s*(?:extern\s+)?(staload|dynload|datasort|dataviewtype|datavtype|datatype|viewtypedef|typedef|stadef|sortdef|abstype|absviewtype|fun|fn|implement|prfun|prfn|praxi|val|macdef)\s+([A-Za-z_][A-Za-z0-9_']*)"
)
_OBERON_RX = re.compile(
    r"^\s*(MODULE|DEFINITION\s+MODULE|IMPLEMENTATION\s+MODULE|IMPORT|CONST|TYPE|VAR|PROCEDURE|CLASS|COMPONENT|OBJECT|TRAIT)\s+([A-Za-z_][A-Za-z0-9_.*]*)"
)
_CLEAN_CURRY_RX = re.compile(
    r"^(?:>\s*)?(?:(module|definition\s+module|implementation\s+module|import|class|instance|data|newtype|type)\s+([A-Za-z_][A-Za-z0-9_.']*)|([a-z][A-Za-z0-9_']*)\s*::)"
)


def extract_ats_clean_oberon_curry_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """ATS2 (.ats/.cats), Clean (.clean), Oberon (.ob), Modula-2 (.i2), Fortress (.fss) & Curry (#853)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "ats"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith(("//", "--", "(*")):
            continue
        if ext in ("ats", "cats"):
            ma = _ATS_RX.match(raw)
            if ma:
                kw, nm = ma.group(1), _slug(ma.group(2))
                kind = "imports" if kw in ("staload", "dynload") else "func" if kw in ("fun", "fn", "implement", "prfun", "prfn", "praxi", "macdef") else "class"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        if ext in ("ob", "i2", "fss", "sa"):
            mo = _OBERON_RX.match(raw)
            if mo:
                kw, nm = _slug(mo.group(1).lower()), _slug(mo.group(2))
                kind = "imports" if kw == "import" else "func" if kw == "procedure" else "class"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            continue
        mc = _CLEAN_CURRY_RX.match(raw)
        if mc:
            if mc.group(1):
                kw, nm = _slug(mc.group(1).lower()), _slug(mc.group(2))
                kind = "imports" if kw == "import" else "class"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            elif mc.group(3):
                anchors.append((i, "func", _slug(mc.group(3)), s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #854 LuxRender / Octane & Interactive Geometry
_LUX_RX = re.compile(
    r'^\s*(Film|Renderer|Sampler|SurfaceIntegrator|VolumeIntegrator|Camera|LookAt|WorldBegin|WorldEnd|'
    r'MakeNamedMaterial|Material|Texture|LightSource|AreaLightSource|Shape|ObjectBegin|ObjectInstance|Include)\b\s*["\']?([A-Za-z0-9_./-]*)'
)
_GEO_XML_RX = re.compile(
    r"^\s*<(KigDocument|Hierarchy|Data|Object|drgeo|figure|point|segment|line|circle|polygon|OCS2|graph|node)\b([^>]*)"
)


def extract_luxrender_geometry_dsl_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """LuxRender (.lxs/.lxm/.lxo/.lux), Octane (.ocs) & Interactive Geometry (.kig/.drgeo/.fgeo/.cdy) (#854)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "lxs"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if ext in ("kig", "drgeo", "fgeo", "ocs"):
            mx = _GEO_XML_RX.match(raw)
            if mx:
                tag = mx.group(1)
                ma = _XML_ATTR_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag in ("KigDocument", "drgeo", "figure", "OCS2", "graph") else "block", nm, s))
            continue
        ml = _LUX_RX.match(raw)
        if ml:
            kw = ml.group(1)
            arg = _slug(ml.group(2)) if ml.group(2) else str(i + 1)
            kind = "imports" if kw == "Include" else "class" if kw in ("WorldBegin", "ObjectBegin", "MakeNamedMaterial") else "section"
            anchors.append((i, kind, f"{kw}_{arg}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #855 Phylogenetics & HMMER
_NEX_BLK_RX = re.compile(r"^\s*begin\s+([A-Za-z0-9_]+)\s*;", re.I)
_HMM_RX = re.compile(r"^(HMMER3/[a-z]|NAME\s+\S+|ACC\s+\S+|DESC\s+.+|LENG\s+\d+|STATS\s+\S+|HMM\s+)")
_BEAST_XML_RX = re.compile(r"^\s*<(beast|data|taxa|alignment|tree|run|distribution|operator|logger|mcmc|model)\b([^>]*)")
_KV_BIO_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.*-]*)\s*=")
_NBRF_RX = re.compile(r"^>([A-Z0-9]{2});(\S+)")


def extract_phylo_mrbayes_hmmer_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Phylogenetics (MrBayes/PAML/Bio++/BEAST/IQ-TREE) & HMMER (.hmmer/.tblout/.nbrf) (#855)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mrbayes"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "beast":
            mx = _BEAST_XML_RX.match(raw)
            if mx:
                tag = mx.group(1)
                ma = _XML_ATTR_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
                anchors.append((i, "class" if tag in ("beast", "run", "mcmc") else "section", nm, s))
            continue
        if ext == "nbrf":
            mn = _NBRF_RX.match(s)
            if mn:
                anchors.append((i, "section", f"seq_{_slug(mn.group(2))}", s))
            continue
        if ext == "hmmer":
            mh = _HMM_RX.match(raw)
            if mh:
                toks = s.split()
                nm = f"{toks[0]}_{_slug(toks[1])}" if len(toks) >= 2 else toks[0]
                anchors.append((i, "section", nm, s))
            continue
        mb = _NEX_BLK_RX.match(raw)
        if mb:
            anchors.append((i, "section", f"begin_{_slug(mb.group(1))}", s))
            continue
        if ext in ("paml", "bpp"):
            mk = _KV_BIO_RX.match(raw)
            if mk:
                anchors.append((i, "const", _slug(mk.group(1)), s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #856 JetBrains, Sublime, jPDL, WMLScript
_IDE_XML_RX = re.compile(
    r"^\s*<(scheme|colors|attributes|option|process-definition|start-state|state|task-node|decision|fork|join|end-state|transition|emma:emma|emma:interpretation|tt|head|body|div)\b([^>]*)"
)
_SUBLIME_KEY_RX = re.compile(r'^\s*"(caption|command|class|name|id|rules|variables)"\s*:\s*"([^"]+)"')
_WMLS_FN_RX = re.compile(r"^\s*(?:extern\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_jetbrains_sublime_jpdl_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """JetBrains .icls, Sublime .sublime-*, jBPM .jpdl/.jbpm, W3C .emma/.imsc & WMLScript .wmls (#856)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "icls"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//"):
            continue
        if ext == "wmls":
            mw = _WMLS_FN_RX.match(raw)
            if mw:
                anchors.append((i, "func", _slug(mw.group(1)), s))
            continue
        if ext.startswith("sublime-"):
            ms = _SUBLIME_KEY_RX.match(raw)
            if ms:
                anchors.append((i, "section", f"{ms.group(1)}_{_slug(ms.group(2))}", s))
            continue
        mx = _IDE_XML_RX.match(raw)
        if mx:
            tag = mx.group(1)
            ma = _XML_ATTR_RX.search(mx.group(2))
            nm = f"{tag}_{_slug(ma.group(1))}" if ma else f"{tag}_{i + 1}"
            kind = "class" if tag in ("scheme", "process-definition", "tt") else "section"
            anchors.append((i, kind, nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)
