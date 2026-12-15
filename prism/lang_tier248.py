"""Prism Tier-248 zero-dependency skeleton extractors (#1222-#1226 -> 1,226 Universal Languages, Prism v29.5 · 24,100 OSS REPOS):
1. NEURON NMODL Ion-Channel DSL & PhysioNet WFDB Biosignal Headers (.nmodl/.hea/.wfdb, #1222)
2. SIL FieldWorks Interlinear, LIFT Lexicon & SFM Linguistics (.flextext/.lift/.sfm, #1223)
3. Flight-Dynamics & Aerodynamics Simulation Specs (.jsbsim/.yasim/.airfoil/.xfoil/.xfl/.openrocket, #1224)
4. Seismology Global-CMT & Climate/Ocean Circulation Configs (.ndk/.nordic/.sfile/.wrf/.roms/.mitgcm/.cesm/.nemo, #1225)
5. Optical/EM Design, OpenRPC & Higher-Order Logic Specs (.zemax/.codev/.lumerical/.eznec/.openrpc/.legalruleml/.nuprl/.lambdaprolog, #1226)
"""
from __future__ import annotations

import os
import re
import unicodedata

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "NMODL_WFDB_BIOSIGNAL_SUFFIXES",
    "SIL_FLEXTEXT_LIFT_SFM_SUFFIXES",
    "FLIGHT_AERO_SIM_SUFFIXES",
    "SEISMO_CLIMATE_MODEL_SUFFIXES",
    "OPTICS_OPENRPC_HOL_SUFFIXES",
    "extract_nmodl_wfdb_biosignal_skeleton",
    "extract_sil_flextext_lift_sfm_skeleton",
    "extract_flight_aero_sim_skeleton",
    "extract_seismo_climate_model_skeleton",
    "extract_optics_openrpc_hol_skeleton",
]

NMODL_WFDB_BIOSIGNAL_SUFFIXES: frozenset[str] = frozenset({
    ".nmodl", ".hea", ".wfdb",
})

SIL_FLEXTEXT_LIFT_SFM_SUFFIXES: frozenset[str] = frozenset({
    ".flextext", ".lift", ".sfm",
})

FLIGHT_AERO_SIM_SUFFIXES: frozenset[str] = frozenset({
    ".jsbsim", ".yasim", ".airfoil", ".xfoil", ".xfl", ".openrocket",
})

SEISMO_CLIMATE_MODEL_SUFFIXES: frozenset[str] = frozenset({
    ".ndk", ".nordic", ".sfile", ".wrf", ".roms", ".mitgcm", ".cesm", ".nemo",
})

OPTICS_OPENRPC_HOL_SUFFIXES: frozenset[str] = frozenset({
    ".zemax", ".codev", ".lumerical", ".eznec", ".openrpc", ".legalruleml", ".nuprl", ".lambdaprolog",
})


def _slug(raw: str, default: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", raw.strip()).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", norm).strip("_.-")
    return s[:64] or default


def _make_ev(lines: list[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110] or f"{eid} L{s}-{e}"
    ev_band = band or infer_se_band(path)
    return _mk(lines, path, s - 1, max(s, e) - 1, kind, eid, ev_band, sig_clean)


def _chunk_fallback(lines: list[str], path: str, prefix: str, band: str | None, chunk: int = 120) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    out: list[SkeletonEvent] = []
    cur = 1
    while cur <= n:
        end = min(n, cur + chunk - 1)
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, "block", f"{prefix}:chunk_L{cur}", cur, end, sig, band))
        cur = end + 1
    return tuple(out)


def _anchors_to_events(
    lines: list[str],
    path: str,
    prefix: str,
    anchors: list[tuple[int, str, str, str]],
    band: str | None,
    *,
    max_span: int = 160,
) -> tuple[SkeletonEvent, ...]:
    n = len(lines)
    if n == 0:
        return ()
    if not anchors:
        return _chunk_fallback(lines, path, prefix, band)
    out: list[SkeletonEvent] = []
    seen: dict[str, int] = {}
    if anchors[0][0] > 1:
        hsig = next((lines[k - 1].strip() for k in range(1, anchors[0][0]) if lines[k - 1].strip()), f"{prefix} header")
        out.append(_make_ev(lines, path, "block", f"{prefix}:header", 1, anchors[0][0] - 1, hsig, band))
    for idx, (s, kind, name, sig) in enumerate(anchors):
        e = (anchors[idx + 1][0] - 1) if idx + 1 < len(anchors) else n
        if e < s:
            continue
        cur = s
        part = 1
        while cur <= e:
            seg_end = min(e, cur + max_span - 1)
            base_nm = name if part == 1 else f"{name}_p{part}"
            cnt = seen.get(base_nm, 0) + 1
            seen[base_nm] = cnt
            uniq = base_nm if cnt == 1 else f"{base_nm}_{cnt}"
            seg_sig = sig if part == 1 else f"{sig} (part {part})"
            out.append(_make_ev(lines, path, kind, f"{prefix}:{uniq}", cur, seg_end, seg_sig, band))
            cur = seg_end + 1
            part += 1
    return tuple(out)


