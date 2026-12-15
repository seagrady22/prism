"""Prism Tier-152 polyglot skeleton extractors (742-746):
- #742: IBM NetRexx / ooRexx / Informix 4GL & Mainframe JCL/Proc (.nrx/.netrexx/.oorexx/.fgl/.per/.proc/.cntl/.alc)
- #743: Standard ML CM / CakeML / MLton / VHDL Gate-Sim (.cm/.fun/.cakeml/.mlton/.polyml/.nir/.vho/.vht)
- #744: Formal Timed Automata & Quantum-Chem/Bio Specs (.nuxmv/.fstar/.idris/.dtmc/.ctmc/.pta/.ta/.castep/.cell/.vcml)
- #745: VFX Editorial / FIX SBE / Shogi & Graph Schemas (.otio/.ale/.ccc/.sbe/.csa/.usi/.jgf/.gedcom/.gramps)
- #746: KiCad Lib-Tables / Podman Quadlets / Metalink & RC Specs (.fp-lib-table/.sym-lib-table/.quadlet/.volume/.procmailrc/.psqlrc/.curlrc/.wgetrc/.gemrc/.pypirc/.meta4/.metalink)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_rexx_fgl_jcl_proc_mainframe_skeleton",
    "extract_sml_cm_cakeml_vhdl_sim_skeleton",
    "extract_nuxmv_ta_castep_vcml_formal_sci_skeleton",
    "extract_otio_ale_sbe_jgf_vfx_schema_skeleton",
    "extract_kicad_table_quadlet_metalink_rc_skeleton",
]

TIER152_SUFFIXES = (
    ".nrx", ".netrexx", ".oorexx", ".fgl", ".per", ".proc", ".cntl", ".alc",
    ".cm", ".fun", ".cakeml", ".mlton", ".polyml", ".nir", ".vho", ".vht",
    ".nuxmv", ".fstar", ".idris", ".dtmc", ".ctmc", ".pta", ".ta", ".castep", ".cell", ".vcml",
    ".otio", ".ale", ".ccc", ".sbe", ".csa", ".usi", ".jgf", ".gedcom", ".gramps",
    ".fp-lib-table", ".sym-lib-table", ".quadlet", ".volume", ".procmailrc", ".psqlrc", ".curlrc", ".wgetrc", ".gemrc", ".pypirc", ".meta4", ".metalink",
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
# #742: IBM NetRexx / ooRexx / Informix 4GL & Mainframe JCL/Proc (.nrx/.netrexx/.oorexx/.fgl/.per/.proc/.cntl/.alc)
# ---------------------------------------------------------------------------
_REXX_DECL_RE = re.compile(
    r"^\s*(?:::)?(package|class|method|routine|attribute|constant|requires|options|properties)\s+([A-Za-z_][A-Za-z0-9_.$]*)",
    re.I,
)
_FGL_DECL_RE = re.compile(
    r"^\s*(DATABASE|SCHEMA|GLOBALS|MAIN|FUNCTION|REPORT|FORM|SCREEN|TABLES|ATTRIBUTES|INSTRUCTIONS)\b\s*([A-Za-z0-9_.]*)",
    re.I,
)
_JCL_STEP_RE = re.compile(r"^//([A-Z0-9@#$]+)\s+(JOB|PROC|EXEC|DD|SET|INCLUDE|PEND)\b", re.I)
_ALC_SEC_RE = re.compile(r"^([A-Z0-9@#$]+)\s+(CSECT|DSECT|MACRO|ENTRY|START|RSECT)\b", re.I)


def extract_rexx_fgl_jcl_proc_mainframe_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".proc", ".cntl")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//*"):
                continue
            mj = _JCL_STEP_RE.match(line)
            if mj:
                nm, op = _clean_ident(mj.group(1)), mj.group(2).upper()
                kind = "module" if op in ("JOB", "PROC") else ("func" if op == "EXEC" else "const")
                anchors.append((idx, kind, f"jcl:{op}_{nm}", s))
    elif low.endswith(".alc"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("*"):
                continue
            ma = _ALC_SEC_RE.match(line)
            if ma:
                anchors.append((idx, "func", f"hlasm:{ma.group(2).upper()}_{_clean_ident(ma.group(1))}", s))
    elif low.endswith((".fgl", ".per")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("--"):
                continue
            mf = _FGL_DECL_RE.match(line)
            if mf:
                kw = mf.group(1).lower()
                nm = _clean_ident(mf.group(2), kw) if mf.group(2) else kw
                kind = "func" if kw in ("main", "function", "report") else "module"
                anchors.append((idx, kind, f"fgl:{kw}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--") or s.startswith("/*") or s.startswith("*"):
                continue
            mr = _REXX_DECL_RE.match(line)
            if mr:
                kw, nm = mr.group(1).lower(), _clean_ident(mr.group(2))
                kind = "class" if kw == "class" else ("module" if kw == "package" else "func")
                anchors.append((idx, kind, f"rexx:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "mainframe_rexx"), band)


# ---------------------------------------------------------------------------
# #743: Standard ML CM / CakeML / MLton / VHDL Gate-Sim (.cm/.fun/.cakeml/.mlton/.polyml/.nir/.vho/.vht)
# ---------------------------------------------------------------------------
_SML_CM_RE = re.compile(r"^\s*(Group|Library|is|structure|signature|functor|funsig|source)\b\s*([A-Za-z0-9_.'/-]*)", re.I)
_SML_DECL_RE = re.compile(
    r"^\s*(structure|signature|functor|datatype|type|eqtype|exception|fun|val|local|open)\s+([A-Za-z_][A-Za-z0-9_']*)"
)
_VHO_DECL_RE = re.compile(
    r"^\s*(LIBRARY|ENTITY|ARCHITECTURE|PACKAGE|COMPONENT|PROCESS|FUNCTION|PROCEDURE)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.I,
)
_NIR_DEF_RE = re.compile(r"^(?:impl|decl_var|func|shader|block)\s+([A-Za-z0-9_@.%-]+)")


def extract_sml_cm_cakeml_vhdl_sim_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".cm"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("(*") or s.startswith("*"):
                continue
            mc = _SML_CM_RE.match(line)
            if mc:
                kw = mc.group(1).lower()
                nm = _clean_ident(mc.group(2), kw) if mc.group(2) else kw
                anchors.append((idx, "module" if kw in ("group", "library", "is") else "const", f"smlcm:{kw}_{nm}", s))
    elif low.endswith((".vho", ".vht")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            mv = _VHO_DECL_RE.match(line)
            if mv:
                kw, nm = mv.group(1).lower(), _clean_ident(mv.group(2))
                kind = "class" if kw in ("entity", "architecture", "package") else "func"
                anchors.append((idx, kind, f"vhdl:{kw}_{nm}", s))
    elif low.endswith(".nir"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            mn = _NIR_DEF_RE.match(s)
            if mn:
                anchors.append((idx, "func", f"nir:{_clean_ident(mn.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("(*") or s.startswith("*"):
                continue
            ms = _SML_DECL_RE.match(line)
            if ms:
                kw, nm = ms.group(1), _clean_ident(ms.group(2))
                kind = "class" if kw in ("structure", "signature", "functor", "datatype") else "func"
                anchors.append((idx, kind, f"sml:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "sml_hdl"), band)


# ---------------------------------------------------------------------------
# #744: Formal Timed Automata & Quantum-Chem/Bio Specs (.nuxmv/.fstar/.idris/.dtmc/.ctmc/.pta/.ta/.castep/.cell/.vcml)
# ---------------------------------------------------------------------------
_NUXMV_RE = re.compile(
    r"^\s*(MODULE|VAR|IVAR|FROZENVAR|DEFINE|ASSIGN|INIT|TRANS|INVAR|FAIRNESS|LTLSPEC|CTLSPEC|INVARSPEC|COMPUTE|process|system|chan|clock|broadcast|module|endmodule|formula|rewards)\b\s*([A-Za-z0-9_]*)"
)
_CELL_BLK_RE = re.compile(r"^\s*%BLOCK\s+([A-Za-z0-9_]+)", re.I)
_CELL_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]{2,})\s*[:=]")
_VCML_TAG_RE = re.compile(
    r"<(BioModel|MathModel|Model|Feature|Membrane|LocalizedCompound|SimpleReaction|FluxStep|SimulationSpec|Simulation|Geometry|MathDescription)(?![A-Za-z0-9_-])([^>]*)>"
)
_VCML_NAME_RE = re.compile(r"""\b(?:Name|name|id)\s*=\s*["']([^"']+)["']""")
_FSTAR_RE = re.compile(r"^(module|open|type|noeq\s+type|val|let(?:\s+rec)?|and|effect|total_effect|data|interface|implementation|record)\s+([A-Za-z_][A-Za-z0-9_'.]*)")


def extract_nuxmv_ta_castep_vcml_formal_sci_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".castep", ".cell")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("!"):
                continue
            mb = _CELL_BLK_RE.match(s)
            if mb:
                anchors.append((idx, "module", f"castep:block_{_clean_ident(mb.group(1))}", s))
                continue
            mk = _CELL_KEY_RE.match(s)
            if mk:
                anchors.append((idx, "const", f"castep:{_clean_ident(mk.group(1))}", s))
    elif low.endswith(".vcml"):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            mv = _VCML_TAG_RE.search(s)
            if mv:
                tag = mv.group(1)
                ma = _VCML_NAME_RE.search(mv.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                anchors.append((idx, "class" if tag in ("BioModel", "MathModel", "Model") else "func", f"vcml:{tag}_{nm}", s))
    elif low.endswith((".fstar", ".idris")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--") or s.startswith("(*"):
                continue
            mf = _FSTAR_RE.match(line)
            if mf:
                kw = re.sub(r"\s+", "_", mf.group(1))
                anchors.append((idx, "module" if kw == "module" else ("class" if "type" in kw or kw in ("data", "record", "interface") else "func"), f"dep:{kw}_{_clean_ident(mf.group(2))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--") or s.startswith("//"):
                continue
            mn = _NUXMV_RE.match(line)
            if mn:
                kw = mn.group(1)
                nm = _clean_ident(mn.group(2), kw) if mn.group(2) else kw
                kind = "class" if kw in ("MODULE", "module", "process") else "func"
                anchors.append((idx, kind, f"formal:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "formal_sci"), band)


# ---------------------------------------------------------------------------
# #745: VFX Editorial / FIX SBE / Shogi & Graph Schemas (.otio/.ale/.ccc/.sbe/.csa/.usi/.jgf/.gedcom/.gramps)
# ---------------------------------------------------------------------------
_SBE_TAG_RE = re.compile(
    r"<(?:[A-Za-z0-9_]+:)?(messageSchema|types|composite|enum|set|type|message|ColorCorrectionCollection|ColorCorrection|SOPNode|SATNode|database|people|person|families|family|events|event)(?![A-Za-z0-9_-])([^>]*)>"
)
_XML_NM_RE = re.compile(r"""\b(?:name|id|package|handle)\s*=\s*["']([^"']+)["']""", re.I)
_OTIO_SCH_RE = re.compile(r'^\s*"OTIO_SCHEMA"\s*:\s*"([^"]+)"')
_ALE_SEC_RE = re.compile(r"^(Heading|Column|Data)\s*$")
_GED_REC_RE = re.compile(r"^0\s+(@[^@]+@|\w+)\s*(\w*)")
_JGF_KEY_RE = re.compile(r'^\s{0,6}"(graph|graphs|nodes|edges|id|label|type|metadata)"\s*:')


def extract_otio_ale_sbe_jgf_vfx_schema_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".otio"):
        for idx, line in enumerate(lines, 1):
            mo = _OTIO_SCH_RE.match(line)
            if mo:
                schema = mo.group(1).split(".")[0]
                nm = f"L{idx}"
                for j in range(idx, min(len(lines), idx + 4)):
                    mn = re.search(r'"name"\s*:\s*"([^"]+)"', lines[j])
                    if mn:
                        nm = _clean_ident(mn.group(1), nm)
                        break
                anchors.append((idx, "class" if schema in ("Timeline", "Stack", "Track") else "func", f"otio:{schema}_{nm}", line.strip()))
    elif low.endswith(".ale"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            ma = _ALE_SEC_RE.match(s)
            if ma:
                anchors.append((idx, "module", f"ale:{ma.group(1)}", s))
    elif low.endswith((".sbe", ".ccc", ".gramps")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            ms = _SBE_TAG_RE.search(s)
            if ms:
                tag = ms.group(1)
                ma = _XML_NM_RE.search(ms.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "module" if tag in ("messageSchema", "types", "ColorCorrectionCollection", "database") else ("class" if tag in ("message", "composite", "enum", "ColorCorrection") else "const")
                anchors.append((idx, kind, f"sch:{tag}_{nm}", s))
    elif low.endswith(".gedcom"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            mg = _GED_REC_RE.match(s)
            if mg:
                anchors.append((idx, "class", f"ged:{_clean_ident(mg.group(2) or mg.group(1))}_{_clean_ident(mg.group(1))}", s))
    elif low.endswith(".jgf"):
        for idx, line in enumerate(lines, 1):
            mj = _JGF_KEY_RE.match(line)
            if mj:
                anchors.append((idx, "module", f"jgf:{mj.group(1)}", line.strip()))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if s.startswith(("V", "N+", "N-", "$", "P1", "PI", "position ", "moves ")):
                tok = _clean_ident(s.split()[0], f"L{idx}")
                anchors.append((idx, "const", f"shogi:{tok}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "vfx_schema"), band)


# ---------------------------------------------------------------------------
# #746: KiCad Lib-Tables / Podman Quadlets / Metalink & RC Specs
# ---------------------------------------------------------------------------
_KICAD_LIB_RE = re.compile(r'^\s*\((fp_lib_table|sym_lib_table|lib)\b(?:\s*\(name\s+"?([^"\)\s]+)"?)?')
_INI_SEC_RE = re.compile(r"^\[([^\]]+)\]")
_META_TAG_RE = re.compile(r"<(metalink|file|hash|url|metaurl|identity|version|description|verification)(?![A-Za-z0-9_-])([^>]*)>")
_RC_KEY_RE = re.compile(r"^\s*(?:\\set\s+|:\d|:0|([A-Za-z_][A-Za-z0-9_.-]*)\s*[=:])")


def extract_kicad_table_quadlet_metalink_rc_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".fp-lib-table", ".sym-lib-table")):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            mk = _KICAD_LIB_RE.match(line)
            if mk:
                tag = mk.group(1)
                nm = _clean_ident(mk.group(2), f"L{idx}") if mk.group(2) else tag
                anchors.append((idx, "module" if "table" in tag else "const", f"kicad:{tag}_{nm}", s))
    elif low.endswith((".meta4", ".metalink")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            mm = _META_TAG_RE.search(s)
            if mm:
                tag = mm.group(1)
                ma = _XML_NM_RE.search(mm.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                anchors.append((idx, "module" if tag == "metalink" else "const", f"meta:{tag}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("#") or s.startswith(";"):
                continue
            ms = _INI_SEC_RE.match(s)
            if ms:
                anchors.append((idx, "module", f"rc:sec_{_clean_ident(ms.group(1))}", s))
                continue
            mr = _RC_KEY_RE.match(line)
            if mr:
                nm = _clean_ident(mr.group(1) if mr.group(1) else s.split()[0], f"L{idx}")
                anchors.append((idx, "const", f"rc:{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "sys_rc_meta"), band)
