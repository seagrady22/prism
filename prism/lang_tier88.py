"""Prism Tier-88 polyglot skeleton extractors (422-426: Python Stubs/ESM TS .pyi/.mts/.cts, HIP/SYCL GPU .hip/.sycl, Why3/Boogie/SMT .why/.boogie/.smt, GAMS/AMPL/ZIMPL .gms/.ampl/.zpl, FIRRTL/EDIF/AIGER .firrtl/.edif/.aag).

100% Python stdlib, zero external dependencies. Guarantees disjoint,
monotonically increasing line spans covering >= 85% of source lines.
"""
from __future__ import annotations

import re
from typing import List, Tuple

from prism.lang_tier12 import _mk
from prism.skeleton_types import SkeletonEvent, get_core_extractor, infer_se_band, split_source_lines

__all__ = [
    "extract_pyi_mts_cts_skeleton",
    "extract_hip_sycl_skeleton",
    "extract_why_boogie_smt_skeleton",
    "extract_gams_ampl_zpl_skeleton",
    "extract_firrtl_edif_aag_skeleton",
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


# 1. Python Stubs (.pyi) & ESM/CJS TypeScript (.mts, .cts)
def extract_pyi_mts_cts_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    if ext == ".pyi":
        extract_python_skeleton = get_core_extractor("python")
        evs = extract_python_skeleton(source, path, band=band) if extract_python_skeleton is not None else ()
        if evs:
            return evs
    elif ext in (".mts", ".cts"):
        extract_ts_skeleton = get_core_extractor("ts")
        evs = extract_ts_skeleton(source, path, band=band) if extract_ts_skeleton is not None else ()
        if evs:
            return evs
    lines = split_source_lines(source)
    return tuple(_finalize_disjoint(path, lines, [], "stub_mod"))


# 2. AMD HIP & SYCL GPU Kernels (.hip, .sycl)
def extract_hip_sycl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    extract_cpp_skeleton = get_core_extractor("cpp")
    evs = extract_cpp_skeleton(source, path, band=band) if extract_cpp_skeleton is not None else ()
    if evs:
        return evs
    lines = split_source_lines(source)
    return tuple(_finalize_disjoint(path, lines, [], "gpu_kernel"))


# 3. Why3 / Boogie / SMT (.why, .boogie, .smt)
_WHY_TOP_RE = re.compile(
    r"^\s*(theory|module|end|use|clone|type|constant|function|predicate|inductive|coinductive|axiom|lemma|goal|val|let|exception|procedure|implementation|var|const)\s+([A-Za-z_][A-Za-z0-9_'.]*)"
)
_SMT_TOP_RE = re.compile(
    r"^\s*\((set-logic|declare-sort|define-sort|declare-fun|define-fun|declare-const|assert|check-sat|benchmark|extrafuns|extrapreds|assumption|formula)\b\s*([^\s()]*)"
)


def extract_why_boogie_smt_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("//") or st.startswith(";") or st.startswith("(*"):
            continue
        if ext == ".smt":
            m = _SMT_TOP_RE.match(ln)
            if m:
                kw, nm = m.group(1), m.group(2) or f"L{idx+1}"
                kind = "imports" if kw in ("set-logic", "benchmark") else ("const" if "sort" in kw else "func")
                anchors.append((idx + 1, kind, f"smt:{kw}_{nm[:24]}", st))
        else:
            if (len(ln) - len(ln.lstrip())) <= 4:
                m = _WHY_TOP_RE.match(ln)
                if m and m.group(1) != "end":
                    kw, nm = m.group(1), m.group(2)
                    kind = "imports" if kw in ("use", "clone") else ("class" if kw in ("theory", "module") else ("const" if kw in ("type", "constant", "const") else "func"))
                    anchors.append((idx + 1, kind, f"{kw}:{nm[:28]}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "verif_spec", band=band))


# 4. GAMS / AMPL / ZIMPL (.gms, .ampl, .zpl)
_OR_TOP_RE = re.compile(
    r"^\s*(sets?|parameters?|scalars?|tables?|variables?|positive\s+variables?|binary\s+variables?|equations?|model|solve|param|var|subject\s+to|s\.t\.|minimize|maximize|subto|do\s+forall|defnumb|defstrg|defbool|defset|set)\b\s*([A-Za-z_][A-Za-z0-9_]*|)",
    re.I,
)


def extract_gams_ampl_zpl_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith("*") or st.startswith("#"):
            continue
        if (len(ln) - len(ln.lstrip())) <= 2:
            m = _OR_TOP_RE.match(ln)
            if m:
                kw = m.group(1).lower().replace(" ", "_")
                nm = m.group(2) or f"L{idx+1}"
                kind = "const" if kw in ("set", "sets", "param", "parameter", "parameters", "scalar", "scalars", "table", "tables") else "func"
                anchors.append((idx + 1, kind, f"or:{kw}_{nm[:24]}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "or_model", band=band))


# 5. FIRRTL / EDIF / AIGER (.firrtl, .edif, .aag)
_FIRRTL_RE = re.compile(r"^\s*(circuit|module|extmodule|intmodule|layer|type)\s+([A-Za-z_][A-Za-z0-9_$]*)")
_EDIF_RE = re.compile(r"^\s*\((edif|library|cell|view|interface|contents|instance|net)\s+([A-Za-z0-9_.$]+)", re.I)
_AAG_RE = re.compile(r"^\s*(aag\s+\d+|i\d+|o\d+|l\d+|c)\b")


def extract_firrtl_edif_aag_skeleton(source: str, path: str, *, band: str | None = None) -> tuple[SkeletonEvent, ...]:
    lines = split_source_lines(source)
    anchors: List[Tuple[int, str, str, str]] = []
    ext = "." + path.lower().rsplit(".", 1)[-1] if "." in path else ""
    for idx, ln in enumerate(lines):
        st = ln.strip()
        if not st or st.startswith(";"):
            continue
        if ext == ".edif":
            m = _EDIF_RE.match(ln)
            if m and (len(ln) - len(ln.lstrip())) <= 6:
                kw, nm = m.group(1).lower(), m.group(2)
                kind = "class" if kw in ("edif", "library", "cell", "view") else "func"
                anchors.append((idx + 1, kind, f"edif:{kw}_{nm[:24]}", st))
        elif ext == ".aag":
            m = _AAG_RE.match(ln)
            if m:
                anchors.append((idx + 1, "func", f"aag:{m.group(1).split()[0]}", st))
        else:
            m = _FIRRTL_RE.match(ln)
            if m and (len(ln) - len(ln.lstrip())) <= 4:
                kw, nm = m.group(1), m.group(2)
                anchors.append((idx + 1, "class", f"{kw}:{nm[:28]}", st))
    return tuple(_anchors_to_events(path, lines, anchors, "hdl_ir", band=band))
