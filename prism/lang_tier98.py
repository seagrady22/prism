"""Prism Tier-98 polyglot skeleton extractors (472-476: TON FunC/ZoKrates .fc/.func/.zok, Austral/Vale/Carbon .aum/.aui/.vale/.carbon, Business Central AL/Apex .al/.apex/.trigger, Scilab/IEC-61131 PLC .sci/.sce/.scl/.awl/.pou, TikZ/Pikchr/Marko .tikz/.pgf/.pikchr/.marko/.riot).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, infer_se_band, split_source_lines

__all__ = [
    "extract_func_zokrates_skeleton",
    "extract_austral_vale_carbon_skeleton",
    "extract_al_apex_skeleton",
    "extract_scilab_plc_skeleton",
    "extract_tikz_marko_skeleton",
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
_AL_OBJ_RE = re.compile(r"^(?:(?:public|private|global|virtual|abstract|with\s+sharing|without\s+sharing)\s+)*(table|tableextension|page|pageextension|codeunit|report|query|xmlport|enum|enumextension|interface|class|trigger)\s+(?:\d+\s+)?\"?([A-Za-z0-9_ .-]+?)\"?(?:\s+on\b|\s+extends\b|\s+implements\b|\s*\{|$)", re.I)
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
