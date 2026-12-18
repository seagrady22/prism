"""Prism Tier-106 polyglot skeleton extractors (512-516: HPC/DFT VASP/ORCA/GAMESS/QChem .vasp/.poscar/.incar/.kpoints/.orca/.gamess/.qchem/.prm, Systems/Policy HIDL/XPCOM/Casbin/OSCAL/Polkit .hidl/.xpcom/.casbin/.oscal/.polkit/.rev/.la, Game Assets ShaderGraph/HLSLInc/Unity-Asset .shadergraph/.hlslinc/.mat/.anim/.asset/.meta, Classic Langs Forth/Lisp/Smalltalk/ObjC/Eiffel .forth/.lsp/.gst/.objc/.eiffel, Packaging/Build APKBUILD/Jenkinsfile/Containerfile/Packer .apkbuild/.pkgbuild/.pkgproj/.containerfile/.jenkinsfile/.justfile/.vagrantfile/.packer).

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
    "extract_hpc_vasp_orca_skeleton",
    "extract_hidl_casbin_polkit_skeleton",
    "extract_shadergraph_unity_asset_skeleton",
    "extract_classic_forth_lsp_objc_skeleton",
    "extract_pkgbuild_jenkins_packer_skeleton",
]

TIER106_SUFFIXES = (
    ".vasp", ".poscar", ".incar", ".kpoints", ".orca", ".gamess", ".qchem", ".prm",
    ".hidl", ".xpcom", ".casbin", ".oscal", ".polkit", ".rev", ".la",
    ".shadergraph", ".hlslinc", ".mat", ".anim", ".asset", ".meta",
    ".forth", ".lsp", ".gst", ".objc", ".eiffel",
    ".apkbuild", ".pkgbuild", ".pkgproj", ".containerfile", ".jenkinsfile", ".justfile", ".vagrantfile", ".packer",
)


# 1. HPC/DFT Input (.vasp, .poscar, .incar, .kpoints, .orca, .gamess, .qchem, .prm)
_HPC_SEC_RE = re.compile(r"^\s*(?:%([A-Za-z0-9_]+)|\$([A-Za-z0-9_]+)|\*\s*(xyz|int|gzmt)|(BONDS|ANGLES|DIHEDRALS|IMPROPER|NONBONDED|ATOMS|Direct|Cartesian|Selective\s+dynamics|Automatic|Monkhorst|Gamma)\b|([A-Z][A-Z0-9_]{2,})\s*=)")


def extract_hpc_vasp_orca_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _HPC_SEC_RE.match(ln)
        if m and len(anchors) < 100:
            tok = next(g for g in m.groups() if g)
            anchors.append((idx + 1, "const", f"hpc:{tok[:24]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "hpc", band=band))


# 2. Systems/Policy HIDL/XPCOM/Casbin/OSCAL/Polkit (.hidl, .xpcom, .casbin, .oscal, .polkit, .rev, .la)
_HIDL_RE = re.compile(r"^\s*(package|import|interface|struct|enum|union|typedef|oneway)\s+([A-Za-z_][A-Za-z0-9_.:@]*)")
_CASBIN_RE = re.compile(r"^\s*\[([A-Za-z0-9_.-]+)\]\s*$")
_POLKIT_RE = re.compile(r"^\s*(polkit\.addRule|polkit\.addAdminRule|<(?:action|policyconfig|catalog|group|control)\b)")


def extract_hidl_casbin_polkit_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _HIDL_RE.match(ln)
        if m and len(anchors) < 120:
            kw, nm = m.group(1), m.group(2)
            kind = "imports" if kw in ("package", "import") else ("func" if kw == "oneway" else "class")
            anchors.append((idx + 1, kind, f"idl:{nm[:28]}", ln.strip()))
            continue
        m = _CASBIN_RE.match(ln)
        if m and len(anchors) < 120:
            anchors.append((idx + 1, "class", f"sec:{m.group(1)[:28]}", ln.strip()))
            continue
        m = _POLKIT_RE.match(ln)
        if m and len(anchors) < 120:
            anchors.append((idx + 1, "func", f"pol:L{idx+1}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "policy", band=band))


# 3. Game Assets ShaderGraph/HLSLInc/Unity (.shadergraph, .hlslinc, .mat, .anim, .asset, .meta)
_HLSLI_RE = re.compile(r"^\s*(?:#include\b|struct\s+([A-Za-z_]\w*)|cbuffer\s+([A-Za-z_]\w*)|(?:void|float\d*|half\d*|int\d*|uint\d*|bool)\s+([A-Za-z_]\w*)\s*\()")
_UNI_HDR_RE = re.compile(r"^(?:---\s+!u!\d+\s+&\d+|([A-Z][A-Za-z0-9_]+):|\s*\"m_Name\"\s*:\s*\"([^\"]+)\")")


def extract_shadergraph_unity_asset_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".hlslinc":
        for idx, ln in enumerate(lines):
            m = _HLSLI_RE.match(ln)
            if m and len(anchors) < 120:
                if ln.lstrip().startswith("#include"):
                    if not anchors or anchors[-1][1] != "imports":
                        anchors.append((idx + 1, "imports", "hlsl:includes", ln.strip()))
                else:
                    nm = m.group(1) or m.group(2) or m.group(3)
                    kind = "func" if m.group(3) else "class"
                    anchors.append((idx + 1, kind, f"hlsl:{nm[:28]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _UNI_HDR_RE.match(ln)
            if m and len(anchors) < 100:
                nm = m.group(1) or m.group(2) or f"L{idx+1}"
                anchors.append((idx + 1, "class", f"asset:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "asset", band=band))


# 4. Classic Langs Forth/Lisp/Smalltalk/ObjC/Eiffel (.forth, .lsp, .gst, .objc, .eiffel)
_FORTH_RE = re.compile(r"^\s*:\s+(\S+)")
_LSP_RE = re.compile(r"^\s*\((defun|defmacro|defclass|defstruct|defvar|defparameter|defpackage|in-package|defmethod)\s+([^\s()]+)", re.IGNORECASE)
_OBJC_RE = re.compile(r"^\s*(?:@(interface|implementation|protocol)\s+([A-Za-z_]\w*)|([+-])\s*\([^)]+\)\s*([A-Za-z_]\w*))")
_EIFFEL_RE = re.compile(r"^\s*(class|deferred\s+class|expanded\s+class|inherit|create|feature)\b(?:\s+([A-Za-z_][A-Za-z0-9_]*))?", re.IGNORECASE)
_GST_RE = re.compile(r"^\s*(?:([A-Z][A-Za-z0-9_]*)\s+(?:subclass:|extend\s*\[)|([a-z][A-Za-z0-9_:]*)[\s\[]*$)")


def extract_classic_forth_lsp_objc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".forth":
        for idx, ln in enumerate(lines):
            m = _FORTH_RE.match(ln)
            if m and len(anchors) < 120:
                anchors.append((idx + 1, "func", f"fth:{m.group(1)[:28]}", ln.strip()))
    elif ext == ".lsp":
        for idx, ln in enumerate(lines):
            m = _LSP_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1).lower(), m.group(2)
                kind = "class" if kw in ("defclass", "defstruct", "defpackage") else "func"
                anchors.append((idx + 1, kind, f"lsp:{nm[:28]}", ln.strip()))
    elif ext == ".objc":
        for idx, ln in enumerate(lines):
            m = _OBJC_RE.match(ln)
            if m and len(anchors) < 120:
                if m.group(1):
                    anchors.append((idx + 1, "class", f"objc:{m.group(2)[:28]}", ln.strip()))
                else:
                    anchors.append((idx + 1, "func", f"objc:{m.group(4)[:28]}", ln.strip()))
    elif ext == ".eiffel":
        for idx, ln in enumerate(lines):
            m = _EIFFEL_RE.match(ln)
            if m and len(anchors) < 120:
                kw, nm = m.group(1).lower(), m.group(2) or f"L{idx+1}"
                anchors.append((idx + 1, "class", f"eif:{kw}:{nm[:24]}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            m = _GST_RE.match(ln)
            if m and len(anchors) < 120:
                nm = m.group(1) or m.group(2)
                anchors.append((idx + 1, "class" if m.group(1) else "func", f"gst:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "classic", band=band))


# 5. Packaging/Build (.apkbuild, .pkgbuild, .pkgproj, .containerfile, .jenkinsfile, .justfile, .vagrantfile, .packer)
_PKG_FN_RE = re.compile(r"^\s*(?:([a-zA-Z_][a-zA-Z0-9_-]*)\s*\(\)\s*\{|stage\s*\(\s*['\"]([^'\"]+)['\"]|FROM\s+(\S+)|(?:source|build|variable|locals)\s+\"([^\"]+)\"|def\s+([A-Za-z_]\w*)|([a-z][a-z0-9_-]*):(?:\s|$))")


def extract_pkgbuild_jenkins_packer_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        m = _PKG_FN_RE.match(ln)
        if m and len(anchors) < 120:
            nm = next((g for g in m.groups() if g), f"L{idx+1}")
            kind = "class" if ln.lstrip().startswith(("FROM", "source", "build")) else "func"
            anchors.append((idx + 1, kind, f"pkg:{nm[:28]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "pkg", band=band))
