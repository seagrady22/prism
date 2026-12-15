"""Prism Tier-155 polyglot skeleton extractors (757-761):
- #757: ASP.NET Master / Inkscape INX / Inno ISL / OpenLaszlo & macOS JXA (.master/.jsf/.lzx/.inx/.isl/.isp/.osascript/.jxa/.osa)
- #758: W3C Semantic Web Explicit RDF/OWL Serializations (.ntriples/.nquads/.rdfxml/.turtle/.owl2/.pddl2)
- #759: gem5 ISA / AArch64 / MSP430 / Baksmali & SystemC HDL (.isa/.aarch64/.msp430/.baksmali/.systemc/.vla/.ger)
- #760: DTrace / eBPF Tracing, OpenSim TRC, VTK MultiBlock & LAPW DFT (.dtrace/.kprobe/.bpf/.trc/.vtm/.elk/.exciting/.wien2k/.vcell)
- #761: Parallax Spin / ITU-T GDMO / PostScript / MetaPost & Alt Langs (.spin/.gdmo/.postscript/.metapost/.reason/.fsharp/.hylang/.fortress/.halide/.taco)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_aspnet_master_inx_isl_jxa_skeleton",
    "extract_semweb_rdfxml_turtle_owl2_skeleton",
    "extract_gem5_isa_aarch64_baksmali_hdl_skeleton",
    "extract_dtrace_vtk_trc_lapw_sci_skeleton",
    "extract_spin_gdmo_postscript_alt_lang_skeleton",
]

TIER155_SUFFIXES = (
    ".master", ".jsf", ".lzx", ".inx", ".isl", ".isp", ".osascript", ".jxa", ".osa",
    ".ntriples", ".nquads", ".rdfxml", ".turtle", ".owl2", ".pddl2",
    ".isa", ".aarch64", ".msp430", ".baksmali", ".systemc", ".vla", ".ger",
    ".dtrace", ".kprobe", ".bpf", ".trc", ".vtm", ".elk", ".exciting", ".wien2k", ".vcell",
    ".spin", ".gdmo", ".postscript", ".metapost", ".reason", ".fsharp", ".hylang", ".fortress", ".halide", ".taco",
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
# #757: ASP.NET Master / Inkscape INX / Inno ISL / OpenLaszlo & macOS JXA
# ---------------------------------------------------------------------------
_ASP_DIR_RE = re.compile(r"<%@\s*(Master|Page|Control|Register|Import|Assembly)\b([^%]*)%>", re.I)
_XML_UI_TAG_RE = re.compile(
    r"<(asp:ContentPlaceHolder|asp:ScriptManager|asp:Panel|inkscape-extension|param|effect|script|command|canvas|class|method|handler|view|dataset|ui:composition|h:form|head|body|form|nav|header|footer|section)(?![A-Za-z0-9_:-])([^>]*)>",
    re.I,
)
_ATTR_ID_RE = re.compile(r"""\b(?:ID|id|name|Name|TagPrefix|Inherits)\s*=\s*["']([^"']+)["']""")
_ISL_SEC_RE = re.compile(r"^\[([^\]]+)\]")
_OSA_FN_RE = re.compile(r"^\s*(?:on|to|function|class|handler)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_aspnet_master_inx_isl_jxa_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".isl", ".isp")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s or s.startswith(";"):
                continue
            ms = _ISL_SEC_RE.match(s)
            if ms:
                anchors.append((idx, "module", f"inno:{_clean_ident(ms.group(1))}", s))
    elif low.endswith((".osascript", ".jxa", ".osa")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--") or s.startswith("//") or s.startswith("#"):
                continue
            mo = _OSA_FN_RE.match(line)
            if mo:
                anchors.append((idx, "func", f"osa:{_clean_ident(mo.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s or s.startswith("<!--"):
                continue
            md = _ASP_DIR_RE.search(s)
            if md:
                kw = md.group(1)
                ma = _ATTR_ID_RE.search(md.group(2))
                nm = _clean_ident(ma.group(1), kw) if ma else kw
                anchors.append((idx, "module", f"asp:{kw}_{nm}", s))
                continue
            mt = _XML_UI_TAG_RE.search(s)
            if mt:
                tag = mt.group(1)
                ma = _ATTR_ID_RE.search(mt.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "class" if tag.lower() in ("class", "inkscape-extension", "canvas") else ("func" if tag.lower() in ("method", "handler", "script", "command") else "const")
                anchors.append((idx, kind, f"ui:{_clean_ident(tag)}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "ui_cfg"), band)


# ---------------------------------------------------------------------------
# #758: W3C Semantic Web Explicit RDF/OWL Serializations (.ntriples/.nquads/.rdfxml/.turtle/.owl2/.pddl2)
# ---------------------------------------------------------------------------
_RDFXML_TAG_RE = re.compile(
    r"<(?:[A-Za-z0-9_]+:)?(RDF|Ontology|Class|ObjectProperty|DatatypeProperty|AnnotationProperty|NamedIndividual|Description|Restriction)(?![A-Za-z0-9_-])([^>]*)>"
)
_RDF_ID_RE = re.compile(r"""\b(?:rdf:about|rdf:ID|IRI|abbreviatedIRI|name)\s*=\s*["']([^"']+)["']""")
_TTL_SUBJ_RE = re.compile(r"^(@prefix|@base|PREFIX|BASE|<[^>]+>|[A-Za-z_][\w-]*:[A-Za-z0-9_.-]+)\b")
_PDDL_RE = re.compile(r"^\s*\(\s*(define|:types|:constants|:predicates|:functions|:action|:durative-action|:derived|:init|:goal)\b\s*([A-Za-z0-9_-]*)")


def extract_semweb_rdfxml_turtle_owl2_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".pddl2"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(";"):
                continue
            mp = _PDDL_RE.match(line)
            if mp:
                kw = mp.group(1).lstrip(":")
                nm = _clean_ident(mp.group(2), kw) if mp.group(2) else kw
                anchors.append((idx, "func", f"pddl:{kw}_{nm}", s))
    elif low.endswith((".rdfxml", ".owl2")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            mr = _RDFXML_TAG_RE.search(s)
            if mr:
                tag = mr.group(1)
                ma = _RDF_ID_RE.search(mr.group(2))
                nm = _clean_ident(ma.group(1).rsplit("/", 1)[-1].rsplit("#", 1)[-1], tag) if ma else tag
                anchors.append((idx, "class", f"owl:{tag}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            mt = _TTL_SUBJ_RE.match(line)
            if mt and len(anchors) < 200:
                tok = _clean_ident(mt.group(1).strip("<>@"), f"L{idx}")
                anchors.append((idx, "const", f"rdf:{tok}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "semweb_rdf"), band)


# ---------------------------------------------------------------------------
# #759: gem5 ISA / AArch64 / MSP430 / Baksmali & SystemC HDL (.isa/.aarch64/.msp430/.baksmali/.systemc/.vla/.ger)
# ---------------------------------------------------------------------------
_ISA_BLK_RE = re.compile(r"^\s*(def\s+(?:format|template|bitfield|operands|operand_types)|decode|namespace|output\s+\w+|let)\b\s*([A-Za-z0-9_.:]*)")
_ASM_LBL_RE = re.compile(r"^(?:\.(?:globl|global|section|func|type)\s+([A-Za-z_.$][\w.$]*)|([A-Za-z_.$][\w.$]*)\s*:)")
_SMALI_RE = re.compile(r"^\.(class|super|source|implements|field|method|annotation)\b\s*(.*)$")
_SC_MOD_RE = re.compile(r"^\s*(SC_MODULE|SC_CTOR|SC_METHOD|SC_THREAD|SC_CTHREAD|class|struct|module)\s*\(?\s*([A-Za-z_][A-Za-z0-9_]*)")


def extract_gem5_isa_aarch64_baksmali_hdl_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".isa"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("#"):
                continue
            mi = _ISA_BLK_RE.match(line)
            if mi:
                kw = re.sub(r"\s+", "_", mi.group(1))
                nm = _clean_ident(mi.group(2), kw) if mi.group(2) else kw
                anchors.append((idx, "func", f"isa:{kw}_{nm}", s))
    elif low.endswith(".baksmali"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            ms = _SMALI_RE.match(s)
            if ms:
                kw = ms.group(1)
                tok = ms.group(2).split()[-1] if ms.group(2).strip() else kw
                anchors.append((idx, "class" if kw == "class" else ("func" if kw == "method" else "const"), f"smali:{kw}_{_clean_ident(tok)}", s))
    elif low.endswith((".systemc", ".vla")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            mc = _SC_MOD_RE.match(line)
            if mc:
                anchors.append((idx, "class", f"hdl:{mc.group(1)}_{_clean_ident(mc.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith(";") or s.startswith("//") or s.startswith("#"):
                continue
            ma = _ASM_LBL_RE.match(line)
            if ma:
                lbl = _clean_ident(ma.group(1) or ma.group(2), f"L{idx}")
                anchors.append((idx, "func", f"asm:{lbl}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "isa_asm"), band)


# ---------------------------------------------------------------------------
# #760: DTrace / eBPF Tracing, OpenSim TRC, VTK MultiBlock & LAPW DFT
# ---------------------------------------------------------------------------
_DTRACE_PROBE_RE = re.compile(r"^([A-Za-z0-9_*?-]+(?::[A-Za-z0-9_*?-]*){1,3}|BEGIN|END|ERROR|tick-\d+\w+|profile-\d+\w+)\b")
_BPF_FN_RE = re.compile(r"^(?:SEC\(\"([^\"]+)\"\)|(?:static\s+)?(?:inline\s+)?(?:int|void|long|u\d+|__u\d+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\()")
_VTM_TAG_RE = re.compile(r"<(VTKFile|vtkMultiBlockDataSet|Block|DataSet|Piece|BioModel|Model|input|structure|groundstate|properties|species)(?![A-Za-z0-9_-])([^>]*)>")
_VTM_NAME_RE = re.compile(r"""\b(?:name|index|file|type|speciesfile)\s*=\s*["']([^"']+)["']""", re.I)
_ELK_BLK_RE = re.compile(r"^([a-z][a-z0-9_]{2,})\s*$")


def extract_dtrace_vtk_trc_lapw_sci_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".dtrace"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("/*") or s.startswith("*") or s.startswith("#"):
                continue
            md = _DTRACE_PROBE_RE.match(line)
            if md:
                anchors.append((idx, "func", f"dtrace:{_clean_ident(md.group(1))}", s))
    elif low.endswith((".kprobe", ".bpf")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            mb = _BPF_FN_RE.match(line)
            if mb:
                nm = _clean_ident(mb.group(1) or mb.group(2), f"L{idx}")
                anchors.append((idx, "func", f"bpf:{nm}", s))
    elif low.endswith((".vtm", ".vcell", ".exciting")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            mv = _VTM_TAG_RE.search(s)
            if mv:
                tag = mv.group(1)
                ma = _VTM_NAME_RE.search(mv.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                anchors.append((idx, "module" if tag in ("VTKFile", "input", "BioModel") else "const", f"sci:{tag}_{nm}", s))
    elif low.endswith(".trc"):
        for idx, line in enumerate(lines, 1):
            if idx <= 6 and line.strip():
                anchors.append((idx, "const", f"trc:hdr_L{idx}", line.strip()))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("!") or s.startswith("#"):
                continue
            me = _ELK_BLK_RE.match(line)
            if me:
                anchors.append((idx, "module", f"dft:{_clean_ident(me.group(1))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "trace_sci"), band)


# ---------------------------------------------------------------------------
# #761: Parallax Spin / ITU-T GDMO / PostScript / MetaPost & Alt Langs
# ---------------------------------------------------------------------------
_SPIN_SEC_RE = re.compile(r"^(CON|VAR|OBJ|PUB|PRI|DAT)\b\s*([A-Za-z0-9_]*)", re.I)
_GDMO_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)\s+(MANAGED\s+OBJECT\s+CLASS|PACKAGE|ATTRIBUTE|ACTION|NOTIFICATION|NAME\s+BINDING|BEHAVIOUR|PARAMETER)\b")
_PS_DEF_RE = re.compile(r"^/([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:\{|\[|<<)|^(%%(?:Page|BeginProlog|EndProlog|BeginSetup|EndSetup|Trailer)\b.*)")
_MP_DEF_RE = re.compile(r"^\s*(beginfig|vardef|primarydef|secondarydef|tertiarydef|def|input)\b\s*([A-Za-z0-9_().]*)")
_ALT_DECL_RE = re.compile(r"^\s*(module|type|let|and|open|def|defn|defclass|component|object|trait|fn|Func|Var)\s+([A-Za-z_][A-Za-z0-9_'-]*)")


def extract_spin_gdmo_postscript_alt_lang_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".spin"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("'") or s.startswith("{"):
                continue
            ms = _SPIN_SEC_RE.match(line)
            if ms:
                kw = ms.group(1).upper()
                nm = _clean_ident(ms.group(2), kw) if ms.group(2) else kw
                anchors.append((idx, "func" if kw in ("PUB", "PRI") else "module", f"spin:{kw}_{nm}", s))
    elif low.endswith(".gdmo"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            mg = _GDMO_RE.match(line)
            if mg:
                kw = re.sub(r"\s+", "_", mg.group(2).lower())
                anchors.append((idx, "class", f"gdmo:{kw}_{_clean_ident(mg.group(1))}", s))
    elif low.endswith(".postscript"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            mp = _PS_DEF_RE.match(line)
            if mp:
                nm = _clean_ident(mp.group(1) or mp.group(2), f"L{idx}")
                anchors.append((idx, "func" if mp.group(1) else "module", f"ps:{nm}", s))
    elif low.endswith(".metapost"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%"):
                continue
            mm = _MP_DEF_RE.match(line)
            if mm:
                anchors.append((idx, "func", f"mp:{mm.group(1)}_{_clean_ident(mm.group(2), mm.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith(";") or s.startswith("#"):
                continue
            ma = _ALT_DECL_RE.match(line)
            if ma:
                kw, nm = ma.group(1), _clean_ident(ma.group(2))
                anchors.append((idx, "class" if kw in ("module", "type", "defclass", "object", "trait") else "func", f"alt:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "alt_lang"), band)
