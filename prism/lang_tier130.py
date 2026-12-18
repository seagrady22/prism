"""Prism Tier-130 polyglot skeleton extractors (632-636: HPC EasyBuild/Spack/Conan/Guix Package Recipes .eb/.spack/.conanfile/.guix/.vcpkg/.rebar/.flake/.shard, FreeCAD-Macro & OpenJSCAD Parametric CAD .fcmacro/.jscad, SAT-DIMACS & Optimization GMPL/GAMS/AMPL-DAT .dimacs/.gmpl/.gams/.dat/.hdd/.nm/.pct, ConTeXt-MkIV/MkXL & Troff-Eqn Typesetting .ctx/.mkiv/.mkxl/.eqn/.refer, QGroundControl Drone Mission Plans & CCSDS Attitude/Tracking Ephemeris .plan/.mission/.fence/.rally/.ardupilot/.aem/.tdm/.ephem).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    build_from_anchors as _build_from_anchors,
    clean_ident as _clean_ident,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_compact as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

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
