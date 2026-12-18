"""Prism Tier-97 polyglot skeleton extractors (467-471 — HISTORIC 9,000-REPO WAVE 103!: ROS URDF/Xacro/MJCF .urdf/.xacro/.mjcf/.launch/.world, Slint GUI .slint, Pest/Lark PEG .pest/.lark, Csound/ChucK/SFZ Audio .csd/.orc/.sco/.ck/.sfz, Mozilla IPDL/XDR IPC .ipdl/.xdr).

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
    "extract_urdf_xacro_mjcf_skeleton",
    "extract_slint_skeleton",
    "extract_pest_lark_skeleton",
    "extract_csound_chuck_sfz_skeleton",
    "extract_ipdl_xdr_skeleton",
]


# 1. ROS URDF / Xacro / MuJoCo MJCF / Gazebo (.urdf, .xacro, .mjcf, .launch, .world)
_ROB_TAG_RE = re.compile(r"<\s*(robot|link|joint|gazebo|transmission|xacro:macro|xacro:include|xacro:property|mujoco|worldbody|actuator|sensor|asset|model|world|launch|node|include)\b([^>]*)>")
_NAME_ATTR_RE = re.compile(r'\b(?:name|pkg|file)="([^"]+)"')


def extract_urdf_xacro_mjcf_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _ROB_TAG_RE.search(ln)
        if m and len(anchors) < 120:
            tag = m.group(1)
            nm = _NAME_ATTR_RE.search(m.group(2))
            label = f"{tag}:{nm.group(1)[:28]}" if nm else tag
            kind = "imports" if "include" in tag else ("func" if tag in ("xacro:macro", "node", "actuator") else "class")
            anchors.append((idx + 1, kind, f"rob:{label}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "robotics", band=band))


# 2. Slint Declarative UI (.slint)
_SLINT_IMP_RE = re.compile(r"^(?:import|export\s+\{)\b")
_SLINT_DECL_RE = re.compile(r"^(?:export\s+)?(component|global|struct|enum)\s+([A-Za-z_][A-Za-z0-9_-]*)")
_SLINT_FN_RE = re.compile(r"^\s*(?:pure\s+|public\s+|protected\s+|private\s+)?(function|callback)\s+([A-Za-z_][A-Za-z0-9_-]*)")


def extract_slint_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _SLINT_IMP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "slint:imports", ln.strip()))
            continue
        m = _SLINT_DECL_RE.match(ln)
        if m:
            anchors.append((idx + 1, "class", f"slint:{m.group(2)}", ln.strip()))
            continue
        m = _SLINT_FN_RE.match(ln)
        if m and len(ln) - len(ln.lstrip()) <= 4:
            anchors.append((idx + 1, "func", f"slint:{m.group(2)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "slint", band=band))


# 3. Pest / Lark PEG Grammars (.pest, .lark)
_PEST_RULE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[@_$!]?\{")
_LARK_RULE_RE = re.compile(r"^([?!]?[a-zA-Z_][a-zA-Z0-9_]*)\s*:")
_LARK_DIR_RE = re.compile(r"^%(import|ignore|declare|override|extend)\b")


def extract_pest_lark_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if ext == ".pest":
            m = _PEST_RULE_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"pest:{m.group(1)}", ln.strip()))
        else:
            if _LARK_DIR_RE.match(ln):
                if not anchors or anchors[-1][1] != "imports":
                    anchors.append((idx + 1, "imports", "lark:directives", ln.strip()))
                continue
            m = _LARK_RULE_RE.match(ln)
            if m:
                nm = m.group(1).lstrip("?!")
                kind = "const" if nm.isupper() else "func"
                anchors.append((idx + 1, kind, f"lark:{nm}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "grammar", band=band))


# 4. Csound / ChucK / SFZ Audio (.csd, .orc, .sco, .ck, .sfz)
_CSD_SEC_RE = re.compile(r"^\s*(?:<(CsOptions|CsInstruments|CsScore)>|(instr|opcode)\s+([A-Za-z0-9_,]+))")
_CK_DECL_RE = re.compile(r"^\s*(?:public\s+|private\s+)?(class|fun)\s+([^\s{(]+(?:\s+[^\s{(]+)?)")
_SFZ_HDR_RE = re.compile(r"^\s*<(control|global|master|group|region|curve|effect)>")


def extract_csound_chuck_sfz_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".ck":
        for idx, ln in enumerate(lines):
            m = _CK_DECL_RE.match(ln)
            if m and len(ln) - len(ln.lstrip()) <= 4:
                kw, rest = m.group(1), m.group(2).split()[-1]
                anchors.append((idx + 1, "class" if kw == "class" else "func", f"ck:{rest}", ln.strip()))
    elif ext == ".sfz":
        for idx, ln in enumerate(lines):
            m = _SFZ_HDR_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "class", f"sfz:{m.group(1)}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _CSD_SEC_RE.match(ln)
            if m:
                if m.group(1):
                    anchors.append((idx + 1, "class", f"csd:{m.group(1)}", ln.strip()))
                else:
                    anchors.append((idx + 1, "func", f"csd:{m.group(2)}:{m.group(3)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "audio", band=band))


# 5. Mozilla IPDL / Sun XDR IPC (.ipdl, .xdr)
_IPDL_IMP_RE = re.compile(r"^\s*(?:include|using)\b")
_IPDL_DECL_RE = re.compile(r"^\s*(?:(?:async|sync|nested\([^)]*\)|\[[^\]]*\])\s+)*(protocol|struct|union|enum|program|const|typedef)\s+([A-Za-z_][A-Za-z0-9_]*)")
_IPDL_MSG_RE = re.compile(r"^\s*(?:async|sync)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")


def extract_ipdl_xdr_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        if _IPDL_IMP_RE.match(ln):
            if not anchors or anchors[-1][1] != "imports":
                anchors.append((idx + 1, "imports", "ipc:imports", ln.strip()))
            continue
        m = _IPDL_DECL_RE.match(ln)
        if m:
            kw, nm = m.group(1), m.group(2)
            kind = "const" if kw in ("const", "typedef") else "class"
            anchors.append((idx + 1, kind, f"ipc:{nm}", ln.strip()))
            continue
        m = _IPDL_MSG_RE.match(ln)
        if m:
            anchors.append((idx + 1, "func", f"ipc:{m.group(1)}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "ipc", band=band))
