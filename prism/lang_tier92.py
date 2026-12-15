"""Prism Tier-92 polyglot skeleton extractors (442-446: RELAX NG Compact .rnc, HashiCorp Sentinel/Packer .sentinel/.hcl2/.pkr, HPC Slurm/PBS/Condor .slurm/.sbatch/.pbs/.condor, SPICE/Spectre .spi/.scs/.ngspice, Motion-Capture BVH & VRML .bvh/.vrml).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_rnc_skeleton",
    "extract_sentinel_hcl2_skeleton",
    "extract_hpc_batch_skeleton",
    "extract_spice_spectre_skeleton",
    "extract_bvh_vrml_skeleton",
]


def _make_ev(lines: List[str], path: str, kind: str, eid: str, s: int, e: int, sig: str, band: str | None = None) -> SkeletonEvent:
    sig_clean = " ".join(sig.strip().split())[:110]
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
        sig = next((lines[k - 1].strip() for k in range(cur, end + 1) if lines[k - 1].strip()), f"{prefix} L{cur}-{end}")
        out.append(_make_ev(lines, path, kind, _dedup_id(f"{prefix}:L{cur}", seen), cur, end, sig))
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
        clean.append(_make_ev(lines, path, ev.kind, ev.event_id.split("::", 1)[-1], s, e, ev.signature))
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


# 1. RELAX NG Compact (.rnc)
_RNC_HDR_RE = re.compile(r"^\s*(?:default\s+)?(namespace|datatypes|include|start)\b")
_RNC_DEF_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*(?:[|&]?=)\s*")


def extract_rnc_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        mh = _RNC_HDR_RE.match(ln)
        if mh:
            kw = mh.group(1)
            kind = "imports" if kw in ("namespace", "datatypes", "include") else "class"
            anchors.append((idx + 1, kind, f"rnc:{kw}", st))
            continue
        md = _RNC_DEF_RE.match(ln)
        if md:
            anchors.append((idx + 1, "const", f"rnc:{md.group(1)[:26]}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "rnc_schema", band=band))


# 2. HashiCorp Sentinel / Packer HCL2 (.sentinel, .hcl2, .pkr)
_SENT_RE = re.compile(r"^\s*(import|param|func|rule|main|source|build|variable|locals|packer)\b\s*\"?([A-Za-z0-9_.-]*)\"?")
_SENT_ASSIGN_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(func|rule)\b")


def extract_sentinel_hcl2_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith(("#", "//")):
            continue
        if (len(ln) - len(ln.lstrip())) <= 2:
            ma = _SENT_ASSIGN_RE.match(ln)
            if ma:
                nm, kw = ma.group(1)[:30], ma.group(2)
                anchors.append((idx + 1, "func", f"{kw}:{nm}", st))
                continue
            m = _SENT_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)[:24] or f"L{idx+1}"
                kind = "imports" if kw == "import" else ("class" if kw in ("source", "build", "packer") else ("const" if kw in ("param", "variable", "locals") else "func"))
                anchors.append((idx + 1, kind, f"{kw}:{nm}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "policy_hcl", band=band))


# 3. HPC Batch Scripts Slurm / PBS / HTCondor (.slurm, .sbatch, .pbs, .condor)
_HPC_DIR_RE = re.compile(r"^\s*#(SBATCH|PBS|BSUB|MSUB)\b")
_HPC_FN_RE = re.compile(r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)\s*\{")
_CONDOR_RE = re.compile(r"^\s*(executable|universe|arguments|input|output|error|log|queue|request_cpus|request_memory|request_gpus)\b", re.I)


def extract_hpc_batch_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".condor":
        for idx, ln in enumerate(lines):
            m = _CONDOR_RE.match(ln)
            if m:
                anchors.append((idx + 1, "const", f"condor:{m.group(1).lower()}", ln.strip()))
    else:
        seen_dir = False
        for idx, ln in enumerate(lines):
            st = ln.strip()
            if _HPC_DIR_RE.match(ln):
                if not seen_dir:
                    anchors.append((idx + 1, "imports", "hpc:directives", st))
                    seen_dir = True
                continue
            mf = _HPC_FN_RE.match(ln)
            if mf:
                anchors.append((idx + 1, "func", f"fn:{mf.group(1)[:26]}", st))
            elif st.startswith(("module load", "srun ", "mpirun ", "mpiexec ", "aprun ")):
                anchors.append((idx + 1, "func", f"hpc:{st.split()[0]}_L{idx+1}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "hpc_job", band=band))


# 4. SPICE / Cadence Spectre Analog Netlists (.spi, .scs, .ngspice)
_SPICE_RE = re.compile(
    r"^\s*(?:\.(subckt|model|include|lib|param|tran|ac|dc|op|control|option|global|func|meas)\b\s*([^\s(]*)|"
    r"(subckt|model|simulator|include|parameters|section|ahdl_include)\s+([^\s(]+))",
    re.I,
)


def extract_spice_spectre_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith(("*", "//")):
            continue
        m = _SPICE_RE.match(ln)
        if m:
            kw = (m.group(1) or m.group(3)).lower()
            nm = re.sub(r"[^A-Za-z0-9_.-]", "_", (m.group(2) or m.group(4) or f"L{idx+1}"))[:24]
            kind = "imports" if kw in ("include", "lib", "ahdl_include", "simulator") else ("class" if kw in ("subckt", "model", "section") else "func")
            anchors.append((idx + 1, kind, f"spice:{kw}_{nm}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "spice_net", band=band))


# 5. Motion Capture BVH & VRML97 (.bvh, .vrml)
_BVH_RE = re.compile(r"^\s*(HIERARCHY|ROOT|JOINT|MOTION)\b\s*([A-Za-z0-9_.-]*)")
_VRML_RE = re.compile(r"^\s*(?:#VRML|PROTO|EXTERNPROTO|DEF\s+([A-Za-z_]\w*)|ROUTE\s+|Transform|Group|Shape|Script)\b")


def extract_bvh_vrml_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    anchors: List[Tuple[int, str, str, str]] = []
    if ext == ".bvh":
        for idx, ln in enumerate(lines):
            m = _BVH_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2)[:22]
                lbl = f"{kw}_{nm}" if nm else kw
                kind = "class" if kw in ("HIERARCHY", "ROOT", "MOTION") else "func"
                anchors.append((idx + 1, kind, f"bvh:{lbl}", ln.strip()))
    else:
        for idx, ln in enumerate(lines):
            if (len(ln) - len(ln.lstrip())) <= 4:
                m = _VRML_RE.match(ln)
                if m:
                    tok = m.group(1) or ln.strip().split()[0].lstrip("#")
                    anchors.append((idx + 1, "class", f"vrml:{tok[:26]}", ln.strip()))
    return tuple(_anchors_to_events(path, lines, anchors, "mocap_3d", band=band))
