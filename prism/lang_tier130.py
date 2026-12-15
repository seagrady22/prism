"""Prism Tier-130 polyglot skeleton extractors (632-636: HPC EasyBuild/Spack/Conan/Guix Package Recipes .eb/.spack/.conanfile/.guix/.vcpkg/.rebar/.flake/.shard, FreeCAD-Macro & OpenJSCAD Parametric CAD .fcmacro/.jscad, SAT-DIMACS & Optimization GMPL/GAMS/AMPL-DAT .dimacs/.gmpl/.gams/.dat/.hdd/.nm/.pct, ConTeXt-MkIV/MkXL & Troff-Eqn Typesetting .ctx/.mkiv/.mkxl/.eqn/.refer, QGroundControl Drone Mission Plans & CCSDS Attitude/Tracking Ephemeris .plan/.mission/.fence/.rally/.ardupilot/.aem/.tdm/.ephem).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_easybuild_spack_conan_pkg_skeleton",
    "extract_fcmacro_jscad_cad_skeleton",
    "extract_dimacs_gmpl_gams_opt_skeleton",
    "extract_context_mkiv_eqn_typeset_skeleton",
    "extract_qgc_mission_ccsds_aero_skeleton",
]

TIER130_SUFFIXES = (
    ".eb", ".spack", ".conanfile", ".guix", ".vcpkg", ".rebar", ".flake", ".shard",
    ".fcmacro", ".jscad",
    ".dimacs", ".gmpl", ".gams", ".dat", ".hdd", ".nm", ".pct",
    ".ctx", ".mkiv", ".mkxl", ".eqn", ".refer",
    ".plan", ".mission", ".fence", ".rally", ".ardupilot", ".aem", ".tdm", ".ephem",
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


# 632: HPC EasyBuild / Spack / Conan / Guix / Vcpkg Package Recipes (.eb/.spack/.conanfile/.guix/.vcpkg/.rebar/.flake/.shard)
_HPC_PKG_RE = re.compile(
    r"^\s*(?:"
    r"(?:class|def)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(easyblock|name|version|toolchain|sources|patches|dependencies|builddependencies|exts_list|sanity_check_paths|moduleclass)\s*="
    r"|\(\s*(?:define-public|define|package)\s+([A-Za-z0-9_.-]+)"
    r"|\"(name|version|dependencies|overrides|features)\"\s*:"
    r")"
)


def extract_easybuild_spack_conan_pkg_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", ";", "//")):
            continue
        m = _HPC_PKG_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(3) or m.group(4) or f"L{idx}"
            kind = "class" if st.startswith(("class ", "(define")) else ("function" if st.startswith("def ") else "const")
            anchors.append((idx, kind, f"pkg:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "hpc_pkg", band=band))


# 633: FreeCAD Macro & OpenJSCAD Parametric CAD (.fcmacro/.jscad)
_CAD_SCRIPT_RE = re.compile(
    r"^\s*(?:"
    r"(?:class|def|async\s+def)\s+([A-Za-z_][A-Za-z0-9_]*)"
    r"|(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)"
    r"|(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:\(|function\b|async\b)"
    r")"
)


def extract_fcmacro_jscad_cad_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", "/*")):
            continue
        m = _CAD_SCRIPT_RE.match(ln)
        if m:
            raw = m.group(1) or m.group(2) or m.group(3) or f"L{idx}"
            kind = "class" if st.startswith("class ") else "function"
            anchors.append((idx, kind, f"cad:{_clean_ident(raw)}", st))
    return tuple(_build_from_anchors(lines, path, anchors, "cad_script", band=band))


# 634: SAT-DIMACS & Optimization GMPL/GAMS/AMPL-DAT (.dimacs/.gmpl/.gams/.dat/.hdd/.nm/.pct)
_OPT_MOD_RE = re.compile(
    r"^\s*(?:"
    r"(?:p)\s+(cnf|wcnf|edge|col|min|max)\s+(\d+)"
    r"|(?:set|param|var|maximize|minimize|s\.t\.|subject\s+to|table|model|solve|display|Sets?|Parameters?|Scalars?|Variables?|Equations?|Table)\s+([A-Za-z_][A-Za-z0-9_.-]*)"
    r"|data\s*;"
    r"|(?:module|formula|rewards|init|endrewards|endmodule)\s*([A-Za-z0-9_\"'.-]*)"
    r")",
    re.IGNORECASE,
)


def extract_dimacs_gmpl_gams_opt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("c ", "#", "*", "//", "/*")):
            continue
        m = _OPT_MOD_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"sat:{m.group(1).lower()}_{m.group(2)}", "class"
            elif m.group(3):
                label, kind = f"opt:{_clean_ident(m.group(3))}", "class"
            elif m.group(4):
                label, kind = f"mod:{_clean_ident(m.group(4))}", "class"
            else:
                label, kind = f"opt:L{idx}", "const"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "opt_deck", band=band))


# 635: ConTeXt MkIV/MkXL & Troff-Eqn/Refer Typesetting (.ctx/.mkiv/.mkxl/.eqn/.refer)
_CTX_EQN_RE = re.compile(
    r"^\s*(?:"
    r"\\(?:def|gdef|edef|xdef|unexpanded\\def|protected\\def|starttext|startcomponent|startproduct|startenvironment|startluacode|define[a-zA-Z]+|setup[a-zA-Z]+|chapter|section|subsection)\s*(?:\[([^\]]+)\]|\\([A-Za-z@]+)|\{([^}]+)\})"
    r"|\.(EQ|EN|TS|TE|PS|PE|SH|SS|TH)\b(?:\s+(.+))?"
    r"|%([A-Z])\s+(.+)"
    r")"
)


def extract_context_mkiv_eqn_typeset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("% ", "%%", '.\\"')):
            continue
        m = _CTX_EQN_RE.match(ln)
        if m:
            if m.group(1) or m.group(2) or m.group(3):
                raw = m.group(1) or m.group(2) or m.group(3)
                label, kind = f"ctx:{_clean_ident(raw)}", "function"
            elif m.group(4):
                raw = m.group(5) or m.group(4)
                label, kind = f"eqn:{_clean_ident(raw)}", "class"
            else:
                if m.group(6) != "T":
                    continue
                label, kind = f"ref:{_clean_ident(m.group(7) or f'L{idx}')}", "const"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "ctx_typeset", band=band))


# 636: QGroundControl Drone Mission Plans & CCSDS Attitude/Tracking Ephemeris (.plan/.mission/.fence/.rally/.ardupilot/.aem/.tdm/.ephem)
_AERO_PLAN_RE = re.compile(
    r"^\s*(?:"
    r"\"(geoFence|mission|rallyPoints|items|complexItems|plannedHomePosition|vehicleType|firmwareType|fileType)\"\s*:"
    r"|(META_START|DATA_START|OBJECT_NAME|OBJECT_ID|CENTER_NAME|REF_FRAME_A|TIME_SYSTEM|ATTITUDE_TYPE|PARTICIPANT_1)\s*(?:=\s*(.+))?"
    r"|<((?:segment|metadata|data|observation|attitudeState))\b"
    r")",
    re.IGNORECASE,
)


def extract_qgc_mission_ccsds_aero_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        st = ln.strip()
        if not st or st.startswith(("#", "//", "COMMENT")):
            continue
        m = _AERO_PLAN_RE.match(ln)
        if m:
            if m.group(1):
                label, kind = f"qgc:{_clean_ident(m.group(1))}", "class"
            elif m.group(2):
                raw = m.group(3) or m.group(2)
                label, kind = f"ccsds:{_clean_ident(raw)}", "class"
            else:
                label, kind = f"aero:{_clean_ident(m.group(4) or f'L{idx}')}", "class"
            anchors.append((idx, kind, label, st))
    return tuple(_build_from_anchors(lines, path, anchors, "aero_plan", band=band))
