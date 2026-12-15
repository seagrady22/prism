"""Prism Tier-171 zero-dependency skeleton extractors (#837-#841 -> 841 Universal Languages, Prism v21.8):
1. Diagrams, Eclipse Papyrus UML/Notation & SBGN/Cytoscape CX (.dio/.notation/.uml2/.sbgn/.cx/.cx2/.vcg/.xgml/.xu/.emx/.epx, #837)
2. LaTeX Class/Font/KOMA Definitions, ConTeXt MkII & TikZ/Gnuplot (.clo/.fd/.lco/.mkii/.tkz/.gplt/.grace, #838)
3. Godot Dialogue Manager, Quest ASLX, Inform 6 & Asset Metadata (.dialogue/.aslx/.import/.rpym/.i6/.overrideController/.physicMaterial, #839)
4. DEC VAX/OpenVMS MACRO-32, BLISS, MMS/CLD & APL/J Lab Scripts (.mar/.m32/.bliss/.mms/.cld/.apls/.ijt, #840)
5. Server/Mail/Proxy VHost Configs & XRDML Crystallography (.vhost/.aliases/.firewalld/.envoy/.traefik/.qmail/.xrdml/.fcf, #841)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "DIAGRAM_PAPYRUS_SBGN_SUFFIXES",
    "TEX_CLO_FD_TIKZ_SUFFIXES",
    "GODOT_DIALOGUE_ASLX_SUFFIXES",
    "VAX_MACRO32_BLISS_APL_SUFFIXES",
    "VHOST_PROXY_XRDML_SUFFIXES",
    "extract_diagram_papyrus_sbgn_skeleton",
    "extract_tex_clo_fd_tikz_skeleton",
    "extract_godot_dialogue_aslx_skeleton",
    "extract_vax_macro32_bliss_apl_skeleton",
    "extract_vhost_proxy_xrdml_skeleton",
]

DIAGRAM_PAPYRUS_SBGN_SUFFIXES: frozenset[str] = frozenset({
    ".dio", ".notation", ".uml2", ".sbgn", ".cx", ".cx2",
    ".vcg", ".xgml", ".xu", ".emx", ".epx",
})

TEX_CLO_FD_TIKZ_SUFFIXES: frozenset[str] = frozenset({
    ".clo", ".fd", ".lco", ".mkii", ".tkz", ".gplt", ".grace",
})

GODOT_DIALOGUE_ASLX_SUFFIXES: frozenset[str] = frozenset({
    ".dialogue", ".aslx", ".import", ".rpym", ".i6",
    ".overrideController", ".physicMaterial",
})

VAX_MACRO32_BLISS_APL_SUFFIXES: frozenset[str] = frozenset({
    ".mar", ".m32", ".bliss", ".mms", ".cld", ".apls", ".ijt",
})

VHOST_PROXY_XRDML_SUFFIXES: frozenset[str] = frozenset({
    ".vhost", ".aliases", ".firewalld", ".envoy", ".traefik",
    ".qmail", ".xrdml", ".fcf",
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


# ----------------------------------------------------------------------------- #837 Diagrams, Papyrus, SBGN, CX, VCG
_DIAG_XML_RX = re.compile(
    r"^\s*<(?:[A-Za-z0-9_-]+:)?(diagram|mxGraphModel|Diagram|packagedElement|ownedAttribute|ownedOperation|map|glyph|arc|section)\b([^>]*)"
)
_XML_NAME_RX = re.compile(r'\b(?:name|id|class|xmi:id|title)\s*=\s*["\']([^"\']+)["\']')
_VCG_RX = re.compile(r"^\s*(graph|node|edge|classname|colorentry)\s*:\s*\{?")
_XU_RX = re.compile(r"^\s*(msc|hscale|width|arcgradient|wordwraparcs)\s*(?:=|\{)")
_CX_KEY_RX = re.compile(r'^\s*"([A-Za-z_][A-Za-z0-9_-]*)"\s*:\s*[\[\{]')


def extract_diagram_papyrus_sbgn_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Draw.io .dio, Papyrus .notation/.uml2, SBGN .sbgn, Cytoscape .cx/.cx2, VCG & Xu diagrams (#837)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dio"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        if ext in ("cx", "cx2"):
            mc = _CX_KEY_RX.match(raw)
            if mc:
                anchors.append((i, "section", f"aspect_{_slug(mc.group(1))}", s))
            continue
        if ext == "vcg":
            mv = _VCG_RX.match(raw)
            if mv:
                mt = re.search(r'title\s*:\s*"([^"]+)"', raw)
                nm = _slug(mt.group(1)) if mt else f"{mv.group(1)}_{i + 1}"
                anchors.append((i, "class" if mv.group(1) == "graph" else "block", f"{mv.group(1)}_{nm}", s))
            continue
        if ext == "xu":
            mxu = _XU_RX.match(raw)
            if mxu:
                anchors.append((i, "section", f"xu_{mxu.group(1)}", s))
            elif "=>" in s or "->" in s or "alt" in s.split()[:1]:
                anchors.append((i, "block", f"msg_{i + 1}", s))
            continue
        mx = _DIAG_XML_RX.match(raw)
        if mx:
            tag = mx.group(1)
            mn = _XML_NAME_RX.search(mx.group(2))
            nm = f"{tag}_{_slug(mn.group(1))}" if mn else f"{tag}_{i + 1}"
            kind = "class" if tag in ("diagram", "Diagram", "packagedElement", "map") else "block"
            anchors.append((i, kind, nm, s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #838 LaTeX .clo/.fd/.lco/.mkii/.tkz & Gnuplot
_TEX_DEF_RX = re.compile(
    r"^\s*\\(ProvidesFile|ProvidesClass|DeclareOption|DeclareFontFamily|DeclareFontShape|DeclareRobustCommand|"
    r"newcommand|renewcommand|providecommand|def|edef|gdef|xdef|setkomavar|LoadLetterOption|"
    r"starttext|startcomponent|startenvironment|definestyle|definetyping|usetikzlibrary|tikzset|begin)\b\s*(?:\[[^\]]*\])?\s*\{?([^}\s\[]*)"
)
_GPLT_RX = re.compile(r"^\s*(set|plot|splot|fit|f\([^)]*\)\s*=|[A-Za-z_][A-Za-z0-9_]*\s*\([^)]*\)\s*=|do\s+for)\b")
_GRACE_RX = re.compile(r"^@(with\s+g\d+|target\s+\S+|version|page\s+size|title|s\d+\s+type)")


def extract_tex_clo_fd_tikz_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """LaTeX .clo/.fd/.lco, ConTeXt .mkii, TikZ .tkz, Gnuplot .gplt & Grace .grace (#838)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "clo"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("%") or s.startswith("#"):
            continue
        if ext == "gplt":
            mg = _GPLT_RX.match(raw)
            if mg:
                anchors.append((i, "func" if "=" in mg.group(1) else "section", f"gplt_{_slug(mg.group(1))}_{i + 1}", s))
            continue
        if ext == "grace":
            mgr = _GRACE_RX.match(raw)
            if mgr:
                anchors.append((i, "section", f"grace_{_slug(mgr.group(1))}", s))
            continue
        mt = _TEX_DEF_RX.match(raw)
        if mt:
            cmd = mt.group(1)
            arg = _slug(mt.group(2).lstrip("\\") or cmd)
            kind = "func" if cmd in ("newcommand", "renewcommand", "providecommand", "def", "edef", "gdef", "xdef", "DeclareRobustCommand") else "section"
            anchors.append((i, kind, f"{cmd}_{arg}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #839 Godot Dialogue, Quest ASLX, Inform 6, .import
_DLG_TITLE_RX = re.compile(r"^~\s*([A-Za-z0-9_.-]+)")
_INI_SEC_RX = re.compile(r"^\[([^\]]+)\]")
_ASLX_RX = re.compile(r"^\s*<(asl|object|verb|command|function|type|turnscript|timer|template)\b([^>]*)")
_I6_RX = re.compile(r"^\s*(?:(\[)\s*([A-Za-z_][A-Za-z0-9_]*)|(Object|Class|Constant|Global|Array|Verb|Extend|Include)\s+([A-Za-z0-9_\"']+))")
_RPYM_RX = re.compile(r"^\s*(label|screen|transform|define|default|init\s+python|python)\b\s*([A-Za-z0-9_.]*)")
_UNITY_DOC_RX = re.compile(r"^---\s+!u!\d+\s+&(\d+)")


def extract_godot_dialogue_aslx_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Godot Dialogue Manager .dialogue, .import, Quest .aslx, Inform 6 .i6, Ren'Py .rpym & Unity assets (#839)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "dialogue"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        if ext == "dialogue":
            md = _DLG_TITLE_RX.match(s)
            if md:
                anchors.append((i, "section", f"node_{_slug(md.group(1))}", s))
            elif s.startswith("import "):
                anchors.append((i, "imports", f"import_{_slug(s[7:])}", s))
            continue
        if ext == "import":
            mi = _INI_SEC_RX.match(s)
            if mi:
                anchors.append((i, "section", f"sec_{_slug(mi.group(1))}", s))
            continue
        if ext == "aslx":
            ma = _ASLX_RX.match(raw)
            if ma:
                tag = ma.group(1)
                mn = _XML_NAME_RX.search(ma.group(2))
                nm = f"{tag}_{_slug(mn.group(1))}" if mn else f"{tag}_{i + 1}"
                kind = "func" if tag in ("function", "verb", "command") else "class"
                anchors.append((i, kind, nm, s))
            continue
        if ext == "i6":
            m6 = _I6_RX.match(raw)
            if m6:
                if m6.group(1):
                    anchors.append((i, "func", f"fn_{_slug(m6.group(2))}", s))
                else:
                    kw = m6.group(3)
                    nm = _slug(m6.group(4).strip('"'))
                    kind = "imports" if kw == "Include" else "class" if kw in ("Object", "Class") else "const"
                    anchors.append((i, kind, f"{kw.lower()}_{nm}", s))
            continue
        if ext == "rpym":
            mr = _RPYM_RX.match(raw)
            if mr:
                kw = mr.group(1).replace(" ", "_")
                nm = _slug(mr.group(2) or kw)
                anchors.append((i, "func" if kw in ("label", "screen", "transform") else "block", f"{kw}_{nm}", s))
            continue
        # Unity YAML assets (.overrideController/.physicMaterial)
        mu = _UNITY_DOC_RX.match(s)
        if mu:
            anchors.append((i, "class", f"obj_{mu.group(1)}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #840 VAX MACRO-32, BLISS, MMS/CLD, APL/J
_MAR_RX = re.compile(r"^\s*(?:\.(TITLE|IDENT|PSECT|ENTRY|MACRO|SUBTITLE|PAGE)\s+([A-Za-z0-9_$.]+)|([A-Za-z_][A-Za-z0-9_$.]*):{1,2})", re.I)
_BLISS_RX = re.compile(r"^\s*(?:GLOBAL\s+|FORWARD\s+)?(MODULE|ROUTINE|STRUCTURE|MACRO|LITERAL|OWN|EXTERNAL)\s+([A-Za-z_][A-Za-z0-9_$]*)", re.I)
_MMS_TGT_RX = re.compile(r"^([A-Za-z0-9_$.()/-]+)\s*:\s*")
_CLD_RX = re.compile(r"^\s*(DEFINE\s+(?:VERB|TYPE|SYNTAX)|MODULE|IMAGE|QUALIFIER|PARAMETER)\s+([A-Za-z_][A-Za-z0-9_$]*)", re.I)
_APL_RX = re.compile(r"^\s*(?::(Namespace|Class|Section|Interface)\s+([A-Za-z_][A-Za-z0-9_]*)|∇\s*([^\n]+))")
_IJT_RX = re.compile(r"^(LABTITLE|LABAUTHOR|LABSECTION|──)\s*[:=]?\s*(.*)")


def extract_vax_macro32_bliss_apl_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """DEC VAX/OpenVMS MACRO-32 (.mar/.m32), BLISS (.bliss), MMS/CLD & APL/J Lab scripts (#840)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "mar"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith(";") or s.startswith("!"):
            continue
        if ext in ("mar", "m32"):
            mm = _MAR_RX.match(raw)
            if mm:
                if mm.group(1):
                    d = mm.group(1).lower()
                    anchors.append((i, "func" if d in ("entry", "macro") else "section", f"{d}_{_slug(mm.group(2))}", s))
                elif mm.group(3):
                    anchors.append((i, "func", f"lbl_{_slug(mm.group(3))}", s))
            continue
        if ext == "bliss":
            mb = _BLISS_RX.match(raw)
            if mb:
                kw = mb.group(1).lower()
                kind = "class" if kw in ("module", "structure") else "func" if kw in ("routine", "macro") else "const"
                anchors.append((i, kind, f"{kw}_{_slug(mb.group(2))}", s))
            continue
        if ext == "mms":
            mt = _MMS_TGT_RX.match(raw)
            if mt and not raw.startswith((" ", "\t")):
                anchors.append((i, "func", f"target_{_slug(mt.group(1))}", s))
            continue
        if ext == "cld":
            mc = _CLD_RX.match(raw)
            if mc:
                kw = _slug(mc.group(1).lower())
                anchors.append((i, "section", f"{kw}_{_slug(mc.group(2))}", s))
            continue
        if ext == "apls":
            ma = _APL_RX.match(raw)
            if ma:
                if ma.group(1):
                    anchors.append((i, "class", f"{ma.group(1).lower()}_{_slug(ma.group(2))}", s))
                else:
                    anchors.append((i, "func", f"dfn_{_slug(ma.group(3))}", s))
            continue
        if ext == "ijt":
            mj = _IJT_RX.match(s)
            if mj:
                anchors.append((i, "section", f"lab_{_slug(mj.group(2) or mj.group(1))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)


# ----------------------------------------------------------------------------- #841 VHost, Proxy, Firewall, Mail & XRDML
_VHOST_RX = re.compile(r"^\s*(?:<(VirtualHost|Directory|Location|Files|IfModule|Proxy)\b([^>]*)|server\s*\{|upstream\s+([A-Za-z0-9_.-]+)|location\s+([^\s{]+))", re.I)
_TOP_YAML_RX = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_.-]*)\s*:\s*(.*)")
_TOML_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_XRDML_RX = re.compile(r"^\s*<(xrdMeasurements|sample|xrdMeasurement|usedWavelength|incidentBeamPath|diffractedBeamPath|scan|dataPoints)\b([^>]*)")
_FCF_LOOP_RX = re.compile(r"^(data_\S+|loop_|_[a-zA-Z0-9_.-]+)")


def extract_vhost_proxy_xrdml_skeleton(
    source: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    """Apache/Nginx .vhost, Envoy/Traefik/Firewalld/Mail configs & XRDML/FCF crystallography (#841)."""
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "vhost"
    anchors: list[tuple[int, str, str, str]] = []
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if ext == "vhost":
            mv = _VHOST_RX.match(raw)
            if mv:
                if mv.group(1):
                    arg = _slug(mv.group(2).rstrip(">") or mv.group(1))
                    anchors.append((i, "section", f"{mv.group(1).lower()}_{arg}", s))
                elif mv.group(3):
                    anchors.append((i, "section", f"upstream_{_slug(mv.group(3))}", s))
                elif mv.group(4):
                    anchors.append((i, "section", f"loc_{_slug(mv.group(4))}", s))
                else:
                    anchors.append((i, "section", f"server_{i + 1}", s))
            continue
        if ext == "xrdml":
            mx = _XRDML_RX.match(raw)
            if mx:
                tag = mx.group(1)
                mn = _XML_NAME_RX.search(mx.group(2))
                nm = f"{tag}_{_slug(mn.group(1))}" if mn else f"{tag}_{i + 1}"
                anchors.append((i, "section", nm, s))
            continue
        if ext == "fcf":
            mf = _FCF_LOOP_RX.match(s)
            if mf and (s.startswith("data_") or s == "loop_"):
                anchors.append((i, "section", f"fcf_{_slug(mf.group(1))}_{i + 1}", s))
            continue
        if ext == "aliases":
            if ":" in s:
                lhs = _slug(s.split(":", 1)[0])
                anchors.append((i, "const", f"alias_{lhs}", s))
            continue
        mt = _TOML_SEC_RX.match(raw)
        if mt:
            anchors.append((i, "section", f"sec_{_slug(mt.group(1))}", s))
            continue
        my = _TOP_YAML_RX.match(raw)
        if my and not raw.startswith((" ", "\t")):
            anchors.append((i, "section", f"key_{_slug(my.group(1))}", s))
    return _partition_by_anchors(lines, path, ext, anchors, band, max_span=120)