def _append_anchor(
    anchors: list[tuple[int, str, str, str]],
    line_no: int,
    kind: str,
    name: str,
    sig: str,
    *,
    cap: int = 45,
) -> None:
    if anchors and anchors[-1][0] == line_no:
        return
    if len(anchors) >= cap and (line_no - anchors[-1][0]) < 120:
        return
    anchors.append((line_no, kind, name, sig))


_NMODL_RX = re.compile(
    r"^\s*(?:"
    r"(TITLE|NEURON|UNITS|PARAMETER|ASSIGNED|STATE|INITIAL|BREAKPOINT|DERIVATIVE|KINETIC|NET_RECEIVE|CONSTANT|INCLUDE|VERBATIM)\b(.*)"
    r"|(PROCEDURE|FUNCTION|FUNCTION_TABLE)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|([A-Za-z0-9_./-]+\.(?:dat|mat|edf|hea))\s+(\d+)\s+([-+0-9./()eE]+)(?:\s+([-+0-9.]+))?"
    r"|([A-Za-z0-9_/-]{1,36})\s+(\d+)\s+(\d+(?:\.\d+)?)\s+(\d+)"
    r"|#\s*([A-Za-z][A-Za-z0-9_ -]{1,32})\s*:\s*(.+)"
    r")",
    re.I,
)


