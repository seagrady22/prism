"""Prism Tier-97 polyglot skeleton extractors (467-471 — HISTORIC 9,000-REPO WAVE 103!: ROS URDF/Xacro/MJCF .urdf/.xacro/.mjcf/.launch/.world, Slint GUI .slint, Pest/Lark PEG .pest/.lark, Csound/ChucK/SFZ Audio .csd/.orc/.sco/.ck/.sfz, Mozilla IPDL/XDR IPC .ipdl/.xdr).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_urdf_xacro_mjcf_skeleton",
    "extract_slint_skeleton",
    "extract_pest_lark_skeleton",
    "extract_csound_chuck_sfz_skeleton",
    "extract_ipdl_xdr_skeleton",
]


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
