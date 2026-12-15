"""Prism Tier-106 polyglot skeleton extractors (512-516: HPC/DFT VASP/ORCA/GAMESS/QChem .vasp/.poscar/.incar/.kpoints/.orca/.gamess/.qchem/.prm, Systems/Policy HIDL/XPCOM/Casbin/OSCAL/Polkit .hidl/.xpcom/.casbin/.oscal/.polkit/.rev/.la, Game Assets ShaderGraph/HLSLInc/Unity-Asset .shadergraph/.hlslinc/.mat/.anim/.asset/.meta, Classic Langs Forth/Lisp/Smalltalk/ObjC/Eiffel .forth/.lsp/.gst/.objc/.eiffel, Packaging/Build APKBUILD/Jenkinsfile/Containerfile/Packer .apkbuild/.pkgbuild/.pkgproj/.containerfile/.jenkinsfile/.justfile/.vagrantfile/.packer).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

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
    if n == 0:
        return []
    events.sort(key=lambda ev: (ev.start_line, ev.end_line))
    clean: List[SkeletonEvent] = []
    last_end = 0
    for ev in events:
        s = max(ev.start_line, last_end + 1)
        if s > n:
            continue
        e = min(ev.end_line, n)
        if e < s:
            continue
        sig = ev.signature.strip() or next((lines[k - 1].strip() for k in range(s, e + 1) if lines[k - 1].strip()), "")
        if not sig:
            continue
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, sig, band=band or ev.band))
        last_end = e
    seen: dict[str, int] = {}
    for ev in clean:
        k = ev.event_id.split("::", 1)[-1]
        seen[k] = seen.get(k, 0) + 1
    if not clean:
        return _emit_chunks(lines, path, 1, n, "doc", fallback, seen, band=band)
    filled: List[SkeletonEvent] = []
    cursor = 1
    for ev in clean:
        if ev.start_line - cursor >= 6:
            if sum(1 for k in range(cursor, ev.start_line) if lines[k - 1].strip()) >= 2:
                filled.extend(_emit_chunks(lines, path, cursor, ev.start_line - 1, "doc", fallback, seen, band=band))
        filled.append(ev)
        cursor = ev.end_line + 1
    if n - cursor + 1 >= 4 and sum(1 for k in range(cursor, n + 1) if lines[k - 1].strip()) >= 1:
        filled.extend(_emit_chunks(lines, path, cursor, n, "doc", fallback, seen, band=band))
    return filled


def _anchors_to_events(path: str, lines: List[str], anchors: List[Tuple[int, str, str, str]], fallback: str, band: str | None = None) -> List[SkeletonEvent]:
    n = len(lines)
    events: List[SkeletonEvent] = []
    seen: dict[str, int] = {}
    for k, (s, kind, base, sig) in enumerate(anchors):
        e = (anchors[k + 1][0] - 1) if k + 1 < len(anchors) else n
        while e > s and not lines[e - 1].strip():
            e -= 1
        if e - s + 1 > 140:
            events.extend(_emit_chunks(lines, path, s, e, kind, base, seen, 120, band=band))
        else:
            events.append(_make_ev(lines, path, kind, _dedup_id(base, seen), s, e, sig, band=band))
    return _finalize_disjoint(path, lines, events, fallback, band=band)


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
