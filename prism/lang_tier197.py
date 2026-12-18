"""Prism Tier-197 zero-dependency skeleton extractors (#967-#971 -> 971 Universal Languages, Prism v24.4):
1. MUGEN Fighting Game State & Animation Scripts (.cns/.air, #967)
2. GCOV/LCOV Coverage & Valgrind Callgrind/Massif Traces (.gcov/.lcov/.callgrind/.cachegrind/.massif/.helgrind, #968)
3. ANSYS Fluent Journal (.jou) & QUCS Circuit Schematics (.qucs, #969)
4. OpenBVE 3D Train Models (.b3d) & MSTS Engine/Wagon (.eng/.wag, #970)
5. Vifm/Vi/Getmail/OCamlInit RC Profiles (.vifmrc/.exrc/.getmailrc/.ocamlinit, #971)
"""
from __future__ import annotations

import os
import re

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    chunk_fallback_part as _chunk_fallback,
    emit_anchored as _emit_anchored,
    make_ev as _make_ev,
    mk as _mk,
    slug as _slug,
)

__all__ = [
    "MUGEN_CNS_AIR_SUFFIXES",
    "GCOV_LCOV_VALGRIND_TRACE_SUFFIXES",
    "FLUENT_JOU_QUCS_SUFFIXES",
    "OPENBVE_B3D_MSTS_SUFFIXES",
    "VIFM_GETMAIL_OCAMLINIT_SUFFIXES",
    "extract_mugen_cns_air_skeleton",
    "extract_gcov_lcov_valgrind_trace_skeleton",
    "extract_fluent_jou_qucs_skeleton",
    "extract_openbve_b3d_msts_skeleton",
    "extract_vifm_getmail_ocamlinit_skeleton",
]

MUGEN_CNS_AIR_SUFFIXES: frozenset[str] = frozenset({
    ".cns", ".air",
})

GCOV_LCOV_VALGRIND_TRACE_SUFFIXES: frozenset[str] = frozenset({
    ".gcov", ".lcov", ".callgrind", ".cachegrind", ".massif", ".helgrind",
})

FLUENT_JOU_QUCS_SUFFIXES: frozenset[str] = frozenset({
    ".jou", ".qucs",
})

OPENBVE_B3D_MSTS_SUFFIXES: frozenset[str] = frozenset({
    ".b3d", ".eng", ".wag",
})

VIFM_GETMAIL_OCAMLINIT_SUFFIXES: frozenset[str] = frozenset({
    ".vifmrc", ".exrc", ".getmailrc", ".ocamlinit",
})


# ---------------------------------------------------------------------------
# 1. MUGEN Fighting Game State & Animation Scripts (.cns/.air, #967)
# ---------------------------------------------------------------------------
_MUGEN_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")


def extract_mugen_cns_air_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "cns"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        m = _MUGEN_SEC_RX.match(ln)
        if m:
            sec = m.group(1).strip()
            low = sec.lower()
            kind = "class" if low.startswith(("statedef", "begin action", "data", "size")) else "function"
            anchors.append((idx, kind, f"sec_{_slug(sec)}", s))
    return _emit_anchored(lines, path, pfx, band or "GAME", anchors)


# ---------------------------------------------------------------------------
# 2. GCOV/LCOV Coverage & Valgrind Profiler Traces (#968)
# ---------------------------------------------------------------------------
_LCOV_REC_RX = re.compile(r"^(TN|SF):(.*)$")
_GCOV_FN_RX = re.compile(r"^function\s+(\S+)\s+called\b")
_CG_REC_RX = re.compile(r"^(fl|fn|ob|events|snapshot)=?(.*)$")


def extract_gcov_lcov_valgrind_trace_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "gcov"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if ext == ".lcov":
            m = _LCOV_REC_RX.match(s)
            if m and m.group(1) == "SF":
                anchors.append((idx, "block", f"sf_{_slug(os.path.basename(m.group(2)))}", s))
            continue
        if ext == ".gcov":
            m = _GCOV_FN_RX.match(s)
            if m:
                anchors.append((idx, "function", f"fn_{_slug(m.group(1))}", s))
            continue
        m_c = _CG_REC_RX.match(s)
        if m_c and m_c.group(1) in ("fl", "fn", "snapshot", "events"):
            tag, val = m_c.group(1), m_c.group(2).strip()
            if tag in ("fl", "snapshot", "events") or not anchors or (idx - anchors[-1][0]) >= 12:
                anchors.append((idx, "function" if tag == "fn" else "block", f"{tag}_{_slug(os.path.basename(val) or str(idx))}", s))
    return _emit_anchored(lines, path, pfx, band or "TESTS", anchors)


