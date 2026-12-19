"""Prism Tier-98 polyglot skeleton extractors (472-476: TON FunC/ZoKrates .fc/.func/.zok, Austral/Vale/Carbon .aum/.aui/.vale/.carbon, Business Central AL/Apex .al/.apex/.trigger, Scilab/IEC-61131 PLC .sci/.sce/.scl/.awl/.pou, TikZ/Pikchr/Marko .tikz/.pgf/.pikchr/.marko/.riot).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines
from prism._lang_common import (
    anchors_to_events_filled as _anchors_to_events,
    dedup_id as _dedup_id,
    emit_chunks as _emit_chunks,
    finalize_disjoint_filled as _finalize_disjoint,
    make_ev as _make_ev,
    mk as _mk,
)

__all__ = [
    "extract_func_zokrates_skeleton",
    "extract_austral_vale_carbon_skeleton",
    "extract_al_apex_skeleton",
    "extract_scilab_plc_skeleton",
    "extract_tikz_marko_skeleton",
]


# 1. TON FunC & ZoKrates (.fc, .func, .zok)
_FUNC_IMP_RE = re.compile(r"^(?:#include|#pragma|from\s+|import\s+)")
_FUNC_CONST_RE = re.compile(r"^(?:const|global)\s+([A-Za-z0-9_<>:,\s]+?)\s*(?:=|;)")
_FUNC_FN_RE = re.compile(r"^(?:forall\s+[^-]*->\s*)?(?:\([^)]*\)|[A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_~][A-Za-z0-9_:-]*)\s*\(")
_ZOK_DECL_RE = re.compile(r"^(def|struct|const|type)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_func_zokrates_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _FUNC_IMP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "zk:imports", ln.strip()))
            continue
        if ext == ".zok":
            m = _ZOK_DECL_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)
                kind = "func" if kw == "def" else ("class" if kw == "struct" else "const")
                anchors.append((idx + 1, kind, f"zok:{nm}", ln.strip()))
        else:
            if _FUNC_CONST_RE.match(ln):
                if not anchors or anchors[-1][1] != "const":
                    anchors.append((idx + 1, "const", f"fc:consts:L{idx+1}", ln.strip()))
                continue
            m = _FUNC_FN_RE.match(ln)
            if m and not ln.startswith(("if", "while", "repeat", "return", "throw")):
                anchors.append((idx + 1, "func", f"fc:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "contract", band=band))


# 2. Austral / Vale / Carbon (.aum, .aui, .vale, .carbon)
_AVC_IMP_RE = re.compile(r"^(?:import|package|export\s+import)\b")
_AVC_TYPE_RE = re.compile(r"^(?:(?:public|private|exported|abstract|base|virtual|sealed)\s+)*(?:module|record|union|struct|interface|class|typeclass|instance|impl)\s+([A-Za-z_][A-Za-z0-9_.]*)")
_AVC_FN_RE = re.compile(r"^(?:(?:public|private|exported|generic|pure|virtual|override|extern)\s+)*(?:function|func|fn|method)\s+([A-Za-z_][A-Za-z0-9_]*)")


def extract_austral_vale_carbon_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _AVC_IMP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "sys:imports", ln.strip()))
            continue
        m = _AVC_TYPE_RE.match(ln.strip())
        if m and len(ln) - len(ln.lstrip()) <= 4:
            anchors.append((idx + 1, "class", f"sys:{m.group(1)}", ln.strip()))
            continue
        m = _AVC_FN_RE.match(ln.strip())
        if m and len(ln) - len(ln.lstrip()) <= 4:
            anchors.append((idx + 1, "func", f"sys:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "syslang", band=band))


# 3. Dynamics 365 AL & Salesforce Apex (.al, .apex, .trigger)
_AL_OBJ_RE = re.compile(r"^(?:@[A-Za-z_]\w*(?:\([^)]*\))?\s+)*(?:(?:public|private|global|virtual|abstract|(?:with|without|inherited)\s+sharing)\s+)*(table|tableextension|page|pageextension|codeunit|report|query|xmlport|enum|enumextension|interface|class|trigger)\s+(?:\d+\s+)?\"?([A-Za-z0-9_ .-]+?)\"?(?:\s+on\b|\s+extends\b|\s+implements\b|\s*\{|$)", re.I)
_AL_PROC_RE = re.compile(r"^\s*(?:local\s+|internal\s+)?(procedure|trigger)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


def extract_al_apex_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _AL_OBJ_RE.match(ln)
        if m:
            nm = m.group(2).strip().replace(" ", "_")[:36]
            anchors.append((idx + 1, "class", f"erp:{m.group(1).lower()}:{nm}", ln.strip()))
            continue
        m = _AL_PROC_RE.match(ln)
        if m and len(ln) - len(ln.lstrip()) <= 8:
            anchors.append((idx + 1, "func", f"erp:{m.group(2)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "erp", band=band))


# 4. Scilab & IEC-61131 PLC (.sci, .sce, .scl, .awl, .pou)
_SCI_FN_RE = re.compile(r"^\s*function\s+(?:(?:\[[^\]]*\]|[A-Za-z_][A-Za-z0-9_]*)\s*=\s*)?([A-Za-z_][A-Za-z0-9_]*)")
_PLC_BLK_RE = re.compile(r"^\s*(FUNCTION_BLOCK|FUNCTION|PROGRAM|DATA_BLOCK|ORGANIZATION_BLOCK|TYPE|CLASS|METHOD|ACTION)\s+\"?([A-Za-z0-9_ .-]+)\"?", re.I)


def extract_scilab_plc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext in (".sci", ".sce"):
            m = _SCI_FN_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"sci:{m.group(1)}", ln.strip()))
        else:
            m = _PLC_BLK_RE.match(ln)
            if m:
                kw = m.group(1).upper()
                nm = m.group(2).strip().split(":")[0].strip().replace(" ", "_")[:36]
                kind = "class" if kw in ("FUNCTION_BLOCK", "DATA_BLOCK", "TYPE", "CLASS") else "func"
                anchors.append((idx + 1, kind, f"plc:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "sciplc", band=band))


# 5. TikZ / PGF / Pikchr / Marko / Riot (.tikz, .pgf, .pikchr, .marko, .riot)
_TIKZ_RE = re.compile(r"^\s*(?:\\begin\{(tikzpicture|scope|axis|groupplot|pgfonlayer)\}|\\(?:def|newcommand|tikzset|pgfplotsset)\s*\{?\\?([A-Za-z0-9_]+))")
_PIK_RE = re.compile(r"^\s*define\s+([A-Za-z_][A-Za-z0-9_]*)")
_MARKO_RE = re.compile(r"^\s*(class\s*\{|static\s*\{|style(?:\.[a-z]+)?\s*\{|<script\b|<style\b|<[a-z][a-z0-9-]*\b)")


def extract_tikz_marko_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext in (".tikz", ".pgf"):
            m = _TIKZ_RE.match(ln)
            if m:
                nm = m.group(1) or m.group(2)
                anchors.append((idx + 1, "class" if m.group(1) else "func", f"tikz:{nm}", ln.strip()))
        elif ext == ".pikchr":
            m = _PIK_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"pik:{m.group(1)}", ln.strip()))
        else:
            m = _MARKO_RE.match(ln)
            if m and len(ln) - len(ln.lstrip()) <= 2 and len(anchors) < 80:
                tok = m.group(1).split()[0].rstrip("{<").lstrip("<")
                kind = "class" if tok in ("class", "static") else "func"
                anchors.append((idx + 1, kind, f"tpl:{tok}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "diagram", band=band))
