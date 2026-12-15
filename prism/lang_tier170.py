"""Prism Tier-170 zero-dependency skeleton extractors (#832-#836 -> 836 Universal Languages, Prism v21.7):
1. ColdFusion / CFML Components & Scripts (.cfm/.cfc/.cfml/.cfs/.lucee/.cfscript/.cfconfig, #832)
2. Maya Embedded Language (MEL) & 3ds Max MacroScript (.mel/.mcr/.msx/.maxscript/.shelves, #833)
3. Gemini Protocol Gemtext, Texinfo Includes & TiddlyWiki (.gmi/.gemtext/.txi/.tiddlywiki/.twee3/.owlx, #834)
4. Go HTML/Text Templates, SSI/Blazor & Package Install Hooks (.gohtml/.gotext/.blazor/.shtml/.dhtml/.jhtml/.thtml/.vsl/.ftl2/.fsscript/.install/.hpack, #835)
5. Formal Model-Checking (mCRL2/PRISM/Rodin), GXL/Ipe XML & CAN/GIS Text (.mcf/.pctl/.rodin/.bpo/.bpr/.gxl/.eqntott/.ipe/.asyncapi/.candump/.ers/.e00/.bna, #836)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "CFML_COMPONENT_SUFFIXES",
    "MEL_MACRO_SUFFIXES",
    "GEMTEXT_TEXINFO_SUFFIXES",
    "GOHTML_INSTALL_SUFFIXES",
    "FORMAL_GXL_IPE_SUFFIXES",
    "extract_cfml_component_skeleton",
    "extract_mel_macro_skeleton",
    "extract_gemtext_texinfo_skeleton",
    "extract_gohtml_install_skeleton",
    "extract_formal_gxl_ipe_skeleton",
]

CFML_COMPONENT_SUFFIXES: frozenset[str] = frozenset({
    ".cfm", ".cfc", ".cfml", ".cfs", ".lucee", ".cfscript", ".cfconfig",
})

MEL_MACRO_SUFFIXES: frozenset[str] = frozenset({
    ".mel", ".mcr", ".msx", ".maxscript", ".shelves",
})

GEMTEXT_TEXINFO_SUFFIXES: frozenset[str] = frozenset({
    ".gmi", ".gemtext", ".txi", ".tiddlywiki", ".twee3", ".owlx",
})

GOHTML_INSTALL_SUFFIXES: frozenset[str] = frozenset({
    ".gohtml", ".gotext", ".blazor", ".shtml", ".dhtml", ".jhtml",
    ".thtml", ".vsl", ".ftl2", ".fsscript", ".install", ".hpack",
})

FORMAL_GXL_IPE_SUFFIXES: frozenset[str] = frozenset({
    ".mcf", ".pctl", ".rodin", ".bpo", ".bpr", ".gxl", ".eqntott",
    ".ipe", ".asyncapi", ".candump", ".ers", ".e00", ".bna",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return (s[:64] or default)


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _emit_chunks(
    lines: list[str],
    path: str,
    prefix: str,
    band: str | None,
    *,
    chunk_size: int = 80,
) -> tuple[SkeletonEvent, ...]:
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
    """Partition 0-based lines cleanly across sorted anchors (line_idx, kind, name, sig) with disjoint spans."""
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


# ----------------------------------------------------------------------------- #832 ColdFusion / CFML
_CFML_TAG_RX = re.compile(
    r"^\s*<(cfcomponent|cfinterface|cffunction|cfproperty|cfscript|cfquery|cfmodule|cfinclude|cfimport|cfparam)\b([^>]*)",
    re.I,
)
_CFML_NAME_ATTR = re.compile(r'\b(?:name|displayname|template|prefix)\s*=\s*["\']([^"\']+)["\']', re.I)
_CFML_SCRIPT_RX = re.compile(
    r"^\s*(?:(?:public|private|package|remote|static|final|abstract)\s+)*"
    r"(?:(component|interface)\b\s*([A-Za-z0-9_.$]*)"
    r"|(?:[A-Za-z0-9_.$]+\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("
    r"|property\s+(?:[A-Za-z0-9_.$]+\s+)?([A-Za-z_][A-Za-z0-9_]*)"
    r"|import\s+([A-Za-z0-9_.*]+))",
    re.I,
)


def extract_cfml_component_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """ColdFusion/CFML tag & CFScript components, interfaces, functions, properties and queries (#832)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "cfml"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("<!---"):
            continue
        mt = _CFML_TAG_RX.match(raw)
        if mt:
            tag = mt.group(1).lower()
            attrs = mt.group(2)
            na = _CFML_NAME_ATTR.search(attrs)
            nm = _slug(na.group(1) if na else tag)
            kind = (
                "class" if tag in ("cfcomponent", "cfinterface")
                else "func" if tag == "cffunction"
                else "imports" if tag in ("cfinclude", "cfimport")
                else "const" if tag in ("cfproperty", "cfparam")
                else "block"
            )
            anchors.append((i, kind, f"{tag}_{nm}", s))
            continue
        ms = _CFML_SCRIPT_RX.match(raw)
        if ms:
            if ms.group(1):
                kw = ms.group(1).lower()
                nm = _slug(ms.group(2) or kw)
                anchors.append((i, "class", f"{kw}_{nm}", s))
            elif ms.group(3):
                anchors.append((i, "func", _slug(ms.group(3)), s))
            elif ms.group(4):
                anchors.append((i, "const", f"prop_{_slug(ms.group(4))}", s))
            elif ms.group(5):
                anchors.append((i, "imports", f"import_{_slug(ms.group(5))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #833 Maya MEL & MaxScript
_MEL_PROC_RX = re.compile(
    r"^\s*(?:global\s+)?proc\s+(?:[A-Za-z_][A-Za-z0-9_]*\s*(?:\[\s*\]\s*)?)?([A-Za-z_][A-Za-z0-9_]*)\s*\("
)
_MEL_SRC_RX = re.compile(r'^\s*source\s+["\']?([^;"\'\s]+)')
_MXS_DECL_RX = re.compile(
    r"^\s*(macroScript|struct|rollout|utility|plugin|tool|rcmenu|fn|function|mapped\s+fn|on)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)


def extract_mel_macro_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Autodesk Maya Embedded Language (MEL) procs/shelves & 3ds Max MacroScript blocks (#833)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mel"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("--"):
            continue
        mp = _MEL_PROC_RX.match(raw)
        if mp:
            anchors.append((i, "func", f"proc_{_slug(mp.group(1))}", s))
            continue
        ms = _MEL_SRC_RX.match(raw)
        if ms:
            anchors.append((i, "imports", f"source_{_slug(ms.group(1))}", s))
            continue
        mx = _MXS_DECL_RX.match(raw)
        if mx:
            kw = mx.group(1).lower().replace(" ", "_")
            nm = _slug(mx.group(2))
            kind = "class" if kw in ("struct", "rollout", "utility", "plugin", "macroscript") else "func"
            anchors.append((i, kind, f"{kw}_{nm}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #834 Gemtext, Texinfo .txi, TiddlyWiki
_GMI_HEAD_RX = re.compile(r"^(#{1,3})\s+(.+)")
_TXI_CMD_RX = re.compile(
    r"^@(node|chapter|section|subsection|subsubsection|unnumbered|appendix|macro|defun|deffn|defvr|deftp|include|settitle)\b\s*(.*)"
)
_TW_HEADER_RX = re.compile(r"^(title|tags|type|created|modified):\s*(.+)")
_TWEE3_PASSAGE_RX = re.compile(r"^::\s*([^\[\{]+)")
_OWLX_TAG_RX = re.compile(
    r"^\s*<(Ontology|Declaration|SubClassOf|EquivalentClasses|ObjectPropertyDomain|DataPropertyDomain|Class|NamedIndividual)\b([^>]*)"
)


def extract_gemtext_texinfo_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Gemini Gemtext headings/links, Texinfo includes, TiddlyWiki/Twee3 passages & OWL/XML (#834)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gmi"
    anchors: list[tuple[int, str, str, str]] = []
    in_pre = False
    for i, raw in enumerate(lines):
        s = raw.strip()
        if ext in ("gmi", "gemtext"):
            if s.startswith("```"):
                in_pre = not in_pre
                if in_pre:
                    alt = _slug(s[3:].strip() or f"pre_{i + 1}")
                    anchors.append((i, "block", f"pre_{alt}", s))
                continue
            if in_pre:
                continue
            mh = _GMI_HEAD_RX.match(raw)
            if mh:
                lvl = len(mh.group(1))
                anchors.append((i, "section", f"h{lvl}_{_slug(mh.group(2))}", s))
            continue
        if ext == "txi":
            mt = _TXI_CMD_RX.match(s)
            if mt:
                cmd = mt.group(1)
                arg = _slug(mt.group(2).split(",")[0] if mt.group(2) else cmd)
                kind = "func" if cmd in ("macro", "defun", "deffn") else "imports" if cmd == "include" else "section"
                anchors.append((i, kind, f"{cmd}_{arg}", s))
            continue
        if ext == "twee3":
            mp = _TWEE3_PASSAGE_RX.match(raw)
            if mp:
                anchors.append((i, "section", f"passage_{_slug(mp.group(1))}", s))
            continue
        if ext == "owlx":
            mo = _OWLX_TAG_RX.match(raw)
            if mo:
                tag = mo.group(1)
                mi = re.search(r'(?:IRI|abbreviatedIRI)\s*=\s*"([^"]+)"', mo.group(2))
                nm = _slug(mi.group(1).split("#")[-1].split("/")[-1] if mi else tag)
                anchors.append((i, "class" if tag in ("Ontology", "Class") else "block", f"{tag}_{nm}", s))
            continue
        # .tiddlywiki metadata/headings
        mtw = _TW_HEADER_RX.match(raw)
        if mtw and mtw.group(1) == "title":
            anchors.append((i, "section", f"tiddler_{_slug(mtw.group(2))}", s))
        elif raw.startswith("!"):
            anchors.append((i, "section", f"head_{_slug(raw.lstrip('! '))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #835 GoHTML, SSI/Blazor, F# Script, .install
_GOHTML_RX = re.compile(r"\{\{-?\s*(define|block|template)\s+\"([^\"]+)\"")
_BLAZOR_RX = re.compile(r"^\s*@(page|code|functions|inject|inherits|layout|using|implements|typeparam)\b\s*(.*)")
_SSI_RX = re.compile(r"<!--#(include|exec|set|if|config|echo)\b([^>]*?)-->", re.I)
_HTML_SEC_RX = re.compile(r"^\s*<(section|article|main|header|footer|nav|form|script|style|template)\b([^>]*)", re.I)
_ID_ATTR_RX = re.compile(r'\b(?:id|name)\s*=\s*["\']([^"\']+)["\']', re.I)
_INSTALL_FN_RX = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*\{?")
_OPAM_INSTALL_SEC_RX = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_-]*)\s*:\s*\[")
_FSSCRIPT_RX = re.compile(r"^\s*(?:(module|namespace|type|open)\s+([A-Za-z_][A-Za-z0-9_.]*)|let\s+(?:rec\s+|inline\s+)?([A-Za-z_][A-Za-z0-9_]*))")
_HPACK_KEY_RX = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_-]*):\s*(.*)")


def extract_gohtml_install_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Go HTML/text templates, Blazor/SSI templates, F# scripts, Arch/OPAM .install & Hpack (#835)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "gohtml"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        if ext in ("gohtml", "gotext"):
            mg = _GOHTML_RX.search(raw)
            if mg:
                anchors.append((i, "func" if mg.group(1) in ("define", "block") else "block", f"{mg.group(1)}_{_slug(mg.group(2))}", s))
                continue
        if ext == "blazor":
            mb = _BLAZOR_RX.match(raw)
            if mb:
                dir_kw = mb.group(1)
                arg = _slug(mb.group(2) or dir_kw)
                kind = "imports" if dir_kw in ("using", "inject") else "class" if dir_kw in ("code", "functions") else "section"
                anchors.append((i, kind, f"{dir_kw}_{arg}", s))
                continue
        if ext == "fsscript":
            mf = _FSSCRIPT_RX.match(raw)
            if mf:
                if mf.group(1):
                    kw = mf.group(1)
                    kind = "imports" if kw == "open" else "class"
                    anchors.append((i, kind, f"{kw}_{_slug(mf.group(2))}", s))
                elif mf.group(3):
                    anchors.append((i, "func", f"let_{_slug(mf.group(3))}", s))
                continue
        if ext == "install":
            mi = _INSTALL_FN_RX.match(raw)
            if mi:
                anchors.append((i, "func", _slug(mi.group(1)), s))
                continue
            mo = _OPAM_INSTALL_SEC_RX.match(raw)
            if mo:
                anchors.append((i, "section", f"opam_{_slug(mo.group(1))}", s))
                continue
        if ext == "hpack":
            mk = _HPACK_KEY_RX.match(raw)
            if mk and not raw.startswith(" "):
                anchors.append((i, "section", f"hpack_{_slug(mk.group(1))}", s))
                continue
        # SSI / Velocity / FreeMarker / HTML section anchors
        mssi = _SSI_RX.search(raw)
        if mssi:
            anchors.append((i, "block", f"ssi_{mssi.group(1).lower()}_{i + 1}", s))
            continue
        if raw.lstrip().startswith(("#macro", "#parse", "#include", "<#macro", "<#function")):
            toks = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", s)
            nm = "_".join(toks[:2]) if len(toks) >= 2 else (toks[0] if toks else "macro")
            anchors.append((i, "func", _slug(nm), s))
            continue
        mh = _HTML_SEC_RX.match(raw)
        if mh:
            tag = mh.group(1).lower()
            aid = _ID_ATTR_RX.search(mh.group(2))
            nm = f"{tag}_{_slug(aid.group(1))}" if aid else f"{tag}_{i + 1}"
            anchors.append((i, "section", nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #836 Formal (mCRL2/PRISM/Rodin), GXL/Ipe XML, CAN/GIS Text
_FORMAL_DECL_RX = re.compile(
    r"^\s*(?:(const|formula|label|filter|P|R|S|module|rewards|global|init)\b\s*([A-Za-z_][A-Za-z0-9_]*)|"
    r"(nu|mu|forall|exists|act|proc|sort|map|eqn)\s+([A-Za-z_][A-Za-z0-9_]*))",
)
_XML_NODE_RX = re.compile(
    r"^\s*<(gxl|graph|node|edge|ipe|ipestyle|page|layer|symbol|bitmap|poRoot|poSequent|prRoot|prProof|rodin)\b([^>]*)"
)
_XML_ID_RX = re.compile(r'\b(?:id|name|title|type)\s*=\s*["\']([^"\']+)["\']')
_EQNTOTT_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*")
_ASYNCAPI_KEY_RX = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_.-]*):\s*(.*)")
_ERS_BLK_RX = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+(?:Begin|End)\b")
_E00_SEC_RX = re.compile(r"^(EXP|ARC|CNT|LAB|PAL|SIN|TOL|TXT|TX6|TX7|PRJ|IFO|LOG|EOS|EOI)\b")


def extract_formal_gxl_ipe_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """mCRL2 .mcf, PRISM .pctl, Rodin .rodin/.bpo/.bpr, GXL/Ipe XML, EQNTOTT, AsyncAPI & CAN/GIS text (#836)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mcf"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("%") or s.startswith("//"):
            continue
        if ext in ("gxl", "ipe", "rodin", "bpo", "bpr"):
            mx = _XML_NODE_RX.match(raw)
            if mx:
                tag = mx.group(1)
                mid = _XML_ID_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(mid.group(1))}" if mid else f"{tag}_{i + 1}"
                kind = "class" if tag in ("gxl", "graph", "ipe", "page", "poRoot", "prRoot") else "block"
                anchors.append((i, kind, nm, s))
            continue
        if ext in ("mcf", "pctl"):
            mf = _FORMAL_DECL_RX.match(raw)
            if mf:
                kw = mf.group(1) or mf.group(3)
                nm = _slug(mf.group(2) or mf.group(4) or kw)
                kind = "const" if kw in ("const", "label") else "func" if kw in ("formula", "proc", "map", "eqn") else "section"
                anchors.append((i, kind, f"{kw}_{nm}", s))
            elif s.startswith(("[", "<", "P=", "P>=", "P<=", "R{", "A[", "E[")):
                anchors.append((i, "func", f"prop_{i + 1}", s))
            continue
        if ext == "eqntott":
            me = _EQNTOTT_RX.match(raw)
            if me:
                anchors.append((i, "const", f"eq_{_slug(me.group(1))}", s))
            continue
        if ext == "asyncapi":
            ma = _ASYNCAPI_KEY_RX.match(raw)
            if ma and not raw.startswith(" "):
                anchors.append((i, "section", f"asyncapi_{_slug(ma.group(1))}", s))
            continue
        if ext == "ers":
            mr = _ERS_BLK_RX.match(raw)
            if mr and "Begin" in raw:
                anchors.append((i, "section", f"ers_{_slug(mr.group(1))}", s))
            continue
        if ext == "e00":
            me0 = _E00_SEC_RX.match(s)
            if me0:
                anchors.append((i, "section", f"e00_{me0.group(1)}_{i + 1}", s))
            continue
        if ext == "bna":
            if s.startswith('"') and "," in s:
                lbl = _slug(s.split(",")[0].strip('"'))
                anchors.append((i, "section", f"bna_{lbl}", s))
            continue
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)