def extract_nmodl_wfdb_biosignal_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith(":"):
            continue
        m = _NMODL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            kind = "section" if kw in {"TITLE", "NEURON", "UNITS", "PARAMETER", "ASSIGNED", "STATE", "CONSTANT"} else "function"
            nm = _slug(f"{kw.lower()}_{idx}", f"nm_{idx}")
        elif m.group(3):
            kind, nm = "function", _slug(m.group(4), f"fn_{idx}")
        elif m.group(5):
            kind, nm = "const", _slug(f"sig_{os.path.basename(m.group(5))}_{idx}", f"sig_{idx}")
        elif m.group(9):
            kind, nm = "section", _slug(f"rec_{m.group(9)}", f"rec_{idx}")
        else:
            kind, nm = "const", _slug(f"meta_{m.group(13)}", f"meta_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "bio", anchors, band)


_SIL_LING_RX = re.compile(
    r"^\s*(?:"
    r"<(interlinear-text|paragraph|phrase|word|morph|entry|sense|example|etymology|variant|relation|header|lift)\b([^>]{0,90})>"
    r"|\\(id|h|mt\d*|c|s\d*|p|lx|hm|lc|se|ps|sn|ge|de|xv|et|va|cf|mr|ref|tx|mb|gl|ft)\b\s*(.*)"
    r"|\"(version|featuresFolders|matchesFolders|views|intrinsics|poses|structure|viewId|poseId|intrinsicId|cameraId)\"\s*:"
    r")",
    re.I,
)


def extract_sil_flextext_lift_sfm_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st:
            continue
        m = _SIL_LING_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            id_m = re.search(r'(?:id|guid)\s*=\s*"([^"]{1,40})"', attrs)
            kind = "class" if tag in {"entry", "interlinear-text", "lift"} else "section"
            nm = _slug(f"{tag}_{id_m.group(1)}" if id_m else f"{tag}_{idx}", f"lg_{idx}")
        elif m.group(3):
            mk_code = m.group(3).lower()
            rest = (m.group(4) or "").strip()[:28]
            kind = "class" if mk_code in {"lx", "id", "c", "ref"} else "section"
            nm = _slug(f"{mk_code}_{rest}" if rest else f"{mk_code}_{idx}", f"sfm_{idx}")
        else:
            jk = m.group(5)
            kind = "class" if jk in {"views", "intrinsics", "poses", "structure"} else "section"
            nm = _slug(f"{jk}_{idx}", f"sfm_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "ling", anchors, band)


_AERO_RX = re.compile(
    r"^\s*(?:"
    r"<(fdm_config|metrics|mass_balance|ground_reactions|propulsion|flight_control|aerodynamics|autopilot|airplane|wing|hstab|vstab|fuselage|thruster|jet|propeller|gear|rocket|stage|nosecone|bodytube|trapezoidfinset|freeformfinset|innertube|parachute|motor|simulation|openrocket|channel|function|axis|table)\b([^>]{0,90})>"
    r"|(NACA\s*\d{4,6}|AIRFOIL|PANEL|OPER|ALFA|REYN|MACH|POLAR|PACC|VISC)\b(.*)"
    r"|\[([A-Za-z0-9_ .-]{1,48})\]"
    r")",
    re.I,
)


def extract_flight_aero_sim_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("#") or st.startswith("!"):
            continue
        m = _AERO_RX.match(line)
        if not m:
            continue
        if m.group(1):
            tag = m.group(1).lower()
            attrs = m.group(2) or ""
            nm_m = re.search(r'name\s*=\s*"([^"]{1,40})"', attrs)
            kind = "class" if tag in {"fdm_config", "airplane", "openrocket", "rocket", "aerodynamics", "flight_control"} else "section"
            nm = _slug(f"{tag}_{nm_m.group(1)}" if nm_m else f"{tag}_{idx}", f"ae_{idx}")
        elif m.group(3):
            kind, nm = "function", _slug(f"{m.group(3)}_{idx}", f"xf_{idx}")
        else:
            kind, nm = "section", _slug(m.group(5), f"sec_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "aero", anchors, band)


_SEISMO_CLIMATE_RX = re.compile(
    r"^\s*(?:"
    r"(&[A-Za-z_][A-Za-z0-9_]*)"
    r"|(PDE[WQ]?|ISC|NEIC|GCMT|MLI|HRV)\s+(\d{4}/\d{2}/\d{2})\s+(\d{2}:\d{2}:\d{2}\.\d)"
    r"|([A-Z]\d{8,14}[A-Z]?)\s+B:"
    r"|(\d{4}\s+\d{1,2}\s+\d{1,2}\s+\d{1,2}\s+\d{1,2}\s+\d+(?:\.\d+)?\s+[LRD])"
    r"|([A-Za-z_][A-Za-z0-9_.]{1,36})\s*(?:==|=)\s*([^!#]{1,60})"
    r")",
)


def extract_seismo_climate_model_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("!") or st.startswith("#"):
            continue
        m = _SEISMO_CLIMATE_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kind, nm = "class", _slug(m.group(1).lstrip("&"), f"nml_{idx}")
        elif m.group(2):
            kind, nm = "class", _slug(f"cmt_{m.group(3)}_{m.group(4)}", f"cmt_{idx}")
        elif m.group(5):
            kind, nm = "section", _slug(f"ev_{m.group(5)}", f"ev_{idx}")
        elif m.group(6):
            kind, nm = "class", _slug(f"hypo_{idx}", f"hyp_{idx}")
        else:
            kind, nm = "const", _slug(m.group(7), f"cfg_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "geo", anchors, band)


_OPTICS_HOL_RX = re.compile(
    r"^\s*(?:"
    r"(SURF|TYPE|CURV|DISZ|GLAS|DIAM|CONI|PARM|VERS|MODE|NAME|NOTE|WAVM|PWAV|ENPD|FLOA|FTYP|XFLN|YFLN|UNIT|RDM|LEN|SO|S\d+|SI|WL|EPD|YOB|CIR|ADD|SET|FUNCTION|ENDFUNCTION)\b(.*)"
    r"|\"(openrpc|info|methods|components|schemas|contentDescriptors|servers|params|result|name)\"\s*:\s*([^,\n]{0,60})"
    r"|<([a-z]+:)?(LegalRuleML|Statements|PrescriptiveStatement|ConstitutiveStatement|Context|Rule|If|Then|Atom|Rel|Formula)\b([^>]{0,80})>"
    r"|(module|sig|type|kind|pi|sigma|theorem|definition|lemma|extract|abs|op|pred)\s+([A-Za-z_][A-Za-z0-9_'_-]*)"
    r")",
    re.I,
)


def extract_optics_openrpc_hol_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: list[tuple[int, str, str, str]] = []
    for idx, line in enumerate(lines, start=1):
        st = line.strip()
        if not st or st.startswith("%") or st.startswith("!") or st.startswith("#"):
            continue
        m = _OPTICS_HOL_RX.match(line)
        if not m:
            continue
        if m.group(1):
            kw = m.group(1).upper()
            kind = "class" if kw in {"SURF", "FUNCTION", "LEN", "MODE"} else "section"
            nm = _slug(f"{kw.lower()}_{(m.group(2) or '')[:16]}_{idx}", f"opt_{idx}")
        elif m.group(3):
            key = m.group(3)
            val = (m.group(4) or "").strip(' "\'{[,')[:24]
            kind = "function" if key in {"methods", "name"} else "section"
            nm = _slug(f"{key}_{val}" if val else f"{key}_{idx}", f"rpc_{idx}")
        elif m.group(6):
            tag = m.group(6)
            kind = "class" if tag in {"LegalRuleML", "Statements", "PrescriptiveStatement", "Rule"} else "section"
            nm = _slug(f"{tag}_{idx}", f"lrml_{idx}")
        else:
            kw = m.group(8).lower()
            kind = "function" if kw in {"theorem", "lemma", "definition", "pred"} else "class"
            nm = _slug(f"{kw}_{m.group(9)}", f"hol_{idx}")
        _append_anchor(anchors, idx, kind, nm, st)
    return _anchors_to_events(lines, path, "opt", anchors, band)
