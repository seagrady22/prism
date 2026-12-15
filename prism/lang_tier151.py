"""Prism Tier-151 polyglot skeleton extractors (737-741):
- #737: SAP CAP / ABAP Core Data Services & RAP (.cds/.bdef/.ddls/.dcls/.ddlx/.srvd)
- #738: Concurrency Process Algebra — CSPm / FDR / FSP / LTS / CADP (.cspm/.fdr/.fsp/.lts/.lotos/.cadp)
- #739: Eiffel / Lazarus / VB6 Project & Config Specs (.ecf/.lpk/.vbp/.vbg/.pbp/.pbf)
- #740: Alt-Compile Web & Effect Languages — Literate CoffeeScript / CJSX / Iced / Gren / Effekt (.litcoffee/.cjsx/.iced/.gren/.effekt/.lsc)
- #741: Retro/Indie Game & Systems BASICs — BlitzMax / PureBasic / Monkey2 / Cerberus X / Oz (.bmx/.pbi/.mx2/.cxs/.oz)

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_sap_cds_bdef_ddls_rap_skeleton",
    "extract_csp_fsp_lts_process_algebra_skeleton",
    "extract_eiffel_lazarus_vb6_proj_skeleton",
    "extract_litcoffee_cjsx_gren_effekt_skeleton",
    "extract_blitzmax_purebasic_monkey2_oz_skeleton",
]

TIER151_SUFFIXES = (
    ".cds", ".bdef", ".ddls", ".dcls", ".ddlx", ".srvd",
    ".cspm", ".fdr", ".fsp", ".lts", ".lotos", ".cadp",
    ".ecf", ".lpk", ".vbp", ".vbg", ".pbp", ".pbf",
    ".litcoffee", ".cjsx", ".iced", ".gren", ".effekt", ".lsc",
    ".bmx", ".pbi", ".mx2", ".cxs", ".oz",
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
# #737: SAP CAP / ABAP Core Data Services & RAP (.cds/.bdef/.ddls/.dcls/.ddlx/.srvd)
# ---------------------------------------------------------------------------
_CDS_DECL_RE = re.compile(
    r"^\s*(?:(?:abstract|root|custom|projection|transient|virtual|managed|unmanaged)\s+)*"
    r"(namespace|using|context|service|entity|aspect|type|view|define\s+(?:root\s+)?view(?:\s+entity)?|define\s+behavior\s+for|define\s+service|define\s+role|annotate\s+(?:view|entity)?|extend|action|function|event)\s+"
    r"([A-Za-z0-9_./:-]+)",
    re.I,
)


def extract_sap_cds_bdef_ddls_rap_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip().lstrip("\ufeff")
        if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
            continue
        m = _CDS_DECL_RE.match(line)
        if m:
            kw = re.sub(r"\s+", "_", m.group(1).lower())
            nm = _clean_ident(m.group(2), kw)
            kind = "class" if any(k in kw for k in ("entity", "service", "view", "aspect", "context", "role", "behavior")) else ("module" if kw in ("namespace", "using") else "func")
            anchors.append((idx, kind, f"cds:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "sap_cds"), band)


# ---------------------------------------------------------------------------
# #738: Concurrency Process Algebra — CSPm / FDR / FSP / LTS / CADP (.cspm/.fdr/.fsp/.lts/.lotos/.cadp)
# ---------------------------------------------------------------------------
_CSP_DECL_RE = re.compile(
    r"^(channel|datatype|nametype|subtype|transparent|external|assert|include|pragma|module|exports|instance)\b\s*([A-Za-z0-9_.,:\[\]-]*)"
)
_CSP_DEF_RE = re.compile(r"^([A-Z][A-Za-z0-9_']*(?:\([^)]*\))?)\s*=")
_FSP_DEF_RE = re.compile(r"^(?:const|range|set|property|progress|menu|fluent|assert|\|\|)?\s*([A-Z][A-Za-z0-9_]*)\s*=")
_LOTOS_RE = re.compile(r"^\s*(specification|process|type|library|behaviour|behavior)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_csp_fsp_lts_process_algebra_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("--") or s.startswith("//") or s.startswith("/*") or s.startswith("(*"):
            continue
        if low.endswith((".lotos", ".cadp")):
            ml = _LOTOS_RE.match(line)
            if ml:
                kw = ml.group(1).lower()
                anchors.append((idx, "class" if kw in ("specification", "process") else "func", f"lotos:{kw}_{_clean_ident(ml.group(2))}", s))
                continue
        mc = _CSP_DECL_RE.match(line)
        if mc:
            kw = mc.group(1)
            nm = _clean_ident(mc.group(2), kw) if mc.group(2) else f"L{idx}"
            kind = "module" if kw in ("module", "include", "exports") else ("class" if kw in ("datatype", "channel") else "func")
            anchors.append((idx, kind, f"csp:{kw}_{nm}", s))
            continue
        if low.endswith((".fsp", ".lts")):
            mf = _FSP_DEF_RE.match(line)
            if mf:
                anchors.append((idx, "func", f"fsp:{_clean_ident(mf.group(1))}", s))
        else:
            md = _CSP_DEF_RE.match(line)
            if md:
                nm = md.group(1).split("(", 1)[0]
                anchors.append((idx, "func", f"csp:proc_{_clean_ident(nm)}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "proc_alg"), band)


# ---------------------------------------------------------------------------
# #739: Eiffel / Lazarus / VB6 Project & Config Specs (.ecf/.lpk/.vbp/.vbg/.pbp/.pbf)
# ---------------------------------------------------------------------------
_ECF_TAG_RE = re.compile(
    r"<(system|target|cluster|library|precompile|root|option|capability|setting|external_include|external_cflag|external_object|external_library|CONFIG|Package|CompilerOptions|Files|RequiredPkgs|Item\d*|project|section)(?![A-Za-z0-9_-])([^>]*)>"
)
_PROJ_NAME_RE = re.compile(r"""\b(?:name|value|location|id)\s*=\s*["']([^"']+)["']""", re.I)
_VBP_KEY_RE = re.compile(r"^([A-Za-z0-9_]+)\s*=\s*(.+)$")
_VBP_SEC_RE = re.compile(r"^\[([^\]]+)\]")


def extract_eiffel_lazarus_vb6_proj_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith((".vbp", ".vbg")):
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s or s.startswith("'"):
                continue
            ms = _VBP_SEC_RE.match(s)
            if ms:
                anchors.append((idx, "module", f"vb:{_clean_ident(ms.group(1))}", s))
                continue
            mk = _VBP_KEY_RE.match(s)
            if mk and mk.group(1) in ("Type", "Reference", "Object", "Form", "Module", "Class", "UserControl", "Startup", "Name", "Project", "StartupProject"):
                val = mk.group(2).split(";")[-1].strip().strip('"')
                anchors.append((idx, "const", f"vb:{mk.group(1)}_{_clean_ident(val, mk.group(1))}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip().lstrip("\ufeff")
            if not s:
                continue
            mt = _ECF_TAG_RE.search(s)
            if mt:
                tag = mt.group(1)
                ma = _PROJ_NAME_RE.search(mt.group(2))
                nm = _clean_ident(ma.group(1), tag) if ma else tag
                kind = "module" if tag in ("system", "Package", "CONFIG", "project") else ("class" if tag in ("target", "cluster", "library") else "const")
                anchors.append((idx, kind, f"prj:{tag}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "proj_spec"), band)


# ---------------------------------------------------------------------------
# #740: Alt-Compile Web & Effect Languages (.litcoffee/.cjsx/.iced/.gren/.effekt/.lsc)
# ---------------------------------------------------------------------------
_COFFEE_DEF_RE = re.compile(
    r"^\s*(?:(class)\s+([A-Za-z_$][\w$.]*)|([A-Za-z_$][\w$.]*)\s*[:=]\s*(?:\([^)]*\)\s*)?[-=]>)"
)
_GREN_DECL_RE = re.compile(
    r"^(module|port\s+module|type\s+alias|type|port)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)
_GREN_FN_RE = re.compile(r"^([a-z][A-Za-z0-9_']*)\s*:(?!:)")
_EFFEKT_DECL_RE = re.compile(
    r"^\s*(?:extern\s+)?(module|namespace|record|type|interface|effect|def|val|var)\s+([A-Za-z_][A-Za-z0-9_]*)"
)
_MD_HDR_RE = re.compile(r"^(#{1,4})\s+(.+)$")


def extract_litcoffee_cjsx_gren_effekt_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".gren"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("--"):
                continue
            mg = _GREN_DECL_RE.match(line)
            if mg:
                kw = re.sub(r"\s+", "_", mg.group(1))
                anchors.append((idx, "class" if "type" in kw else "module", f"gren:{kw}_{_clean_ident(mg.group(2))}", s))
                continue
            mf = _GREN_FN_RE.match(line)
            if mf:
                anchors.append((idx, "func", f"gren:fn_{_clean_ident(mf.group(1))}", s))
    elif low.endswith(".effekt"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("//") or s.startswith("/*"):
                continue
            me = _EFFEKT_DECL_RE.match(line)
            if me:
                kw, nm = me.group(1), _clean_ident(me.group(2))
                kind = "class" if kw in ("record", "type", "interface", "effect") else ("module" if kw in ("module", "namespace") else "func")
                anchors.append((idx, kind, f"effekt:{kw}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s:
                continue
            if low.endswith(".litcoffee"):
                mh = _MD_HDR_RE.match(line)
                if mh:
                    anchors.append((idx, "module", f"litcoffee:sec_{_clean_ident(mh.group(2))}", s))
                    continue
            if s.startswith("#"):
                continue
            mc = _COFFEE_DEF_RE.match(line)
            if mc:
                if mc.group(1):
                    anchors.append((idx, "class", f"coffee:class_{_clean_ident(mc.group(2))}", s))
                else:
                    anchors.append((idx, "func", f"coffee:fn_{_clean_ident(mc.group(3))}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "alt_web_fp"), band)


# ---------------------------------------------------------------------------
# #741: Retro/Indie Game & Systems BASICs + Oz (.bmx/.pbi/.mx2/.cxs/.oz)
# ---------------------------------------------------------------------------
_BMX_DECL_RE = re.compile(
    r"^\s*(?:(?:Public|Private|Protected|Abstract|Final|Extern|Strict|SuperStrict)\s+)*"
    r"(Module|Namespace|Import|Type|Struct|Class|Interface|Enum|Method|Function|Procedure|ProcedureC|ProcedureDLL|Macro|Declare)\s+([A-Za-z_][A-Za-z0-9_$.]*)",
    re.I,
)
_OZ_DECL_RE = re.compile(
    r"^\s*(functor|class|proc|fun|meth|define|declare)\b\s*(?:\{\s*)?([A-Za-z_][A-Za-z0-9_]*)"
)


def extract_blitzmax_purebasic_monkey2_oz_skeleton(
    text: str, path: str, *, band: str | None = None
) -> tuple[SkeletonEvent, ...]:
    lines = text.splitlines()
    low = path.lower()
    anchors: List[Tuple[int, str, str, str]] = []
    if low.endswith(".oz"):
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("%"):
                continue
            mo = _OZ_DECL_RE.match(line)
            if mo:
                kw, nm = mo.group(1), _clean_ident(mo.group(2))
                kind = "class" if kw in ("class", "functor") else "func"
                anchors.append((idx, kind, f"oz:{kw}_{nm}", s))
    else:
        for idx, line in enumerate(lines, 1):
            s = line.strip()
            if not s or s.startswith("'") or s.startswith(";") or s.startswith("//"):
                continue
            mb = _BMX_DECL_RE.match(line)
            if mb:
                kw = mb.group(1).lower()
                nm = _clean_ident(mb.group(2), kw)
                if kw == "import":
                    continue
                kind = "class" if kw in ("type", "struct", "class", "interface", "enum") else ("module" if kw in ("module", "namespace") else "func")
                anchors.append((idx, kind, f"basic:{kw}_{nm}", s))
    return _apply_band(_build_from_anchors(lines, path, anchors, "indie_basic"), band)