# ---------------------------------------------------------------------------
# 3. ANSYS Fluent Journal (.jou) & QUCS Schematics (.qucs, #969)
# ---------------------------------------------------------------------------
_JOU_CMD_RX = re.compile(r"^\s*(/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*|\(ti-menu-load-string\b|\(define\b)")
_QUCS_SEC_RX = re.compile(r"^\s*<(Properties|Symbol|Components|Wires|Diagrams|Paintings|Qucs Schematic[^>]*)\b")


def extract_fluent_jou_qucs_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "jou"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith((";", "#")):
            continue
        if ext == ".qucs":
            m = _QUCS_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "class", f"sec_{_slug(m.group(1))}", s))
            continue
        m_j = _JOU_CMD_RX.match(ln)
        if m_j and (not anchors or (idx - anchors[-1][0]) >= 5 or m_j.group(1).startswith(("/file", "/solve", "/define", "(define"))):
            anchors.append((idx, "function" if m_j.group(1).startswith(("/solve", "(define")) else "config", f"cmd_{_slug(m_j.group(1))}", s))
    return _emit_anchored(lines, path, pfx, band or "COMPUTE", anchors)


# ---------------------------------------------------------------------------
# 4. OpenBVE 3D Train Models (.b3d) & MSTS Engine/Wagon (.eng/.wag, #970)
# ---------------------------------------------------------------------------
_B3D_SEC_RX = re.compile(r"^\s*\[(MeshBuilder|Texture)\]", re.IGNORECASE)
_MSTS_BLK_RX = re.compile(r"^\s*(Wagon|Engine|Lights|Sound|BrakeEquipmentType|Coupling|Effects|EngineControllers|EngineVariables)\s*\(")


def extract_openbve_b3d_msts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "b3d"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(";"):
            continue
        if ext == ".b3d":
            m = _B3D_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "class" if m.group(1).lower() == "meshbuilder" else "config", f"{m.group(1).lower()}_L{idx}", s))
            continue
        m_m = _MSTS_BLK_RX.match(ln)
        if m_m:
            kw = m_m.group(1)
            anchors.append((idx, "class" if kw in ("Wagon", "Engine") else "config", f"{kw.lower()}_L{idx}", s))
    return _emit_anchored(lines, path, pfx, band or "SIM", anchors)


# ---------------------------------------------------------------------------
# 5. Vifm/Vi/Getmail/OCamlInit RC Profiles (.vifmrc/.exrc/.getmailrc/.ocamlinit, #971)
# ---------------------------------------------------------------------------
_VIFM_CMD_RX = re.compile(r"^\s*(command!?|filetype|filextype|fileviewer|mark|highlight|colorscheme|nnoremap|nmap|map|set|let|source)\b\s*([^\s]*)")
_GETMAIL_SEC_RX = re.compile(r"^\s*\[([^\]]+)\]")
_OCAMLINIT_RX = re.compile(r"^\s*(#use|#load|#require|#directory|open|let|module)\b\s*([^\s;]*)")


def extract_vifm_getmail_ocamlinit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = os.path.splitext(path)[1].lower()
    pfx = ext.lstrip(".") or "vifmrc"
    anchors: list[tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s or s.startswith(('"', "#")) and not (ext == ".ocamlinit" and s.startswith("#")):
            continue
        if ext == ".getmailrc":
            m = _GETMAIL_SEC_RX.match(ln)
            if m:
                anchors.append((idx, "config", f"sec_{_slug(m.group(1))}", s))
            continue
        if ext == ".ocamlinit":
            m = _OCAMLINIT_RX.match(ln)
            if m:
                kw, arg = m.group(1), m.group(2)
                anchors.append((idx, "imports" if kw.startswith("#") or kw == "open" else "function", f"{_slug(kw)}_{_slug(arg or str(idx))}", s))
            continue
        m_v = _VIFM_CMD_RX.match(ln)
        if m_v and (m_v.group(1) in ("command", "command!", "filetype", "fileviewer", "colorscheme", "source") or not anchors or (idx - anchors[-1][0]) >= 8):
            anchors.append((idx, "function" if m_v.group(1).startswith("command") else "config", f"{_slug(m_v.group(1))}_{_slug(m_v.group(2) or str(idx))}", s))
    return _emit_anchored(lines, path, pfx, band or "CONFIG", anchors)
