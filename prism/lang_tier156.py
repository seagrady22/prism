"""Prism Tier-156 polyglot skeleton extractors (762-766):
- #762: .NET T4 Text Templates, EF EDMX, WCF XAMLX & Roslyn Ruleset (.tt/.ttinclude/.t4/.edmx/.xamlx/.ruleset/.globalconfig/.dotsettings/.svc)
- #763: BibLaTeX Style/Citation/Localization & MakeIndex (.bbx/.cbx/.lbx/.dbx/.ist)
- #764: Salesforce Lightning Aura / Visualforce & WSDL2/RelaxNG (.aura/.vf/.design/.tokens/.wsdl2/.xsd2/.xsl2/.relaxng)
- #765: Draw.io / Excalidraw / Dia / XFig / V-Ray & Mitsuba Scenes (.drawio/.excalidraw/.dia/.fig/.xfig/.vrscene/.mitsuba/.xbm)
- #766: BYOND DMM / KSP Craft / GZDoom MenuDef / Uncrustify & GitModules (.dmm/.craft/.sfs/.menudef/.kos/.pawn/.denizen/.uncrustify/.astylerc/.gitmodules/.codeowners)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_dotnet_t4_edmx_ruleset_skeleton",
    "extract_biblatex_bbx_cbx_lbx_skeleton",
    "extract_salesforce_aura_vf_relaxng_skeleton",
    "extract_drawio_excalidraw_vrscene_diag_skeleton",
    "extract_dmm_craft_menudef_uncrustify_cfg_skeleton",
]

TIER156_SUFFIXES = (
    ".tt", ".ttinclude", ".t4", ".edmx", ".xamlx", ".ruleset", ".globalconfig", ".dotsettings", ".svc",
    ".bbx", ".cbx", ".lbx", ".dbx", ".ist",
    ".aura", ".vf", ".design", ".tokens", ".wsdl2", ".xsd2", ".xsl2", ".relaxng",
    ".drawio", ".excalidraw", ".dia", ".fig", ".xfig", ".vrscene", ".mitsuba", ".xbm",
    ".dmm", ".craft", ".sfs", ".menudef", ".kos", ".pawn", ".denizen", ".uncrustify", ".astylerc", ".gitmodules", ".codeowners",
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
# #762: .NET T4 Text Templates, EF EDMX, WCF XAMLX & Roslyn Ruleset
# ---------------------------------------------------------------------------
_T4_DIR_RE = re.compile(r"<#@\s*(template|output|assembly|import|include|parameter|cleanupbehavior)\b(.*?)#>", re.I)
_T4_FN_RE = re.compile(r"^\s*(?:public|private|protected|internal|static|override|virtual|void|[A-Za-z_][\w<>\[\]?]*)\s+(?:static\s+)?(?:[A-Za-z_][\w<>\[\]?]*\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:\{|=>)")
_EDMX_TAG_RE = re.compile(
    r"<(?:[A-Za-z0-9_]+:)?(Edmx|Runtime|StorageModels|ConceptualModels|Mappings|Schema|EntityContainer|EntityType|ComplexType|EnumType|Association|Function|RuleSet|Rules|Rule|WorkflowService|Sequence|Receive|SendReply|ResourceDictionary)(?![A-Za-z0-9_-])([^>]*)>"
)
_XML_NM_RE = re.compile(r"""\b(?:Name|Id|Namespace|AnalyzerId|Service|file|name|namespace)\s*=\s*["']([^"']+)["']""")


def extract_dotnet_t4_edmx_ruleset_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".tt", ".ttinclude", ".t4")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            md = _T4_DIR_RE.search(s)
            if md:
                kw = md.group(1).lower()
                ma = _XML_NM_RE.search(md.group(2))
                nm = _clean_ident(ma.group(1), kw) if ma else kw
                anchors.append((idx, "module" if kw == "template" else "const", f"t4:{kw}_{nm}", s))
                continue
            if s.startswith("<#+"):
                anchors.append((idx, "class", f"t4:feature_L{idx}", s))
                continue
            mf = _T4_FN_RE.match(line)
            if mf and mf.group(1) not in ("if", "for", "foreach", "while", "switch", "catch", "using", "lock"):
                anchors.append((idx, "func", f"t4:fn_{_clean_ident(mf.group(1))}", s))
    elif low.endswith(".globalconfig"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("["):
                anchors.append((idx, "module", f"gcfg:{_clean_ident(s.strip('[]'))}", s))
            elif "=" in s and len(anchors) < 120:
                k = s.split("=", 1)[0].strip()
                anchors.append((idx, "const", f"gcfg:{_clean_ident(k)}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            if low.endswith(".svc") and "<%@" in s:
                anchors.append((idx, "module", f"wcf:ServiceHost_L{idx}", s))
                continue
            me = _EDMX_TAG_RE.search(s)
            if me:
                tag = me.group(1)
                ma = _XML_NM_RE.search(me.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "class" if tag in ("EntityType", "ComplexType", "EnumType", "Association", "Schema") else ("func" if tag in ("Function", "Rule") else "module")
                anchors.append((idx, kind, f"ef:{tag}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "dotnet_t4"), band)


# ---------------------------------------------------------------------------
# #763: BibLaTeX Style/Citation/Localization & MakeIndex (.bbx/.cbx/.lbx/.dbx/.ist)
# ---------------------------------------------------------------------------
_BIBLATEX_CMD_RE = re.compile(
    r"^\\(ProvidesFile|RequireBibliographyStyle|RequireCitationStyle|InheritBibliographyExtras|InheritBibliographyStrings|DeclareBibliographyDriver|DeclareBibliographyStrings|DeclareBibliographyExtras|DeclareBibliographyOption|DeclareCiteCommand|DeclareFieldFormat|DeclareNameFormat|DeclareListFormat|DeclareIndexFieldFormat|DeclareSortingTemplate|DeclareSourcemap|DeclareDatamodelFields|DeclareDatamodelEntrytypes|newbibmacro|renewbibmacro|providebibmacro|defbibenvironment|newcommand|renewcommand)\*?\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}"
)
_IST_KEY_RE = re.compile(r"^([a-z_][a-z0-9_]*)\s+")


def extract_biblatex_bbx_cbx_lbx_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".ist"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%"):
                continue
            mk = _IST_KEY_RE.match(s)
            if mk:
                anchors.append((idx, "const", f"ist:{_clean_ident(mk.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%"):
                continue
            mb = _BIBLATEX_CMD_RE.match(s)
            if mb:
                cmd, arg = mb.group(1), _clean_ident(mb.group(2))
                kind = "module" if "Provides" in cmd or "Require" in cmd else "func"
                anchors.append((idx, kind, f"biblatex:{cmd}_{arg}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "biblatex_sty"), band)


# ---------------------------------------------------------------------------
# #764: Salesforce Lightning Aura / Visualforce & WSDL2/RelaxNG
# ---------------------------------------------------------------------------
_SF_TAG_RE = re.compile(
    r"<(?:[A-Za-z0-9_]+:)?(component|application|interface|event|tokens|token|attribute|handler|method|registerEvent|page|form|pageBlock|pageBlockSection|actionFunction|define|grammar|start|element|description|interface|operation|binding|service|schema|complexType|simpleType|template|function)(?![A-Za-z0-9_-])([^>]*)>"
)
_SF_ATTR_RE = re.compile(r"""\b(?:name|id|controller|extends|match|title|event)\s*=\s*["']([^"']+)["']""", re.I)


def extract_salesforce_aura_vf_relaxng_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip().lstrip("\ufeff")
        if not s or s.startswith("<!--"):
            continue
        ms = _SF_TAG_RE.search(s)
        if ms:
            tag = ms.group(1)
            ma = _SF_ATTR_RE.search(ms.group(2))
            nm = _clean_ident(ma.group(1), tag) if ma else tag
            kind = "class" if tag in ("component", "application", "interface", "grammar", "page", "schema", "complexType") else ("func" if tag in ("method", "handler", "actionFunction", "define", "operation", "template", "function") else "const")
            anchors.append((idx, kind, f"sfdc:{tag}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "sfdc_xml"), band)


# ---------------------------------------------------------------------------
# #765: Draw.io / Excalidraw / Dia / XFig / V-Ray & Mitsuba Scenes
# ---------------------------------------------------------------------------
_DIAG_TAG_RE = re.compile(
    r"<(?:[A-Za-z0-9_]+:)?(mxfile|diagram|mxGraphModel|layer|object|scene|sensor|integrator|bsdf|shape|emitter|texture|medium)(?![A-Za-z0-9_-])([^>]*)>"
)
_DIAG_ATTR_RE = re.compile(r"""\b(?:name|id|type|label)\s*=\s*["']([^"']+)["']""")
_VRAY_NODE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z0-9_@.:/-]+)\s*\{")
_EXCAL_KEY_RE = re.compile(r'^\s{0,6}"(type|version|source|elements|appState|files)"\s*:')
_XBM_DEF_RE = re.compile(r"^#define\s+([A-Za-z0-9_]+)|static\s+(?:unsigned\s+)?char\s+([A-Za-z0-9_]+)")


def extract_drawio_excalidraw_vrscene_diag_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".vrscene"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mv = _VRAY_NODE_RE.match(line)
            if mv:
                anchors.append((idx, "class", f"vray:{_clean_ident(mv.group(1))}_{_clean_ident(mv.group(2))}", s))
    elif low.endswith(".excalidraw"):
        for idx, line in enumerate(lines, 1):
            me = _EXCAL_KEY_RE.match(line)
            if me:
                anchors.append((idx, "module", f"excal:{me.group(1)}", line.strip()))
    elif low.endswith(".xbm"):
        for idx, line in enumerate(lines, 1):
            mx = _XBM_DEF_RE.match(line.strip())
            if mx:
                nm = _clean_ident(mx.group(1) or mx.group(2))
                anchors.append((idx, "const", f"xbm:{nm}", line.strip()))
    elif low.endswith((".fig", ".xfig")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if idx == 1 or s.startswith(("6 ", "-6")):
                anchors.append((idx, "module", f"xfig:grp_L{idx}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            md = _DIAG_TAG_RE.search(s)
            if md:
                tag = md.group(1)
                ma = _DIAG_ATTR_RE.search(md.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                anchors.append((idx, "class" if tag in ("mxfile", "diagram", "scene", "layer") else "const", f"diag:{tag}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "diag_scene"), band)


# ---------------------------------------------------------------------------
# #766: BYOND DMM / KSP Craft / GZDoom MenuDef / Uncrustify & GitModules
# ---------------------------------------------------------------------------
_DMM_DEF_RE = re.compile(r'^"([A-Za-z0-9_]+)"\s*=\s*\(')
_DMM_MAP_RE = re.compile(r"^\(\d+,\d+,\d+\)\s*=")
_KSP_BLK_RE = re.compile(r"^([A-Z][A-Z0-9_]{2,})\s*$")
_MENUDEF_RE = re.compile(r"^\s*(ListMenu|OptionMenu|AddOptionMenu|OptionValue|OptionString|DefaultListMenu|DefaultOptionMenu)\s+\"?([A-Za-z0-9_.-]+)\"?", re.I)
_KOS_FN_RE = re.compile(r"^\s*(?:GLOBAL\s+|LOCAL\s+)?(FUNCTION|LOCK|WHEN|ON)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_PAWN_FN_RE = re.compile(r"^(?:stock|public|forward|native)\s+(?:[A-Za-z0-9_]+:)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_GITMOD_RE = re.compile(r'^\[submodule\s+"([^"]+)"\]')
_UNCRUST_RE = re.compile(r"^([a-z][a-z0-9_]{3,})\s*=")


def extract_dmm_craft_menudef_uncrustify_cfg_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".dmm"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            md = _DMM_DEF_RE.match(s)
            if md and len(anchors) < 160:
                anchors.append((idx, "const", f"dmm:tile_{_clean_ident(md.group(1))}", s))
            elif _DMM_MAP_RE.match(s):
                anchors.append((idx, "module", f"dmm:grid_L{idx}", s))
    elif low.endswith((".craft", ".sfs")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            mk = _KSP_BLK_RE.match(line)
            if mk:
                anchors.append((idx, "class", f"ksp:{mk.group(1)}_L{idx}", s))
    elif low.endswith(".menudef"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mm = _MENUDEF_RE.match(line)
            if mm:
                anchors.append((idx, "class", f"menu:{mm.group(1)}_{_clean_ident(mm.group(2))}", s))
    elif low.endswith(".kos"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mk = _KOS_FN_RE.match(line)
            if mk:
                anchors.append((idx, "func", f"kos:{mk.group(1).lower()}_{_clean_ident(mk.group(2))}", s))
    elif low.endswith(".pawn"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            mp = _PAWN_FN_RE.match(line)
            if mp:
                anchors.append((idx, "func", f"pawn:{_clean_ident(mp.group(1))}", s))
    elif low.endswith(".gitmodules"):
        for idx, line in enumerate(lines, 1):
            mg = _GITMOD_RE.match(line.strip())
            if mg:
                anchors.append((idx, "module", f"gitmod:{_clean_ident(mg.group(1))}", line.strip()))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mu = _UNCRUST_RE.match(s)
            if mu and len(anchors) < 120:
                anchors.append((idx, "const", f"fmt:{_clean_ident(mu.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mod_cfg"), band)
