"""Prism Tier-149 polyglot skeleton extractors (727-731):
- #727: Bison/Flex C++ & Parser-Gen Specs (.ypp/.lpp/.jison/.sablecc)
- #728: VDM / Event-B / K-Framework Formal Methods (.vdmsl/.vdmpp/.vdmrt/.vdm/.bum/.buc/.kore)
- #729: OpenColorIO / ACES CLF / OpenSim Color & Biomechanics (.ocio/.clf/.spi1d/.spi3d/.3dl/.osim)
- #730: CIM/WMI MOF & Windows PowerShell/WinUI Metadata (.mof/.ps1xml/.resw/.wsc)
- #731: FreeMarker / JSP-Tag / JSF-XHTML / ZPT / Surface Web Templates (.ftlh/.ftlx/.tag/.xhtml/.zpt/.sface/.qweb/.genshi)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_bison_ypp_lpp_jison_sablecc_skeleton",
    "extract_vdm_eventb_kore_formal_skeleton",
    "extract_ocio_clf_osim_sci_skeleton",
    "extract_mof_ps1xml_resw_wsc_win_skeleton",
    "extract_ftlh_tag_xhtml_zpt_sface_tpl_skeleton",
]

TIER149_SUFFIXES = (
    ".ypp", ".lpp", ".jison", ".sablecc",
    ".vdmsl", ".vdmpp", ".vdmrt", ".vdm", ".bum", ".buc", ".kore",
    ".ocio", ".clf", ".spi1d", ".spi3d", ".3dl", ".osim",
    ".mof", ".ps1xml", ".resw", ".wsc",
    ".ftlh", ".ftlx", ".tag", ".xhtml", ".zpt", ".sface", ".qweb", ".genshi",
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
# #727: Bison/Flex C++ & Parser-Gen Specs (.ypp/.lpp/.jison/.sablecc)
# ---------------------------------------------------------------------------
_BISON_SEC_RE = re.compile(r"^%%\s*$")
_BISON_DIR_RE = re.compile(
    r"^%(token|type|nterm|left|right|nonassoc|precedence|start|union|define|option|code|parse-param|lex-param|destructor|printer|x|s|lex|ebnf|include|locations|pure-parser|require|skeleton|language|glr-parser|expect)\b\s*(.*)$"
)
_BISON_RULE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:(?!:)")
_SABLE_SEC_RE = re.compile(
    r"^(Package|Helpers|States|Tokens|Ignored\s+Tokens|Productions|Abstract\s+Syntax\s+Tree)\b(.*)$"
)
_SABLE_DEF_RE = re.compile(r"^\s{0,4}([A-Za-z_][A-Za-z0-9_]*)\s*=")
_CPP_FN_RE = re.compile(r"^(?:[A-Za-z_][\w:<>*&\s]+?\s+)?([A-Za-z_~][\w:]*)\s*\([^;]*\)\s*(?:const\s*)?\{")


def extract_bison_ypp_lpp_jison_sablecc_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    sec = 0
    in_prologue = False
    is_sable = low.endswith(".sablecc")
    is_lex = low.endswith(".lpp")
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
            continue
        if is_sable:
            ms = _SABLE_SEC_RE.match(s)
            if ms:
                anchors.append((idx, "module", f"sable:{_clean_ident(ms.group(1))}", s))
                continue
            md = _SABLE_DEF_RE.match(line)
            if md:
                anchors.append((idx, "func", f"sable:def_{_clean_ident(md.group(1))}", s))
            continue
        if s == "%{":
            in_prologue = True
            anchors.append((idx, "module", f"bison:prologue_L{idx}", s))
            continue
        if s == "%}":
            in_prologue = False
            continue
        if in_prologue:
            continue
        if _BISON_SEC_RE.match(s):
            sec += 1
            sec_name = "rules" if sec == 1 else "epilogue"
            anchors.append((idx, "module", f"bison:section_{sec_name}", f"%% ({sec_name})"))
            continue
        if sec == 0:
            md = _BISON_DIR_RE.match(s)
            if md:
                kw = md.group(1)
                rest = _clean_ident(md.group(2).split()[0], kw) if md.group(2).strip() else kw
                anchors.append((idx, "const", f"bison:{kw}_{rest}", s))
                continue
            if is_lex:
                ml = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s+\S+", line)
                if ml and not line[0].isspace():
                    anchors.append((idx, "const", f"flex:macro_{_clean_ident(ml.group(1))}", s))
        elif sec == 1:
            if not is_lex:
                mr = _BISON_RULE_RE.match(line)
                if mr:
                    anchors.append((idx, "func", f"grammar:{_clean_ident(mr.group(1))}", s))
            else:
                if not line[0].isspace() and not s.startswith("|") and not s.startswith("{"):
                    tok = _clean_ident(s.split()[0], f"rule_L{idx}")
                    anchors.append((idx, "func", f"flex:rule_{tok}", s))
        else:
            mf = _CPP_FN_RE.match(line)
            if mf:
                anchors.append((idx, "func", f"bison:fn_{_clean_ident(mf.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "bison_gen"), band)


# ---------------------------------------------------------------------------
# #728: VDM / Event-B / K-Framework Formal Methods (.vdmsl/.vdmpp/.vdmrt/.vdm/.bum/.buc/.kore)
# ---------------------------------------------------------------------------
_VDM_MOD_RE = re.compile(r"^\s*(module|class|system)\s+([A-Za-z_][A-Za-z0-9_']*)\b")
_VDM_SEC_RE = re.compile(
    r"^\s*(exports|imports|definitions|types|values|state|instance\s+variables|functions|operations|traces|thread|sync)\b"
)
_VDM_DEF_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|static|pure|async)\s+)*([A-Za-z_][A-Za-z0-9_']*)\s*(?:\[[^\]]+\])?\s*(?::\s*[^=]|(?:\([^)]*\)\s*(?:==|==>)))"
)
_EVB_TAG_RE = re.compile(
    r"<(org\.eventb\.core\.(?:machineFile|contextFile|variable|invariant|event|variant|refinesMachine|seesContext|carrierSet|constant|axiom|extendsContext|guard|action|parameter|witness))(?![A-Za-z0-9_.-])([^>]*)>"
)
_KORE_DECL_RE = re.compile(
    r"^\s*(module|sort|hooked-sort|symbol|hooked-symbol|alias|axiom|claim|import)\b\s*([A-Za-z0-9_'\\`{}\[\]-]*)"
)
_XML_ATTR_NAME_RE = re.compile(r"""\b(?:org\.eventb\.core\.label|org\.eventb\.core\.identifier|name|id)\s*=\s*["']([^"']+)["']""")


def extract_vdm_eventb_kore_formal_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".bum", ".buc")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mt = _EVB_TAG_RE.search(s)
            if mt:
                short_tag = mt.group(1).rsplit(".", 1)[-1]
                ma = _XML_ATTR_NAME_RE.search(mt.group(2))
                nm = _clean_ident(ma.group(1), short_tag) if ma else f"L{idx}"
                kind = "class" if short_tag in ("machineFile", "contextFile") else ("func" if short_tag in ("event", "invariant", "axiom") else "const")
                anchors.append((idx, kind, f"evb:{short_tag}_{nm}", s))
    elif low.endswith(".kore"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//"):
                continue
            mk = _KORE_DECL_RE.match(s)
            if mk:
                kw = mk.group(1)
                nm = _clean_ident(mk.group(2), f"L{idx}")
                kind = "module" if kw in ("module", "import") else ("class" if "sort" in kw else "func")
                anchors.append((idx, kind, f"kore:{kw}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--") or s.startswith("/*"):
                continue
            mm = _VDM_MOD_RE.match(line)
            if mm:
                anchors.append((idx, "class", f"vdm:{mm.group(1)}_{_clean_ident(mm.group(2))}", s))
                continue
            ms = _VDM_SEC_RE.match(line)
            if ms:
                anchors.append((idx, "module", f"vdm:sec_{_clean_ident(ms.group(1))}", s))
                continue
            md = _VDM_DEF_RE.match(line)
            if md and md.group(1) not in ("if", "then", "else", "let", "in", "for", "while", "return", "pre", "post", "inv", "dcl", "cases", "end"):
                anchors.append((idx, "func", f"vdm:{_clean_ident(md.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "vdm_formal"), band)


# ---------------------------------------------------------------------------
# #729: OpenColorIO / ACES CLF / OpenSim Color & Biomechanics (.ocio/.clf/.spi1d/.spi3d/.3dl/.osim)
# ---------------------------------------------------------------------------
_OCIO_TOP_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:")
_OCIO_TAG_RE = re.compile(r"^\s*-\s*!<([A-Za-z0-9_]+)>")
_OCIO_NAME_RE = re.compile(r"^\s*-?\s*name\s*:\s*['\"]?([^'\"#]+)")
_CLF_TAG_RE = re.compile(
    r"<(ProcessList|LUT1D|LUT3D|Matrix|Range|Log|Exponent|ASC_CDL|IndexMap|Info|Description|InputDescriptor|OutputDescriptor)(?![A-Za-z0-9_-])([^>]*)>"
)
_OSIM_TAG_RE = re.compile(
    r"<(OpenSimDocument|Model|BodySet|JointSet|CoordinateSet|ForceSet|ControllerSet|MarkerSet|ContactGeometrySet|ProbeSet|ConstraintSet|WrapObjectSet|Body|Ground|[A-Za-z0-9_]*(?:Joint|Muscle|Actuator|Force|Controller|Marker|Coordinate|Geometry))(?![A-Za-z0-9_-])([^>]*)>"
)
_LUT_HDR_RE = re.compile(r"^(Version|From|To|Length|Components|SPILUT|Mesh|3DMESH|LUT_1D_SIZE|LUT_3D_SIZE|TITLE|DOMAIN_MIN|DOMAIN_MAX)\b(.*)$")
_GEN_NAME_ATTR_RE = re.compile(r"""\b(?:name|id)\s*=\s*["']([^"']+)["']""")


def extract_ocio_clf_osim_sci_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".ocio"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mt = _OCIO_TOP_RE.match(line)
            if mt:
                anchors.append((idx, "module", f"ocio:{_clean_ident(mt.group(1))}", s))
                continue
            mg = _OCIO_TAG_RE.match(line)
            if mg:
                nm = f"L{idx}"
                for j in range(idx, min(len(lines), idx + 3)):
                    mn = _OCIO_NAME_RE.match(lines[j])
                    if mn:
                        nm = _clean_ident(mn.group(1), nm)
                        break
                anchors.append((idx, "class", f"ocio:{mg.group(1)}_{nm}", s))
                continue
            if line.startswith("  - name:"):
                mn = _OCIO_NAME_RE.match(line)
                if mn:
                    anchors.append((idx, "const", f"ocio:item_{_clean_ident(mn.group(1))}", s))
    elif low.endswith(".clf"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mc = _CLF_TAG_RE.search(s)
            if mc:
                tag = mc.group(1)
                ma = _GEN_NAME_ATTR_RE.search(mc.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "module" if tag == "ProcessList" else "func"
                anchors.append((idx, kind, f"clf:{tag}_{nm}", s))
    elif low.endswith(".osim"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mo = _OSIM_TAG_RE.search(s)
            if mo:
                tag = mo.group(1)
                ma = _GEN_NAME_ATTR_RE.search(mo.group(2))
                if tag in ("OpenSimDocument", "Model") or tag.endswith("Set") or ma:
                    nm = _clean_ident(ma.group(1), tag) if ma else tag
                    kind = "class" if tag in ("Model", "Body") or tag.endswith("Set") else "func"
                    anchors.append((idx, kind, f"osim:{tag}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mh = _LUT_HDR_RE.match(s)
            if mh:
                anchors.append((idx, "const", f"lut:{_clean_ident(mh.group(1))}", s))
            elif s == "{":
                anchors.append((idx, "module", f"lut:table_L{idx}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ocio_osim"), band)


# ---------------------------------------------------------------------------
# #730: CIM/WMI MOF & Windows PowerShell/WinUI Metadata (.mof/.ps1xml/.resw/.wsc)
# ---------------------------------------------------------------------------
_MOF_PRAGMA_RE = re.compile(r"^\s*#pragma\s+([A-Za-z_][A-Za-z0-9_]*)\b(.*)$", re.I)
_MOF_CLASS_RE = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_MOF_INST_RE = re.compile(r"^\s*instance\s+of\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_MOF_QUAL_RE = re.compile(r"^\s*qualifier\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I)
_PS1XML_TAG_RE = re.compile(
    r"<(Configuration|Types|Type|ViewDefinitions|View|TableControl|ListControl|CustomControl|WideControl|Controls|SelectionSets|SelectionSet|ScriptProperty|ScriptMethod|NoteProperty|AliasProperty|CodeMethod|CodeProperty|PropertySet|MemberSet)(?![A-Za-z0-9_-])([^>]*)>"
)
_PS1XML_NAMED_TAGS = frozenset({
    "Type", "View", "SelectionSet", "ScriptProperty", "ScriptMethod",
    "NoteProperty", "AliasProperty", "CodeMethod", "CodeProperty", "PropertySet", "MemberSet",
})
_RESW_TAG_RE = re.compile(r"<(root|xsd:schema|resheader|data)(?![A-Za-z0-9_:-])([^>]*)>")
_WSC_TAG_RE = re.compile(r"<(package|component|registration|public|property|method|event|implements|script)(?![A-Za-z0-9_-])([^>]*)>", re.I)


def extract_mof_ps1xml_resw_wsc_win_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".mof"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
                continue
            mp = _MOF_PRAGMA_RE.match(s)
            if mp:
                anchors.append((idx, "module", f"mof:pragma_{_clean_ident(mp.group(1))}", s))
                continue
            mc = _MOF_CLASS_RE.match(s)
            if mc:
                anchors.append((idx, "class", f"mof:class_{_clean_ident(mc.group(1))}", s))
                continue
            mi = _MOF_INST_RE.match(s)
            if mi:
                anchors.append((idx, "func", f"mof:instance_{_clean_ident(mi.group(1))}", s))
                continue
            mq = _MOF_QUAL_RE.match(s)
            if mq:
                anchors.append((idx, "const", f"mof:qual_{_clean_ident(mq.group(1))}", s))
    elif low.endswith(".ps1xml"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mt = _PS1XML_TAG_RE.search(s)
            if mt:
                tag = mt.group(1)
                nm = tag
                if tag in _PS1XML_NAMED_TAGS:
                    for j in range(idx - 1, min(len(lines), idx + 2)):
                        mn = re.search(r"<Name>\s*([^<]+?)\s*</Name>", lines[j])
                        if mn:
                            nm = _clean_ident(mn.group(1), tag)
                            break
                kind = "class" if tag in ("Type", "View", "SelectionSet") else ("module" if tag in ("Configuration", "Types", "ViewDefinitions") else "func")
                anchors.append((idx, kind, f"ps1xml:{tag}_{nm}", s))
    elif low.endswith(".resw"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mr = _RESW_TAG_RE.search(s)
            if mr:
                tag = mr.group(1)
                ma = _GEN_NAME_ATTR_RE.search(mr.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "module" if tag in ("root", "xsd:schema") else "const"
                anchors.append((idx, kind, f"resw:{tag}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mw = _WSC_TAG_RE.search(s)
            if mw:
                tag = mw.group(1).lower()
                ma = _GEN_NAME_ATTR_RE.search(mw.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "class" if tag in ("package", "component") else ("func" if tag in ("method", "script", "event") else "const")
                anchors.append((idx, kind, f"wsc:{tag}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mof_win"), band)


# ---------------------------------------------------------------------------
# #731: FreeMarker / JSP-Tag / JSF-XHTML / ZPT / Surface Web Templates
#       (.ftlh/.ftlx/.tag/.xhtml/.zpt/.sface/.qweb/.genshi)
# ---------------------------------------------------------------------------
_FTL_DIR_RE = re.compile(r"<#(macro|function|import|include|assign|global|local|ftl)\b\s*([A-Za-z0-9_.\"'/-]*)")
_JSP_DIR_RE = re.compile(r"<%@\s*(tag|attribute|variable|taglib|include|page)\b([^%]*)%>")
_JSP_TAG_RE = re.compile(r"<(?:jsp|c|fmt|fn):(directive\.[A-Za-z]+|doBody|invoke|set|choose|forEach)\b([^>]*)>")
_XHTML_TAG_RE = re.compile(
    r"<(ui:composition|ui:define|ui:decorate|ui:insert|ui:include|h:head|h:body|h:form|f:metadata|f:view|p:dialog|p:dataTable|metal:define-macro|metal:fill-slot|tal:define|tal:block|py:def|py:match|t|template|section|header|main|footer|nav|form|script|style)(?![A-Za-z0-9_:-])([^>]*)>"
)
_SFACE_DIR_RE = re.compile(r"<(#slot|#for|#if|#case|#match|[A-Z][A-Za-z0-9_.]+)(?![A-Za-z0-9_.-])([^>]*)>")
_TPL_ATTR_RE = re.compile(r"""\b(?:t-name|name|id|function|path|macro|slot|define-macro|fill-slot|var)\s*=\s*["']([^"']+)["']""")


def extract_ftlh_tag_xhtml_zpt_sface_tpl_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    is_ftl = low.endswith((".ftlh", ".ftlx"))
    is_tag = low.endswith(".tag")
    is_sface = low.endswith(".sface")
    for idx, line in enumerate(lines, 1):
        s = line.strip().lstrip("\ufeff")
        if not s or s.startswith("<!--") or s.startswith("<#--") or s.startswith("<%--"):
            continue
        if is_ftl:
            mf = _FTL_DIR_RE.search(s)
            if mf:
                kw = mf.group(1)
                nm = _clean_ident(mf.group(2), kw)
                kind = "func" if kw in ("macro", "function") else "const"
                anchors.append((idx, kind, f"ftl:{kw}_{nm}", s))
                continue
        if is_tag:
            mj = _JSP_DIR_RE.search(s)
            if mj:
                kw = mj.group(1)
                ma = _TPL_ATTR_RE.search(mj.group(2))
                nm = _clean_ident(ma.group(1), kw) if ma else kw
                kind = "module" if kw == "tag" else "const"
                anchors.append((idx, kind, f"jsptag:{kw}_{nm}", s))
                continue
            mjt = _JSP_TAG_RE.search(s)
            if mjt:
                kw = mjt.group(1)
                ma = _TPL_ATTR_RE.search(mjt.group(2))
                nm = _clean_ident(ma.group(1), kw) if ma else kw
                anchors.append((idx, "func", f"jsptag:{_clean_ident(kw)}_{nm}", s))
                continue
        if is_sface:
            msf = _SFACE_DIR_RE.search(s)
            if msf:
                tag = msf.group(1)
                ma = _TPL_ATTR_RE.search(msf.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else _clean_ident(tag)
                kind = "func" if tag.startswith("#") else "class"
                anchors.append((idx, kind, f"sface:{_clean_ident(tag)}_{nm}", s))
                continue
        mx = _XHTML_TAG_RE.search(s)
        if mx:
            tag = mx.group(1)
            attrs = mx.group(2)
            ma = _TPL_ATTR_RE.search(attrs)
            if tag == "t" and not ma:
                continue
            nm = _clean_ident(ma.group(1), tag) if ma else _clean_ident(tag)
            kind = "func" if tag in ("ui:define", "py:def", "py:match", "metal:define-macro", "script", "template") or (tag == "t" and ma) else "module"
            anchors.append((idx, kind, f"tpl:{_clean_ident(tag)}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "web_tpl_ext"), band)
